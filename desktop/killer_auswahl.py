"""
Selection screen for the Killer mode: the five levels as cards, each with "X of Y
still new" and a "+ mehr" (more) button that produces new puzzles of that level live.
Deliberately built like pit_widget.py - the same Qt pattern, just with Killer puzzles.

Three safety nets against endless runs, on top of each other:
  1. per puzzle: erzeuge_killer has its own time budget (5 s), so there is no inner
     endless loop in the first place;
  2. a cap on attempts (MAX_VERSUCHE_FAKTOR) - after that many failed attempts it
     stops;
  3. a total time budget (ZEIT_BUDGET) - after that it returns what it has.
Plus the cancel button, which takes effect between two puzzles.
"""
import time

from PySide6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QMessageBox,
)
from PySide6.QtCore import Qt, Signal, QThread

from hintergrund_widget import HintergrundWidget
from styles import lade_schriften, karten_faktor
from killer_logic import erzeuge_killer
from killer_pool import STUFEN
from killer_solver import (
    benote_killer, stufe_von, als_einsteiger, mit_starthilfen, ERZEUGUNG,
)

# The generation parameters come from killer_solver.ERZEUGUNG - ONE source for the
# stock, new puzzles on the PC and new puzzles on the phone. There used to be a fixed
# {2: 6, 3: 3} for all levels here; the puzzles generated with it lacked the
# deliberately cut cages and the spatial layout, so they were different material from
# the baked stock.


class _NachschubWorker(QThread):
    """
    Generates new puzzles of ONE level in the background: generate + classify until
    `anzahl` hits are reached (or cancel/cap/time). Every hit is reported
    individually; APPENDING to the stock + saving happens in the main thread (treffer
    slot), so that the stock is never changed from two threads at once (clean Qt
    pattern).
    """

    treffer = Signal(str, dict)         # (level, puzzle dict)
    fortschritt = Signal(int, int)      # (found, count)
    fertig = Signal(int, bool, bool)    # (found, cancelled, given up)

    MAX_VERSUCHE_FAKTOR = 60            # this many attempts per requested puzzle
    # Seconds for the whole run. The slowest case (Experte) takes a measured ~2.5
    # minutes for 10 puzzles - so 8 minutes leave plenty of room. The net is meant for
    # real outliers, not for everyday use.
    ZEIT_BUDGET = 480.0

    def __init__(self, stufe, anzahl, vorhandene, parent=None):
        super().__init__(parent)
        self.stufe = stufe
        self.anzahl = anzahl
        self.vorhandene = vorhandene    # Set of known signatures (duplicates)
        self._abbrechen = False

    def abbrechen(self):
        self._abbrechen = True

    def _passendes(self):
        """One puzzle of this level - or None if the attempt missed."""
        gewichte, eindeutig_ziel, lage = ERZEUGUNG[self.stufe]
        raetsel = erzeuge_killer(gewichte, eindeutig_ziel=eindeutig_ziel,
                                 lage=lage)
        if self.stufe == "einsteiger":
            return als_einsteiger(raetsel)      # sets the free starting digits
        # FIRST the starting digits, THEN the grading (see benote_killer).
        mit_starthilfen(raetsel, self.stufe)
        if stufe_von(benote_killer(raetsel.kaefige,
                                   raetsel.vorgaben)) != self.stufe:
            return None
        return raetsel

    def run(self):
        from killer_pool import _signatur

        gefunden = 0
        versuche = 0
        max_versuche = max(200, self.anzahl * self.MAX_VERSUCHE_FAKTOR)
        frist = time.perf_counter() + self.ZEIT_BUDGET
        aufgegeben = False
        while gefunden < self.anzahl and not self._abbrechen:
            if versuche >= max_versuche or time.perf_counter() > frist:
                aufgegeben = True
                break
            versuche += 1
            raetsel = self._passendes()
            if raetsel is None:
                continue
            eintrag = raetsel.as_dict()
            sig = _signatur(eintrag)
            if sig in self.vorhandene:
                continue                        # duplicate
            self.vorhandene.add(sig)
            self.treffer.emit(self.stufe, eintrag)
            gefunden += 1
            self.fortschritt.emit(gefunden, self.anzahl)
        self.fertig.emit(gefunden, self._abbrechen, aufgegeben)


