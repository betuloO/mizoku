"""
Offline tool (not part of the app): bakes a stock of Killer Sudokus and writes
killer_vorrat.json. Run once, then commit/embed the JSON.

Why a stock: Leicht/Mittel can be generated live quickly (~0.2-0.8 s), but
Schwer/Experte need generate-and-filter (~12 s) - too slow for the game. A pre-baked
stock solves that (like "Into the Pit") and makes the mobile version simpler (just
draw a puzzle, no grading in JS).

Efficient through GENERATE-AND-BUCKET: every generated puzzle is graded and lands in
the bucket of its level; generation continues until all buckets are full (the rarest -
Experte, ~8 % - is the bottleneck, everything else fills up along the way).

EINSTEIGER (beginner) is the special case: this level does not depend on the hardest
technique but on **free starting digits** (see killer_solver.starthilfen). A puzzle
qualifies if 3 revealed digits are enough to solve it without the rule of 45 and it
has enough cages with a unique combination. It then does NOT also go into its
technique bucket (otherwise the same grid would be in there twice).

Usage:   python tools/baue_killer_vorrat.py [per_level] [output_file] [--ergaenzen]
         --ergaenzen: load the existing file and only fill up buckets that are too
         short (e.g. to bake a newly added level).
"""
import json
import os
import sys
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL / "desktop"))   # logic and solvers live there

from killer_logic import erzeuge_killer
from killer_solver import (
    benote_killer, stufe_von, als_einsteiger, mit_starthilfen, ERZEUGUNG,
)

STUFEN = ("einsteiger", "leicht", "mittel", "schwer", "experte")


def backe(pro_stufe, ausgabe, ergaenzen=False):
    koerbe = {s: [] for s in STUFEN}
    if ergaenzen and os.path.exists(ausgabe):
        with open(ausgabe, encoding="utf-8") as datei:
            vorhanden = json.load(datei)
        for stufe, liste in vorhanden.items():
            koerbe.setdefault(stufe, [])
            koerbe[stufe] = liste
        stand = ", ".join(f"{s} {len(koerbe.get(s, []))}" for s in STUFEN)
        print(f"Ergänze vorhandene Datei ({stand})", flush=True)

    t0 = time.perf_counter()
    erzeugt = 0

    def stand(phase):
        text = ", ".join(f"{s} {len(koerbe[s])}/{pro_stufe}" for s in STUFEN)
        print(f"  [{phase}] {erzeugt} erzeugt | {text} | "
              f"{time.perf_counter()-t0:.0f}s", flush=True)

    # ONE PHASE PER LEVEL, because every level has its own generation parameters
    # (killer_solver.ERZEUGUNG): its own number of deliberately cut cages with a unique
    # combination, and for the hard levels also the spatial layout "gespreizt" (spread).
    # There used to be two phases for two to three levels each; one generated puzzle
    # could then serve several buckets, but the levels could not be tuned separately -
    # Leicht got more gift cages than Einsteiger, Mittel and Schwer were identical. The
    # price is more generating; measured yield per attempt: Einsteiger 100 %, Leicht 38
    # %, Mittel 32 %, Schwer 17 %, Experte 21 %.
    for stufe in STUFEN:
        gewichte, eindeutig_ziel, lage = ERZEUGUNG[stufe]
        while len(koerbe[stufe]) < pro_stufe:
            r = erzeuge_killer(gewichte, eindeutig_ziel=eindeutig_ziel,
                               lage=lage)
            erzeugt += 1

            if stufe == "einsteiger":
                # Einsteiger does not depend on the technique but on starting digits as
                # NEEDED: enough of them that the rule of 45 is not necessary.
                einsteiger = als_einsteiger(r)
                if einsteiger is not None:
                    koerbe["einsteiger"].append(einsteiger.as_dict())
            else:
                # FIRST set the starting digits, THEN grade: the level should say what
                # the player experiences, and a free digit can lower the technique
                # needed (a Mittel puzzle is tier 2 without it, usually only tier 1 with
                # it). stufe_von can return None (tier 1, but the rule of 45 is needed
                # too often) - such puzzles belong to no level.
                mit_starthilfen(r, stufe)
                if stufe_von(benote_killer(r.kaefige, r.vorgaben)) == stufe:
                    koerbe[stufe].append(r.as_dict())

            if erzeugt % 25 == 0:
                stand(stufe)

    with open(ausgabe, "w", encoding="utf-8") as datei:
        json.dump(koerbe, datei)
    dt = time.perf_counter() - t0
    print(f"\nFertig: {ausgabe} ({erzeugt} erzeugt in {dt:.0f}s)", flush=True)
    for s in STUFEN:
        print(f"  {s:10s}: {len(koerbe[s])}", flush=True)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    pro_stufe = int(args[0]) if args else 100
    ausgabe = args[1] if len(args) > 1 else str(WURZEL / "data" / "killer_vorrat.json")
    backe(pro_stufe, ausgabe, ergaenzen="--ergaenzen" in sys.argv)
