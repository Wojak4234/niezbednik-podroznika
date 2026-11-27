import pandas as pd
from sklearn.cluster import KMeans
from pyproj import Geod


def czas_przejscia(a, b):
    """Czas przejścia pieszo (4 km/h) w minutach. a, b = (lat, lon)."""
    _, _, odleglosc_m = Geod(ellps="WGS84").inv(a[1], a[0], b[1], b[0])
    return round(odleglosc_m / 4000 * 60)


def rozpisz_dzien(dane, plan):
    """Zamienia listę indeksów atrakcji na listę elementów dnia: atrakcje i przejścia.
    Każdy element to krotka (rodzaj, nazwa, czas w minutach)."""
    elementy = []
    for n, i in enumerate(plan):
        if n > 0:
            a = tuple(dane.loc[plan[n - 1], ['Y', 'X']])
            b = tuple(dane.loc[i, ['Y', 'X']])
            elementy.append(('przejście', 'Przejście', czas_przejscia(a, b)))
        elementy.append(('atrakcja', dane.loc[i, 'Nazwa_atrakcji'], dane.loc[i, 'Czas_min']))
    return elementy


def stworz_plan_podrozy(gdf, liczba_dni, liczba_godzin, pref_hist, pref_rozr, pref_natu):
    """Zwraca DataFrame z planem: kolumny dzien, rodzaj ('atrakcja'/'przejście'), nazwa, czas_min."""
    dane = gdf.reset_index(drop=True).copy()

    def czas_planu(plan):
        return sum(czas for _, _, czas in rozpisz_dzien(dane, plan))

    dane['wartosc'] = (dane['ciekawosc'] * 1.5 + dane['historia'] * pref_hist
                       + dane['rozrywka'] * pref_rozr + dane['natura'] * pref_natu)

    dane['dzien'] = KMeans(n_clusters=liczba_dni, n_init=10, random_state=0).fit_predict(dane[['Y', 'X']]) + 1

    limit = liczba_godzin * 60  # limit czasu na dzień w minutach
    plany = {}                  # dzień -> lista indeksów atrakcji
    wybrane = set()             # atrakcje użyte w którymkolwiek dniu

    for dzien, grupa in dane.groupby('dzien'):
        plan = []
        for i in grupa.sort_values('wartosc', ascending=False).index:
            if czas_planu(plan + [i]) <= limit:
                plan.append(i)
        plany[dzien] = plan
        wybrane.update(plan)

    po_ciekawosci = dane.sort_values('ciekawosc', ascending=False).index
    for dzien, plan in plany.items():
        for i in po_ciekawosci:
            if i not in wybrane and czas_planu(plan + [i]) <= limit:
                plan.append(i)
                wybrane.add(i)

    rekordy = []
    for dzien, plan in plany.items():
        for rodzaj, nazwa, czas in rozpisz_dzien(dane, plan):
            rekordy.append({'dzien': dzien, 'rodzaj': rodzaj, 'nazwa': nazwa, 'czas_min': czas})

    return pd.DataFrame(rekordy)