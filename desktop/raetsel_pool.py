"""
Puzzle stock for the "Into the Pit" mode.

Loads the pre-generated puzzles, graded by solving technique, from the bundled
data/raetsel_vorrat.json (created by tools/baue_raetsel_vorrat.py) and draws from it -
preferably puzzles NOT played yet. Which puzzles have been played is stored
permanently in gespielt.json next to the exe (in .gitignore, like the save games), so
that puzzles do not repeat across sessions.

Puzzles generated on the device ("+ mehr" in PitWidget) are stored permanently in
pit_eigen.json (also next to the exe, in .gitignore) and appended to their band on
loading - the bundled stock stays untouched, new puzzles are only added on top
(counterpart of mischePitEigenEin/mizoku_pit_eigen on the phone).

Every puzzle is uniquely identified by its 81-digit string - that string is also the
"played" ID.
"""
import json
import random

from pfade import ressourcen_pfad, speicher_pfad
from technik_solver import benote

# The SEVEN "Into the Pit" bands (shown as Into the Pit I-VI + Experte). A band =
# hardest solving technique needed; the order is the display order and also ascending
# difficulty:
#   I  leicht          - singles only
#   II mittel          - locked candidates / subsets
#   III schwer         - X-Wing / XY-Wing / colouring
#   IV fortgeschritten - "good group": Swordfish/Jellyfish, XYZ-/W-Wing,
#                        Unique Rectangle, BUG+1 (cheap + explainable)
#   V  kette           - X-Chain / XY-Chain AND 3D Medusa (here since 2026-08-04,
#                        Medusa is harder than XY-Chain -> chain level)
#   VI meister         - AIC / ALS (solves a lot, but too expensive live + hard to
#                        explain -> only a pre-baked name hint)
#   Experte            - unsolved even with those ("solver gives up") - fixed invariant
BAENDER = ("leicht", "mittel", "schwer", "fortgeschritten",
           "kette", "meister", "experte")

# The "good group" (band IV): advanced one-step patterns, cleanly explainable and cheap
# to compute live on the phone (all measured < 0.6 ms/call). 3D Medusa does NOT belong
# here any more - it is as hard as the chains and moves to the chain level (deliberate
# decision: Medusa is harder than XY-Chain, see _KETTE_STUFE below).
GUTE_GRUPPE = frozenset({
    "Swordfish", "Jellyfish", "XYZ-Wing", "W-Wing",
    "Unique Rectangle", "BUG+1",
})
# The "Meister" techniques (band VI): AIC/ALS - they solve a lot, but are expensive live
# and hardly comprehensible for humans -> no live explanation, only the pre-baked name
# hint ("needs: ALS chain …").
MEISTER_TECHNIKEN = frozenset({
    "AIC", "ALS-XZ", "ALS-XY-Wing", "Death Blossom", "Sue de Coq",
})
# Technique sets of the easier bands (for classifying by the hardest technique used).
# Basics (singles) = band I; everything else is above.
_TIER2 = frozenset({"Locked Candidates", "Nacktes Subset", "Verstecktes Subset"})
_TIER3 = frozenset({"X-Wing", "XY-Wing", "Färbung"})
_KETTEN = frozenset({"X-Chain", "XY-Chain"})
# Chain level (band V): the chains AND 3D Medusa. Medusa is as hard as the chains - but
# the solver catalogue puts the chains BEFORE Medusa, so Medusa only comes into play
# when no chain solves the step. Both count as band V.
_KETTE_STUFE = _KETTEN | frozenset({"3D-Medusa"})
# All extra techniques that can be explained live (good group + 3D Medusa), enabled
# through zusatz=. The chains themselves run separately through the ketten=True flag.
# ONE source for classifying AND for the in-game Explain (sudoku_widget imports
# LIVE_ZUSATZ).
LIVE_ZUSATZ = GUTE_GRUPPE | frozenset({"3D-Medusa"})

# Difficulty (share of holes) used to generate a band - identical to the phone
# (PIT_ERZEUGE_SCHWIERIGKEIT in vorlage.html). Shared by the offline tool
# baue_raetsel_vorrat.py AND the live generation in PitWidget.
PIT_ERZEUGE_SCHWIERIGKEIT = {
    "leicht": 0.45, "mittel": 0.7, "schwer": 0.7, "fortgeschritten": 0.7,
    "kette": 0.7, "meister": 0.7, "experte": 0.7,
}


