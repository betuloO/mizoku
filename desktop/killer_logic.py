"""
Killer Sudoku logic (generating, solving, uniqueness, rough grading) - self-contained,
but in the spirit of sudoku_logic.py. Only the full starting grid (zufaellige_loesung)
is reused from there.

Killer Sudoku = normal Sudoku WITHOUT givens. The grid is divided into "cages"
(orthogonally connected groups of cells); every cage has a target sum, and no digit
may occur twice inside a cage.

Data model: a puzzle is a cage partition (covers all 81 cells exactly once) + the
matching solution. A cage = (sum, (cells…)) with flat indices 0..80. Serialised as a
JSON-friendly dict (KillerRaetsel).

This module is the engine without a UI, testable headless. Its core is the Killer
solver _killer_suche (backtracking WITH constraint propagation), which like
sudoku_logic._suche counts solutions up to a limit AND remembers the first one -> this
gives both the uniqueness proof AND the solution. The generator does not dig holes, it
cuts the solved grid into cages and checks uniqueness. A light logic grader gives a
rough estimate of the difficulty.
"""
import time
import random
from itertools import combinations

from sudoku_logic import zufaellige_loesung
from killer_helfer import kombinationen

_ALLE = 0b111111111


# --- Geometry --------------------------------------------------------------

def _n4(i):
    """Orthogonal neighbours (up/down/left/right) of cell i."""
    z, s = divmod(i, 9)
    aus = []
    if z > 0:
        aus.append(i - 9)
    if z < 8:
        aus.append(i + 9)
    if s > 0:
        aus.append(i - 1)
    if s < 8:
        aus.append(i + 1)
    return aus


