import pandas as pd

from trip_functions.kanban import plan_do_kanban_html
from trip_functions.stworz_plan_podrozy import czas_przejscia, rozpisz_dzien, stworz_plan_podrozy


def dane_testowe():
    return pd.DataFrame({
        "Nazwa_atrakcji": ["A", "B", "C", "D"],
        "Czas_min": [60, 90, 45, 30],
        "Y": [48.85, 48.86, 48.90, 48.91],
        "X": [2.35, 2.36, 2.30, 2.31],
        "ciekawosc": [0.9, 0.8, 0.7, 0.6],
        "historia": [0.5, 0.4, 0.3, 0.2],
        "rozrywka": [0.1, 0.2, 0.3, 0.4],
        "natura": [0.0, 0.1, 0.2, 0.3],
    })


def test_czas_przejscia_zero_dla_tego_samego_punktu():
    assert czas_przejscia((48.85, 2.35), (48.85, 2.35)) == 0


def test_czas_przejscia_okolo_15_min_na_km():
    # ~1 km na północ przy 4 km/h
    assert 14 <= czas_przejscia((48.85, 2.35), (48.859, 2.35)) <= 16


def test_rozpisz_dzien_przeplata_atrakcje_i_przejscia():
    elementy = rozpisz_dzien(dane_testowe(), [0, 1])
    assert [e[0] for e in elementy] == ["atrakcja", "przejście", "atrakcja"]


def test_plan_szanuje_limit_godzin_i_liczbe_dni():
    plan = stworz_plan_podrozy(dane_testowe(), 2, 4, 0.3, 0.4, 0.3)
    assert set(plan["dzien"]) <= {1, 2}
    assert (plan.groupby("dzien")["czas_min"].sum() <= 4 * 60).all()


def test_kanban_ma_kolumne_na_dzien():
    plan = stworz_plan_podrozy(dane_testowe(), 2, 4, 0.3, 0.4, 0.3)
    html = plan_do_kanban_html(plan)
    assert html.count('class="kolumna"') == plan["dzien"].nunique()
    assert "Dzień 1" in html


def test_kanban_escapuje_html():
    plan = pd.DataFrame([{"dzien": 1, "rodzaj": "atrakcja", "nazwa": "<b>x</b>", "czas_min": 10}])
    assert "<b>x</b>" not in plan_do_kanban_html(plan)
