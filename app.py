import math
import unicodedata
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

app = FastAPI(title="Niezbędnik Podróżnika") #utworzenie aplikacji fastAPI

from sqlalchemy import create_engine

engine = create_engine(os.getenv("DATABASE_URL"))
gdf = gpd.read_postgis(
    """SELECT a.*, b.ciekawosc, b.historia, b.rozrywka, b.natura
       FROM atrakcje a JOIN atrakcje_atrybuty b ON a."ID" = b."ID" """,
    engine,
    geom_col="geometry"
)

# klucz API google oraz kolory używane do oznaczania poszczególnych dni
GOOGLE_API_KEY_ENV = os.getenv("GOOGLE_API_KEY", "")
KOLORY_HEX = ["#2563eb", "#16a34a", "#9333ea", "#ea580c", "#dc2626", "#0891b2", "#ca8a04"]

# określenie danych, które użytkownik musi przesłać, aby wygenerować plan
class PlanRequest(BaseModel):
    miasto: str
    liczba_dni: int
    liczba_godzin: int
    pref_hist: float
    pref_rozr: float
    pref_natu: float
    nocleg_lat: float
    nocleg_lon: float
    tryb_podrozy: str = "OPTIMAL"  # "OPTIMAL", "WALK" lub "TRANSIT"
    api_key: Optional[str] = None

# funkcja pobiera z google maps trasę między dwoma punktami
# zwraca przebieg trasy, czas przejazdu i jaki dokładnie transport wybrać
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

            # informacje o liniach i przystankach komunikacji miejskiej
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

# przygotowanie dane planu podróży, połączenie planu z informacjami o trasach i czasie
def zbuduj_dane_planu(req: PlanRequest):
    gdf_miasto = gdf[gdf["Miasto"] == req.miasto].copy()
    # dla wstępnego planowania (klastrowania) tryb OPTIMAL i TRANSIT zakładają szybsze przemieszczanie na długich dystansach
    tryb_planista = "Pieszo" if req.tryb_podrozy == "WALK" else "Komunikacja miejska"
    klucz = req.api_key or GOOGLE_API_KEY_ENV

    wycieczka = stworz_plan_podrozy(
        gdf_miasto,
        req.liczba_dni,
        req.liczba_godzin,
        req.pref_hist,
        req.pref_rozr,
        req.pref_natu,
        nocleg_lat_lon=(req.nocleg_lat, req.nocleg_lon),
        tryb_podrozy=tryb_planista
    )

    # przygotowanie dodatkowych informacji o atrakcjach
    atrakcje_meta = gdf_miasto.set_index("Nazwa_atrakcji")[["Kategoria", "Opis", "Y", "X"]].to_dict("index")
    dni_wynik = {}

    # przetwarzanie plany osobno dla każdego dnia
    for dzien, grupa in wycieczka.groupby("dzien"):
        dzien_int = int(dzien)
        elementy = []
        odcinki_trasy = []
        czas_laczny = 0

        # rozdzielenie atrakcji od odcinków przeznaczonych na transport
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
            else: # domyślnie odcinek jest jako linia prosta między punktami
                start_pt = (float(row["start_lat"]), float(row["start_lon"]))
                end_pt = (float(row["end_lat"]), float(row["end_lon"]))
                punkty_linii = [start_pt, end_pt]
                czas_odcinka = int(row["czas_min"])
                czy_transit = (req.tryb_podrozy == "TRANSIT")
                opis_ruchu = "Komunikacja miejska" if czy_transit else "Pieszo"

                if klucz: # jeśli jest klucz API, pobierana jest dokładna trasa z Google Maps
                    if req.tryb_podrozy == "OPTIMAL":
                        # sprawdzenie czasu pieszo
                        w_pts, w_min, w_opis = pobierz_trase_google(start_pt, end_pt, klucz, "WALK")
                        if w_pts is not None and w_min <= 30:
                            punkty_linii, czas_odcinka, opis_ruchu = w_pts, w_min, w_opis
                            czy_transit = False
                        else:
                            # powyżej 30 min pieszo -> przełączenie na komunikację miejską
                            t_pts, t_min, t_opis = pobierz_trase_google(start_pt, end_pt, klucz, "TRANSIT")
                            if t_pts is not None:
                                punkty_linii, czas_odcinka, opis_ruchu = t_pts, t_min, t_opis
                                czy_transit = True
                            elif w_pts is not None:
                                punkty_linii, czas_odcinka, opis_ruchu = w_pts, w_min, w_opis
                                czy_transit = False
                    else:
                        g_pts, g_min, g_opis = pobierz_trase_google(start_pt, end_pt, klucz, req.tryb_podrozy)
                        if g_pts is not None:
                            punkty_linii, czas_odcinka, opis_ruchu = g_pts, g_min, g_opis
                else:
                    # tryb offline (bez klucza Google API) dla OPTIMAL:
                    # w stworz_plan_podrozy przy tryb_planista="Komunikacja miejska" prędkość to 12 km/h,
                    # więc odpowiednik > 30 min pieszo (4.5 km/h, czyli > 2.25 km) to > 11 min w trybie 12 km/h
                    if req.tryb_podrozy == "OPTIMAL":
                        szacowany_pieszo = round(czas_odcinka * (12.0 / 4.5))
                        if szacowany_pieszo <= 30:
                            czas_odcinka = szacowany_pieszo
                            opis_ruchu = "Pieszo"
                            czy_transit = False
                        else:
                            opis_ruchu = "Komunikacja miejska"
                            czy_transit = True

                # dodanie czasu przejazdu i informacji o odcinku do wyniku dnia
                czas_laczny += czas_odcinka
                elementy.append({
                    "rodzaj": "przejscie",
                    "nazwa": row["nazwa"],
                    "czas_min": czas_odcinka,
                    "opis_ruchu": opis_ruchu,
                    "czy_transit": czy_transit
                })
                odcinki_trasy.append({
                    "punkty": punkty_linii,
                    "czy_transit": czy_transit,
                    "opis": f"{row['nazwa']} ({opis_ruchu}, {czas_odcinka} min)"
                })

        dni_wynik[dzien_int] = {
            "czas_laczny_min": czas_laczny,
            "elementy": elementy,
            "trasy": odcinki_trasy
        }

    return dni_wynik

