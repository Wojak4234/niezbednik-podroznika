import math
import io
import os
import requests
import polyline
import pandas as pd
import geopandas as gpd
from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
from fpdf import FPDF
from staticmap import StaticMap, Line, CircleMarker
from PIL import Image, ImageDraw, ImageFont

from trip_functions.stworz_plan_podrozy import stworz_plan_podrozy

app = FastAPI(title="Niezbędnik Podróżnika")

atrybuty = pd.read_csv("atrakcje_atrybuty.csv")
gdf = gpd.read_file("atrakcje.geojson").merge(atrybuty, on="ID")

GOOGLE_API_KEY_ENV = os.getenv("GOOGLE_API_KEY", "")
KOLORY_HEX = ["#2563eb", "#16a34a", "#9333ea", "#ea580c", "#dc2626", "#0891b2", "#ca8a04"]


class PlanRequest(BaseModel):
    miasto: str
    liczba_dni: int
    liczba_godzin: int
    pref_hist: float
    pref_rozr: float
    pref_natu: float
    nocleg_lat: float
    nocleg_lon: float
    tryb_podrozy: str = "WALK"
    api_key: Optional[str] = None


def pobierz_trase_google(start_latlon, end_latlon, api_key, tryb="WALK"):
    url = "https://routes.googleapis.com/directions/v2:computeRoutes"
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": "routes.duration,routes.polyline.encodedPolyline,routes.legs.steps.transitDetails,routes.legs.steps.travelMode"
    }
    body = {
        "origin": {"location": {"latLng": {"latitude": start_latlon[0], "longitude": start_latlon[1]}}},
        "destination": {"location": {"latLng": {"latitude": end_latlon[0], "longitude": end_latlon[1]}}},
        "travelMode": tryb,
        "languageCode": "pl"
    }
    try:
        res = requests.post(url, json=body, headers=headers, timeout=8)
        data = res.json()
        if "routes" in data and data["routes"]:
            route = data["routes"][0]
            punkty = polyline.decode(route["polyline"]["encodedPolyline"])
            czas_min = round(int(route["duration"].replace("s", "")) / 60)

            etapy_transit = []
            for leg in route.get("legs", []):
                for step in leg.get("steps", []):
                    td = step.get("transitDetails")
                    if td and "transitLine" in td:
                        linia = td["transitLine"].get("nameShort") or td["transitLine"].get("name", "")
                        typ = td["transitLine"].get("vehicle", {}).get("name", {}).get("text", "Komunikacja")
                        skad = td.get("stopDetails", {}).get("departureStop", {}).get("name", "")
                        dokad = td.get("stopDetails", {}).get("arrivalStop", {}).get("name", "")
                        przystanki = td.get("stopCount", "")
                        opis_etapu = f"{typ} {linia}".strip()
                        if skad and dokad:
                            opis_etapu += f" ({skad} -> {dokad}" + (f", {przystanki} przyst.)" if przystanki else ")")
                        etapy_transit.append(opis_etapu)

            if etapy_transit:
                opis = " | ".join(etapy_transit)
            else:
                opis = "Komunikacja miejska / pieszo" if tryb == "TRANSIT" else "Pieszo"
            return punkty, czas_min, opis
    except Exception:
        pass
    return None, None, None


