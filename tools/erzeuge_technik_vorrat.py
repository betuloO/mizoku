"""
Offline tool: generates puzzles that force a TARGET TECHNIQUE ("fish Sudoku", "AIC
Sudoku", ...). Idea: a puzzle forces technique T if it
- gets STUCK with ONLY the basic techniques (singles/locked/subsets), but
- is SOLVED purely logically with basics + T.
The player then has to apply T (and otherwise only basics) - a clean practice puzzle
for exactly that technique.

Uses the solver's whitelist mode (benote(..., nur=...)). Rare techniques (e.g.
Swordfish) are rarely generated -> the tool generates many puzzles and filters;
precisely the "stock for rare cases". Hits go to technik_raetsel.json (technique ->
list of 81-digit strings), duplicates removed.

Usage (from the project root):
    .venv\\Scripts\\python.exe tools/erzeuge_technik_vorrat.py "Swordfish" 20
    .venv\\Scripts\\python.exe tools/erzeuge_technik_vorrat.py "W-Wing" 30 0.55 60
(Arguments: technique, count, [difficulty=0.55], [time budget in seconds=120].)

The technique name must match a catalogue name exactly, e.g.:
  X-Wing, Swordfish, Jellyfish, XY-Wing, XYZ-Wing, W-Wing, Färbung, 3D-Medusa,
  Unique Rectangle, BUG+1, X-Chain, XY-Chain, AIC, ALS-XZ, ALS-XY-Wing,
  Death Blossom, Sue de Coq.
"""
import json
import sys
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL / "desktop"))   # logic and solvers live there

from sudoku_logic import erzeuge_raetsel
from technik_solver import erzwingt          # strict (default) or loose
from raetsel_pool import board_zu_kette

DATEI = WURZEL / "technik_raetsel.json"


def _lade():
    try:
        with open(DATEI, encoding="utf-8") as datei:
            return json.load(datei)
    except (OSError, ValueError):
        return {}


def _speichere(daten):
    with open(DATEI, "w", encoding="utf-8") as datei:
        json.dump(daten, datei)


def erzeuge(ziel, anzahl, schwierigkeit=0.55, budget_s=120, streng=True):
    daten = _lade()
    schluessel = ziel if streng else ziel + " (locker)"
    vorhanden = set(daten.get(schluessel, []))
    treffer = []
    versuche = 0
    start = time.time()
    print(f"Erzeuge '{ziel}' ({'streng' if streng else 'locker'}) ...", flush=True)
    while len(treffer) < anzahl and time.time() - start < budget_s:
        versuche += 1
        board = erzeuge_raetsel(schwierigkeit)
        kette = board_zu_kette(board)
        if kette in vorhanden:
            continue
        if erzwingt(board, ziel, streng=streng):
            vorhanden.add(kette)
            treffer.append(kette)
            daten.setdefault(schluessel, []).append(kette)
            _speichere(daten)             # save immediately (robust against cancelling)
            print(f"  Treffer {len(treffer)}/{anzahl} nach {versuche} Versuchen "
                  f"({time.time() - start:.0f}s)", flush=True)
    quote = 100 * len(treffer) / versuche if versuche else 0
    print(f"Fertig: {len(treffer)} '{schluessel}'-Rätsel in {versuche} Versuchen "
          f"({time.time() - start:.0f}s, Ausbeute {quote:.1f}%). "
          f"Gesamt in {DATEI}: {len(daten.get(schluessel, []))}.")
    return treffer


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Aufruf: erzeuge_technik_vorrat.py <Technik> <Anzahl> "
              "[Schwierigkeit=0.55] [Budget-Sekunden=120] [locker]")
        print("Default = STRENG (keine leichtere Technik löst es). 'locker' als "
              "5. Argument = nur Basis+Ziel (Ziel reicht, evtl. auch leichter lösbar).")
        raise SystemExit(1)
    ziel = sys.argv[1]
    anzahl = int(sys.argv[2])
    schwierigkeit = float(sys.argv[3]) if len(sys.argv) > 3 else 0.55
    budget = float(sys.argv[4]) if len(sys.argv) > 4 else 120
    streng = not (len(sys.argv) > 5 and sys.argv[5].lower().startswith("locker"))
    erzeuge(ziel, anzahl, schwierigkeit, budget, streng)