# funkcja tworzy obraz mapy z trasami
def generuj_obraz_mapy(dni_wynik, nocleg_lat, nocleg_lon):
    """Renderuje statyczną mapę PNG na czystym podkładzie Google Maps."""
    m = StaticMap(
        1100, 620,
        url_template="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}&apistyle=s.t:2|p.v:off"
    )

    for idx, (dzien, info) in enumerate(dni_wynik.items()):
        kolor = KOLORY_HEX[idx % len(KOLORY_HEX)]
        for trasa in info["trasy"]:
            coords_lonlat = [(pt[1], pt[0]) for pt in trasa["punkty"]]
            if len(coords_lonlat) >= 2:
                m.add_line(Line(coords_lonlat, kolor, 5))

        for el in info["elementy"]:
            if el["rodzaj"] == "atrakcja":
                m.add_marker(CircleMarker((el["lon"], el["lat"]), "#ffffff", 20))
                m.add_marker(CircleMarker((el["lon"], el["lat"]), kolor, 15))

    # marker noclegu
    m.add_marker(CircleMarker((nocleg_lon, nocleg_lat), "#000000", 24))
    m.add_marker(CircleMarker((nocleg_lon, nocleg_lat), "#facc15", 16))

    image = m.render()

    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 12)
    except Exception:
        font = ImageFont.load_default()

    # przeliczenie współrzędnych geo na współrzędne mapy
    def lon_to_x(lon, zoom):
        return ((lon + 180.0) / 360.0) * (2 ** zoom)

    def lat_to_y(lat, zoom):
        lat_rad = math.radians(lat)
        return (1.0 - math.log(math.tan(lat_rad) + (1.0 / math.cos(lat_rad))) / math.pi) / 2.0 * (2 ** zoom)

    # dodanie etykiet z numerem dnia i kolejnością atrakcji
    licznik_etykiet = 0
    for dzien, info in dni_wynik.items():
        nr = 1
        for el in info["elementy"]:
            if el["rodzaj"] == "atrakcja":
                px = int(m._x_to_px(lon_to_x(el["lon"], m.zoom)))
                py = int(m._y_to_px(lat_to_y(el["lat"], m.zoom)))
                etykieta = f"{dzien}.{nr}"

                # Naprzemienne przesunięcie etykiety (nad lub pod punktem), aby uniknąć nakładania
                offset_y = -27 if licznik_etykiet % 2 == 0 else 11
                draw.rectangle([px - 14, py + offset_y, px + 16, py + offset_y + 15], fill="#111827", outline="#ffffff", width=1)
                draw.text((px - 10, py + offset_y + 1), etykieta, fill="#ffffff", font=font)

                nr += 1
                licznik_etykiet += 1

    # zapis mapy do bufora pamięci
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    buf.seek(0)
    return buf

# strona główna aplikacji - zwraca plik html interfejsu użytkownika
@app.get("/")
def index():
    return FileResponse("static/index.html")