def klassifiziere(board):
    """
    Assigns a puzzle to its band (band = hardest technique needed) and returns (band,
    hint). The ONLY source of this classification - used by the offline tool
    baue_raetsel_vorrat.py AND the live generation, so that both classify identically
    (counterpart of pitBandVon on the phone).

    Two gradings:
      1. Full repertoire that can be explained LIVE: basics + X-Wing/XY-Wing/colouring
         + good group + 3D Medusa + chains. That is EXACTLY what the in-game Explain
         can do (see sudoku_widget: benote(ketten=True, zusatz=LIVE_ZUSATZ)). If this
         solves the puzzle -> band I-V by the HARDEST technique actually used
         (chains/3D Medusa > good group > tier 3 > tier 2 > singles only). Puzzles
         that need the good group AND chains combined are thus consistently "kette"
         (explainable live) instead of wrongly "meister"; 3D Medusa now counts as
         chain level.
      2. Otherwise AIC/ALS on top: if that solves it -> "meister" (with a name hint
         for the hard technique, as there is no live explanation), else -> "experte".

    hint = sorted list of the hard techniques (meister only), otherwise None.
    """
    e = benote(board, ketten=True, zusatz=LIVE_ZUSATZ)
    if e.geloest:
        genutzt = e.benoetigte_techniken
        if genutzt & _KETTE_STUFE:  # Chains OR 3D Medusa -> band V
            return ("kette", None)
        if genutzt & GUTE_GRUPPE:
            return ("fortgeschritten", None)
        if genutzt & _TIER3:
            return ("schwer", None)
        if genutzt & _TIER2:
            return ("mittel", None)
        return ("leicht", None)
    eF = benote(board, ketten=True, zusatz=LIVE_ZUSATZ | MEISTER_TECHNIKEN)
    if eF.geloest:
        # Only the hard techniques (AIC/ALS) as a hint - the reason for the missing live
        # explanation; leave out accompanying good-group steps.
        hart = sorted(eF.benoetigte_techniken & MEISTER_TECHNIKEN)
        return ("meister", hart or None)
    return ("experte", None)


def band_von(ergebnis=None, board=None):
    """Compatibility wrapper: use klassifiziere(board). `ergebnis` is ignored (the
    classification needs the whole repertoire, not just the standard grading). Without
    `board` -> "experte"."""
    return "experte" if board is None else klassifiziere(board)[0]


def kette_zu_board(kette):
    """81-digit string -> 9x9 grid (None = empty cell), as SudokuWidget expects it."""
    return [
        [int(kette[z * 9 + s]) if kette[z * 9 + s] != "0" else None
         for s in range(9)]
        for z in range(9)
    ]


def board_zu_kette(board):
    """9x9 grid (0 or None = empty) -> 81-digit string. Inverse of kette_zu_board."""
    return "".join(str(z if z else 0) for zeile in board for z in zeile)


class Vorrat:
    def __init__(self):
        with open(ressourcen_pfad("data/raetsel_vorrat.json"), encoding="utf-8") as datei:
            self.baender = json.load(datei)
        # Name hints ("needs: ALS chain …") are stored under the special key "_tags"
        # (puzzle string -> techniques), only for Meister puzzles. Take them out, so
        # that iterating over the bands (BAENDER) does not mistake them for a band.
        self.tags = self.baender.pop("_tags", {})
        self.gespielt = self._lade_gespielt()
        # Append self-generated puzzles to the end of each band (without duplicates)
        self.eigene = self._lade_eigene()
        self._mische_eigene_ein()

    def _lade_gespielt(self):
        try:
            with open(speicher_pfad("gespielt.json"), encoding="utf-8") as datei:
                return set(json.load(datei))
        except (OSError, ValueError):
            return set()  # missing/broken -> as if nothing had been played yet

    def _speichere_gespielt(self):
        try:
            with open(speicher_pfad("gespielt.json"), "w", encoding="utf-8") as datei:
                json.dump(sorted(self.gespielt), datei)
        except OSError:
            pass  # e.g. a write-protected folder - then simply without remembering

    def _lade_eigene(self):
        try:
            with open(speicher_pfad("pit_eigen.json"), encoding="utf-8") as datei:
                daten = json.load(datei)
            if isinstance(daten, dict):
                return {band: list(daten.get(band, [])) for band in BAENDER}
        except (OSError, ValueError):
            pass
        return {band: [] for band in BAENDER}

    def _mische_eigene_ein(self):
        for band in BAENDER:
            vorhanden = set(self.baender.get(band, []))
            for kette in self.eigene.get(band, []):
                if kette not in vorhanden:
                    self.baender.setdefault(band, []).append(kette)
                    vorhanden.add(kette)

    def _speichere_eigene(self):
        try:
            with open(speicher_pfad("pit_eigen.json"), "w", encoding="utf-8") as datei:
                json.dump(self.eigene, datei)
        except OSError:
            pass

    def ergaenze(self, band, kette):
        """
        Appends a self-generated puzzle to the band (in memory) and saves it
        permanently right away (pit_eigen.json) - robust against cancelling. Runs in
        the main thread (called from the worker's treffer slot).
        """
        self.baender.setdefault(band, []).append(kette)
        self.eigene.setdefault(band, []).append(kette)
        self._speichere_eigene()

    def hinweis(self, kette):
        """Name hint (list of techniques) for a puzzle, or None. Only Meister puzzles
        have one - they are not explained live."""
        return self.tags.get(kette)

    def anzahl_gesamt(self, band):
        return len(self.baender.get(band, []))

    def anzahl_offen(self, band):
        """How many puzzles of this band have NOT been played yet."""
        return sum(1 for kette in self.baender.get(band, [])
                   if kette not in self.gespielt)

    def ziehe(self, band):
        """
        Draws a puzzle from the band - preferably one not played yet. If all have been
        played, it draws from the whole band (repeats allowed). Permanently marks the
        drawn puzzle as played and returns it. None only if the band is empty.
        """
        pool = self.baender.get(band, [])
        if not pool:
            return None
        offen = [kette for kette in pool if kette not in self.gespielt]
        kette = random.choice(offen if offen else pool)
        self.gespielt.add(kette)
        self._speichere_gespielt()
        return kette
