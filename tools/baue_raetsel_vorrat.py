"""
Creates the puzzle stock for the "Into the Pit" mode: SEVEN bands (shown as Into the
Pit I-VI + Expert), sorted by the solving technique needed (technik_solver /
raetsel_pool.klassifiziere), and writes them to raetsel_vorrat.json.

Run once offline, then commit the JSON:
    .venv\\Scripts\\python.exe tools/baue_raetsel_vorrat.py

Optional arguments (for testing without overwriting the real stock):
    python tools/baue_raetsel_vorrat.py [scale] [output_file]
      scale        - factor on all targets (e.g. 0.02 for a quick mini stock), default
      1.0
      output_file  - default data/raetsel_vorrat.json

Band definition = hardest technique needed (see raetsel_pool.BAENDER):
  leicht / mittel / schwer  - purely logical (singles / locked+subsets / X-Wing+
                              XY-Wing+colouring), fully covered by Explain
  fortgeschritten           - "good group": Swordfish/Jellyfish, XYZ-/W-Wing,
                              Unique Rectangle, BUG+1 (explainable)
  kette                     - X-Chain / XY-Chain AND 3D Medusa (Medusa is harder
                              than XY-Chain, part of the chain level since 2026-08-04)
  meister                   - AIC / ALS (solvable, but only with a pre-baked
                              technique name instead of a live explanation)
  experte                   - unsolved even with those ("solver gives up")

For meister puzzles the name hint (which technique) is stored under the special key
"_tags" (puzzle string -> techniques).

Full run ~35-60 min - the bottleneck is "fortgeschritten" (~6% yield at 0.7); the
AIC/ALS grading for meister/experte takes extra time. Experte has no target, it
accumulates along the way (rare, ~3%).
"""
import json
import sys
from pathlib import Path
from time import perf_counter

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL / "desktop"))   # logic and solvers live there

from sudoku_logic import erzeuge_raetsel
from raetsel_pool import klassifiziere, board_zu_kette, PIT_ERZEUGE_SCHWIERIGKEIT

SKALA = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
AUSGABE = sys.argv[2] if len(sys.argv) > 2 else str(WURZEL / "data" / "raetsel_vorrat.json")

# Targets per band. 1000 for the common ones, fewer for the rarer/more expensive ones
# (today's stock also has Kette/Experte < 1000). Experte has NO target - it accumulates
# while the others are being filled.
BASIS_ZIELE = {
    "leicht": 1000, "mittel": 1000, "schwer": 1000,
    "fortgeschritten": 700, "kette": 700, "meister": 700,
}
ZIELE = {b: max(1, round(z * SKALA)) for b, z in BASIS_ZIELE.items()}


def main():
    koerbe = {b: [] for b in
              ("leicht", "mittel", "schwer", "fortgeschritten",
               "kette", "meister", "experte")}
    tags = {}   # puzzle string -> [techniques]  (meister only)
    start = perf_counter()

    # Leicht at low difficulty (few holes)
    while len(koerbe["leicht"]) < ZIELE["leicht"]:
        board = erzeuge_raetsel(PIT_ERZEUGE_SCHWIERIGKEIT["leicht"])
        band, _ = klassifiziere(board)
        if band == "leicht":
            koerbe["leicht"].append(board_zu_kette(board))
    print(f"Leicht fertig: {len(koerbe['leicht'])} "
          f"({perf_counter() - start:.0f}s)", flush=True)

    # All other target bands at 0.7 in ONE pass. Experte accumulates.
    ziel_baender = ("mittel", "schwer", "fortgeschritten", "kette", "meister")
    versuche = 0
    while any(len(koerbe[b]) < ZIELE[b] for b in ziel_baender):
        versuche += 1
        board = erzeuge_raetsel(PIT_ERZEUGE_SCHWIERIGKEIT["schwer"])
        band, hinweis = klassifiziere(board)
        if band == "experte":
            koerbe["experte"].append(board_zu_kette(board))  # no target, just collect
        elif len(koerbe[band]) < ZIELE[band]:
            kette = board_zu_kette(board)
            koerbe[band].append(kette)
            if band == "meister" and hinweis:
                tags[kette] = hinweis
        if versuche % 500 == 0:
            stand = "  ".join(f"{b[:4]}={len(koerbe[b])}" for b in
                              ("mittel", "schwer", "fortgeschritten",
                               "kette", "meister", "experte"))
            print(f"  ...{versuche} Versuche: {stand} "
                  f"({perf_counter() - start:.0f}s)", flush=True)

    ausgabe = dict(koerbe)
    ausgabe["_tags"] = tags
    with open(AUSGABE, "w", encoding="utf-8") as datei:
        json.dump(ausgabe, datei)

    groessen = "  ".join(f"{b}={len(koerbe[b])}" for b in koerbe)
    print(f"\nFertig in {perf_counter() - start:.0f}s -> {AUSGABE}\n  {groessen}\n"
          f"  meister-Hinweise: {len(tags)}", flush=True)


if __name__ == "__main__":
    main()
