import geopandas as gpd
import folium
import webbrowser
import threading
import http.server
import socketserver
import time

# 1. Wczytanie pliku GeoJSON
gdf = gpd.read_file("atrakcje.geojson")

# 2. Tworzymy bazową mapę (bez domyślnego podkładu, bo dodajemy je ręcznie do LayerControl)
m = folium.Map(location=[51.5194, -0.127], zoom_start=12, tiles=None)

# Podkład 1: Google Maps BEZ restauracji, sklepów i innych POI
folium.TileLayer(
    tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}&apistyle=s.t:2|p.v:off",
    attr="Google",
    name="Google Maps (czysty)"
).add_to(m)

# Podkład 2: Oficjalny OpenStreetMap
folium.TileLayer(
    tiles="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    attr='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors | <a href="https://www.openstreetmap.org/fixthemap">Report a map issue</a>',
    name="OpenStreetMap",
    referrer_policy="origin"
).add_to(m)

# Podkład 3: CartoDB Voyager (zapasowy styl o niemal identycznej kolorystyce jak Wikimedia)
folium.TileLayer(
    tiles="https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png",
    attr='&copy; OSM &copy; CARTO',
    name="OSM Voyager (Carto)"
).add_to(m)

# Podkład 4 i 5: Esri
folium.TileLayer("Esri.WorldStreetMap", name="Esri Street").add_to(m)
folium.TileLayer("Esri.WorldImagery", name="Satelita (Esri)").add_to(m)

# Podkład 6: Wikimedia Maps (dodany na końcu, więc otworzy się jako domyślny)
folium.TileLayer(
    tiles="https://maps.wikimedia.org/osm-intl/{z}/{x}/{y}.png",
    attr='Wikimedia maps | &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    name="Wikimedia Maps",
    referrer_policy="origin"
).add_to(m)

# 3. Nakładamy atrakcje na mapę
# Słownik mapujący Twoje kategorie na (kolor_pinezki, ikona_FontAwesome)
style_kategorii = {
    "Muzea i galerie": ("red", "landmark"),
    "Parki i ogrody": ("green", "tree"),
    "Zabytki i architektura": ("blue", "archway"),
    "Atrakcje miejskie i rozrywka": ("orange", "camera")
}

# Tworzymy grupę warstw (żeby działała w LayerControl)
warstwa_atrakcji = folium.FeatureGroup(name="Atrakcje")

for _, row in gdf.iterrows():
    kat = row["Kategoria"]
    # Pobieramy kolor i ikonę (domyślnie szara pinezka 'info-sign', jeśli trafi się nowa kategoria)
    kolor, ikona = style_kategorii.get(kat, ("gray", "info-sign"))

    # Treść dymku po kliknięciu (HTML)
    popup_html = f"""
    <b>{row['Nazwa_atrakcji']}</b><br>
    <i>{kat}</i> ({row['Czas_min']} min)<br>
    <hr style="margin:4px 0;">
    {row['Opis']}
    """

    folium.Marker(
        location=[row.geometry.y, row.geometry.x],  # Folium wymaga kolejności [Lat, Lon]
        tooltip=f"{row['Nazwa_atrakcji']} ({kat})",
        popup=folium.Popup(popup_html, max_width=250),
        icon=folium.Icon(color=kolor, icon=ikona, prefix="fa")  # prefix="fa" włącza ikony FontAwesome
    ).add_to(warstwa_atrakcji)

warstwa_atrakcji.add_to(m)

# 4. Przełącznik warstw w prawym górnym rogu
folium.LayerControl().add_to(m)

# 5. Zapis do HTML
plik_html = "mapa_atrakcji.html"
m.save(plik_html)

# 6. Uruchomienie lokalnego serwera HTTP, aby przeglądarka wysyłała nagłówek HTTP Referer
PORT = 8000
handler = http.server.SimpleHTTPRequestHandler
httpd = socketserver.TCPServer(("", PORT), handler)

threading.Thread(target=httpd.serve_forever, daemon=True).start()
webbrowser.open(f"http://localhost:{PORT}/{plik_html}")

# Utrzymujemy skrypt przy życiu, żeby serwer działał podczas przeglądania mapy
input("Serwer działa. Naciśnij Enter w konsoli, aby zamknąć...")
httpd.shutdown()