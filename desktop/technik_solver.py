"""
technik_solver.py - solves Sudokus "like a human": exclusively with named logical
techniques, NEVER by guessing. Deliberately separate from sudoku_logic._suche (which
stays the brute-force solver for the uniqueness proof).

Purpose:
  1. Grade the difficulty = the hardest technique needed to solve it.
  2. Explain which technique applies where - in the game as staged help ("where ->
     which technique -> answer") and as a complete solving path.

Scope: singles, locked candidates, naked/hidden subsets, X-Wing, XY-Wing and simple
colouring are always on. Fish, further wings, uniqueness techniques, 3D Medusa,
chains, AIC and ALS can be enabled in addition (parameters `ketten` and `zusatz`).
Puzzles that need even harder logic stay unsolved here - the caller can then at least
show the finished solution through sudoku_logic.loese_raetsel ("graceful
degradation").

How it works: a loop always tries the CHEAPEST technique first; as soon as one has an
effect, it starts over. So the highest technique tier ever needed cleanly measures the
difficulty - and because the simplest possible step is always taken, the grade is
never artificially inflated (a puzzle is only as hard as its easiest solving path).

Every step is a tuple (stufe, name, ort, text, zellen):
  stufe  - technique tier (difficulty class)
  name   - technique name ("Nacktes Single", ...)
  ort    - short location ("Z1S2" = row 1, column 2, or the affected cells) for the
  "where?" stage
  text   - full explanation of this step (the "answer")
  zellen - list of flat indices (0-80) of the "where?" cells; the game highlights them
  in the grid (ort is exactly their coordinates as text).
"""

from itertools import combinations
from collections import defaultdict


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _flach(board):
    """9x9 grid (values None/0/1-9) to a flat list of 81, 0 = empty."""
    return [z if z in range(1, 10) else 0 for zeile in board for z in zeile]


def _koord(index):
    """Readable cell name, e.g. 'Z3S5' = row (Zeile) 3, column (Spalte) 5 (1-based)."""
    return f"Z{index // 9 + 1}S{index % 9 + 1}"