def zbuduj_dane_planu(req: PlanRequest):
    gdf_miasto = gdf[gdf["Miasto"] == req.miasto].copy()
    tryb_opis = "Komunikacja miejska" if req.tryb_podrozy == "TRANSIT" else "Pieszo"
    klucz = req.api_key or GOOGLE_API_KEY_ENV

    wycieczka = stworz_plan_podrozy(
        gdf_miasto,
        req.liczba_dni,
        req.liczba_godzin,
        req.pref_hist,
        req.pref_rozr,
        req.pref_natu,
        nocleg_lat_lon=(req.nocleg_lat, req.nocleg_lon),
        tryb_podrozy=tryb_opis
    )

    atrakcje_meta = gdf_miasto.set_index("Nazwa_atrakcji")[["Kategoria", "Opis", "Y", "X"]].to_dict("index")
    dni_wynik = {}

    for dzien, grupa in wycieczka.groupby("dzien"):
        dzien_int = int(dzien)
        elementy = []
        odcinki_trasy = []
        czas_laczny = 0

        for _, row in grupa.iterrows():
            if row["rodzaj"] == "atrakcja":
                meta = atrakcje_meta.get(row["nazwa"], {})
                czas_laczny += int(row["czas_min"])
                elementy.append({
                    "rodzaj": "atrakcja",
                    "nazwa": row["nazwa"],
                    "czas_min": int(row["czas_min"]),
                    "kategoria": meta.get("Kategoria", ""),
                    "opis": meta.get("Opis", ""),
                    "lat": float(row["start_lat"]),
                    "lon": float(row["start_lon"])
                })
            else:
                start_pt = (float(row["start_lat"]), float(row["start_lon"]))
                end_pt = (float(row["end_lat"]), float(row["end_lon"]))
                punkty_linii = [start_pt, end_pt]
                czas_odcinka = int(row["czas_min"])
                opis_ruchu = tryb_opis

                if klucz:
                    g_pts, g_min, g_opis = pobierz_trase_google(start_pt, end_pt, klucz, req.tryb_podrozy)
                    if g_pts:
                        punkty_linii = g_pts
                        czas_odcinka = g_min
                        opis_ruchu = g_opis

                czas_laczny += czas_odcinka
                elementy.append({
                    "rodzaj": "przejscie",
                    "nazwa": row["nazwa"],
                    "czas_min": czas_odcinka,
                    "opis_ruchu": opis_ruchu
                })
                odcinki_trasy.append({
                    "punkty": punkty_linii,
                    "opis": f"{row['nazwa']} ({opis_ruchu}, {czas_odcinka} min)"
                })

        dni_wynik[dzien_int] = {
            "czas_laczny_min": czas_laczny,
            "elementy": elementy,
            "trasy": odcinki_trasy
        }

    return dni_wynik


def generuj_obraz_mapy(dni_wynik, nocleg_lat, nocleg_lon):
    """Renderuje statyczną mapę PNG z trasami, noclegiem i ponumerowanymi atrakcjami."""
    m = StaticMap(1100, 620, url_template="https://tile.openstreetmap.org/{z}/{x}/{y}.png")

    for idx, (dzien, info) in enumerate(dni_wynik.items()):
        kolor = KOLORY_HEX[idx % len(KOLORY_HEX)]
        for trasa in info["trasy"]:
            coords_lonlat = [(pt[1], pt[0]) for pt in trasa["punkty"]]
            if len(coords_lonlat) >= 2:
                m.add_line(Line(coords_lonlat, kolor, 4))

        for el in info["elementy"]:
            if el["rodzaj"] == "atrakcja":
                m.add_marker(CircleMarker((el["lon"], el["lat"]), "#ffffff", 18))
                m.add_marker(CircleMarker((el["lon"], el["lat"]), kolor, 14))

    # Marker noclegu
    m.add_marker(CircleMarker((nocleg_lon, nocleg_lat), "#000000", 22))
    m.add_marker(CircleMarker((nocleg_lon, nocleg_lat), "#facc15", 14))

    image = m.render()

    # Nanoszenie etykiet [Dzień.Punkt] na wyrenderowany obrazek (projekcja Web Mercator)
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 11)
    except Exception:
        font = ImageFont.load_default()

    def lon_to_x(lon, zoom):
        return ((lon + 180.0) / 360.0) * (2 ** zoom)

    def lat_to_y(lat, zoom):
        lat_rad = math.radians(lat)
        return (1.0 - math.log(math.tan(lat_rad) + (1.0 / math.cos(lat_rad))) / math.pi) / 2.0 * (2 ** zoom)

    for dzien, info in dni_wynik.items():
        nr = 1
        for el in info["elementy"]:
            if el["rodzaj"] == "atrakcja":
                px = int(m._x_to_px(lon_to_x(el["lon"], m.zoom)))
                py = int(m._y_to_px(lat_to_y(el["lat"], m.zoom)))
                etykieta = f"{dzien}.{nr}"
                draw.rectangle([px - 12, py - 24, px + 14, py - 10], fill="#111827")
                draw.text((px - 10, py - 23), etykieta, fill="#ffffff", font=font)
                nr += 1

    buf = io.BytesIO()
    image.save(buf, format="PNG")
    buf.seek(0)
    return buf


