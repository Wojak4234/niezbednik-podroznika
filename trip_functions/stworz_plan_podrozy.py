import pandas as pd
import numpy as np
from sklearn.cluster import KMeans
from pyproj import Geod

geod = Geod(ellps="WGS84")


def czas_przejscia(a, b, predkosc_kmh=4.5):
    """Czas przejścia (lub średniego dojazdu) w minutach. a, b = (lat, lon)."""
    _, _, odleglosc_m = geod.inv(a[1], a[0], b[1], b[0])
    return round(odleglosc_m / (predkosc_kmh * 1000) * 60)


def optymalizuj_kolejnosc_dnia(dane, indeksy, nocleg_lat_lon):
    """Układa atrakcje danego dnia w logiczną pętlę zaczynającą i kończącą się w noclegu."""
    if not indeksy:
        return []
    nieodwiedzone = list(indeksy)
    trasa = []
    aktualny_punkt = nocleg_lat_lon

    while nieodwiedzone:
        najblizszy = min(
            nieodwiedzone,
            key=lambda idx: czas_przejscia(aktualny_punkt, (dane.loc[idx, 'Y'], dane.loc[idx, 'X']))
        )
        trasa.append(najblizszy)
        aktualny_punkt = (dane.loc[najblizszy, 'Y'], dane.loc[najblizszy, 'X'])
        nieodwiedzone.remove(najblizszy)

    return trasa


def rozpisz_dzien(dane, plan, nocleg_lat_lon=None, predkosc_kmh=4.5):
    """Zamienia listę indeksów atrakcji na listę elementów dnia: dojścia/przejścia i atrakcje."""
    if not plan:
        return []

    elementy = []
    # 1. Start z noclegu do pierwszej atrakcji
    if nocleg_lat_lon is not None:
        pierwsza = (dane.loc[plan[0], 'Y'], dane.loc[plan[0], 'X'])
        elementy.append(('przejście', 'Start z noclegu', czas_przejscia(nocleg_lat_lon, pierwsza, predkosc_kmh), nocleg_lat_lon, pierwsza))

    # 2. Atrakcje i przejścia między nimi
    for n, i in enumerate(plan):
        if n > 0:
            a = (dane.loc[plan[n - 1], 'Y'], dane.loc[plan[n - 1], 'X'])
            b = (dane.loc[i, 'Y'], dane.loc[i, 'X'])
            elementy.append(('przejście', f"Przejście -> {dane.loc[i, 'Nazwa_atrakcji']}", czas_przejscia(a, b, predkosc_kmh), a, b))
        pkt = (dane.loc[i, 'Y'], dane.loc[i, 'X'])
        elementy.append(('atrakcja', dane.loc[i, 'Nazwa_atrakcji'], dane.loc[i, 'Czas_min'], pkt, pkt))

    # 3. Powrót z ostatniej atrakcji do noclegu
    if nocleg_lat_lon is not None:
        ostatnia = (dane.loc[plan[-1], 'Y'], dane.loc[plan[-1], 'X'])
        elementy.append(('przejście', 'Powrót do noclegu', czas_przejscia(ostatnia, nocleg_lat_lon, predkosc_kmh), ostatnia, nocleg_lat_lon))

    return elementy


def stworz_plan_podrozy(gdf, liczba_dni, liczba_godzin, pref_hist, pref_rozr, pref_natu, nocleg_lat_lon=None, tryb_podrozy="Pieszo"):
    """Zwraca DataFrame z planem podróży uwzględniającym nocleg i optymalizację trasy."""
    dane = gdf.reset_index(drop=True).copy()
    predkosc_kmh = 12.0 if tryb_podrozy == "Komunikacja miejska" else 4.5

    def czas_planu(plan):
        uporzadkowany = optymalizuj_kolejnosc_dnia(dane, plan, nocleg_lat_lon) if nocleg_lat_lon else plan
        return sum(czas for _, _, czas, _, _ in rozpisz_dzien(dane, uporzadkowany, nocleg_lat_lon, predkosc_kmh))

    dane['wartosc'] = (
        dane['ciekawosc'] * 1.5
        + dane['historia'] * pref_hist
        + dane['rozrywka'] * pref_rozr
        + dane['natura'] * pref_natu
    )

    n_clusters = min(liczba_dni, len(dane))
    dane['dzien'] = KMeans(n_clusters=n_clusters, n_init=10, random_state=42).fit_predict(dane[['Y', 'X']]) + 1

    limit = liczba_godzin * 60
    plany = {d: [] for d in range(1, n_clusters + 1)}
    wybrane = set()

    for dzien, grupa in dane.groupby('dzien'):
        plan = []
        for i in grupa.sort_values('wartosc', ascending=False).index:
            if czas_planu(plan + [i]) <= limit:
                plan.append(i)
        plany[dzien] = plan
        wybrane.update(plan)

    po_wartosci = dane.sort_values('wartosc', ascending=False).index
    for dzien in plany:
        for i in po_wartosci:
            if i not in wybrane and czas_planu(plany[dzien] + [i]) <= limit:
                plany[dzien].append(i)
                wybrane.add(i)

    rekordy = []
    for dzien, plan in plany.items():
        uporzadkowany = optymalizuj_kolejnosc_dnia(dane, plan, nocleg_lat_lon) if nocleg_lat_lon else plan
        for rodzaj, nazwa, czas, start_xy, end_xy in rozpisz_dzien(dane, uporzadkowany, nocleg_lat_lon, predkosc_kmh):
            rekordy.append({
                'dzien': dzien,
                'rodzaj': rodzaj,
                'nazwa': nazwa,
                'czas_min': czas,
                'start_lat': start_xy[0],
                'start_lon': start_xy[1],
                'end_lat': end_xy[0],
                'end_lon': end_xy[1]
            })

    return pd.DataFrame(rekordy)