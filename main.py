import geopandas as gpd
import webbrowser

gdf = gpd.read_file("atrakcje.geojson")

mapa = gdf.explore(
    tiles="Esri.WorldStreetMap",  # działa bez klucza API i bez blokad lokalnych plików
    column="Kategoria",
    tooltip=["Nazwa_atrakcji", "Kategoria"],
    popup=["Nazwa_atrakcji", "Kategoria", "Czas_min", "Miasto", "Opis"],
    marker_kwds={"radius": 8, "fill": True},
    legend=True
)

mapa.save("mapa_atrakcji.html")
webbrowser.open("mapa_atrakcji.html")