def _box_nr(index):
    """Number of the 3x3 box (0-8) the cell is in."""
    return (index // 9 // 3) * 3 + (index % 9 // 3)


# ---------------------------------------------------------------------------
# Fixed structure: the 27 units (rows/columns/boxes) and the neighbours of every cell
# (the 20 cells that share a unit with it). Computed once in advance, because they never
# change.
# ---------------------------------------------------------------------------

def _baue_einheiten():
    zeilen = [[z * 9 + s for s in range(9)] for z in range(9)]
    spalten = [[z * 9 + s for z in range(9)] for s in range(9)]
    boxen = []
    for bz in range(3):
        for bs in range(3):
            boxen.append([(bz * 3 + z) * 9 + (bs * 3 + s)
                          for z in range(3) for s in range(3)])
    return zeilen, spalten, boxen


_ZEILEN, _SPALTEN, _BOXEN = _baue_einheiten()
_EINHEITEN = _ZEILEN + _SPALTEN + _BOXEN


def _baue_nachbarn():
    nachbarn = [set() for _ in range(81)]
    for einheit in _EINHEITEN:
        for i in einheit:
            nachbarn[i].update(j for j in einheit if j != i)
    return nachbarn


_NACHBARN = _baue_nachbarn()


# ---------------------------------------------------------------------------
# Result of the grading
# ---------------------------------------------------------------------------

class Ergebnis:
    """
    schritte: list of (stufe, name, ort, text, zellen) - the complete solving path in
    words (which is also the "explanation").
    hoechste_stufe: 0 = was already empty/full, 1-3 = hardest technique tier used, 4 =
    stuck (beyond the repertoire) or solved with tier 4 techniques.
    geloest: True if solved completely by pure logic.
    gitter: the (possibly partly) filled list of 81 at the end.
    """

    def __init__(self):
        self.geloest = False
        self.schritte = []
        self.hoechste_stufe = 0
        self.gitter = None

    @property
    def benoetigte_techniken(self):
        """Set of the technique names that were actually needed."""
        return {name for _, name, _, _, _ in self.schritte}


# The basic techniques (tier 1-2) - the basis for technique-forcing generation: "do the
# basics solve it?" vs. "do basics + target technique solve it?".
BASIS_TECHNIKEN = frozenset({
    "Nacktes Single", "Verstecktes Single", "Locked Candidates",
    "Nacktes Subset", "Verstecktes Subset",
})

# Difficulty ranking of the techniques (smaller = easier). For technique-forcing
# generation in STRICT mode: "easier than T" = all with a smaller rank. Same rank =
# about equally hard. The exact ranking is known to be somewhat subjective in Sudoku
# (especially within a group) - this is a usable, deliberately chosen convention.
TECHNIK_RANG = {
    "Nacktes Single": 0, "Verstecktes Single": 0,
    "Locked Candidates": 1, "Nacktes Subset": 1, "Verstecktes Subset": 1,
    "X-Wing": 2,
    "XY-Wing": 3, "W-Wing": 3, "Swordfish": 3,
    "XYZ-Wing": 4, "Jellyfish": 4, "Färbung": 4,
    "Unique Rectangle": 5, "BUG+1": 5,
    "X-Chain": 6, "XY-Chain": 6,
    "3D-Medusa": 7,
    "AIC": 8,
    "ALS-XZ": 9, "ALS-XY-Wing": 9, "Death Blossom": 9, "Sue de Coq": 9,
}


def leichter_als(ziel):
    """Set of all technique names with a smaller difficulty rank than `ziel` (target)."""
    grenze = TECHNIK_RANG[ziel]
    return frozenset(name for name, rang in TECHNIK_RANG.items() if rang < grenze)


STUFEN_NAME = {
    0: "leer/trivial",
    1: "leicht (nur Singles)",
    2: "mittel (Locked Candidates / Subsets)",
    3: "schwer (X-Wing / XY-Wing / Färbung)",
    4: "sehr schwer (braucht Ketten - nicht rein logisch gelöst)",
}


# ---------------------------------------------------------------------------
# The human-style solver itself
#
# Every technique method returns (zellen, text) or None:
#   zellen - list of flat indices to look at ("where?")
#   text   - the full explanation/answer
# ---------------------------------------------------------------------------

def _aktion_aus_diff(vor_werte, vor_kandidaten, werte, kandidaten):
    """
    Machine-readable action from the difference between two solver states: if the step
    filled a cell, it is a "setzen" (place; the accompanying candidate eliminations in
    the neighbours are only a consequence); otherwise it only eliminated candidates
    ("streichen").
        ("setzen", cell, digit)  |  ("streichen", frozenset{(cell, digit)})
    """
    gesetzt = [(i, werte[i]) for i in range(81)
               if vor_werte[i] == 0 and werte[i] != 0]
    if gesetzt:
        i, d = gesetzt[0]
        return ("setzen", i, d)
    streichungen = frozenset(
        (i, d) for i in range(81) if vor_werte[i] == 0
        for d in (vor_kandidaten[i] - kandidaten[i]))
    return ("streichen", streichungen)


class _Loeser:
    def __init__(self, board, ketten=False, ketten_max=8, ketten_kuerzeste=False,
                 zusatz=(), aic_max=12, nur=None):
        # ketten=True additionally enables the (more expensive) chain techniques.
        # Default False -> benote()/naechster_schritt() behave exactly as before.
        # ketten_max = maximum chain length (search depth).
        # ketten_kuerzeste=True -> the chain techniques return the SHORTEST chain
        # (iterative deepening by length) instead of the first one found. Important for
        # explaining (short chains are easier to follow); plain classification keeps
        # using first-found (faster, the length does not matter - all that counts is
        # "solvable with chains yes/no").
        # zusatz = set of further technique names to enable (e.g. {"Swordfish",
        # "Jellyfish"}). For extending the collection of techniques step by step +
        # measuring each family separately - default empty = unchanged behaviour.
        self.ketten = ketten
        self.ketten_max = ketten_max
        self.ketten_kuerzeste = ketten_kuerzeste
        self.zusatz = set(zusatz)
        self.aic_max = aic_max
        # nur = optional whitelist of technique names: if set, ONLY these techniques are
        # used (for technique-forcing generation: compare "basics" with "basics + target
        # technique").
        self.nur = set(nur) if nur is not None else None
        self.werte = _flach(board)
        # Set of candidates per empty cell (which digits are still possible there).
        # Filled cells get an empty set.
        self.kandidaten = [set() for _ in range(81)]
        for i in range(81):
            if self.werte[i] == 0:
                belegt = {self.werte[j] for j in _NACHBARN[i] if self.werte[j]}
                self.kandidaten[i] = set(range(1, 10)) - belegt

    @classmethod
    def von_position(cls, werte, kandidaten, **kw):
        """Solver from an EXPLICIT position (81 values + candidate sets) instead of from
        a board. Necessary because the training candidates may already have been
        reduced by locked candidates/subsets - so they can NOT be recomputed from the
        values alone."""
        selbst = cls([[0] * 9 for _ in range(9)], **kw)
        selbst.werte = list(werte)
        selbst.kandidaten = [set(s) for s in kandidaten]
        return selbst

    # -- Basic operations -------------------------------------------------

    def _setze(self, i, ziffer):
        """Enters a digit for good and removes it from all neighbours."""
        self.werte[i] = ziffer
        self.kandidaten[i] = set()
        for j in _NACHBARN[i]:
            self.kandidaten[j].discard(ziffer)

    def _entferne(self, ziffer, zellen, text):
        """
        Removes `ziffer` (digit) from the candidates of the given cells (where
        present). Returns a description if something was really removed, otherwise
        None (the technique then had no effect).
        """
        betroffen = [i for i in zellen if ziffer in self.kandidaten[i]]
        if not betroffen:
            return None
        for i in betroffen:
            self.kandidaten[i].discard(ziffer)
        orte = ", ".join(_koord(i) for i in betroffen)
        return f"{text} -> {ziffer} entfällt in {orte}."

    # -- Techniques (each returns (zellen, text) or None) -----------------

    def _nacktes_single(self):
        """Cell with only one possible candidate left -> enter it."""
        for i in range(81):
            if self.werte[i] == 0 and len(self.kandidaten[i]) == 1:
                ziffer = next(iter(self.kandidaten[i]))
                self._setze(i, ziffer)
                return ([i],
                        f"Nacktes Single: {_koord(i)} kann nur {ziffer} sein.")
        return None

    def _verstecktes_single(self):
        """A digit fits into only one single cell of a unit."""
        for einheit in _EINHEITEN:
            for ziffer in range(1, 10):
                if any(self.werte[i] == ziffer for i in einheit):
                    continue
                moegliche = [i for i in einheit
                             if self.werte[i] == 0 and ziffer in self.kandidaten[i]]
                if len(moegliche) == 1:
                    i = moegliche[0]
                    self._setze(i, ziffer)
                    return ([i],
                            f"Verstecktes Single: {ziffer} passt in dieser "
                            f"Einheit nur in {_koord(i)}.")
        return None

    def _locked_candidates(self):
        """
        Locked candidates in both variants:
        - Pointing: within a box, a digit is confined to one row/column
                        -> remove it from the rest of that row/column.
        - Claiming: within a row/column, a digit is confined to one box
                        -> remove it from the rest of that box.
        The cells the digit is locked in are highlighted.
        """
        # Pointing: box -> row/column
        for box in _BOXEN:
            for ziffer in range(1, 10):
                zellen = [i for i in box if self.werte[i] == 0
                          and ziffer in self.kandidaten[i]]
                if len(zellen) < 2:
                    continue
                if len({i // 9 for i in zellen}) == 1:
                    zeile = _ZEILEN[zellen[0] // 9]
                    text = self._entferne(
                        ziffer, [i for i in zeile if i not in box],
                        f"Locked Candidate: {ziffer} sitzt in seiner Box "
                        f"nur in Zeile {zellen[0] // 9 + 1}")
                    if text:
                        return (list(zellen), text)
                if len({i % 9 for i in zellen}) == 1:
                    spalte = _SPALTEN[zellen[0] % 9]
                    text = self._entferne(
                        ziffer, [i for i in spalte if i not in box],
                        f"Locked Candidate: {ziffer} sitzt in seiner Box "
                        f"nur in Spalte {zellen[0] % 9 + 1}")
                    if text:
                        return (list(zellen), text)
        # Claiming: row/column -> box
        for linie in _ZEILEN + _SPALTEN:
            for ziffer in range(1, 10):
                zellen = [i for i in linie if self.werte[i] == 0
                          and ziffer in self.kandidaten[i]]
                if len(zellen) < 2:
                    continue
                if len({_box_nr(i) for i in zellen}) == 1:
                    box = _BOXEN[_box_nr(zellen[0])]
                    text = self._entferne(
                        ziffer, [i for i in box if i not in linie],
                        f"Locked Candidate: {ziffer} sitzt in dieser Linie "
                        f"nur in einer Box")
                    if text:
                        return (list(zellen), text)
        return None

    def _nacktes_subset(self):
        """
        Naked pair/triple/quad: `groesse` (size) cells of a unit whose candidates
        together are exactly `groesse` different digits -> these digits can be removed
        from the other cells of the unit.
        """
        namen = {2: "Paar", 3: "Tripel", 4: "Quad"}
        for groesse in (2, 3, 4):
            for einheit in _EINHEITEN:
                leere = [i for i in einheit if self.werte[i] == 0]
                if len(leere) <= groesse:
                    continue
                for gruppe in combinations(leere, groesse):
                    union = set()
                    for i in gruppe:
                        union |= self.kandidaten[i]
                    if len(union) == groesse:
                        rest = [i for i in leere if i not in gruppe]
                        betroffen = [i for i in rest if self.kandidaten[i] & union]
                        if betroffen:
                            for i in betroffen:
                                self.kandidaten[i] -= union
                            gruppe_orte = ", ".join(_koord(i) for i in gruppe)
                            orte = ", ".join(_koord(i) for i in betroffen)
                            return (list(gruppe),
                                    f"Nacktes {namen[groesse]} {sorted(union)} "
                                    f"in {gruppe_orte} -> diese Ziffern "
                                    f"entfallen in {orte}.")
        return None

    def _verstecktes_subset(self):
        """
        Hidden pair/triple/quad: `groesse` (size) digits that only occur in the same
        `groesse` cells of a unit -> all OTHER candidates can be removed from these
        cells.
        """
        namen = {2: "Paar", 3: "Tripel", 4: "Quad"}
        for groesse in (2, 3, 4):
            for einheit in _EINHEITEN:
                leere = [i for i in einheit if self.werte[i] == 0]
                if len(leere) <= groesse:
                    continue
                ziffer_orte = {}
                for ziffer in range(1, 10):
                    if any(self.werte[i] == ziffer for i in einheit):
                        continue
                    orte = [i for i in leere if ziffer in self.kandidaten[i]]
                    if 1 <= len(orte) <= groesse:
                        ziffer_orte[ziffer] = set(orte)
                for ziffern in combinations(sorted(ziffer_orte), groesse):
                    zellen = set()
                    for z in ziffern:
                        zellen |= ziffer_orte[z]
                    if len(zellen) == groesse:
                        zielziffern = set(ziffern)
                        betroffen = [i for i in zellen
                                     if self.kandidaten[i] - zielziffern]
                        if betroffen:
                            for i in betroffen:
                                self.kandidaten[i] &= zielziffern
                            zellen_sortiert = sorted(zellen)
                            zellen_orte = ", ".join(_koord(i)
                                                    for i in zellen_sortiert)
                            return (zellen_sortiert,
                                    f"Verstecktes {namen[groesse]} "
                                    f"{sorted(ziffern)} in {zellen_orte} -> "
                                    f"andere Kandidaten dort entfallen.")
        return None

    def _x_wing(self):
        """
        X-Wing for one digit: if in exactly two rows it only occurs in the SAME two
        columns, it can be removed from all other rows in these columns (and
        symmetrically with rows/columns swapped). The four corner cells of the pattern
        are highlighted.
        """
        for ziffer in range(1, 10):
            # row-based
            paare = {}
            for z in range(9):
                spalten = [s for s in range(9)
                           if self.werte[z * 9 + s] == 0
                           and ziffer in self.kandidaten[z * 9 + s]]
                if len(spalten) == 2:
                    paare[z] = tuple(spalten)
            for z1, z2 in combinations(paare, 2):
                if paare[z1] == paare[z2]:
                    s1, s2 = paare[z1]
                    ecken = [z * 9 + s for z in (z1, z2) for s in (s1, s2)]
                    ziele = [z * 9 + s for z in range(9) if z not in (z1, z2)
                             for s in (s1, s2)]
                    text = self._entferne(
                        ziffer, ziele,
                        f"X-Wing (Zeilen {z1 + 1},{z2 + 1} / "
                        f"Spalten {s1 + 1},{s2 + 1}) für {ziffer}")
                    if text:
                        return (ecken, text)
            # column-based
            paare = {}
            for s in range(9):
                zeilen = [z for z in range(9)
                          if self.werte[z * 9 + s] == 0
                          and ziffer in self.kandidaten[z * 9 + s]]
                if len(zeilen) == 2:
                    paare[s] = tuple(zeilen)
            for s1, s2 in combinations(paare, 2):
                if paare[s1] == paare[s2]:
                    z1, z2 = paare[s1]
                    ecken = [z * 9 + s for z in (z1, z2) for s in (s1, s2)]
                    ziele = [z * 9 + s for s in range(9) if s not in (s1, s2)
                             for z in (z1, z2)]
                    text = self._entferne(
                        ziffer, ziele,
                        f"X-Wing (Spalten {s1 + 1},{s2 + 1} / "
                        f"Zeilen {z1 + 1},{z2 + 1}) für {ziffer}")
                    if text:
                        return (ecken, text)
        return None

    def _xy_wing(self):
        """
        XY-Wing: a "pivot" with exactly two candidates {x, y} and two "pincer" cells
        that see the pivot and have exactly two candidates each: {x, z} and {y, z}.
        Whichever digit the pivot ends up with - one of the two pincers becomes z. So
        z can be removed from all cells that see BOTH pincers. Pivot and the two
        pincers are highlighted.
        """
        zwei = [i for i in range(81)
                if self.werte[i] == 0 and len(self.kandidaten[i]) == 2]
        zweiset = set(zwei)
        for pivot in zwei:
            x, y = sorted(self.kandidaten[pivot])
            nachbarn = [j for j in _NACHBARN[pivot] if j in zweiset]
            for a in nachbarn:
                ka = self.kandidaten[a]
                if x in ka and y not in ka:            # pincer a = {x, z}
                    z = (ka - {x}).pop()
                    for b in nachbarn:                 # pincer b = {y, z}
                        if b != a and self.kandidaten[b] == {y, z}:
                            ziele = [i for i in (_NACHBARN[a] & _NACHBARN[b])
                                     if i != pivot and self.werte[i] == 0]
                            text = self._entferne(
                                z, ziele,
                                f"XY-Wing: Pivot {_koord(pivot)} mit {x}/{y}, "
                                f"Fühler {_koord(a)} und {_koord(b)} "
                                f"(beide bieten {z} an)")
                            if text:
                                return ([pivot, a, b], text)
        return None

    def _faerbung(self):
        """
        Simple colouring for one digit: wherever the digit is possible in exactly TWO
        places of a unit (conjugate pair), one of the two must hold it - the cells
        linked this way are coloured alternately in two colours. Two conclusions:
        - If two cells of the SAME colour see each other, this colour cannot hold the
          digit (it would be in a unit twice) -> the digit is eliminated in all cells
          of this colour.
        - If an uncoloured cell sees BOTH colours, a neighbouring cell holds the digit
          in any case -> it is eliminated in this cell.
        The colour chain concerned is highlighted.
        """
        for ziffer in range(1, 10):
            zellen = [i for i in range(81)
                      if self.werte[i] == 0 and ziffer in self.kandidaten[i]]
            zset = set(zellen)
            # Conjugate pairs as links (opposite colours)
            nachbar = {i: set() for i in zellen}
            for einheit in _EINHEITEN:
                paar = [i for i in einheit if i in zset]
                if len(paar) == 2:
                    a, b = paar
                    nachbar[a].add(b)
                    nachbar[b].add(a)
            # Two-colour every connected chain (depth-first search)
            farbe = {}
            for start in zellen:
                if start in farbe:
                    continue
                farbe[start] = 0
                stapel = [start]
                kette = [start]
                while stapel:
                    cur = stapel.pop()
                    for nb in nachbar[cur]:
                        if nb not in farbe:
                            farbe[nb] = 1 - farbe[cur]
                            stapel.append(nb)
                            kette.append(nb)
                farb0 = [i for i in kette if farbe[i] == 0]
                farb1 = [i for i in kette if farbe[i] == 1]
                # Conclusion 1: two cells of the same colour see each other
                for gleiche in (farb0, farb1):
                    if any(b in _NACHBARN[a]
                           for a, b in combinations(gleiche, 2)):
                        text = self._entferne(
                            ziffer, gleiche,
                            f"Färbung: In der {ziffer}-Kette sehen sich zwei "
                            f"gleichfarbige Zellen")
                        if text:
                            return (kette, text)
                # Conclusion 2: an uncoloured cell sees both colours
                ziele = [i for i in zellen if i not in farbe
                         and any(a in _NACHBARN[i] for a in farb0)
                         and any(b in _NACHBARN[i] for b in farb1)]
                text = self._entferne(
                    ziffer, ziele,
                    f"Färbung: Zelle sieht beide Farben der {ziffer}-Kette")
                if text:
                    return (kette, text)
        return None

    def _fisch(self, groesse):
        """
        Basic fish of size `groesse` for one digit (3 = Swordfish, 4 = Jellyfish; size
        2 would be X-Wing, already handled by _x_wing). Row-based: choose `groesse`
        base rows in which the digit is possible in only 2..groesse columns each; if
        the UNION of these columns is exactly `groesse` columns, the digit must "use
        up" all of them in the base rows -> it is eliminated in the same columns in
        all OTHER rows. Column-based symmetrically. The base candidate cells are
        highlighted. ONLY through the zusatz flag.
        """
        for ziffer in range(1, 10):
            for zeilen in (True, False):
                treffer = self._fisch_orientierung(ziffer, groesse, zeilen)
                if treffer:
                    return treffer
        return None

    def _fisch_orientierung(self, ziffer, groesse, zeilen):
        def zelle(b, q):
            return b * 9 + q if zeilen else q * 9 + b
        # For every base line: the cross positions with the candidate (only 2..groesse
        # qualify as a fish base; 1 would be a single, >groesse breaks it).
        basis = {}
        for b in range(9):
            quer = [q for q in range(9)
                    if self.werte[zelle(b, q)] == 0
                    and ziffer in self.kandidaten[zelle(b, q)]]
            if 2 <= len(quer) <= groesse:
                basis[b] = set(quer)
        for kombo in combinations(basis, groesse):
            cover = set()
            for b in kombo:
                cover |= basis[b]
            if len(cover) != groesse:
                continue
            basis_zellen = [zelle(b, q) for b in kombo for q in basis[b]]
            ziele = [zelle(b, q) for b in range(9) if b not in kombo
                     for q in cover
                     if self.werte[zelle(b, q)] == 0
                     and ziffer in self.kandidaten[zelle(b, q)]]
            name = {3: "Swordfish", 4: "Jellyfish"}[groesse]
            richtung = "Zeilen" if zeilen else "Spalten"
            text = self._entferne(
                ziffer, ziele,
                f"{name} auf {ziffer} ({richtung} "
                f"{','.join(str(b + 1) for b in kombo)})")
            if text:
                return (basis_zellen, text)
        return None

    def _xyz_wing(self):
        """
        XYZ-Wing: a pivot with exactly THREE candidates {x,y,z} and two bivalue
        pincers that see the pivot, with {x,z} and {y,z} (union = the three pivot
        candidates, common digit = z). Whatever the pivot holds - pivot, pincer A or
        pincer B is z. So z is eliminated in every cell that sees ALL THREE (pivot +
        both pincers). ONLY through the zusatz flag. (Related to XY-Wing, just with a
        three-candidate pivot.)
        """
        for pivot in range(81):
            if self.werte[pivot] != 0 or len(self.kandidaten[pivot]) != 3:
                continue
            fuehler = [j for j in _NACHBARN[pivot]
                       if self.werte[j] == 0 and len(self.kandidaten[j]) == 2
                       and self.kandidaten[j] <= self.kandidaten[pivot]]
            for a, b in combinations(fuehler, 2):
                gemeinsam = self.kandidaten[a] & self.kandidaten[b]
                if (len(gemeinsam) == 1
                        and self.kandidaten[a] | self.kandidaten[b] == self.kandidaten[pivot]):
                    z = next(iter(gemeinsam))
                    ziele = [i for i in (_NACHBARN[pivot] & _NACHBARN[a] & _NACHBARN[b])
                             if self.werte[i] == 0 and z in self.kandidaten[i]
                             and i not in (pivot, a, b)]
                    text = self._entferne(
                        z, ziele,
                        f"XYZ-Wing: Pivot {_koord(pivot)} "
                        f"{sorted(self.kandidaten[pivot])}, Fühler {_koord(a)} "
                        f"und {_koord(b)} (gemeinsame Ziffer {z})")
                    if text:
                        return ([pivot, a, b], text)
        return None

    def _w_wing(self):
        """
        W-Wing: two bivalue cells P, Q with the SAME candidate pair {x,y} that do NOT
        see each other, connected by a strong digit: some unit has exactly two places
        U, W for x, where U sees one end point and W the other. Then one of the two
        {x,y} cells is certainly y -> y is eliminated in every cell that sees BOTH (P
        and Q). Symmetrically with x/y swapped. ONLY through the zusatz flag.
        """
        paare = {}
        for i in range(81):
            if self.werte[i] == 0 and len(self.kandidaten[i]) == 2:
                paare.setdefault(frozenset(self.kandidaten[i]), []).append(i)
        for paar, zellen in paare.items():
            if len(zellen) < 2:
                continue
            x, y = sorted(paar)
            for p, q in combinations(zellen, 2):
                if q in _NACHBARN[p]:
                    continue  # must NOT see each other
                for stark, elim in ((x, y), (y, x)):
                    treffer = self._w_wing_link(p, q, stark, elim, x, y)
                    if treffer:
                        return treffer
        return None

    def _w_wing_link(self, p, q, stark, elim, x, y):
        for einheit in _EINHEITEN:
            orte = [i for i in einheit
                    if self.werte[i] == 0 and stark in self.kandidaten[i]]
            if len(orte) != 2:
                continue
            u, w = orte
            if u in (p, q) or w in (p, q):
                continue
            verbindet = ((u in _NACHBARN[p] and w in _NACHBARN[q])
                         or (w in _NACHBARN[p] and u in _NACHBARN[q]))
            if not verbindet:
                continue
            ziele = [i for i in (_NACHBARN[p] & _NACHBARN[q])
                     if self.werte[i] == 0 and elim in self.kandidaten[i]
                     and i not in (p, q, u, w)]
            text = self._entferne(
                elim, ziele,
                f"W-Wing: {_koord(p)} und {_koord(q)} beide {{{x},{y}}}, "
                f"starke {stark}-Verbindung über {_koord(u)}/{_koord(w)}")
            if text:
                return ([p, q, u, w], text)
        return None

    def _unique_rectangle(self):
        """
        Unique Rectangle (type 1 + 2): uses the fact that the puzzle has EXACTLY ONE
        solution. Four cells in 2 rows × 2 columns touching exactly 2 boxes must not
        all four hold the same pair {x,y} (that would be a "deadly pattern" with two
        solutions). This leads to eliminations:
          Type 1: three corners = {x,y}, the fourth ⊃ {x,y} -> x,y are eliminated in
          the fourth.
          Type 2: two corners = {x,y}, the other two = {x,y,z} -> z is eliminated in
          all cells that see BOTH {x,y,z} corners.
        ONLY valid for unique puzzles (our stock is). ONLY through the zusatz flag.
        """
        for r1, r2 in combinations(range(9), 2):
            for c1, c2 in combinations(range(9), 2):
                # exactly 2 boxes: either rows in the same band OR columns in the same
                # stack, not both (1 box) and not neither (4 boxes)
                if (r1 // 3 == r2 // 3) == (c1 // 3 == c2 // 3):
                    continue
                ecken = (r1 * 9 + c1, r1 * 9 + c2, r2 * 9 + c1, r2 * 9 + c2)
                if any(self.werte[i] != 0 for i in ecken):
                    continue
                kand = [self.kandidaten[i] for i in ecken]
                treffer = self._ur_typ1(ecken, kand) or self._ur_typ2(ecken, kand)
                if treffer:
                    return treffer
        return None

    def _ur_typ1(self, ecken, kand):
        for v in range(4):
            andere = [j for j in range(4) if j != v]
            if (all(len(kand[j]) == 2 for j in andere)
                    and len({frozenset(kand[j]) for j in andere}) == 1):
                paar = frozenset(kand[andere[0]])
                if paar <= kand[v] and len(kand[v]) > 2:
                    x, y = sorted(paar)
                    zelle = ecken[v]
                    entfernt = [d for d in (x, y) if d in self.kandidaten[zelle]]
                    if entfernt:
                        for d in entfernt:
                            self.kandidaten[zelle].discard(d)
                        text = ("Unique Rectangle (Typ 1): Ecken "
                                + "/".join(_koord(i) for i in ecken)
                                + f", dreimal {{{x},{y}}} -> "
                                + "; ".join(f"{d} entfällt in {_koord(zelle)}"
                                            for d in entfernt))
                        return (list(ecken), text)
        return None

    def _ur_typ2(self, ecken, kand):
        for zwei in combinations(range(4), 2):
            andere = [j for j in range(4) if j not in zwei]
            if not (len(kand[zwei[0]]) == 2 and kand[zwei[0]] == kand[zwei[1]]):
                continue
            paar = kand[zwei[0]]
            if (len(kand[andere[0]]) == 3 and kand[andere[0]] == kand[andere[1]]
                    and paar < kand[andere[0]]):
                z = next(iter(kand[andere[0]] - paar))
                e1, e2 = ecken[andere[0]], ecken[andere[1]]
                ziele = [i for i in (_NACHBARN[e1] & _NACHBARN[e2])
                         if self.werte[i] == 0 and z in self.kandidaten[i]
                         and i not in ecken]
                x, y = sorted(paar)
                text = self._entferne(
                    z, ziele,
                    "Unique Rectangle (Typ 2): Ecken "
                    + "/".join(_koord(i) for i in ecken)
                    + f", zweimal {{{x},{y}}} + {z}")
                if text:
                    return (list(ecken), text)
        return None

    def _bug_plus_eins(self):
        """
        BUG+1 (Bivalue Universal Grave + 1): uses uniqueness. If EVERY open cell were
        bivalue and every digit possible exactly twice in every unit, the puzzle would
        have an EVEN number of solutions (>=2) - impossible for a unique puzzle. If
        the position is only ONE cell away from that (exactly one trivalue cell, all
        others bivalue), this cell must hold the digit that occurs THREE times (odd)
        in its box - otherwise the forbidden grave would arise. ONLY through the
        zusatz flag.
        """
        leer = [i for i in range(81) if self.werte[i] == 0]
        drei = [i for i in leer if len(self.kandidaten[i]) == 3]
        if len(drei) != 1:
            return None
        if any(len(self.kandidaten[i]) != 2 for i in leer if i != drei[0]):
            return None
        c = drei[0]
        # FULL BUG check (not just "one trivalue, the rest bivalue"): in a REAL BUG+1
        # every digit occurs as a candidate exactly 0 or 2 times in every unit - EXCEPT
        # in the three units of the trivalue cell c, where EXACTLY the "true" digit
        # occurs 3 times (the other two candidates of c 2 times). Without this check the
        # technique could PLACE a WRONG value in a position that merely happens to look
        # like this (and is no real BUG). We determine the true digit as the one that
        # occurs three times in all three units of c, and require the 0/2 balance
        # everywhere else.
        wahr_je_einheit = []
        for einheit in _EINHEITEN:
            enthaelt_c = c in einheit
            drei_ziffern = []
            for d in range(1, 10):
                anzahl = sum(1 for i in einheit
                             if self.werte[i] == 0 and d in self.kandidaten[i])
                if anzahl in (0, 2):
                    continue
                if enthaelt_c and anzahl == 3:
                    drei_ziffern.append(d)
                else:
                    return None  # unbalanced -> no real BUG+1
            if enthaelt_c:
                if len(drei_ziffern) != 1:
                    return None  # exactly one digit occurring 3 times expected per unit of c
                wahr_je_einheit.append(drei_ziffern[0])
        # The true digit must be the same in all three units of c AND a candidate of c.
        if len(set(wahr_je_einheit)) != 1:
            return None
        d = wahr_je_einheit[0]
        if d not in self.kandidaten[c]:
            return None
        self._setze(c, d)
        return ([c], f"BUG+1: Alle offenen Zellen wären zweiwertig außer "
                     f"{_koord(c)} - für Eindeutigkeit muss dort {d} stehen.")

    def _medusa(self):
        """
        3D Medusa: colouring across ALL digits at once. Nodes are candidates (cell,
        digit). Strong links (opposite colour): a bivalue cell {a,b} connects
        (cell,a)-(cell,b); a conjugate pair (digit d exactly twice in a unit) connects
        the two (cell,d). Every connected component is two-coloured; exactly one
        colour per component is "true". Two conclusions:
          A) If a colour contradicts itself (two candidates of the same colour in the
          same cell, OR the same digit in the same colour in cells that see each
          other), this colour is completely false -> all its candidates are
          eliminated.
          B) If an UNcoloured candidate (cell,d) sees both colours of the same digit d
          within the SAME component, it is eliminated.
        Generalises simple colouring. ONLY through the zusatz flag.
        """
        adj = defaultdict(list)
        for i in range(81):
            if self.werte[i] == 0 and len(self.kandidaten[i]) == 2:
                a, b = sorted(self.kandidaten[i])
                adj[(i, a)].append((i, b))
                adj[(i, b)].append((i, a))
        for einheit in _EINHEITEN:
            for d in range(1, 10):
                orte = [i for i in einheit
                        if self.werte[i] == 0 and d in self.kandidaten[i]]
                if len(orte) == 2:
                    adj[(orte[0], d)].append((orte[1], d))
                    adj[(orte[1], d)].append((orte[0], d))
        # two-colour the components
        farbe = {}
        komp_id = {}
        komponenten = []
        for knoten in adj:
            if knoten in farbe:
                continue
            farbe[knoten] = 0
            komp_id[knoten] = len(komponenten)
            stapel = [knoten]
            komp = [knoten]
            while stapel:
                k = stapel.pop()
                for nb in adj[k]:
                    if nb not in farbe:
                        farbe[nb] = 1 - farbe[k]
                        komp_id[nb] = len(komponenten)
                        stapel.append(nb)
                        komp.append(nb)
            komponenten.append(komp)
        # Conclusion A: contradictory colour -> remove entirely
        for komp in komponenten:
            for C in (0, 1):
                gef = [(i, d) for (i, d) in komp if farbe[(i, d)] == C]
                zellen_ziffern = defaultdict(list)
                ziffer_zellen = defaultdict(list)
                for (i, d) in gef:
                    zellen_ziffern[i].append(d)
                    ziffer_zellen[d].append(i)
                konflikt = any(len(v) >= 2 for v in zellen_ziffern.values())
                if not konflikt:
                    for d, zellen in ziffer_zellen.items():
                        if any(b in _NACHBARN[a]
                               for a, b in combinations(zellen, 2)):
                            konflikt = True
                            break
                if not konflikt:
                    continue
                per_ziffer = defaultdict(list)
                for (i, d) in gef:
                    if d in self.kandidaten[i]:
                        per_ziffer[d].append(i)
                if per_ziffer:
                    for d, zellen in per_ziffer.items():
                        for i in zellen:
                            self.kandidaten[i].discard(d)
                    segs = "; ".join(
                        f"{d} entfällt in " + ", ".join(_koord(i) for i in per_ziffer[d])
                        for d in sorted(per_ziffer))
                    return ([i for (i, d) in komp],
                            f"3D-Medusa: eine Farbe widerspricht sich -> {segs}")
        # Conclusion B: an uncoloured candidate sees both colours of the same digit
        for i in range(81):
            if self.werte[i] != 0:
                continue
            for d in sorted(self.kandidaten[i]):
                if (i, d) in farbe:
                    continue
                gesehen = defaultdict(set)
                for j in _NACHBARN[i]:
                    if (j, d) in farbe:
                        gesehen[komp_id[(j, d)]].add(farbe[(j, d)])
                if any(len(cols) == 2 for cols in gesehen.values()):
                    self.kandidaten[i].discard(d)
                    return ([i], f"3D-Medusa: {_koord(i)} sieht beide Farben von "
                                 f"{d} -> {d} entfällt in {_koord(i)}")
        return None

    def _aic(self, max_knoten=12, budget=400000):
        """
        General AIC (Alternating Inference Chain): a chain over candidate nodes (cell,
        digit), alternating STRONG (at least one true) and WEAK (at most one true)
        links, starting AND ending strong. Assuming the start node is false, the
        alternation forces the end node to be true -> start OR end is true -> every
        candidate that weakly sees BOTH ends is eliminated.

        Strong links: bivalue cell {a,b} -> (i,a)-(i,b); conjugate pair (digit d
        exactly twice in a unit) -> (i,d)-(j,d). Weak links: same cell, other digit;
        same digit, cells that see each other. Generalises X-Chain (one digit) and
        XY-Chain (bivalue) - an AIC may MIX digits. ONLY through the zusatz flag
        (grading).

        Node as an integer i*9+(d-1). `max_knoten` caps the chain length, `budget` the
        search steps per call (protection against outliers).
        """
        werte, kand = self.werte, self.kandidaten
        knoten = [i * 9 + (d - 1) for i in range(81)
                  if werte[i] == 0 for d in kand[i]]
        # strong adjacency
        stark = defaultdict(set)
        for i in range(81):
            if werte[i] == 0 and len(kand[i]) == 2:
                a, b = sorted(kand[i])
                stark[i * 9 + a - 1].add(i * 9 + b - 1)
                stark[i * 9 + b - 1].add(i * 9 + a - 1)
        for einheit in _EINHEITEN:
            for d in range(1, 10):
                orte = [i for i in einheit if werte[i] == 0 and d in kand[i]]
                if len(orte) == 2:
                    n0, n1 = orte[0] * 9 + d - 1, orte[1] * 9 + d - 1
                    stark[n0].add(n1)
                    stark[n1].add(n0)
        # weak adjacency (precomputed)
        schwach = {}
        for n in knoten:
            i, d = n // 9, n % 9 + 1
            s = {i * 9 + e - 1 for e in kand[i] if e != d}
            for j in _NACHBARN[i]:
                if werte[j] == 0 and d in kand[j]:
                    s.add(j * 9 + d - 1)
            schwach[n] = s
        schritte = [budget]  # as a list, so that the helper function can decrease it

        def eliminiere(s0, nk, pfad):
            ziele = (schwach[s0] & schwach[nk]) - set(pfad)
            per_ziffer = defaultdict(list)
            for n in ziele:
                i, d = n // 9, n % 9 + 1
                if d in kand[i]:
                    per_ziffer[d].append(i)
            if not per_ziffer:
                return None
            for d, zellen in per_ziffer.items():
                for i in zellen:
                    kand[i].discard(d)
            ketten_zellen = []
            for n in pfad:
                if n // 9 not in ketten_zellen:
                    ketten_zellen.append(n // 9)
            segs = "; ".join(f"{d} entfällt in " + ", ".join(_koord(i) for i in per_ziffer[d])
                             for d in sorted(per_ziffer))
            # Deliberately WITHOUT the full chain (Z1S2(4) - …): too technical for the
            # in-game help; the cells involved are marked anyway.
            return (ketten_zellen, f"AIC (Länge {len(pfad)}) -> {segs}")

        for s0 in knoten:
            if s0 not in stark:
                continue  # must start with a strong link
            stapel = [(s0, True, (s0,), frozenset((s0,)))]
            while stapel:
                if schritte[0] <= 0:
                    return None  # budget exhausted -> give up (conservative)
                schritte[0] -= 1
                cur, braucht_stark, pfad, besucht = stapel.pop()
                nachbarn = stark.get(cur, ()) if braucht_stark else schwach[cur]
                for nxt in nachbarn:
                    if nxt in besucht:
                        continue
                    if not braucht_stark and nxt not in stark:
                        continue  # a weak step must be able to continue strongly
                    npfad = pfad + (nxt,)
                    if braucht_stark and len(npfad) >= 4 and nxt != s0:
                        treffer = eliminiere(s0, nxt, npfad)
                        if treffer:
                            return treffer
                    if len(npfad) < max_knoten:
                        stapel.append((nxt, not braucht_stark, npfad, besucht | {nxt}))
        return None

    def _als_liste(self, max_groesse=4):
        """
        All Almost Locked Sets up to `max_groesse` cells: N cells of ONE unit with
        exactly N+1 candidates (size 1 = bivalue cell). As a list of (cells:
        frozenset, candidates: frozenset). Duplicates (same set of cells) are skipped.
        """
        ergebnis = []
        gesehen = set()
        for haus in _EINHEITEN:
            leer = [i for i in haus if self.werte[i] == 0]
            for groesse in range(1, min(max_groesse, len(leer) - 1) + 1):
                for gruppe in combinations(leer, groesse):
                    cands = set()
                    for i in gruppe:
                        cands |= self.kandidaten[i]
                    if len(cands) == groesse + 1:
                        key = frozenset(gruppe)
                        if key not in gesehen:
                            gesehen.add(key)
                            ergebnis.append((key, frozenset(cands)))
        return ergebnis

    def _als_xz(self):
        """
        ALS-XZ: two ALSs (disjoint cells) with a RESTRICTED common candidate X (all X
        cells of one see all X cells of the other -> X is in at most one of the two)
        and another common Z. Then Z is certainly in one of the two ALSs -> Z is
        eliminated in every cell (outside both ALSs) that sees ALL Z cells of both.
        ONLY through the zusatz flag.
        """
        als = self._als_liste()
        info = []
        for zellen, cands in als:
            proz = {d: frozenset(i for i in zellen if d in self.kandidaten[i])
                    for d in cands}
            info.append((zellen, cands, proz))
        for a in range(len(info)):
            zellenA, candsA, prozA = info[a]
            for b in range(a + 1, len(info)):
                zellenB, candsB, prozB = info[b]
                if zellenA & zellenB:
                    continue
                gemeinsam = candsA & candsB
                if len(gemeinsam) < 2:
                    continue
                # restricted common candidates (X): all X cells see each other
                rcc = [x for x in gemeinsam
                       if all(j in _NACHBARN[i] for i in prozA[x] for j in prozB[x])]
                if not rcc:
                    continue
                for X in rcc:
                    for Z in gemeinsam:
                        if Z == X:
                            continue
                        zcells = prozA[Z] | prozB[Z]
                        sicht = set.intersection(*(_NACHBARN[c] for c in zcells))
                        ziele = [i for i in sicht
                                 if self.werte[i] == 0 and Z in self.kandidaten[i]
                                 and i not in zellenA and i not in zellenB]
                        text = self._entferne(
                            Z, ziele,
                            f"ALS-XZ: ALS {'/'.join(_koord(i) for i in sorted(zellenA))} "
                            f"und {'/'.join(_koord(i) for i in sorted(zellenB))}, "
                            f"eingeschränkt gemeinsam X={X}, Z={Z}")
                        if text:
                            return (sorted(zellenA | zellenB), text)
        return None

    def _als_info(self, max_groesse=4):
        """ALS list as (cells, candidates, {digit: frozenset of cells})."""
        info = []
        for zellen, cands in self._als_liste(max_groesse):
            proz = {d: frozenset(i for i in zellen if d in self.kandidaten[i])
                    for d in cands}
            info.append((zellen, cands, proz))
        return info

    def _als_rcc_kanten(self, info):
        """Edges (a, b, x): a,b disjoint, x restricted common."""
        kanten = defaultdict(list)
        n = len(info)
        for a in range(n):
            za, ca, pa = info[a]
            for b in range(a + 1, n):
                zb, cb, pb = info[b]
                if za & zb:
                    continue
                for x in (ca & cb):
                    if all(j in _NACHBARN[i] for i in pa[x] for j in pb[x]):
                        kanten[a].append((b, x))
                        kanten[b].append((a, x))
        return kanten

    def _als_xy_wing(self):
        """
        ALS-XY-Wing: a pivot ALS C with two different restricted common candidates - X
        to pincer ALS A, Y to pincer ALS B (all three pairwise disjoint). If A and B
        share another candidate Z (Z ≠ X,Y), Z is certainly in A or B -> Z is
        eliminated in every outside cell that sees ALL Z cells of A and B. (Stretched
        ALS-XZ / ALS chain of length 3.) ONLY through the zusatz flag.
        """
        info = self._als_info()
        kanten = self._als_rcc_kanten(info)
        for c in kanten:
            zc = info[c][0]
            for i1 in range(len(kanten[c])):
                A, X = kanten[c][i1]
                for i2 in range(len(kanten[c])):
                    B, Y = kanten[c][i2]
                    if A == B or X == Y:
                        continue
                    zA, cA, pA = info[A]
                    zB, cB, pB = info[B]
                    if (zA & zB) or (zA & zc) or (zB & zc):
                        continue
                    for Z in (cA & cB):
                        if Z == X or Z == Y:
                            continue
                        zcells = pA[Z] | pB[Z]
                        sicht = set.intersection(*(_NACHBARN[cc] for cc in zcells))
                        ziele = [i for i in sicht
                                 if self.werte[i] == 0 and Z in self.kandidaten[i]
                                 and i not in zA and i not in zB and i not in zc]
                        text = self._entferne(
                            Z, ziele,
                            f"ALS-XY-Wing: Pivot {'/'.join(_koord(i) for i in sorted(zc))}, "
                            f"Fühler {'/'.join(_koord(i) for i in sorted(zA))} (X={X}) und "
                            f"{'/'.join(_koord(i) for i in sorted(zB))} (Y={Y}), Z={Z}")
                        if text:
                            return (sorted(zA | zB | zc), text)
        return None

    def _death_blossom(self):
        """
        Death Blossom: a "stem" cell S (2-3 candidates) with one ALS "petal" per stem
        candidate di - di is restricted common between S and the petal (S sees all di
        cells of the petal). The petals are pairwise disjoint. Whichever value di S
        takes: the matching petal becomes locked -> a common candidate Z of all petals
        (Z not a stem candidate) is certainly in one petal -> Z is eliminated in every
        cell that sees ALL Z cells of all petals. ONLY through the zusatz flag.
        """
        info = self._als_info()
        for s in range(81):
            if self.werte[s] != 0 or not (2 <= len(self.kandidaten[s]) <= 3):
                continue
            stamm = self.kandidaten[s]
            # candidate petals per stem digit (di restricted common with S)
            blaetter = {}
            passt = True
            for di in stamm:
                liste = [eintrag for eintrag in info
                         if di in eintrag[1] and s not in eintrag[0]
                         and all(j in _NACHBARN[s] for j in eintrag[2][di])]
                if not liste:
                    passt = False
                    break
                blaetter[di] = liste
            if not passt:
                continue
            treffer = self._death_blossom_waehle(s, sorted(stamm), blaetter, stamm)
            if treffer:
                return treffer
        return None

    def _death_blossom_waehle(self, s, stamm_list, blaetter, stamm):
        # choose one petal per stem digit: pairwise disjoint, with a common non-stem Z.
        # Depth-first search with pruning (no common Z -> stop).
        def rek(idx, gewaehlt, benutzt, gemeinsam):
            if idx == len(stamm_list):
                for Z in (gemeinsam - stamm):
                    zcells = set()
                    for (zellen, cands, proz) in gewaehlt:
                        zcells |= proz[Z]
                    sicht = set.intersection(*(_NACHBARN[c] for c in zcells))
                    ziele = [i for i in sicht
                             if self.werte[i] == 0 and Z in self.kandidaten[i]
                             and i != s and i not in benutzt]
                    text = self._entferne(
                        Z, ziele,
                        f"Death Blossom: Stamm {_koord(s)} {stamm_list}, "
                        f"{len(stamm_list)} ALS-Blätter, Z={Z}")
                    if text:
                        return (sorted(benutzt | {s}), text)
                return None
            for (zellen, cands, proz) in blaetter[stamm_list[idx]]:
                if zellen & benutzt:
                    continue
                neu = cands if gemeinsam is None else (gemeinsam & cands)
                if not (neu - stamm):
                    continue  # no common non-stem Z possible any more
                res = rek(idx + 1, gewaehlt + [(zellen, cands, proz)],
                          benutzt | zellen, neu)
                if res:
                    return res
            return None
        return rek(0, [], frozenset(), None)

    def _sue_de_coq(self):
        """
        Sue de Coq: base = 2-3 empty cells in the intersection of a box and a line
        (row/column) with exactly 2 extra candidates (|candidates| = |base|+2). Plus
        one ALS in the rest of the box and one in the rest of the line, whose
        candidates are DISJOINT and together cover the base candidates, with |cand(box
        ALS)∪cand(line ALS)| = |base|+|box ALS|+|line ALS|. The compound U = base ∪
        both ALSs is then a "locked set" (number of cells = number of candidates) ->
        every candidate is confined to its cells in U and is eliminated in cells
        outside U that see all of its U cells. ONLY through the zusatz flag.
        """
        def cands(zellen):
            m = set()
            for i in zellen:
                m |= self.kandidaten[i]
            return m

        def teilmengen(zellen, maxgroesse):
            for g in range(1, min(maxgroesse, len(zellen)) + 1):
                for t in combinations(zellen, g):
                    yield t

        for box in _BOXEN:
            for linie in _ZEILEN + _SPALTEN:
                schnitt = [i for i in box if i in linie and self.werte[i] == 0]
                if len(schnitt) < 2:
                    continue
                box_rest = [i for i in box if i not in linie and self.werte[i] == 0]
                lin_rest = [i for i in linie if i not in box and self.werte[i] == 0]
                for bg in (2, 3):
                    if bg > len(schnitt):
                        continue
                    for basis in combinations(schnitt, bg):
                        V = cands(basis)
                        if len(V) != bg + 2:
                            continue
                        for ab in teilmengen(box_rest, 4):
                            cb = cands(ab)
                            if not (cb & V):
                                continue
                            for al in teilmengen(lin_rest, 4):
                                cl = cands(al)
                                if (cb & cl) or not (cl & V):
                                    continue
                                if not V <= (cb | cl):
                                    continue
                                if len(cb | cl) != bg + len(ab) + len(al):
                                    continue
                                treffer = self._sdc_eliminiere(basis, ab, al, cb | cl)
                                if treffer:
                                    return treffer
        return None

    def _sdc_eliminiere(self, basis, ab, al, alle_cands):
        U = set(basis) | set(ab) | set(al)
        for x in sorted(alle_cands):
            xzellen = [i for i in U if x in self.kandidaten[i]]
            if not xzellen:
                continue
            sicht = set.intersection(*(_NACHBARN[c] for c in xzellen))
            ziele = [i for i in sicht
                     if self.werte[i] == 0 and x in self.kandidaten[i] and i not in U]
            text = self._entferne(
                x, ziele,
                "Sue de Coq: Basis "
                + "/".join(_koord(i) for i in sorted(basis))
                + " + Box-ALS " + "/".join(_koord(i) for i in sorted(ab))
                + " + Linien-ALS " + "/".join(_koord(i) for i in sorted(al)))
            if text:
                return (sorted(U), text)
        return None

    def _xy_chain(self, max_laenge=8):
        """
        XY-Chain: a chain of BIVALUE cells (exactly two candidates) through which a
        digit z is "passed on" alternately. Start AND end cell have z as a candidate;
        the chain forces at least ONE of the two to hold z in the end. So z is
        eliminated in every cell that sees BOTH ends.

        Mechanics (strong links INSIDE every bivalue cell "if not a, then b", weak
        links BETWEEN cells that see each other "not both a"):
            start{z,r} -(weak on r)- c1{r,x} -(weak on x)- ... - end{y,z}
        Assuming start is NOT z (so it is r), this forces the whole chain through to
        end = z. If start is z after all, then start holds the z. Either way: start OR
        end is z.

        A generalisation of XY-Wing (which IS the XY-Chain of length 3) - so here only
        from length 4, because _xy_wing already clears the length 3 cases.
        `max_laenge` caps the chain length (search depth). The whole chain is
        highlighted.

        ketten_kuerzeste=True -> iterative deepening: first all chains of length 4,
        then 5, … -> the FIRST one found (and applied) is therefore the shortest.
        Otherwise: the first one found of any length (faster, for classifying).
        """
        if self.ketten_kuerzeste:
            for grenze in range(4, max_laenge + 1):
                treffer = self._xy_chain_suche(grenze, grenze)
                if treffer:
                    return treffer
            return None
        return self._xy_chain_suche(4, max_laenge)

    def _xy_chain_suche(self, min_len, max_len):
        """Looks for an XY-Chain whose length (number of cells) is within [min_len,
        max_len] (search depth capped at max_len). The first match is applied."""
        bivalue = [i for i in range(81)
                   if self.werte[i] == 0 and len(self.kandidaten[i]) == 2]
        bivalset = set(bivalue)
        for start in bivalue:
            for z in self.kandidaten[start]:
                rest = (self.kandidaten[start] - {z}).pop()  # the "other" one at the start
                # Depth-first search: standing at `cur`, `carry` must move on through a
                # weak link to a neighbouring bivalue cell not yet visited (carry = the
                # digit cur holds under the assumption "start != z").
                stapel = [(start, rest, [start], frozenset([start]))]
                while stapel:
                    cur, carry, pfad, besucht = stapel.pop()
                    for nxt in _NACHBARN[cur]:
                        if nxt not in bivalset or nxt in besucht:
                            continue
                        if carry not in self.kandidaten[nxt]:
                            continue
                        ander = (self.kandidaten[nxt] - {carry}).pop()
                        npfad = pfad + [nxt]
                        if ander == z and min_len <= len(npfad) <= max_len:
                            # nxt = {carry, z}; under the assumption nxt = z. So start
                            # OR nxt holds z -> remove z from the cells both can see.
                            ziele = [i for i in (_NACHBARN[start] & _NACHBARN[nxt])
                                     if self.werte[i] == 0
                                     and z in self.kandidaten[i]
                                     and i not in besucht]
                            text = self._entferne(
                                z, ziele,
                                f"XY-Chain auf {z}: "
                                + " -> ".join(_koord(i) for i in npfad))
                            if text:
                                return (npfad, text)
                        if len(npfad) < max_len:
                            stapel.append((nxt, ander, npfad, besucht | {nxt}))
        return None

    def _x_chain(self, max_laenge=8):
        """
        X-Chain: a chain for ONE digit z that alternates STRONG and WEAK links and
        starts AND ends with a strong link.
          - strong link = conjugate pair (a unit has exactly two places for z -> if
            one is not z, the other is).
          - weak link = two z cells that see each other (not both z).
        Assuming the starting point is NOT z, the chain flips alternately on/off/on/…
        and forces z=on at the end point (also strongly linked). So: start OR end
        holds z -> z is eliminated in every cell that sees BOTH ends.

        Generalises simple colouring (which only uses conjugate pairs): thanks to the
        additional weak link, X-Chain also catches Skyscraper / Two-String Kite /
        Turbot Fish. Only from 4 cells (shorter ones are X-Wing/colouring/single
        territory). `max_laenge` caps the search depth.

        ketten_kuerzeste=True -> iterative deepening by length (shortest first),
        otherwise first found (faster, for classifying). See _xy_chain.
        """
        if self.ketten_kuerzeste:
            for grenze in range(4, max_laenge + 1):
                treffer = self._x_chain_suche(grenze, grenze)
                if treffer:
                    return treffer
            return None
        return self._x_chain_suche(4, max_laenge)

    def _x_chain_suche(self, min_len, max_len):
        """Looks for an X-Chain whose length is within [min_len, max_len] (search depth
        capped at max_len). The first match is applied."""
        for z in range(1, 10):
            zellen = [i for i in range(81)
                      if self.werte[i] == 0 and z in self.kandidaten[i]]
            if len(zellen) < 4:
                continue
            zset = set(zellen)
            # strong links (conjugate pairs)
            stark = {i: set() for i in zellen}
            for einheit in _EINHEITEN:
                paar = [i for i in einheit if i in zset]
                if len(paar) == 2:
                    a, b = paar
                    stark[a].add(b)
                    stark[b].add(a)
            # weak links (z cells that see each other)
            schwach = {i: {j for j in _NACHBARN[i] if j in zset} for i in zellen}

            for start in zellen:
                if not stark[start]:
                    continue  # must start with a strong link
                # State: (cur, brauche_stark, path, visited). brauche_stark = the type
                # the NEXT link (cur->nxt) must have.
                stapel = [(start, True, [start], frozenset([start]))]
                while stapel:
                    cur, brauche_stark, pfad, besucht = stapel.pop()
                    kanten = stark[cur] if brauche_stark else schwach[cur]
                    for nxt in kanten:
                        if nxt in besucht:
                            continue
                        npfad = pfad + [nxt]
                        # The link just taken was strong (brauche_stark) and the length
                        # is within the window -> nxt is an end point (ends strong).
                        if brauche_stark and min_len <= len(npfad) <= max_len:
                            ziele = [i for i in (_NACHBARN[start] & _NACHBARN[nxt])
                                     if self.werte[i] == 0
                                     and z in self.kandidaten[i]
                                     and i not in besucht]
                            text = self._entferne(
                                z, ziele,
                                f"X-Chain auf {z}: "
                                + " -> ".join(_koord(i) for i in npfad))
                            if text:
                                return (npfad, text)
                        if len(npfad) < max_len:
                            stapel.append((nxt, not brauche_stark, npfad,
                                           besucht | {nxt}))
        return None

    # -- Loop -------------------------------------------------------------

    def _katalog(self):
        # ALL techniques in "cheapest first" order (tier 1-4). _techniken filters from
        # this one source depending on the mode. Chains/AIC use their length parameters
        # through self.
        # Order = ascending difficulty (easiest first). The greedy solver takes the
        # FIRST technique that has an effect - so the order decides WHICH technique it
        # picks and thereby how a puzzle is classified. Important decision: 3D Medusa is
        # HARDER than the chains and therefore comes AFTER X-/XY-Chain (Medusa used to
        # run before the chains and was picked unnecessarily often, although an easier
        # chain solved the same step).
        return [
            (1, "Nacktes Single", self._nacktes_single),
            (1, "Verstecktes Single", self._verstecktes_single),
            (2, "Locked Candidates", self._locked_candidates),
            (2, "Nacktes Subset", self._nacktes_subset),
            (2, "Verstecktes Subset", self._verstecktes_subset),
            # Tier 3 "schwer" (X-Wing/XY-Wing/colouring) - BEFORE the good group, so
            # that a schwer puzzle is not wrongly classified as fortgeschritten (band
            # border schwer<fortgeschritten).
            (3, "X-Wing", self._x_wing),
            (3, "XY-Wing", self._xy_wing),
            (3, "Färbung", self._faerbung),
            # Good group (band IV fortgeschritten) - BEFORE the chains.
            (3, "Swordfish", lambda: self._fisch(3)),
            (3, "Jellyfish", lambda: self._fisch(4)),
            (3, "XYZ-Wing", self._xyz_wing),
            (3, "W-Wing", self._w_wing),
            (3, "Unique Rectangle", self._unique_rectangle),
            (3, "BUG+1", self._bug_plus_eins),
            # Chain level (band V): first the chains, THEN 3D Medusa. Deliberate
            # decision: Medusa is harder than XY-Chain and therefore comes AFTER the
            # chains - the greedy solver takes the easier chain if both solve the step
            # (Medusa used to run BEFORE the chains as part of the good group and was
            # picked unnecessarily often).
            (4, "XY-Chain", lambda: self._xy_chain(self.ketten_max)),
            (4, "X-Chain", lambda: self._x_chain(self.ketten_max)),
            (4, "3D-Medusa", self._medusa),
            # Meister (band VI): AIC/ALS - the hardest, at the very end.
            (4, "AIC", lambda: self._aic(self.aic_max)),
            (4, "ALS-XZ", self._als_xz),
            (4, "ALS-XY-Wing", self._als_xy_wing),
            (4, "Death Blossom", self._death_blossom),
            (4, "Sue de Coq", self._sue_de_coq),
        ]

    def _techniken(self):
        # Order = cheapest technique first (from the catalogue).
        katalog = self._katalog()
        if self.nur is not None:
            # Whitelist mode (e.g. for technique-forcing generation): ONLY the named
            # techniques are active, whatever their tier.
            return [t for t in katalog if t[1] in self.nur]
        # Default: basics + X-Wing/XY-Wing/colouring ALWAYS; extra techniques only if in
        # self.zusatz; chains only with the ketten flag (True = both kinds, or a set of
        # names).
        aktiv = {"Nacktes Single", "Verstecktes Single", "Locked Candidates",
                 "Nacktes Subset", "Verstecktes Subset",
                 "X-Wing", "XY-Wing", "Färbung"}
        aktiv |= set(self.zusatz)
        if self.ketten:
            aktiv |= (set(self.ketten)
                      if isinstance(self.ketten, (set, frozenset, list, tuple))
                      else {"X-Chain", "XY-Chain"})
        return [t for t in katalog if t[1] in aktiv]

    def ein_schritt(self):
        """
        Applies the first (cheapest) technique that has an effect and returns (stufe,
        name, ort, text, zellen) - or None if none applies.
        """
        for stufe, name, funktion in self._techniken():
            ergebnis = funktion()
            if ergebnis is not None:
                zellen, text = ergebnis
                ort = ", ".join(_koord(i) for i in zellen)
                return (stufe, name, ort, text, zellen)
        return None

    def loese(self):
        ergebnis = Ergebnis()
        while not all(self.werte):
            schritt = self.ein_schritt()
            if schritt is None:
                break  # stuck
            ergebnis.schritte.append(schritt)
            ergebnis.hoechste_stufe = max(ergebnis.hoechste_stufe, schritt[0])

        ergebnis.geloest = all(self.werte)
        ergebnis.gitter = self.werte[:]
        if not ergebnis.geloest:
            ergebnis.hoechste_stufe = 4  # beyond our repertoire
        return ergebnis


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def benote(board, ketten=False, ketten_max=8, ketten_kuerzeste=False, zusatz=(),
           aic_max=12, nur=None):
    """
    Solves a puzzle purely logically and returns an Ergebnis (steps, tier, whether
    solved). Does not modify the board passed in.
    ketten=True additionally enables the chain techniques (default False = unchanged
    behaviour). ketten_max caps the chain length. ketten_kuerzeste=True returns the
    SHORTEST instead of the first chain found (for explaining; classification keeps
    using first-found). zusatz = set of further technique names (e.g. {"Swordfish"}),
    for extending the collection + measuring. Default empty = unchanged.
    """
    return _Loeser(board, ketten=ketten, ketten_max=ketten_max,
                   ketten_kuerzeste=ketten_kuerzeste, zusatz=zusatz,
                   aic_max=aic_max, nur=nur).loese()


def naechster_schritt(board, ketten=False, ketten_kuerzeste=False, zusatz=()):
    """
    The next single logical step for the CURRENT state as (stufe, name, ort, text,
    zellen) - or None if nothing works any more (solved or stuck). ketten=True
    additionally enables the chain techniques (see benote).
    """
    return _Loeser(board, ketten=ketten, ketten_kuerzeste=ketten_kuerzeste,
                   zusatz=zusatz).ein_schritt()


def technik_streichungen(werte, kandidaten, ziel, ketten_max=8, aic_max=12,
                         max_instanzen=30):
    """
    ALL applications of technique `ziel` (target) valid at THIS position (explicit
    values + candidates), as a list `[(aktion, schritt), ...]`. Important for the
    trainer: a technique can exist SEVERAL times in the same position (e.g. three
    Swordfish - one each for digits 1, 4, 6), and EVERY one is a correct find. So the
    trainer must accept all of them, not just the first one found.

    Method: a solver with ONLY `ziel` greedily applies one instance after the other
    (on the board reduced so far) and records each - until none applies. The first one
    found is exactly the one the normal solver would take first. `aktion`/`schritt` as
    in `trainingsposition`.
    """
    loeser = _Loeser.von_position(werte, kandidaten, nur={ziel},
                                  ketten_max=ketten_max, aic_max=aic_max)
    instanzen = []
    for _ in range(max_instanzen):
        vor_w = loeser.werte[:]
        vor_k = [set(s) for s in loeser.kandidaten]
        schritt = loeser.ein_schritt()
        if schritt is None or schritt[1] != ziel:
            break
        aktion = _aktion_aus_diff(vor_w, vor_k, loeser.werte, loeser.kandidaten)
        instanzen.append((aktion, schritt))
    return instanzen


def trainingsposition(board, ziel, streng=False, ketten_max=8, aic_max=12):
    """
    For the training mode (positioned): solves `board` cheapest-first and stops as
    soon as the NEXT step is a `ziel` (target) step. Returns the state BEFORE it:
        (werte, kandidaten, instanzen)
      werte      - list of 81 (0 = empty): the board at this point
      kandidaten - list of sets: the CORRECT notes at this point (necessary, because
      many techniques only eliminate candidates)
      instanzen  - list of ALL `ziel` applications valid at this point as `(aktion,
      schritt)` (see technik_streichungen); the trainer accepts each of them, not just
      the first. instanzen[0] is the one the solver would take first. `aktion` is
      machine-readable (`("setzen", cell, digit)` or `("streichen", {(cell,
      digit)})`), `schritt` = (stufe, name, ort, text, zellen).
    None if `ziel` is never the next step on this path.

    streng=False (default, for PRACTISING): only BASIS + ziel are active -> at the
    stopping point the basic techniques are stuck and `ziel` applies; puzzles for this
    can be generated in plenty for practically EVERY technique (at high difficulty).
    An even easier non-basic move MIGHT be possible there as well - irrelevant for
    recognising patterns.
    streng=True (strict): ALL easier ones + ziel are active -> at the stopping point
    `ziel` is the minimal technique needed (cleaner, but rare for many techniques).
    """
    basis = leichter_als(ziel) if streng else BASIS_TECHNIKEN
    aktiv = set(basis) | {ziel}
    loeser = _Loeser(board, ketten_max=ketten_max, aic_max=aic_max, nur=aktiv)
    while True:
        vor_werte = loeser.werte[:]
        vor_kandidaten = [set(s) for s in loeser.kandidaten]
        schritt = loeser.ein_schritt()          # applies the step
        if schritt is None:
            return None                          # solved/stuck without ziel
        if schritt[1] == ziel:
            # Collect ALL valid ziel applications at exactly this position (the basics
            # are stuck here, otherwise the step would not have been a ziel instance) -
            # the trainer should accept each of them.
            instanzen = technik_streichungen(
                vor_werte, vor_kandidaten, ziel,
                ketten_max=ketten_max, aic_max=aic_max)
            if not instanzen:   # safety net - ziel has just applied
                aktion = _aktion_aus_diff(vor_werte, vor_kandidaten,
                                          loeser.werte, loeser.kandidaten)
                instanzen = [(aktion, schritt)]
            return (vor_werte, vor_kandidaten, instanzen)


def erzwingt(board, ziel, streng=True):
    """
    True if `board` forces technique `ziel` (target).
    streng=True: NO easier technique (smaller rank) solves it, only `ziel` cracks it
    -> a real "pure ziel puzzle".
    streng=False: only the basics (singles/locked/subsets) are ruled out - `ziel` is
    enough, but something easier might solve it, too (loose).
    """
    leichter = set(leichter_als(ziel)) if streng else set(BASIS_TECHNIKEN)
    if benote(board, nur=leichter).geloest:
        return False                             # already solvable more easily
    return benote(board, nur=leichter | {ziel}).geloest