# zwraca listę miast wraz ze współrzędnymi geograficznymi atrakcji
@app.get("/api/miasta")
def get_miasta():
    miasta_info = {}
    for miasto, grupa in gdf.groupby("Miasto"):
        miasta_info[miasto] = {
            "lat": float(grupa["Y"].mean()),
            "lon": float(grupa["X"].mean())
        }
    return miasta_info

# endpoint API odpowiedzialny za wygenerowanie planu w formacie danych
@app.post("/api/plan")
def generuj_plan(req: PlanRequest):
    return {"dni": zbuduj_dane_planu(req)}

# generuje dokument PDF z planem
# zawiera plan podróży, mapę, szczegóły trasy dla każdego dnia
@app.post("/api/pdf")
def generuj_pdf(req: PlanRequest):
    dni_wynik = zbuduj_dane_planu(req)
    mapa_buf = generuj_obraz_mapy(dni_wynik, req.nocleg_lat, req.nocleg_lon)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # fonty
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    font_bold_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    pdf.add_font("DejaVu", "", font_path)
    pdf.add_font("DejaVu", "B", font_bold_path)

    # tytuł dokumentu i podstawowe informacje o wycieczce
    pdf.set_font("DejaVu", "B", 18)
    pdf.cell(0, 10, f"Plan podróży: {req.miasto}", new_x="LMARGIN", new_y="NEXT")

    tryb_nazwy = {
        "OPTIMAL": "Optymalnie (pieszo do 30 min, powyżej komunikacja)",
        "TRANSIT": "Komunikacja miejska",
        "WALK": "Pieszo"
    }
    tryb_txt = tryb_nazwy.get(req.tryb_podrozy, req.tryb_podrozy)

    pdf.set_font("DejaVu", "", 10)
    pdf.set_text_color(80, 80, 80)
    pdf.cell(
        0, 6,
        f"Liczba dni: {req.liczba_dni} | Czas dziennie: {req.liczba_godzin}h | "
        f"Nocleg: {req.nocleg_lat:.4f}, {req.nocleg_lon:.4f}",
        new_x="LMARGIN", new_y="NEXT"
    )
    pdf.cell(0, 6, f"Tryb: {tryb_txt}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # umieszczenie mapy
    pdf.image(mapa_buf, x=10, w=190)
    pdf.set_font("DejaVu", "", 8)
    pdf.cell(0, 5, "Legenda mapy: Żółty punkt = Nocleg (Start/Meta) | Etykiety [Dzień.Punkt] = kolejność zwiedzania", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    for idx, (dzien, info) in enumerate(dni_wynik.items()):
        hex_col = KOLORY_HEX[idx % len(KOLORY_HEX)].lstrip("#")
        r, g, b = tuple(int(hex_col[i:i+2], 16) for i in (0, 2, 4))

        godz = info["czas_laczny_min"] // 60
        mins = info["czas_laczny_min"] % 60

        pdf.set_x(pdf.l_margin)
        pdf.set_fill_color(r, g, b)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("DejaVu", "B", 12)
        pdf.cell(0, 8, f"  Dzień {dzien} (łączny czas: {godz} godz. {mins} min)", fill=True, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

        # wypisanie atrakcji i przejść w kolejności zaplanowanej dla danego dnia
        nr_punktu = 1
        for el in info["elementy"]:
            if el["rodzaj"] == "atrakcja":
                pdf.set_x(pdf.l_margin)
                pdf.set_text_color(20, 20, 20)
                pdf.set_font("DejaVu", "B", 10)
                pdf.multi_cell(0, 6, f"{dzien}.{nr_punktu}. {el['nazwa']} — zwiedzanie: {el['czas_min']} min ({el['kategoria']})", new_x="LMARGIN", new_y="NEXT")
                if el.get("opis"):
                    pdf.set_x(14)
                    pdf.set_text_color(90, 90, 90)
                    pdf.set_font("DejaVu", "", 9)
                    pdf.multi_cell(0, 5, str(el["opis"]), new_x="LMARGIN", new_y="NEXT")
                nr_punktu += 1
            else:
                pdf.set_x(14)
                pdf.set_text_color(r, g, b)
                pdf.set_font("DejaVu", "", 9)
                pdf.multi_cell(0, 5, f"-> {el['nazwa']} | Transport: {el['opis_ruchu']} ({el['czas_min']} min)", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

    nazwa_pliku = unicodedata.normalize("NFKD", req.miasto).encode("ascii", "ignore").decode("ascii")
    pdf_bytes = bytes(pdf.output())
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=Plan_podrozy_{nazwa_pliku}.pdf"}
    )


app.mount("/static", StaticFiles(directory="static"), name="static")
