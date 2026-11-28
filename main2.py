import pandas as pd
import geopandas as gpd
import random
import webbrowser

from shapely.geometry import LineString
from trip_functions.stworz_plan_podrozy import stworz_plan_podrozy
from trip_functions.kanban import plan_do_kanban_html

# Preferencje (Wybiera uzytkownik)
MIASTO = "Paryż"

LICZBA_DNI = 4
LICZBA_GODZIN = 8

pref_hist = 0.3
pref_rozr = 0.4
pref_natu = 0.3



# Selekcja atrakcji z 1 miasta
atrybuty = pd.read_csv("atrakcje_atrybuty.csv")

gdf = gpd.read_file("atrakcje.geojson")
gdf = gdf.merge(atrybuty, on="ID")
gdf_miasto = gdf[gdf["Miasto"] == MIASTO]

wycieczka = stworz_plan_podrozy(gdf_miasto, LICZBA_DNI, LICZBA_GODZIN, pref_hist, pref_rozr, pref_natu)

wycieczka = wycieczka.merge(gdf_miasto, left_on="nazwa", right_on="Nazwa_atrakcji", how="left")
wycieczka = gpd.GeoDataFrame(wycieczka, geometry="geometry", crs=gdf_miasto.crs)

for dzien, plan in wycieczka.groupby('dzien'):
    print(f"Dzień {dzien} (łącznie {plan['czas_min'].sum()} min):")
    print(plan[['rodzaj', 'nazwa', 'czas_min']].to_string(index=False))

atrakcje_planu = wycieczka[wycieczka["rodzaj"] == "atrakcja"]

trasy = atrakcje_planu.groupby("dzien")["geometry"].apply(lambda punkty: LineString(list(punkty))).reset_index()
trasy = gpd.GeoDataFrame(trasy, geometry="geometry", crs=gdf_miasto.crs)

mapa = trasy.explore(
    tiles="Esri.WorldStreetMap",
    column="dzien",
    categorical=True,
    style_kwds={"weight": 4},
    legend=False
)

atrakcje_planu.explore(
    m=mapa,
    column="dzien",
    categorical=True,
    tooltip=["Nazwa_atrakcji", "dzien"],
    popup=["Nazwa_atrakcji", "dzien", "Kategoria", "Czas_min", "Miasto", "Opis"],
    marker_kwds={"radius": 8, "fill": True},
    legend=True
)

# Plan w formie tablicy kanban (kolumna = dzień)
with open("kanban_planu.html", "w", encoding="utf-8") as f:
    f.write(plan_do_kanban_html(wycieczka[["dzien", "rodzaj", "nazwa", "czas_min"]]))

mapa.save("mapa_atrakcji.html")
webbrowser.open("mapa_atrakcji.html")