import os
import requests
import polyline
import pandas as pd
import geopandas as gpd
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional

from trip_functions.stworz_plan_podrozy import stworz_plan_podrozy

app = FastAPI(title="Niezbędnik Podróżnika")

# Wczytanie danych przy starcie kontenera
atrybuty = pd.read_csv("atrakcje_atrybuty.csv")
gdf = gpd.read_file("atrakcje.geojson").merge(atrybuty, on="ID")

GOOGLE_API_KEY_ENV = os.getenv("GOOGLE_API_KEY", "")


class PlanRequest(BaseModel):
    miasto: str
    liczba_dni: int
    liczba_godzin: int
    pref_hist: float
    pref_rozr: float
    pref_natu: float
    nocleg_lat: float
    nocleg_lon: float
    tryb_podrozy: str = "WALK"  # "WALK" lub "TRANSIT"
    api_key: Optional[str] = None


def pobierz_trase_google(start_latlon, end_latlon, api_key, tryb="WALK"):
    url = "https://routes.googleapis.com/directions/v2:computeRoutes"
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": "routes.duration,routes.polyline.encodedPolyline,routes.legs.steps.transitDetails"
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

            linie = []
            for leg in route.get("legs", []):
                for step in leg.get("steps", []):
                    td = step.get("transitDetails")
                    if td and "transitLine" in td:
                        nazwa = td["transitLine"].get("nameShort") or td["transitLine"].get("name", "")
                        typ = td["transitLine"].get("vehicle", {}).get("name", {}).get("text", "")
                        linie.append(f"{typ} {nazwa}".strip())

            opis = " → ".join(linie) if linie else ("Komunikacja miejska" if tryb == "TRANSIT" else "Pieszo")
            return punkty, czas_min, opis
    except Exception:
        pass
    return None, None, None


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

    return {"dni": dni_wynik}


app.mount("/static", StaticFiles(directory="static"), name="static")