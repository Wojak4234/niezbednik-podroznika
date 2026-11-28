from html import escape


def plan_do_kanban_html(plan, tytul="Plan podróży"):
    """Tablica kanban: kolumna = dzień, karta = atrakcja lub przejście.
    plan: DataFrame z kolumnami dzien, rodzaj, nazwa, czas_min."""
    kolumny = []
    for dzien, grupa in plan.groupby("dzien"):
        karty = "".join(
            # escape() chroni HTML przed znakami specjalnymi w nazwach
            f'<div class="karta {escape(str(r.rodzaj))}">{escape(str(r.nazwa))}'
            f'<span>{int(r.czas_min)} min</span></div>'
            for r in grupa.itertuples()
        )
        # łączny czas dnia pokazany w nagłówku kolumny
        suma = int(grupa["czas_min"].sum())
        kolumny.append(
            f'<div class="kolumna"><h2>Dzień {dzien} <small>{suma} min</small></h2>{karty}</div>'
        )
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8">'
        f"<title>{escape(tytul)}</title><style>"
        "body{font-family:sans-serif;background:#f4f5f7}"
        ".tablica{display:flex;gap:12px;align-items:flex-start}"
        ".kolumna{background:#ebecf0;border-radius:6px;padding:8px;min-width:220px}"
        ".karta{background:#fff;border-radius:4px;padding:8px;margin:6px 0;"
        "box-shadow:0 1px 2px #0003;display:flex;justify-content:space-between;gap:8px}"
        ".karta.przejście{background:#fffbe6;font-style:italic}"
        "small{font-weight:normal;color:#666}"
        f"</style></head><body><h1>{escape(tytul)}</h1>"
        f'<div class="tablica">{"".join(kolumny)}</div></body></html>'
    )