_NACHBARN4 = [_n4(i) for i in range(81)]
_BOX_VON = [(i // 9 // 3) * 3 + (i % 9) // 3 for i in range(81)]

_ZEILEN = [[z * 9 + s for s in range(9)] for z in range(9)]
_SPALTEN = [[z * 9 + s for z in range(9)] for s in range(9)]
_BOXEN = [[(bz * 3 + dz) * 9 + (bs * 3 + ds) for dz in range(3) for ds in range(3)]
          for bz in range(3) for bs in range(3)]
_EINHEITEN = _ZEILEN + _SPALTEN + _BOXEN

# Sudoku peers (row/column/box) per cell - for constraint propagation.
_SUDOKU_PEERS = [set() for _ in range(81)]
for _einheit in _EINHEITEN:
    for _i in _einheit:
        _SUDOKU_PEERS[_i].update(j for j in _einheit if j != _i)

# For every (cage size, sum): which digits occur in ANY matching combination? Classic
# "Killer combinations" (necessary-condition filter for grading).
_KOMBI_ERLAUBT = {}
for _groesse in range(1, 10):
    for _combo in combinations(range(1, 10), _groesse):
        _KOMBI_ERLAUBT.setdefault((_groesse, sum(_combo)), set()).update(_combo)


# --- The Killer solver (backtracking WITH constraint propagation) ---------

def _killer_suche(kaefige, obergrenze):
    """
    Counts solutions up to `obergrenze` (limit) and remembers the first one found.
    Returns (count, first solution as a list of 81 or None).

    Works on candidate bit masks (bit d-1 = digit d still possible) and PROPAGATES to
    a fixed point before every guess:
      - remove determined cells from their peers (row/column/box AND cage),
      - dynamic cage sum restriction (which digits still fit into the remaining cells
        so that the remaining sum can be reached with different digits),
      - hidden singles (row/column/box).
    Only when nothing is forced any more does it branch on the cell with the fewest
    candidates. This keeps the search tree small - the earlier pure backtracker
    WITHOUT propagation was slower by orders of magnitude (seconds to minutes per
    uniqueness check).
    """
    kaefig_von = [0] * 81
    kaefig_zellen = [zellen for _, zellen in kaefige]
    kaefig_ziel = [summe for summe, _ in kaefige]
    for cid, zellen in enumerate(kaefig_zellen):
        for z in zellen:
            kaefig_von[z] = cid

    treffer = 0
    erste = None

    def propagiere(cand):
        """Removes impossible candidates up to the fixed point. False = contradiction."""
        aendern = True
        while aendern:
            aendern = False
            # 1) determined cell -> remove its digit from all peers (Sudoku + cage)
            for i in range(81):
                if cand[i].bit_count() == 1:
                    bit = cand[i]
                    for j in _SUDOKU_PEERS[i]:
                        if cand[j] & bit:
                            cand[j] &= ~bit
                            if not cand[j]:
                                return False
                            aendern = True
                    for j in kaefig_zellen[kaefig_von[i]]:
                        if j != i and (cand[j] & bit):
                            cand[j] &= ~bit
                            if not cand[j]:
                                return False
                            aendern = True
            # 2) dynamic cage sum restriction
            for cid, zellen in enumerate(kaefig_zellen):
                rest = [z for z in zellen if cand[z].bit_count() != 1]
                belegt = [cand[z].bit_length() for z in zellen if cand[z].bit_count() == 1]
                if not rest:
                    if sum(belegt) != kaefig_ziel[cid]:
                        return False
                    continue
                rest_ziel = kaefig_ziel[cid] - sum(belegt)
                belegt_set = set(belegt)
                verfuegbar = [d for d in range(1, 10) if d not in belegt_set]
                vereinigung = 0
                for z in rest:
                    vereinigung |= cand[z]
                erlaubt = 0
                for combo in combinations(verfuegbar, len(rest)):
                    if sum(combo) == rest_ziel and all(vereinigung & (1 << (d - 1)) for d in combo):
                        for d in combo:
                            erlaubt |= 1 << (d - 1)
                for z in rest:
                    neu = cand[z] & erlaubt
                    if neu != cand[z]:
                        if not neu:
                            return False
                        cand[z] = neu
                        aendern = True
            # 3) hidden singles (row/column/box): if a digit fits into only one cell of
            #    a
            #    unit, it belongs there; if it fits into none, the position is
            #    contradictory.
            for einheit in _EINHEITEN:
                for d in range(1, 10):
                    bit = 1 << (d - 1)
                    stellen = [i for i in einheit if cand[i] & bit]
                    if not stellen:
                        return False
                    if len(stellen) == 1 and cand[stellen[0]] != bit:
                        cand[stellen[0]] = bit
                        aendern = True
        return True

    def suche(cand):
        nonlocal treffer, erste
        if not propagiere(cand):
            return
        # Cell with the fewest (>1) candidates to branch on
        bester = -1
        beste_anzahl = 10
        for i in range(81):
            pc = cand[i].bit_count()
            if 1 < pc < beste_anzahl:
                beste_anzahl = pc
                bester = i
        if bester == -1:
            treffer += 1
            if erste is None:
                erste = [cand[i].bit_length() for i in range(81)]
            return
        maske = cand[bester]
        while maske:
            bit = maske & -maske
            maske ^= bit
            kopie = cand[:]
            kopie[bester] = bit
            suche(kopie)
            if treffer >= obergrenze:
                return

    suche([_ALLE] * 81)
    return treffer, erste


def anzahl_loesungen_killer(kaefige, obergrenze=2):
    """Counts solutions up to `obergrenze` (we care about 'exactly one?')."""
    return _killer_suche(kaefige, obergrenze)[0]


def hat_eindeutige_loesung_killer(kaefige):
    """Exact (not heuristic): does the cage partition have exactly one solution?"""
    return anzahl_loesungen_killer(kaefige, 2) == 1


def loese_killer(kaefige):
    """First solution as a 9x9 grid (ints 1-9), or None if unsolvable."""
    _, loesung = _killer_suche(kaefige, 1)
    if loesung is None:
        return None
    return [loesung[z * 9:(z + 1) * 9] for z in range(9)]


# --- Data model ------------------------------------------------------------

class KillerRaetsel:
    """A Killer puzzle: cage partition + matching solution.

    `vorgaben` are optional **free starting digits** (81 values, 0 = empty). Classic
    Killer has NONE - only the easier levels get a few, so that the start is not so
    hard (see killer_solver.starthilfen and STARTHILFEN).
    """

    def __init__(self, kaefige, loesung, vorgaben=None):
        # kaefige: list of (sum, (cells…)); loesung: 81 ints (row by row)
        self.kaefige = [(int(s), tuple(zellen)) for s, zellen in kaefige]
        self.loesung = list(loesung)
        self.vorgaben = list(vorgaben) if vorgaben else [0] * 81
        # How the puzzle came about - only set for freshly generated ones, see
        # Erzeugungsbericht. Deliberately does NOT go into as_dict().
        self.erzeugung = None

    def as_dict(self):
        daten = {
            "kaefige": [[s, list(zellen)] for s, zellen in self.kaefige],
            "loesung": "".join(str(z) for z in self.loesung),
        }
        # Only write them if there are any - keeps the stock small, and old files
        # without the field stay valid.
        if any(self.vorgaben):
            daten["vorgaben"] = "".join(str(v) for v in self.vorgaben)
        return daten

    @classmethod
    def from_dict(cls, daten):
        kaefige = [(s, tuple(zellen)) for s, zellen in daten["kaefige"]]
        loesung = [int(x) for x in daten["loesung"]]
        vorgaben = [int(x) for x in daten.get("vorgaben", "")] or None
        return cls(kaefige, loesung, vorgaben)


# --- Generator -------------------------------------------------------------

# Default weights for cage sizes (mostly 2-4, rarely 5). SIZE 1 IS DELIBERATELY EXCLUDED
# (such cages would in effect be givens, and this is classic Killer). _partitioniere
# merges leftover single cells into neighbours.
_STANDARD_GEWICHTE = {2: 3, 3: 4, 4: 3, 5: 1}
# Fallback under time pressure: smaller cages are more constrained and therefore unique
# much more often -> guarantees a unique puzzle quickly.
_KLEIN_GEWICHTE = {2: 6, 3: 2}

# Number of attempts _schneide_eindeutige makes per starting cell and cage size. With a
# single one (the old behaviour) the search ends at ~8.7 unique cages, with four at ~13
# - and more than four hardly gains anything.
_SCHNITT_VERSUCHE = 4

# This many failed cuts may ONE solution cost before a new one is rolled. Measured, a
# puzzle normally needs 4-13 attempts; only with many gift cages (eindeutig_ziel from
# ~16) does it climb to several hundred, and some solutions never succeed. See the
# emergency exit in erzeuge_killer.
_ANLAEUFE_JE_LOESUNG = 200


# (sum, size) pairs with EXACTLY ONE possible digit combination - the "gift" cages (3 on
# 2 cells = 1+2, 24 on 3 cells = 7+8+9 …). Among experts they are the hallmark of easy
# Killer puzzles ("locked cages"); by chance only ~3 of them appear per puzzle,
# deliberately about 12 can be cut.
_EINDEUTIGE_KAEFIGE = {
    (summe, groesse)
    for groesse in (2, 3, 4)
    for summe in range(3, 46)
    if len(kombinationen(summe, groesse)) == 1
}


def eindeutige_kaefige(kaefige):
    """Number of cages whose (sum, size) allows only ONE digit combination (3 on 2 cells
    = 1+2, 17 on 2 = 8+9 …). `killer_solver` passes through to this function - one
    source for both."""
    return sum(1 for summe, zellen in kaefige
               if len(kombinationen(summe, len(zellen))) == 1)


class Erzeugungsbericht:
    """How a puzzle came about - purely a MEASUREMENT, it does not go into the stock.

    What for: when its time is up, `erzeuge_killer` SILENTLY switches to
    `_KLEIN_GEWICHTE`. A finished puzzle therefore does not show whether the requested
    cage weights held or whether the emergency programme ran. This is exactly what
    defeated the earlier attempt to use cage SIZE as a difficulty axis: what got
    measured in the end was always the fallback.
    """

    def __init__(self, rueckfall, anlaeufe, sekunden, gewichte,
                 eindeutig_ziel, eindeutig_erreicht):
        self.rueckfall = rueckfall              # did the cutting run in the emergency programme?
        self.anlaeufe = anlaeufe                # partitioning attempts
        self.sekunden = sekunden
        self.gewichte = dict(gewichte)          # the ones ACTUALLY used
        self.eindeutig_ziel = eindeutig_ziel    # requested
        self.eindeutig_erreicht = eindeutig_erreicht   # delivered

    def __repr__(self):
        return (f"Erzeugungsbericht(rueckfall={self.rueckfall}, "
                f"anlaeufe={self.anlaeufe}, sekunden={self.sekunden:.2f}, "
                f"eindeutig={self.eindeutig_erreicht}/{self.eindeutig_ziel})")


def _ziel_groesse(gewichte):
    return random.choices(list(gewichte), weights=list(gewichte.values()))[0]


def _schneide_eindeutige(loesung, kaefig_von, kaefige, naechste, ziel_anzahl,
                         groessen=(2, 3, 4), versuche=_SCHNITT_VERSUCHE):
    """
    Phase 1 of the cutting: cuts out up to `ziel_anzahl` cages whose (sum, size)
    allows only ONE digit combination. Works on the cells still free and enters the
    result in kaefig_von/kaefige; returns the next free cage number.

    `versuche` is the lever for the CEILING (measured 2026-09-05): with a single
    random walk per starting cell and size the search ends at ~8.7 cages - if the walk
    fails, the cell is used up, although another path through the same neighbourhood
    would have fitted. With four attempts and size 4 allowed as well it is ~13.
    """
    gefunden = 0
    for start in random.sample(range(81), 81):
        if gefunden >= ziel_anzahl:
            break
        if kaefig_von[start] != -1:
            continue
        gelegt = False
        for groesse in groessen:
            if gelegt:
                break
            for _versuch in range(versuche):
                zellen = [start]
                ziffern = {loesung[start]}
                while len(zellen) < groesse:
                    front = [n for z in zellen for n in _NACHBARN4[z]
                             if kaefig_von[n] == -1 and n not in zellen
                             and loesung[n] not in ziffern]
                    if not front:
                        break
                    pick = random.choice(front)
                    zellen.append(pick)
                    ziffern.add(loesung[pick])
                if len(zellen) != groesse:
                    continue
                if (sum(ziffern), groesse) not in _EINDEUTIGE_KAEFIGE:
                    continue
                for z in zellen:
                    kaefig_von[z] = naechste
                kaefige[naechste] = zellen
                naechste += 1
                gefunden += 1
                gelegt = True
                break
    return naechste


def _partitioniere(loesung, gewichte, eindeutig_ziel=0, lage=None):
    """
    Divides the solved grid into orthogonally connected cages (region growing). A cage
    must not contain two equal solution digits (otherwise the no-repeat rule would
    already be broken in the solution). Size-1 cages are merged into a compatible
    neighbour at the end; if that fails for a single cell (all neighbours share the
    digit) -> None (try again). Returns: list of (sum, (cells…)).

    `lage` is the spatial axis: None = as before (chance decides), "kompakt" (compact)
    = prefer to stay in the starting cell's box while growing, "gespreizt" (spread) =
    prefer to cross the box border. Background: if a cage stays within one row, column
    or box, the exclusion rule hits all its digits equally - it is easier. If it
    reaches across several, it does not.
    """
    kaefig_von = [-1] * 81
    kaefige = {}
    naechste = 0

    # Phase 1 (optional): deliberately cut cages with a unique combination. Only then is
    # the rest grown normally - so the "gift" cages determine the structure, not chance.
    if eindeutig_ziel:
        naechste = _schneide_eindeutige(loesung, kaefig_von, kaefige, naechste,
                                        eindeutig_ziel)
    geschnitten = set(kaefige)      # for the merging, see below

    reihenfolge = list(range(81))
    random.shuffle(reihenfolge)

    for seed in reihenfolge:
        if kaefig_von[seed] != -1:
            continue
        cid = naechste
        naechste += 1
        zellen = [seed]
        kaefig_von[seed] = cid
        ziffern = {loesung[seed]}
        ziel = _ziel_groesse(gewichte)
        while len(zellen) < ziel:
            front = [n for z in zellen for n in _NACHBARN4[z]
                     if kaefig_von[n] == -1 and loesung[n] not in ziffern]
            if not front:
                break
            # Spatial preference: only a PREFERENCE, not a must - if there is no
            # suitable neighbour, the cage keeps growing as before.
            if lage == "kompakt":
                enger = [n for n in front if _BOX_VON[n] == _BOX_VON[seed]]
            elif lage == "gespreizt":
                enger = [n for n in front if _BOX_VON[n] != _BOX_VON[seed]]
            else:
                enger = None
            pick = random.choice(enger or front)
            kaefig_von[pick] = cid
            zellen.append(pick)
            ziffern.add(loesung[pick])
        kaefige[cid] = zellen

    # Merge size-1 cages. The cages CUT in phase 1 are avoided here: if one of them
    # takes in the single cell, its sum and size change - and those are exactly what
    # made it unique. Measured, this cost ~1.6 of the cut cages per puzzle (8.7 cut, 7.1
    # survived). It is only a preference: if there is no other compatible neighbour, the
    # cell is still merged into a cut one, otherwise the whole layout would be lost
    # needlessly.
    for cid in list(kaefige):
        if len(kaefige[cid]) == 1:
            x = kaefige[cid][0]
            moegliche = [kaefig_von[n] for n in _NACHBARN4[x]
                         if kaefig_von[n] != cid
                         and loesung[x] not in {loesung[c]
                                                for c in kaefige[kaefig_von[n]]}]
            if not moegliche:
                return None
            frei = [oid for oid in moegliche if oid not in geschnitten]
            ziel = (frei or moegliche)[0]
            kaefige[ziel].append(x)
            kaefig_von[x] = ziel
            del kaefige[cid]

    return [(sum(loesung[z] for z in zellen), tuple(zellen))
            for zellen in kaefige.values()]


def erzeuge_killer(gewichte=None, zeit_budget=5.0, eindeutig_ziel=0, lage=None):
    """
    Generates a Killer puzzle with a UNIQUE solution: create a full grid, cut it into
    cages, check uniqueness exactly; otherwise partition again. When the time budget
    is used up, switch to smaller cages (almost always unique) -> guaranteed to end
    with a unique puzzle.

    `eindeutig_ziel`: this many cages with a UNIQUE combination are deliberately cut
    first (see _schneide_eindeutige). 0 = purely random as before. This is the lever
    for the easy levels.

    `lage`: spatial axis, see _partitioniere ("kompakt"/"gespreizt").

    The finished puzzle carries an `erzeugung` report: whether the requested weights
    held or the emergency programme ran, how many attempts it took and how many unique
    cages came out in the end. WITHOUT this feedback every experiment with the
    difficulty axes blindly measures the fallback (see Erzeugungsbericht).
    """
    gewichte = gewichte or _STANDARD_GEWICHTE
    start = time.perf_counter()
    frist = start + zeit_budget
    loesung = [z for zeile in zufaellige_loesung() for z in zeile]
    anlaeufe = 0
    seit_loesung = 0
    while True:
        rueckfall = time.perf_counter() >= frist
        aktuelle = _KLEIN_GEWICHTE if rueckfall else gewichte
        anlaeufe += 1
        seit_loesung += 1
        # Emergency exit against an ENDLESS RUN (really happened, 3 hours): the solution
        # is rolled only ONCE above, and the time budget does not abort - it merely
        # changes the weights, `eindeutig_ziel` stays in force. If this particular
        # solution allows no unique layout with that many gift cages, the loop spins
        # forever. So after enough failures roll the SOLUTION again - cutting
        # differently no longer helps at that point.
        if seit_loesung > _ANLAEUFE_JE_LOESUNG:
            loesung = [z for zeile in zufaellige_loesung() for z in zeile]
            seit_loesung = 0
        kaefige = _partitioniere(loesung, aktuelle, eindeutig_ziel, lage)
        if kaefige is not None and anzahl_loesungen_killer(kaefige, 2) == 1:
            raetsel = KillerRaetsel(kaefige, loesung)
            raetsel.erzeugung = Erzeugungsbericht(
                rueckfall=rueckfall, anlaeufe=anlaeufe,
                sekunden=time.perf_counter() - start, gewichte=aktuelle,
                eindeutig_ziel=eindeutig_ziel,
                eindeutig_erreicht=eindeutige_kaefige(kaefige))
            return raetsel


# --- Light logic grader (rough difficulty) --------------------------------

def loest_mit_logik(kaefige):
    """
    Tries to solve the puzzle with light logic ONLY (no search/no guessing):
      - cage combinations (digits allowed by size+sum) + no repeats in the cage + sum
        pin (last open cage cell),
      - naked singles, hidden singles (row/column/box).
    Returns (geloest: bool, techniques used: set). A rough first grader - good enough
    to see the DISTRIBUTION of difficulty.
    """
    n = len(kaefige)
    kaefig_von = [0] * 81
    groesse = [0] * n
    for cid, (summe, zellen) in enumerate(kaefige):
        groesse[cid] = len(zellen)
        for z in zellen:
            kaefig_von[z] = cid

    werte = [0] * 81
    cand = [set(range(1, 10)) for _ in range(81)]
    benutzt = set()

    def setze(i, d):
        werte[i] = d
        cand[i] = {d}
        z, s = divmod(i, 9)
        b = _BOX_VON[i]
        c = kaefig_von[i]
        for j in range(81):
            if j != i and werte[j] == 0:
                jz, js = divmod(j, 9)
                if jz == z or js == s or _BOX_VON[j] == b or kaefig_von[j] == c:
                    cand[j].discard(d)

    aendern = True
    while aendern and any(werte[i] == 0 for i in range(81)):
        aendern = False

        # Cage logic
        for cid, (summe, zellen) in enumerate(kaefige):
            offen = [z for z in zellen if werte[z] == 0]
            belegt = sum(werte[z] for z in zellen if werte[z])
            schon = {werte[z] for z in zellen if werte[z]}
            erlaubt = _KOMBI_ERLAUBT.get((groesse[cid], summe), set())
            for z in offen:
                neu = (cand[z] & erlaubt) - schon
                if neu != cand[z]:
                    cand[z] = neu
                    benutzt.add("Käfig-Kombi")
                    aendern = True
            if len(offen) == 1:
                d = summe - belegt
                z = offen[0]
                if werte[z] == 0 and d in cand[z]:
                    setze(z, d)
                    benutzt.add("Käfig-Summe")
                    aendern = True

        # naked singles
        for i in range(81):
            if werte[i] == 0 and len(cand[i]) == 1:
                setze(i, next(iter(cand[i])))
                benutzt.add("Single")
                aendern = True

        # hidden singles
        for einheit in _EINHEITEN:
            for d in range(1, 10):
                if any(werte[i] == d for i in einheit):
                    continue
                stellen = [i for i in einheit if werte[i] == 0 and d in cand[i]]
                if len(stellen) == 1:
                    setze(stellen[0], d)
                    benutzt.add("Verstecktes Single")
                    aendern = True

    geloest = all(werte[i] != 0 for i in range(81))
    return geloest, benutzt


# --- Self-test / measurement (headless) -----------------------------------

def _kaefig_stats(kaefige):
    groessen = [len(zellen) for _, zellen in kaefige]
    return len(kaefige), sum(groessen) / len(groessen), max(groessen)


def _selbsttest(anzahl=40, gewichte=None):
    """Generates `anzahl` puzzles, checks them HARD (unique + solution is right) and
    measures time/structure/solvability by logic - the basis for deciding between live
    generation and stock, and for the levels."""
    zeiten = []
    kaefig_zahlen = []
    avg_groessen = []
    max_groessen = []
    logik_geloest = 0
    fehler = []
    for _ in range(anzahl):
        t0 = time.perf_counter()
        r = erzeuge_killer(gewichte)
        zeiten.append(time.perf_counter() - t0)
        anzahl_loes, erste = _killer_suche(r.kaefige, 2)
        if anzahl_loes != 1:
            fehler.append(("nicht eindeutig", anzahl_loes))
        elif erste != r.loesung:
            fehler.append(("Lösung weicht ab", None))
        for summe, zellen in r.kaefige:
            if sum(r.loesung[z] for z in zellen) != summe:
                fehler.append(("Summe falsch", (summe, zellen)))
            if len(set(r.loesung[z] for z in zellen)) != len(zellen):
                fehler.append(("Ziffer doppelt im Käfig", zellen))
        c, avg, mx = _kaefig_stats(r.kaefige)
        kaefig_zahlen.append(c)
        avg_groessen.append(avg)
        max_groessen.append(mx)
        if loest_mit_logik(r.kaefige)[0]:
            logik_geloest += 1

    zeiten.sort()
    med = zeiten[len(zeiten) // 2]
    print(f"Rätsel:            {anzahl}", flush=True)
    print(f"Fehler:            {len(fehler)}  {fehler[:3]}", flush=True)
    print(f"Zeit/Rätsel:       median {med*1000:.0f} ms, max {max(zeiten)*1000:.0f} ms, "
          f"min {min(zeiten)*1000:.0f} ms", flush=True)
    print(f"Käfige/Rätsel:     {sum(kaefig_zahlen)/anzahl:.1f} "
          f"(Ø-Größe {sum(avg_groessen)/anzahl:.2f}, größter {max(max_groessen)})", flush=True)
    print(f"Von Logik gelöst:  {logik_geloest}/{anzahl} "
          f"({100*logik_geloest/anzahl:.0f}%)  (Rest bräuchte härtere Technik/Suche)", flush=True)


if __name__ == "__main__":
    print("=== Standard-Gewichte (2-5) ===", flush=True)
    _selbsttest(30)
    print("\n=== Kleinere Käfige (2-3) ===", flush=True)
    _selbsttest(30, {2: 6, 3: 3})
    print("\n=== Größere Käfige (3-5) ===", flush=True)
    _selbsttest(20, {3: 3, 4: 4, 5: 3})