@app.get("/")
def index():
    return FileResponse("static/index.html")


@app.get("/api/miasta")
def get_miasta():
    miasta_info = {}
    for miasto, grupa in gdf.groupby("Miasto"):
        miasta_info[miasto] = {
            "lat": float(grupa["Y"].mean()),
            "lon": float(grupa["X"].mean())
        }
    return miasta_info


@app.post("/api/plan")
def generuj_plan(req: PlanRequest):
    return {"dni": zbuduj_dane_planu(req)}


@app.post("/api/pdf")
def generuj_pdf(req: PlanRequest):
    dni_wynik = zbuduj_dane_planu(req)
    mapa_buf = generuj_obraz_mapy(dni_wynik, req.nocleg_lat, req.nocleg_lon)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Rejestracja czcionki z polskimi znakami
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    font_bold_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    pdf.add_font("DejaVu", "", font_path)
    pdf.add_font("DejaVu", "B", font_bold_path)

    # Nagłówek dokumentu
    pdf.set_font("DejaVu", "B", 18)
    pdf.cell(0, 10, f"Plan podróży: {req.miasto}", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("DejaVu", "", 10)
    tryb_txt = "Komunikacja miejska" if req.tryb_podrozy == "TRANSIT" else "Pieszo"
    pdf.set_text_color(80, 80, 80)
    pdf.cell(
        0, 6,
        f"Liczba dni: {req.liczba_dni} | Czas dziennie: {req.liczba_godzin}h | Tryb: {tryb_txt} | "
        f"Nocleg: {req.nocleg_lat:.4f}, {req.nocleg_lon:.4f}",
        new_x="LMARGIN", new_y="NEXT"
    )
    pdf.ln(3)

    # Osadzenie mapy
    pdf.image(mapa_buf, x=10, w=190)
    pdf.set_font("DejaVu", "", 8)
    pdf.cell(0, 5, "Legenda mapy: Żółty punkt = Nocleg (Start/Meta) | Etykiety [Dzień.Punkt] = kolejność zwiedzania", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    # Szczegółowy harmonogram dla każdego dnia
    for idx, (dzien, info) in enumerate(dni_wynik.items()):
        hex_col = KOLORY_HEX[idx % len(KOLORY_HEX)].lstrip("#")
        r, g, b = tuple(int(hex_col[i:i+2], 16) for i in (0, 2, 4))

        godz = info["czas_laczny_min"] // 60
        mins = info["czas_laczny_min"] % 60

        pdf.set_fill_color(r, g, b)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("DejaVu", "B", 12)
        pdf.cell(0, 8, f"  Dzień {dzien} (łączny czas: {godz} godz. {mins} min)", fill=True, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

        nr_punktu = 1
        for el in info["elementy"]:
            if el["rodzaj"] == "atrakcja":
                pdf.set_text_color(20, 20, 20)
                pdf.set_font("DejaVu", "B", 10)
                pdf.multi_cell(0, 6, f"{dzien}.{nr_punktu}. {el['nazwa']} — zwiedzanie: {el['czas_min']} min ({el['kategoria']})")
                if el.get("opis"):
                    pdf.set_text_color(90, 90, 90)
                    pdf.set_font("DejaVu", "", 9)
                    pdf.set_x(14)
                    pdf.multi_cell(0, 5, el["opis"])
                nr_punktu += 1
            else:
                pdf.set_text_color(r, g, b)
                pdf.set_font("DejaVu", "", 9)
                pdf.set_x(14)
                pdf.multi_cell(0, 5, f"-> {el['nazwa']} | Transport: {el['opis_ruchu']} ({el['czas_min']} min)")
        pdf.ln(4)

    pdf_bytes = bytes(pdf.output())
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=Plan_podrozy_{req.miasto}.pdf"}
    )


app.mount("/static", StaticFiles(directory="static"), name="static")