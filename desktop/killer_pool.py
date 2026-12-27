"""
Puzzle stock for the Killer mode.

Loads the pre-baked puzzles from the bundled data/killer_vorrat.json (created by
tools/baue_killer_vorrat.py) and draws from it - preferably puzzles NOT played yet.
Deliberately built like raetsel_pool.Vorrat in the "Into the Pit" mode, only with
Killer puzzles (cages + solution + starting digits) instead of 81-digit strings:

- killer_gespielt.json (next to the exe, in .gitignore) permanently remembers which
  puzzles have been played -> "X of Y still new".
- killer_eigen.json (also next to the exe) collects the puzzles generated on the
  device ("+ mehr" in the selection screen). They are appended to the end of the level
  on loading; the bundled stock stays untouched.

Unlike in the Pit, a Killer puzzle is not a single string but a dictionary. The
"played" ID is therefore a short SIGNATURE of solution and cage layout (see _signatur)
- the solution alone is not enough, the same grid of numbers can be cut into cages in
different ways.
"""
import hashlib
import json
import random

from pfade import ressourcen_pfad, speicher_pfad
from killer_logic import KillerRaetsel
from killer_solver import erzeuge_killer_stufe, erzeuge_einsteiger

# Display order = ascending difficulty. "einsteiger" does not depend on a technique but
# on free starting digits (see killer_solver).
STUFEN = ("einsteiger", "leicht", "mittel", "schwer", "experte")

_LIVE_GEWICHTE = {2: 6, 3: 3}
_vorrat = None


def _signatur(eintrag):
    """Short unique ID of a Killer puzzle: solution + cage layout. For every cell the
    smallest cell number of its cage is noted - that defines the partition
    unambiguously (the sums follow from solution + partition)."""
    kopf_von = [0] * 81
    for _summe, zellen in eintrag["kaefige"]:
        kopf = min(zellen)
        for z in zellen:
            kopf_von[z] = kopf
    roh = eintrag["loesung"] + "|" + ",".join(str(k) for k in kopf_von)
    return hashlib.sha1(roh.encode("ascii")).hexdigest()[:16]


class KillerVorrat:
    def __init__(self):
        self.stufen = self._lade_vorrat()
        self.gespielt = self._lade_gespielt()
        self.eigene = self._lade_eigene()
        self._mische_eigene_ein()

    # -- Loading / saving -------------------------------------------------

    def _lade_vorrat(self):
        try:
            with open(ressourcen_pfad("data/killer_vorrat.json"), encoding="utf-8") as datei:
                daten = json.load(datei)
        except (OSError, ValueError):
            daten = {}
        return {stufe: list(daten.get(stufe, [])) for stufe in STUFEN}

    def _lade_gespielt(self):
        try:
            with open(speicher_pfad("killer_gespielt.json"), encoding="utf-8") as datei:
                return set(json.load(datei))
        except (OSError, ValueError):
            return set()   # missing/broken -> as if nothing had been played yet

    def _speichere_gespielt(self):
        try:
            with open(speicher_pfad("killer_gespielt.json"), "w", encoding="utf-8") as datei:
                json.dump(sorted(self.gespielt), datei)
        except OSError:
            pass           # e.g. a write-protected folder - then without remembering

    def _lade_eigene(self):
        try:
            with open(speicher_pfad("killer_eigen.json"), encoding="utf-8") as datei:
                daten = json.load(datei)
            if isinstance(daten, dict):
                return {stufe: list(daten.get(stufe, [])) for stufe in STUFEN}
        except (OSError, ValueError):
            pass
        return {stufe: [] for stufe in STUFEN}

    def _speichere_eigene(self):
        try:
            with open(speicher_pfad("killer_eigen.json"), "w", encoding="utf-8") as datei:
                json.dump(self.eigene, datei)
        except OSError:
            pass

    def _mische_eigene_ein(self):
        for stufe in STUFEN:
            vorhanden = {_signatur(e) for e in self.stufen[stufe]}
            for eintrag in self.eigene.get(stufe, []):
                sig = _signatur(eintrag)
                if sig not in vorhanden:
                    self.stufen[stufe].append(eintrag)
                    vorhanden.add(sig)

    # -- Queries ----------------------------------------------------------

    def anzahl_gesamt(self, stufe):
        return len(self.stufen.get(stufe, []))

    def anzahl_offen(self, stufe):
        """How many puzzles of this level have NOT been played yet."""
        return sum(1 for e in self.stufen.get(stufe, [])
                   if _signatur(e) not in self.gespielt)

    def signaturen(self, stufe):
        """All known signatures of a level (duplicate check when generating)."""
        return {_signatur(e) for e in self.stufen.get(stufe, [])}

    # -- Drawing / adding -------------------------------------------------

    def ziehe(self, stufe):
        """
        One puzzle of this level - preferably one that has not been played. It is
        marked as played and saved IMMEDIATELY (robust against cancelling). If the
        bucket is empty, a puzzle is generated live.
        """
        liste = self.stufen.get(stufe, [])
        if not liste:
            return _erzeuge_live(stufe)
        offen = [e for e in liste if _signatur(e) not in self.gespielt]
        eintrag = random.choice(offen or liste)   # all played -> repeat
        self.gespielt.add(_signatur(eintrag))
        self._speichere_gespielt()
        return KillerRaetsel.from_dict(eintrag)

    def ergaenze(self, stufe, eintrag):
        """
        Appends a self-generated puzzle to the level (in memory) and saves it
        permanently right away (killer_eigen.json) - robust against cancelling. Runs
        in the MAIN thread (from the worker's treffer slot).
        """
        self.stufen.setdefault(stufe, []).append(eintrag)
        self.eigene.setdefault(stufe, []).append(eintrag)
        self._speichere_eigene()


def _erzeuge_live(stufe):
    """Last resort without a stock: takes several seconds depending on the level."""
    if stufe == "einsteiger":
        return erzeuge_einsteiger(_LIVE_GEWICHTE)
    return erzeuge_killer_stufe(stufe, _LIVE_GEWICHTE)


def vorrat():
    """The one stock of the session (selection screen and game share it - otherwise the
    screen would not know about puzzles just played)."""
    global _vorrat
    if _vorrat is None:
        _vorrat = KillerVorrat()
    return _vorrat


def hole_raetsel(stufe):
    """A Killer puzzle of the level (KillerRaetsel). Without a stock it may generate
    live, which can take several seconds -> the caller should run it in a thread (see
    main._KillerWorker)."""
    return vorrat().ziehe(stufe)