class KillerAuswahl(HintergrundWidget):
    """The five Killer levels as cards, with stock count and new puzzles."""

    stufe_gewaehlt = Signal(str)
    zurueck_geklickt = Signal()

    # New puzzles per "+ mehr" click. Deliberately 10 instead of 20 as in the Pit: a
    # Killer attempt costs ~1.2 s (generate + grade) instead of a fraction, and for
    # Leicht/Schwer/Experte only one in ten fits. With 10 a click stays at ~0.5 to 2.5
    # minutes; anyone who wants more clicks again.
    ANZAHL_NACHSCHUB = 10

    STUFEN_TITEL = {
        "einsteiger": "Einsteiger", "leicht": "Leicht", "mittel": "Mittel",
        "schwer": "Schwer", "experte": "Experte",
    }
    # The subtitles name BOTH axes: the hardest technique needed and the free starting
    # digits (killer_solver.STARTHILFEN). Without the second one, a player on "Leicht"
    # would face green digits the screen never mentions.
    STUFEN_UNTERTITEL = {
        "einsteiger": "3 Starthilfen · Regel der 45 nicht nötig",
        "leicht": "2 Starthilfen · Käfig-Kombis · die 45 höchstens zweimal",
        "mittel": "1 Starthilfe · mehrzellige 45 · Locked Candidates",
        # No "&" in button texts: Qt reads it as a mnemonic marker and swallows it
        # ("Subsets & Wings" became "Subsets Wings").
        "schwer": "ohne Starthilfe · Subsets und Wings",
        "experte": "ohne Starthilfe · Färbung und darüber hinaus",
    }
    # Expected duration for ANZAHL_NACHSCHUB puzzles. Measured again on 2026-09-05,
    # AFTER switching to "grade as played": this turned Mittel from the cheapest into
    # the most expensive level (yield 45 % -> 11 %, 2.9 s -> 10.9 s per hit), because a
    # puzzle there must still require tier 2 WITH its starting digit. Seconds per hit:
    # Einsteiger 2.5 · Leicht 1.7 · Mittel 10.9 · Schwer 3.8 · Experte 2.8. Better a
    # generous estimate than a flattering one - an overly optimistic figure has already
    # been noticed unpleasantly on the phone.
    DAUER_HINWEIS = {
        "einsteiger": "etwa eine halbe Minute",
        "leicht": "etwa eine halbe Minute",
        "mittel": "etwa zwei Minuten",
        "schwer": "etwa eine Minute",
        "experte": "etwa eine Minute",
    }

    def __init__(self, vorrat, bild_pfad="assets/images/Metal2.jpg"):
        super().__init__(bild_pfad)
        self.vorrat = vorrat
        self.karten = {}
        self.mehr_knoepfe = {}
        self._worker = None
        self._laeuft = False
        self._laufende_stufe = None
        self._baue_oberflaeche()

    def _baue_oberflaeche(self):
        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(8)
        layout.setContentsMargins(120, 16, 120, 16)

        self.schrift_titel = lade_schriften()["titel"]
        self.titel = QLabel("Killer-MiZoku")
        self.titel.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.titel)

        self.unter = QLabel("Die Käfig-Summen führen zur Lösung - auf den leichteren "
                            "Stufen helfen ein paar Startziffern.")
        self.unter.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.unter)

        for stufe in STUFEN:
            zeile = QHBoxLayout()
            zeile.setSpacing(8)
            zeile.addStretch()

            karte = QPushButton(self._karten_text(stufe))
            karte.setStyleSheet(self._karten_stil(stufe))
            karte.clicked.connect(
                lambda checked=False, s=stufe: self._on_karte_clicked(s))
            zeile.addWidget(karte)
            self.karten[stufe] = karte

            mehr = QPushButton("+ mehr")
            mehr.setToolTip(f"{self.ANZAHL_NACHSCHUB} neue Rätsel für "
                            f"{self.STUFEN_TITEL[stufe]} erzeugen")
            mehr.clicked.connect(
                lambda checked=False, s=stufe: self._on_mehr_clicked(s))
            zeile.addWidget(mehr)
            self.mehr_knoepfe[stufe] = mehr

            zeile.addStretch()
            layout.addLayout(zeile)

        self.zurueck_button = QPushButton("Zurück zum Menü")
        self.zurueck_button.clicked.connect(self.zurueck_geklickt.emit)
        layout.addWidget(self.zurueck_button, alignment=Qt.AlignCenter)

        self.setLayout(layout)
        self._skaliere()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._skaliere()

    def _skaliere(self):
        """As in PitWidget - same factor from styles.karten_faktor, so that the two
        selection screens do not drift apart."""
        if not hasattr(self, "zurueck_button"):
            return
        f = karten_faktor(self.width(), self.height())
        self._faktor = f
        self.titel.setStyleSheet(
            f'background: transparent; color: #4CAF50; '
            f'font-family: "{self.schrift_titel}"; font-size: {int(52 * f)}px;')
        self.unter.setStyleSheet(
            f"font-size: {int(16 * f)}px; background: transparent; color: #999999;")
        for stufe, karte in self.karten.items():
            karte.setFixedSize(int(600 * f), int(58 * f))
            karte.setStyleSheet(self._karten_stil(stufe))
        for knopf in self.mehr_knoepfe.values():
            knopf.setFixedSize(int(110 * f), int(58 * f))
            knopf.setStyleSheet(f"font-size: {int(16 * f)}px; padding: 4px;")
        self.zurueck_button.setFixedSize(int(286 * f), int(46 * f))
        self.zurueck_button.setStyleSheet(f"font-size: {int(19 * f)}px; padding: 4px;")

    # -- Card texts ---------------------------------------------------------

    def _karten_text(self, stufe):
        offen = self.vorrat.anzahl_offen(stufe)
        gesamt = self.vorrat.anzahl_gesamt(stufe)
        if gesamt == 0:
            stand = "kein Vorrat · wird live erzeugt"
        elif offen == 0:
            stand = f"alle {gesamt} gespielt · ab jetzt Wiederholung"
        else:
            stand = f"noch {offen} von {gesamt} neu"
        return (f"{self.STUFEN_TITEL[stufe]}\n"
                f"{self.STUFEN_UNTERTITEL[stufe]}  ·  {stand}")

    def _karten_stil(self, stufe):
        gedaempft = " color: #777777;" if self.vorrat.anzahl_offen(stufe) == 0 else ""
        groesse = int(17 * getattr(self, "_faktor", 1.0))
        return f"font-size: {groesse}px; padding: 8px;{gedaempft}"

    def _aktualisiere_karte(self, stufe):
        self.karten[stufe].setText(self._karten_text(stufe))
        self.karten[stufe].setStyleSheet(self._karten_stil(stufe))

    # -- Choosing a level -------------------------------------------------

    def _on_karte_clicked(self, stufe):
        # No level choice while new puzzles are being generated: the screen would change
        # although the worker still points to it.
        if self._laeuft:
            return
        self.stufe_gewaehlt.emit(stufe)

    # -- New puzzles ------------------------------------------------------

    def _on_mehr_clicked(self, stufe):
        if self._laeuft:
            if self._worker is not None:       # the active button is "Abbrechen" (cancel)
                self._worker.abbrechen()
            return
        box = QMessageBox(self)
        box.setWindowTitle("Nachschub erzeugen")
        box.setText(
            f"{self.ANZAHL_NACHSCHUB} neue Rätsel für "
            f"{self.STUFEN_TITEL[stufe]} erzeugen?\n\n"
            f"Das dauert {self.DAUER_HINWEIS[stufe]}. Du kannst jederzeit "
            "abbrechen - schon gefundene Rätsel bleiben erhalten.")
        erzeugen = box.addButton("Erzeugen", QMessageBox.AcceptRole)
        box.addButton("Abbrechen", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is erzeugen:
            self._starte_nachschub(stufe)

    def _starte_nachschub(self, stufe):
        self._laeuft = True
        self._laufende_stufe = stufe
        self._worker = _NachschubWorker(
            stufe, self.ANZAHL_NACHSCHUB, self.vorrat.signaturen(stufe), self)
        self._worker.treffer.connect(self._on_treffer)
        self._worker.fortschritt.connect(self._on_fortschritt)
        self._worker.fertig.connect(self._on_fertig)
        for s, knopf in self.mehr_knoepfe.items():
            knopf.setEnabled(s == stufe)
        self.mehr_knoepfe[stufe].setText("Abbrechen")
        # Lock "Zurück" (back): it would remove this screen (and with it the running
        # worker QThread, its child) -> "QThread destroyed while running". Let it finish
        # or be cancelled first.
        self.zurueck_button.setEnabled(False)
        self._worker.start()

    def _on_treffer(self, stufe, eintrag):
        # Main thread: append to the stock + save permanently right away
        self.vorrat.ergaenze(stufe, eintrag)

    def _on_fortschritt(self, gefunden, anzahl):
        stufe = self._laufende_stufe
        self.karten[stufe].setText(
            f"{self.STUFEN_TITEL[stufe]}\nerzeuge {gefunden} von {anzahl} …")

    def _on_fertig(self, gefunden, abgebrochen, aufgegeben):
        stufe = self._laufende_stufe
        self._laeuft = False
        self._worker = None
        for knopf in self.mehr_knoepfe.values():
            knopf.setEnabled(True)
        self.mehr_knoepfe[stufe].setText("+ mehr")
        self.zurueck_button.setEnabled(True)
        self._aktualisiere_karte(stufe)

        if abgebrochen:
            kopf = "Abgebrochen."
        elif aufgegeben:
            kopf = ("Abbruch nach dem Sicherheits-Limit - diese Stufe ist "
                    "gerade schwer zu treffen.")
        else:
            kopf = "Fertig!"
        box = QMessageBox(self)
        box.setWindowTitle("Nachschub")
        box.setText(f"{kopf} {gefunden} neue Rätsel für "
                    f"{self.STUFEN_TITEL[stufe]} hinzugefügt.")
        box.addButton("Alles klar", QMessageBox.AcceptRole)
        box.exec()
