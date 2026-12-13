"""Generuje harmonogram projektu z zarzadzanie/zadania.csv:
- harmonogram.xlsx: arkusze Kanban, Zadania (wykonawcy, daty) i Gantt,
- HARMONOGRAM.md: tablica kanban i wykres Gantta (mermaid) wyświetlane przez GitHub.
Uruchomienie: python zarzadzanie/generuj_harmonogram.py"""
from datetime import timedelta
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

KATALOG = Path(__file__).parent
STATUSY = ["Todo", "In Progress", "Done"]
KOLORY = {"Todo": "BFBFBF", "In Progress": "FFC000", "Done": "70AD47"}
MERMAID_STATUS = {"Todo": "", "In Progress": "active, ", "Done": "done, "}


def wczytaj():
    return pd.read_csv(KATALOG / "zadania.csv", parse_dates=["start", "koniec"])


def zapisz_xlsx(zadania):
    wb = Workbook()
    naglowek = Font(bold=True)

    # Kanban: kolumna = status
    ws = wb.active
    ws.title = "Kanban"
    for kol, status in enumerate(STATUSY, start=1):
        ws.cell(1, kol, status).font = naglowek
        ws.column_dimensions[get_column_letter(kol)].width = 38
        for wiersz, nazwa in enumerate(zadania[zadania["status"] == status]["zadanie"], start=2):
            ws.cell(wiersz, kol, nazwa).fill = PatternFill("solid", fgColor=KOLORY[status])

    # Zadania: wykonawcy i harmonogram
    ws = wb.create_sheet("Zadania")
    ws.append(["ID", "Zadanie", "Wykonawca", "Status", "Start", "Koniec"])
    for komorka in ws[1]:
        komorka.font = naglowek
    for z in zadania.itertuples():
        ws.append([z.id, z.zadanie, z.wykonawca, z.status, z.start.date(), z.koniec.date()])
    for kol, szer in zip("ABCDEF", [6, 40, 22, 14, 12, 12]):
        ws.column_dimensions[kol].width = szer

    # Gantt: jeden wiersz na zadanie, jedna kolumna na dzień, pasek = wypełnione komórki
    ws = wb.create_sheet("Gantt")
    dni = pd.date_range(zadania["start"].min(), zadania["koniec"].max())
    ws.cell(1, 1, "Zadanie").font = naglowek
    ws.column_dimensions["A"].width = 40
    for kol, dzien in enumerate(dni, start=2):
        ws.cell(1, kol, dzien.strftime("%d.%m")).font = naglowek
        ws.column_dimensions[get_column_letter(kol)].width = 6
    for wiersz, z in enumerate(zadania.itertuples(), start=2):
        ws.cell(wiersz, 1, z.zadanie)
        for kol, dzien in enumerate(dni, start=2):
            if z.start <= dzien <= z.koniec:
                ws.cell(wiersz, kol).fill = PatternFill("solid", fgColor=KOLORY[z.status])
    wb.save(KATALOG / "harmonogram.xlsx")


def zapisz_md(zadania):
    linie = ["# Harmonogram projektu", "", "Plik wygenerowany przez `generuj_harmonogram.py` z `zadania.csv`.", "",
             "## Tablica Kanban", "", "| " + " | ".join(STATUSY) + " |", "|" + "---|" * len(STATUSY)]
    kolumny = [zadania[zadania["status"] == s]["zadanie"].tolist() for s in STATUSY]
    for i in range(max(len(k) for k in kolumny)):
        linie.append("| " + " | ".join(k[i] if i < len(k) else "" for k in kolumny) + " |")

    linie += ["", "## Zadania i wykonawcy", "", "| ID | Zadanie | Wykonawca | Status | Start | Koniec |", "|---|---|---|---|---|---|"]
    for z in zadania.itertuples():
        linie.append(f"| {z.id} | {z.zadanie} | {z.wykonawca} | {z.status} | {z.start:%Y-%m-%d} | {z.koniec:%Y-%m-%d} |")

    linie += ["", "## Wykres Gantta", "", "```mermaid", "gantt", "    dateFormat YYYY-MM-DD", "    axisFormat %d.%m"]
    for z in zadania.itertuples():
        # mermaid traktuje datę końca jako wyłączną, więc dodajemy dzień
        koniec = (z.koniec + timedelta(days=1)).strftime("%Y-%m-%d")
        linie.append(f"    {z.zadanie.replace(':', ' ')} :{MERMAID_STATUS[z.status]}t{z.id}, {z.start:%Y-%m-%d}, {koniec}")
    linie += ["```", ""]
    (KATALOG / "HARMONOGRAM.md").write_text("\n".join(linie), encoding="utf-8")


if __name__ == "__main__":
    dane = wczytaj()
    zapisz_xlsx(dane)
    zapisz_md(dane)
    print("Zapisano harmonogram.xlsx i HARMONOGRAM.md")
