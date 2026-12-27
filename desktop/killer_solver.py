"""
Killer technique solver: solves Killer Sudokus exclusively with named logical
techniques (NEVER by guessing) - the counterpart of technik_solver.py for classic
Sudoku. Purpose: (1) grade the difficulty (hardest technique needed), (2) explain and
generate deliberately.

Important Killer peculiarities:
- Cages are additional "no repeat" units (for naked singles/subsets). BUT: a cage does
  NOT contain every digit 1-9 (only `size` of them), so HIDDEN singles/subsets apply
  ONLY to rows/columns/boxes, not to cages.
- The cage sum provides two techniques unique to Killer: cage combinations (which
  digits fit into the remaining cells at all?) and the rule of 45 (every
  row/column/box sums to 45 -> innies/outies).

Tiers, from which the level is derived (see the technique catalogue below):
  1 = singles + cage combinations + single innies/outies (Killer basics)
  2 = multi-cell rule of 45, locked candidates
  3 = subsets, wings
  4 = colouring; 5 = beyond (not solved purely logically with this repertoire)
"""
import random
import time
from itertools import combinations

from killer_logic import (
    _EINHEITEN, _ZEILEN, _SPALTEN, _BOXEN, _BOX_VON, _SUDOKU_PEERS,
    erzeuge_killer, eindeutige_kaefige as _eindeutige_kaefige,
)

# Regions for the rule of 45: connected runs of 1-3 rows/columns (sum 45*count) plus the
# 9 boxes. Covers the usual innie/outie cases.
_REGIONEN = []
for _start in range(9):
    for _laenge in (1, 2, 3):
        if _start + _laenge <= 9:
            _REGIONEN.append(
                ([z * 9 + s for z in range(_start, _start + _laenge) for s in range(9)],
                 45 * _laenge))
            _REGIONEN.append(
                ([z * 9 + s for s in range(_start, _start + _laenge) for z in range(9)],
                 45 * _laenge))
for _box in _BOXEN:
    _REGIONEN.append((list(_box), 45))


def _koord(i):
    return f"Z{i // 9 + 1}S{i % 9 + 1}"


class Ergebnis:
    def __init__(self):
        self.geloest = False
        self.schritte = []          # list of (tier, name)
        self.hoechste = 0

    @property
    def benoetigte_techniken(self):
        return {name for _, name in self.schritte}


class _KillerLoeser:
    def __init__(self, kaefige, vorgaben=None, nur=None):
        # nur: set of names - the solver then works with these techniques ONLY (for
        # measuring/generating, e.g. "what is possible without the rule of 45?"). None =
        # full catalogue.
        self.nur = set(nur) if nur else None
        self.kaefig_zellen = [tuple(zellen) for _, zellen in kaefige]
        self.kaefig_ziel = [summe for summe, _ in kaefige]
        self.kaefig_von = [0] * 81
        for cid, zellen in enumerate(self.kaefig_zellen):
            for z in zellen:
                self.kaefig_von[z] = cid
        self.werte = [0] * 81
        self.cand = [set(range(1, 10)) for _ in range(81)]
        # Units without repeats (for NAKED techniques): row/column/box + cages
        self.nr_einheiten = [list(e) for e in _EINHEITEN] + \
                            [list(z) for z in self.kaefig_zellen]
        # "Full" units (contain every digit 1-9) for HIDDEN techniques
        self.voll_einheiten = _EINHEITEN
        # Peers for wings: Sudoku peers + cage peers (cage = no repeats)
        self.peers = [_SUDOKU_PEERS[i] | (set(self.kaefig_zellen[self.kaefig_von[i]]) - {i})
                      for i in range(81)]
        # Pre-fill optional givens (81 values, 0 = empty) - for explaining from the
        # CURRENT state of the game (the numbers entered by the player).
        if vorgaben:
            for i, d in enumerate(vorgaben):
                if d:
                    self._setze(i, d)

    # -- Basic operations -------------------------------------------------

    def _setze(self, i, d):
        self.werte[i] = d
        self.cand[i] = {d}
        for j in _SUDOKU_PEERS[i]:
            self.cand[j].discard(d)
        for j in self.kaefig_zellen[self.kaefig_von[i]]:
            if j != i:
                self.cand[j].discard(d)

    # -- Techniques (each returns True if it had an effect) ---------------

    def _nacktes_single(self):
        for i in range(81):
            if self.werte[i] == 0 and len(self.cand[i]) == 1:
                self._setze(i, next(iter(self.cand[i])))
                return True
        return False

    def _verstecktes_single(self):
        for einheit in self.voll_einheiten:
            for d in range(1, 10):
                if any(self.werte[i] == d for i in einheit):
                    continue
                stellen = [i for i in einheit if self.werte[i] == 0 and d in self.cand[i]]
                if len(stellen) == 1:
                    self._setze(stellen[0], d)
                    return True
        return False

    @staticmethod
    def _hat_matching(candlists, digits, fix_i, fix_d):
        """Is there an assignment of the `digits` (without fix_d) to the cells (without
        fix_i) such that every digit lands in a different cell with a matching
        candidate? (Small bipartite matching.)"""
        rest_d = [d for d in digits if d != fix_d]
        rest_c = [i for i in range(len(candlists)) if i != fix_i]

        def rek(idx, benutzt):
            if idx == len(rest_d):
                return True
            d = rest_d[idx]
            for c in rest_c:
                if c not in benutzt and d in candlists[c]:
                    if rek(idx + 1, benutzt | {c}):
                        return True
            return False

        return rek(0, frozenset())

    def _kombi_rechne(self, offen, rest_ziel, used):
        """Only COMPUTES the position-exact combination elimination without applying it:
        returns the remaining candidates per open cell, or None if nothing changes.
        Separated from applying it, so that `_kaefig_kombi` can first LOOK at what a
        cage would achieve."""
        if not offen:
            return None
        k = len(offen)
        candlists = [self.cand[z] for z in offen]
        verfuegbar = [d for d in range(1, 10) if d not in used]
        moeglich = [set() for _ in offen]
        for combo in combinations(verfuegbar, k):
            if sum(combo) != rest_ziel:
                continue
            for i in range(k):
                for d in combo:
                    if d in candlists[i] and d not in moeglich[i] \
                            and self._hat_matching(candlists, combo, i, d):
                        moeglich[i].add(d)
        neu = [self.cand[z] & moeglich[i] for i, z in enumerate(offen)]
        if all(neu[i] == self.cand[z] for i, z in enumerate(offen)):
            return None
        return neu

    def _kombi_anwenden(self, offen, neu):
        for i, z in enumerate(offen):
            self.cand[z] = neu[i]

    def _kombi_streiche(self, offen, rest_ziel, used):
        """POSITION-EXACT combination elimination on a set of cells with DIFFERENT digits
        and a known remaining sum (cage OR rule-of-45 innie/outie): a digit only stays
        in a cell if there is a matching overall combination (different digits,
        remaining sum) that places this digit EXACTLY THERE. Sound, and stronger than
        the plain union variant."""
        neu = self._kombi_rechne(offen, rest_ziel, used)
        if neu is None:
            return False
        self._kombi_anwenden(offen, neu)
        return True

    def _kaefig_kombi(self):
        """Dynamic cage sum restriction. Returns after the FIRST cage with an effect (one
        deduction per step - important for explaining; irrelevant for grading, it just
        yields more and smaller steps).

        PRESENTATION RULE (2026-09-05): a FIRST pass only takes cages that DETERMINE a
        cell (candidates reduced to exactly one) - only if there is none does the
        first cage with any effect get its turn. Reason: otherwise the solver works
        through ~28 trivial eliminations in storage order before the first digit falls
        (measured). Technique and grading do not change, only the order of the steps.
        `kaefigKombi` in mobile/vorlage.html must stay identical (parity
        `killer_solver_ok`)."""
        erster = None       # first cage with any effect
        for cid, zellen in enumerate(self.kaefig_zellen):
            offen = [z for z in zellen if self.werte[z] == 0]
            if not offen:
                continue
            belegt = [self.werte[z] for z in zellen if self.werte[z]]
            rest_ziel = self.kaefig_ziel[cid] - sum(belegt)
            neu = self._kombi_rechne(offen, rest_ziel, set(belegt))
            if neu is None:
                continue
            if any(len(neu[i]) == 1 and len(self.cand[z]) > 1
                   for i, z in enumerate(offen)):
                self._kombi_anwenden(offen, neu)
                return True
            if erster is None:
                erster = (offen, neu)
        if erster is not None:
            self._kombi_anwenden(*erster)
            return True
        return False

    def _cages_in(self, zellen):
        """Cages that intersect `zellen` -> {cid: [cells of cid in `zellen`]}."""
        d = {}
        for c in zellen:
            d.setdefault(self.kaefig_von[c], []).append(c)
        return d

    def _regel_45(self):
        """Rule of 45: in a region of N full houses the digits sum to 45*N. Cages
        completely inside are known; if exactly one open "edge" cell remains (innie),
        it is determined. Outie: if exactly one cage sticks out of the region with
        exactly ONE cell, that cell is determined."""
        for zellen, ziel in _REGIONEN:
            zellenmenge = set(zellen)
            cages_in = {}
            for c in zellen:
                cages_in.setdefault(self.kaefig_von[c], []).append(c)
            bekannt = 0
            rand = []            # cells of partly protruding cages (inside)
            teil_cages = []
            for cid, drin in cages_in.items():
                if len(drin) == len(self.kaefig_zellen[cid]):
                    bekannt += self.kaefig_ziel[cid]
                else:
                    rand.extend(drin)
                    teil_cages.append(cid)
            rest_summe = ziel - bekannt

            # Innie: exactly one open edge cell -> determined
            offen = [c for c in rand if self.werte[c] == 0]
            belegt = sum(self.werte[c] for c in rand if self.werte[c])
            if len(offen) == 1:
                d = rest_summe - belegt
                z = offen[0]
                if 1 <= d <= 9 and d in self.cand[z]:
                    self._setze(z, d)
                    return True

            # Outie: exactly one partial cage that sticks out with exactly ONE cell
            if len(teil_cages) == 1:
                cid = teil_cages[0]
                aussen = [c for c in self.kaefig_zellen[cid] if c not in zellenmenge]
                if len(aussen) == 1:
                    x = aussen[0]
                    d = self.kaefig_ziel[cid] - rest_summe
                    if self.werte[x] == 0 and 1 <= d <= 9 and d in self.cand[x]:
                        self._setze(x, d)
                        return True
        return False

    def _regel_45_kombi(self):
        """Multi-cell rule of 45: if a small group of edge cells with a known sum
        remains, apply combination elimination to it. Only where the cells are
        guaranteed to be DIFFERENT: innies of ONE house (all in the same house) or
        outie cells of ONE cage (all in the same cage)."""
        for haus in _EINHEITEN:
            cages = self._cages_in(haus)
            # Innie: edge cells (of partly protruding cages), all in the house ->
            # different
            bekannt = 0
            rand = []
            teil = []
            for cid, drin in cages.items():
                if len(drin) == len(self.kaefig_zellen[cid]):
                    bekannt += self.kaefig_ziel[cid]
                else:
                    rand.extend(drin)
                    teil.append(cid)
            offen = [c for c in rand if self.werte[c] == 0]
            if 2 <= len(offen) <= 4:
                belegt = [self.werte[c] for c in rand if self.werte[c]]
                rest = 45 - bekannt - sum(belegt)
                if self._kombi_streiche(offen, rest, set(belegt)):
                    return True
            # Outie: exactly ONE partial cage whose outside cells (in the same cage ->
            # different) have a known sum.
            if len(teil) == 1:
                cid = teil[0]
                innen_summe = 45 - bekannt
                aussen = [c for c in self.kaefig_zellen[cid] if c not in set(haus)]
                offen_a = [c for c in aussen if self.werte[c] == 0]
                if 2 <= len(offen_a) <= 4:
                    belegt_a = [self.werte[c] for c in aussen if self.werte[c]]
                    rest = self.kaefig_ziel[cid] - innen_summe - sum(belegt_a)
                    if self._kombi_streiche(offen_a, rest, set(belegt_a)):
                        return True
        return False

    def _locked_candidates(self):
        """Pointing/claiming (box<->row/column) on the candidates."""
        for box in _BOXEN:
            for d in range(1, 10):
                zellen = [i for i in box if self.werte[i] == 0 and d in self.cand[i]]
                if len(zellen) < 2:
                    continue
                if len({i // 9 for i in zellen}) == 1:
                    zeile = _ZEILEN[zellen[0] // 9]
                    if self._streiche(d, [i for i in zeile if i not in box]):
                        return True
                if len({i % 9 for i in zellen}) == 1:
                    spalte = _SPALTEN[zellen[0] % 9]
                    if self._streiche(d, [i for i in spalte if i not in box]):
                        return True
        for linie in _ZEILEN + _SPALTEN:
            for d in range(1, 10):
                zellen = [i for i in linie if self.werte[i] == 0 and d in self.cand[i]]
                if len(zellen) < 2:
                    continue
                if len({_BOX_VON[i] for i in zellen}) == 1:
                    box = _BOXEN[_BOX_VON[zellen[0]]]
                    if self._streiche(d, [i for i in box if i not in linie]):
                        return True
        return False

    def _streiche(self, d, zellen):
        getroffen = [i for i in zellen if self.werte[i] == 0 and d in self.cand[i]]
        for i in getroffen:
            self.cand[i].discard(d)
        return bool(getroffen)

    def _nacktes_subset(self):
        """Naked pair/triple in a row/column/box OR cage."""
        for groesse in (2, 3):
            for einheit in self.nr_einheiten:
                leere = [i for i in einheit if self.werte[i] == 0]
                if len(leere) <= groesse:
                    continue
                for gruppe in combinations(leere, groesse):
                    union = set()
                    for i in gruppe:
                        union |= self.cand[i]
                    if len(union) == groesse:
                        rest = [i for i in leere if i not in gruppe]
                        getroffen = False
                        for i in rest:
                            if self.cand[i] & union:
                                self.cand[i] -= union
                                getroffen = True
                        if getroffen:
                            return True
        return False

    def _verstecktes_subset(self):
        """Hidden pair/triple - only in full units (row/column/box)."""
        for groesse in (2, 3):
            for einheit in self.voll_einheiten:
                leere = [i for i in einheit if self.werte[i] == 0]
                if len(leere) <= groesse:
                    continue
                orte = {}
                for d in range(1, 10):
                    if any(self.werte[i] == d for i in einheit):
                        continue
                    stellen = [i for i in leere if d in self.cand[i]]
                    if 1 <= len(stellen) <= groesse:
                        orte[d] = set(stellen)
                for ziffern in combinations(sorted(orte), groesse):
                    zellen = set()
                    for d in ziffern:
                        zellen |= orte[d]
                    if len(zellen) == groesse:
                        zielziffern = set(ziffern)
                        getroffen = False
                        for i in zellen:
                            if self.cand[i] - zielziffern:
                                self.cand[i] &= zielziffern
                                getroffen = True
                        if getroffen:
                            return True
        return False

    def _x_wing(self):
        """X-Wing on one digit (rows/columns) - standard Sudoku, also valid in Killer
        (only uses the row/column structure)."""
        for d in range(1, 10):
            paare = {}
            for z in range(9):
                spalten = [s for s in range(9)
                           if self.werte[z * 9 + s] == 0 and d in self.cand[z * 9 + s]]
                if len(spalten) == 2:
                    paare[z] = tuple(spalten)
            for z1, z2 in combinations(paare, 2):
                if paare[z1] == paare[z2]:
                    s1, s2 = paare[z1]
                    ziele = [z * 9 + s for z in range(9) if z not in (z1, z2) for s in (s1, s2)]
                    if self._streiche(d, ziele):
                        return True
            paare = {}
            for s in range(9):
                zeilen = [z for z in range(9)
                          if self.werte[z * 9 + s] == 0 and d in self.cand[z * 9 + s]]
                if len(zeilen) == 2:
                    paare[s] = tuple(zeilen)
            for s1, s2 in combinations(paare, 2):
                if paare[s1] == paare[s2]:
                    z1, z2 = paare[s1]
                    ziele = [z * 9 + s for s in range(9) if s not in (s1, s2) for z in (z1, z2)]
                    if self._streiche(d, ziele):
                        return True
        return False

    def _xy_wing(self):
        """XY-Wing on bivalue cells; "seeing" includes cage peers."""
        zwei = [i for i in range(81) if self.werte[i] == 0 and len(self.cand[i]) == 2]
        zweiset = set(zwei)
        for pivot in zwei:
            x, y = sorted(self.cand[pivot])
            nachbarn = [j for j in self.peers[pivot] if j in zweiset]
            for a in nachbarn:
                ka = self.cand[a]
                if x in ka and y not in ka:
                    z = (ka - {x}).pop()
                    for b in nachbarn:
                        if b != a and self.cand[b] == {y, z}:
                            ziele = [i for i in (self.peers[a] & self.peers[b])
                                     if i != pivot and self.werte[i] == 0 and z in self.cand[i]]
                            if self._streiche(z, ziele):
                                return True
        return False

    def _xyz_wing(self):
        """XYZ-Wing: pivot with 3 candidates {x,y,z}, two bivalue pincers {x,z}/{y,z}
        that see the pivot -> z is eliminated in cells that see all three."""
        for pivot in range(81):
            if self.werte[pivot] != 0 or len(self.cand[pivot]) != 3:
                continue
            fuehler = [j for j in self.peers[pivot]
                       if self.werte[j] == 0 and len(self.cand[j]) == 2
                       and self.cand[j] <= self.cand[pivot]]
            for a, b in combinations(fuehler, 2):
                gem = self.cand[a] & self.cand[b]
                if len(gem) == 1 and self.cand[a] | self.cand[b] == self.cand[pivot]:
                    z = next(iter(gem))
                    ziele = [i for i in (self.peers[pivot] & self.peers[a] & self.peers[b])
                             if self.werte[i] == 0 and z in self.cand[i] and i not in (pivot, a, b)]
                    if self._streiche(z, ziele):
                        return True
        return False

    def _w_wing(self):
        """W-Wing: two bivalue cells with the same {x,y} that do NOT see each other,
        connected by a strong x link (full unit with exactly 2 places for x) -> y is
        eliminated in cells that see both."""
        paare = {}
        for i in range(81):
            if self.werte[i] == 0 and len(self.cand[i]) == 2:
                paare.setdefault(frozenset(self.cand[i]), []).append(i)
        for paar, zellen in paare.items():
            if len(zellen) < 2:
                continue
            x, y = sorted(paar)
            for p, q in combinations(zellen, 2):
                if q in self.peers[p]:
                    continue
                for stark, elim in ((x, y), (y, x)):
                    if self._w_wing_link(p, q, stark, elim):
                        return True
        return False

    def _w_wing_link(self, p, q, stark, elim):
        for einheit in self.voll_einheiten:
            orte = [i for i in einheit if self.werte[i] == 0 and stark in self.cand[i]]
            if len(orte) != 2:
                continue
            u, w = orte
            if u in (p, q) or w in (p, q):
                continue
            if ((u in self.peers[p] and w in self.peers[q])
                    or (w in self.peers[p] and u in self.peers[q])):
                ziele = [i for i in (self.peers[p] & self.peers[q])
                         if self.werte[i] == 0 and elim in self.cand[i] and i not in (p, q, u, w)]
                if self._streiche(elim, ziele):
                    return True
        return False

    def _faerbung(self):
        """Simple colouring per digit: two-colour conjugate pairs (full unit with exactly
        2 places) as a chain. If two cells of the same colour see each other
        (including cage peers) -> that colour is out; if an uncoloured cell sees both
        colours -> the digit is out there."""
        for d in range(1, 10):
            zellen = [i for i in range(81) if self.werte[i] == 0 and d in self.cand[i]]
            zset = set(zellen)
            nachbar = {i: set() for i in zellen}
            for einheit in self.voll_einheiten:
                paar = [i for i in einheit if i in zset]
                if len(paar) == 2:
                    a, b = paar
                    nachbar[a].add(b)
                    nachbar[b].add(a)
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
                for gleiche in (farb0, farb1):
                    if any(b in self.peers[a] for a, b in combinations(gleiche, 2)):
                        if self._streiche(d, gleiche):
                            return True
                ziele = [i for i in zellen if i not in farbe
                         and any(a in self.peers[i] for a in farb0)
                         and any(b in self.peers[i] for b in farb1)]
                if self._streiche(d, ziele):
                    return True
        return False

    # -- Loop -------------------------------------------------------------

    def _katalog(self):
        # Tier = difficulty class (-> level). IMPORTANT (measured): the rule of 45
        # (single innie/outie) is the BASELINE for Killer without givens and therefore
        # belongs to "Leicht" (tier 1), NOT to advanced. The multi-cell rule of 45 and
        # locked candidates are "Mittel" (2), subsets and wings "Schwer" (3), colouring
        # "Experte" (4); unsolved -> 5 (beyond).
        katalog = [
            (1, "Nacktes Single", self._nacktes_single),
            (1, "Verstecktes Single", self._verstecktes_single),
            (1, "Käfig-Kombi", self._kaefig_kombi),
            (1, "Regel 45", self._regel_45),
            (2, "Regel-45-Kombi", self._regel_45_kombi),
            (2, "Locked Candidates", self._locked_candidates),
            (3, "Nacktes Subset", self._nacktes_subset),
            (3, "Verstecktes Subset", self._verstecktes_subset),
            (3, "X-Wing", self._x_wing),
            (3, "XY-Wing", self._xy_wing),
            (3, "XYZ-Wing", self._xyz_wing),
            (3, "W-Wing", self._w_wing),
            (4, "Färbung", self._faerbung),
        ]
        if self.nur is not None:
            katalog = [eintrag for eintrag in katalog if eintrag[1] in self.nur]
        return katalog

    def loese(self):
        erg = Ergebnis()
        katalog = self._katalog()
        while not all(self.werte):
            fuer_einen = None
            for tier, name, funktion in katalog:
                if funktion():
                    fuer_einen = (tier, name)
                    break
            if fuer_einen is None:
                break   # stuck
            erg.schritte.append(fuer_einen)
            erg.hoechste = max(erg.hoechste, fuer_einen[0])
        erg.geloest = all(self.werte)
        if not erg.geloest:
            erg.hoechste = 5   # beyond our repertoire (tier 4 = colouring)
        return erg

    def erklaere(self):
        """Like loese(), but returns (name, cells, text) per step - what the technique
        ACHIEVES (from the difference in state) and which cells are affected. For the
        in-game Explain; starts from the current (possibly pre-filled) state."""
        schritte = []
        katalog = self._katalog()
        while not all(self.werte):
            vor_werte = self.werte[:]
            vor_cand = [set(c) for c in self.cand]
            name = None
            for _tier, tname, funktion in katalog:
                if funktion():
                    name = tname
                    break
            if name is None:
                break
            gesetzt = [(i, self.werte[i]) for i in range(81)
                       if vor_werte[i] == 0 and self.werte[i] != 0]
            if gesetzt:
                i, d = gesetzt[0]
                schritte.append((name, [i], f"{name}: {_koord(i)} = {d}"))
            else:
                teile = {}
                for i in range(81):
                    if self.werte[i] == 0:
                        for d in (vor_cand[i] - self.cand[i]):
                            teile.setdefault(d, []).append(i)
                zellen = sorted({i for liste in teile.values() for i in liste})
                segs = "; ".join(
                    f"{d} entfällt in " + ", ".join(_koord(i) for i in teile[d])
                    for d in sorted(teile))
                schritte.append((name, zellen, f"{name}: {segs}"))
        return schritte


def benote_killer(kaefige, vorgaben=None):
    """Solves purely logically and returns Ergebnis (geloest, schritte, highest tier).

    `vorgaben` are the revealed digits. **They are part of the GRADING** (see
    `mit_starthilfen`): a level has to describe what the player experiences, and a
    free digit can lower the technique needed. Measured: a Mittel puzzle is tier 2
    without its starting digit, but only tier 1 with it in three out of four cases -
    without this, "Mittel" would technically mean the same as "Leicht"."""
    return _KillerLoeser(kaefige, vorgaben).loese()


def benote_killer_schritte(kaefige, vorgaben=None):
    """Explanation steps (name, cells, text) from the current state (vorgaben = 81
    values, 0 = empty). For the in-game Explain."""
    return _KillerLoeser(kaefige, vorgaben).erklaere()


# Level -> target tier (hardest technique needed). "experte" = tier 4 (colouring) OR
# beyond our solver (tier 5, but provably unique by brute force).
# --- Einsteiger level: free digits instead of the rule of 45 ---------------
#
# Measured on 100 stock puzzles each: WITHOUT the rule of 45 only 2 of 60 "easy" puzzles
# can be solved, and the first number only falls after ~25 steps of pure elimination -
# the same on EVERY level. So the 45 is the real gatekeeper, not the technique in the
# late game. Also measured: the usual number of unique cages does NOT help with that
# (they reveal the set of digits, not the position). What helps is revealed digits - and
# surprisingly few: 1.6 on average (range 1-3) are enough for cage combinations and
# singles alone to suffice. That is exactly the Einsteiger (beginner) level.
BASIS_TECHNIKEN = ("Nacktes Single", "Verstecktes Single", "Käfig-Kombi")


def basis_loesbar(kaefige, vorgaben=None):
    """(geloest, filled cells) with cage combinations and singles alone - i.e. WITHOUT
    the rule of 45 and anything higher."""
    loeser = _KillerLoeser(kaefige, vorgaben, nur=BASIS_TECHNIKEN)
    loeser.loese()
    return all(loeser.werte), sum(1 for w in loeser.werte if w)


def starthilfen(kaefige, loesung, max_hilfen=3, kandidaten=14, zufall=random,
                mindestens=1):
    """
    Looks for as FEW cells as possible whose reveal makes the puzzle solvable without
    the rule of 45. Greedy: try a few candidates per round and take the cell that
    leads furthest.

    `mindestens` (at least) gives away digits beyond what is necessary: very rarely a
    puzzle gets by without any - but the Einsteiger level promises fixed digits, so it
    gets them anyway.

    Returns: list of cell indices, or None if `max_hilfen` are not enough.
    """
    vorgaben = [0] * 81
    gewaehlt = []
    for _runde in range(max_hilfen + 1):
        if basis_loesbar(kaefige, vorgaben)[0] and len(gewaehlt) >= mindestens:
            return gewaehlt
        if len(gewaehlt) == max_hilfen:
            return None
        offen = [i for i in range(81) if not vorgaben[i]]
        beste, bester_stand = None, -1
        for i in zufall.sample(offen, min(kandidaten, len(offen))):
            probe = list(vorgaben)
            probe[i] = loesung[i]
            stand = basis_loesbar(kaefige, probe)[1]
            if stand > bester_stand:
                beste, bester_stand = i, stand
        vorgaben[beste] = loesung[beste]
        gewaehlt.append(beste)
    return None


def eindeutige_kaefige(kaefige):
    """Number of cages whose (sum, size) allows only ONE digit combination (e.g. 3 on 2
    cells = 1+2). They solve nothing, but there is something certain to note down
    right away - hence a feel-good criterion for the Einsteiger level. Lives in
    killer_logic, so that the generator (Erzeugungsbericht) and the level
    classification use the same count."""
    return _eindeutige_kaefige(kaefige)


EINSTEIGER_HILFEN = 3      # at most this many starting digits are allowed
EINSTEIGER_GABEN = 3       # ... and at least this many unique cages
# ... and AT LEAST this many. Without this lower limit the greedy search takes as few as
# necessary (measured 1.1) - and then the Einsteiger level is LESS mixed than Leicht
# with its fixed 2 (measured 5.9 versus 8.0 digits within the first 20 steps). With 3
# the ladder descends cleanly: 3 / 2 / 1 / 0 / 0. It costs no yield, because more
# revealed digits can only make a puzzle easier.
EINSTEIGER_MINDESTENS = 3


def als_einsteiger(raetsel, max_hilfen=EINSTEIGER_HILFEN,
                   min_gaben=EINSTEIGER_GABEN,
                   mindestens=EINSTEIGER_MINDESTENS):
    """
    Sets the starting digits and returns the puzzle - or None if it is not suitable
    for beginners. The ONE source for this: baking the stock, live generation and "+
    mehr" all go through here.
    """
    if eindeutige_kaefige(raetsel.kaefige) < min_gaben:
        return None
    hilfen = starthilfen(raetsel.kaefige, raetsel.loesung, max_hilfen,
                         mindestens=mindestens)
    if hilfen is None:
        return None
    for i in hilfen:
        raetsel.vorgaben[i] = raetsel.loesung[i]
    return raetsel


def erzeuge_einsteiger(gewichte=None, zeit_budget=12.0, max_hilfen=EINSTEIGER_HILFEN,
                       min_gaben=EINSTEIGER_GABEN):
    """An Einsteiger puzzle: solvable without the rule of 45 thanks to its starting
    digits, plus at least `min_gaben` unique cages."""
    standard, eindeutig_ziel, lage = ERZEUGUNG["einsteiger"]
    gewichte = gewichte or standard
    frist = time.perf_counter() + zeit_budget
    letztes = None
    while True:
        r = erzeuge_killer(gewichte, eindeutig_ziel=eindeutig_ziel, lage=lage)
        letztes = r
        fertig = als_einsteiger(r, max_hilfen, min_gaben)
        if fertig is not None:
            return fertig
        if time.perf_counter() > frist:
            # Last resort: at least offer starting digits, even without the gift cages
            hilfen = starthilfen(letztes.kaefige, letztes.loesung, max_hilfen + 2)
            for i in (hilfen or []):
                letztes.vorgaben[i] = letztes.loesung[i]
            return letztes


STUFEN = {"leicht": 1, "mittel": 2, "schwer": 3, "experte": 4}

# How often "Leicht" may require the rule of 45 at most. Measured, this number is
# INDEPENDENT of the technique tier (Leicht and Mittel have almost the same
# distribution, average 3.2, range 0-7) - so it works as a second dimension of its own.
# Without the cap the jump from the Einsteiger level (45 never needed) to Leicht (3.2
# times on average) would be too big. At 2, ~30 % of the tier 1 puzzles survive, and
# Leicht is easier than Mittel in BOTH dimensions.
LEICHT_MAX_45 = 2


# Generation parameters per level: (cage size weights, target for deliberately cut cages
# with a UNIQUE combination, spatial layout).
#
# Measured (12-20 puzzles each), and these findings are behind the numbers:
# 1. Deliberately cut unique cages work: they raise the number of "gift" cages from 2.6
#    to ~7 and let you into the puzzle WITHOUT the rule of 45 (12 instead of 0 cells
#    that can be filled), so they halve the cold start. Getting by entirely without the
#    45 only works in ~15 %, though - that still takes the starting digits of the
#    Einsteiger level.
# 2. Cage SIZE can NOT be steered upwards (although experts name it as a difficulty
#    axis): with weights in favour of size 4/5 almost the same distribution comes out as
#    with {2:6,3:3}, because large cages are rarely unique, the time budget runs out and
#    the fallback to small cages kicks in. It only costs time (11-21 s instead of 1.1 s
#    per puzzle) and does not make the puzzles harder. So small cages it is.
# 3. The SPATIAL layout of the cages, on the other hand, is the strongest lever
#    (2026-09-05, 40 puzzles each): cages across box borders raise the share of puzzles
#    that need tier 3 from 10 % to 48 %; compact ones lower it to 5 %. That is why
#    Schwer and Experte say "gespreizt" (spread) - it also improves the yield there
#    (Experte 8 % -> 21 %). "kompakt" is NOT used: it costs 8.80 s per puzzle with 38 %
#    fallback, while spread costs 0.60 s with 2 %.
#
# The values are (cage size weights, target for unique cages, layout).
ERZEUGUNG = {
    "einsteiger": ({2: 8, 3: 2}, 14, None),
    "leicht": ({2: 8, 3: 2}, 10, None),
    "mittel": ({2: 6, 3: 3}, 6, None),
    "schwer": ({2: 6, 3: 3}, 3, "gespreizt"),
    "experte": ({2: 6, 3: 3}, 0, "gespreizt"),
}

# How many digits a level gives away (green, read-only). Together with the unique cages
# this forms the ladder - both controls fall in the same direction, so each level feels
# harder than the one before. "einsteiger" is deliberately missing here: there
# `als_einsteiger` decides by NEED (enough that the rule of 45 is not necessary at all).
#
# Measured (25 puzzles each), digits within the first 20 explanation steps - the
# yardstick for the goal "mixed instead of split in two halves":
#   Einsteiger 8.2 | Leicht 7.7 | Mittel 4.8 | Schwer 0.0 | Experte 0.2
#   first digit at step 2 / 2 / 2 / 26 / 24
# So Schwer and Experte deliberately stay classic Killer without given digits - the jump
# to them is intended. For Mittel a rule "only if necessary" was examined and rejected:
# it would apply to 100 % of the puzzles, because NO Mittel puzzle gets going by itself
# within the first ten steps.
STARTHILFEN = {
    "leicht": 2,
    "mittel": 1,
    "schwer": 0,
    "experte": 0,
}


def verschenke_ziffern(raetsel, anzahl, kandidaten=14, zufall=random):
    """Reveals `anzahl` digits and enters them as givens - greedily the ones that carry
    furthest (try a few cells per round and take the one after which the basic
    techniques get furthest).

    Difference to `starthilfen`: THERE the number is the result of a condition
    ("enough to solve it without the rule of 45") and the function returns None if it
    cannot be met. HERE the number is given, with no claim about the result - on hard
    levels that condition could never be met.
    """
    for _runde in range(anzahl):
        offen = [i for i in range(81) if not raetsel.vorgaben[i]]
        if not offen:
            return raetsel
        beste, bester_stand = None, -1
        for i in zufall.sample(offen, min(kandidaten, len(offen))):
            probe = list(raetsel.vorgaben)
            probe[i] = raetsel.loesung[i]
            stand = basis_loesbar(raetsel.kaefige, probe)[1]
            if stand > bester_stand:
                beste, bester_stand = i, stand
        raetsel.vorgaben[beste] = raetsel.loesung[beste]
    return raetsel


def mit_starthilfen(raetsel, stufe):
    """Gives away the digits intended for `stufe` (level). The ONE source for this, so
    that stock, live generation and "+ mehr" never drift apart."""
    anzahl = STARTHILFEN.get(stufe, 0)
    if anzahl:
        verschenke_ziffern(raetsel, anzahl)
    return raetsel


def anzahl_45(ergebnis):
    """How often the grading needed the rule of 45."""
    return sum(1 for _tier, name in ergebnis.schritte if name == "Regel 45")


def stufe_von(ergebnis):
    """
    Level from a grading - the ONE source for stock (baue_killer_vorrat) and live
    generation, so that the two never drift apart.

    None means "fits no level": a tier 1 puzzle that needs the rule of 45 too often.
    There are plenty of those, they are simply discarded. (The Einsteiger level does
    not depend on the technique but on starting digits - see erzeuge_einsteiger.)
    """
    if ergebnis.hoechste == 1:
        return "leicht" if anzahl_45(ergebnis) <= LEICHT_MAX_45 else None
    return {2: "mittel", 3: "schwer"}.get(ergebnis.hoechste, "experte")


def erzeuge_killer_stufe(stufe, gewichte=None, zeit_budget=12.0):
    """Generates a Killer puzzle of the requested level by generate-and-filter: generate
    + grade until the classification matches the level (as in Into the Pit). When the
    budget is used up, the last one generated is returned (last resort - may then
    differ from the target level)."""
    if stufe not in STUFEN:
        raise KeyError(stufe)
    standard, eindeutig_ziel, lage = ERZEUGUNG[stufe]
    gewichte = gewichte or standard
    frist = time.perf_counter() + zeit_budget
    letztes = None
    while True:
        r = erzeuge_killer(gewichte, eindeutig_ziel=eindeutig_ziel, lage=lage)
        # FIRST set the starting digits, THEN grade - the level should say what the
        # player experiences (see benote_killer).
        mit_starthilfen(r, stufe)
        if stufe_von(benote_killer(r.kaefige, r.vorgaben)) == stufe:
            return r
        letztes = r
        if time.perf_counter() > frist:
            return letztes


# --- Measurement ----------------------------------------------------------

if __name__ == "__main__":
    import collections
    import killer_logic as K

    def messe(name, gewichte, anzahl):
        print(f"=== {name} ===", flush=True)
        geloest = 0
        tiers = collections.Counter()
        techniken = collections.Counter()
        for _ in range(anzahl):
            r = K.erzeuge_killer(gewichte)
            erg = benote_killer(r.kaefige)
            if erg.geloest:
                geloest += 1
                tiers[erg.hoechste] += 1
            else:
                tiers[4] += 1
            for _, tname in erg.schritte:
                techniken[tname] += 1
        print(f"  rein logisch gelöst: {geloest}/{anzahl}", flush=True)
        print(f"  härtester Tier (1-3 gelöst, 4=festgefahren): {dict(sorted(tiers.items()))}",
              flush=True)
        print(f"  Techniken benutzt: {dict(techniken.most_common())}", flush=True)

    messe("klein 2-3", {2: 6, 3: 3}, 25)
    messe("mittel 2-4", {2: 4, 3: 4, 4: 2}, 15)
