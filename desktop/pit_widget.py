import time

from PySide6.QtWidgets import (
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QMessageBox,
)
from PySide6.QtCore import Qt, Signal, QThread

from hintergrund_widget import HintergrundWidget
from styles import lade_schriften, karten_faktor
from raetsel_pool import klassifiziere, board_zu_kette, PIT_ERZEUGE_SCHWIERIGKEIT, BAENDER
from sudoku_logic import erzeuge_raetsel


class _NachschubWorker(QThread):
    """
    Generates new puzzles of ONE band in the background: generate + grade + classify
    until `anzahl` hits are reached (or cancel). Every hit is reported individually;
    APPENDING to the stock + saving happens in the main thread (treffer slot), so that
    vorrat.baender is never changed from two threads at once (clean Qt pattern). The
    heavy work (generate + grade) runs here in the thread, the UI stays responsive.
    """
    treffer = Signal(str, str)        # (band, puzzle string)
    fortschritt = Signal(int, int)    # (found, count)
    fertig = Signal(int, bool, bool)  # (found, cancelled, out of time)

    def __init__(self, band, anzahl, vorhandene, zeit_budget, parent=None):
        super().__init__(parent)
        self.band = band
        self.anzahl = anzahl
        self.vorhandene = vorhandene   # Set of known puzzle strings (duplicate check)
        self.zeit_budget = zeit_budget
        self._abbrechen = False

    def abbrechen(self):
        self._abbrechen = True

    def run(self):
        """
        Searches until the batch is full OR the time is up - whichever comes first.
        The deadline is checked BETWEEN two attempts, a running one is finished: the
        run can therefore exceed the budget by the length of one attempt (measured up
        to ~4 s, when classifying a hard puzzle still has to go through AIC/ALS). That
        is why the dialog says "around" and not "at most".

        There used to be a cap on attempts here, `max(300, anzahl*60)`, which silently
        assumed a yield of 1/60; for the hard bands (Experte measured at 1.6 %) this
        was right on the edge and the run regularly ended too early - without saying
        so. Time is the more honest measure: the player waits seconds, not attempts.
        """
        schwierigkeit = PIT_ERZEUGE_SCHWIERIGKEIT[self.band]
        gefunden = 0
        frist = time.monotonic() + self.zeit_budget
        while (gefunden < self.anzahl and not self._abbrechen
               and time.monotonic() < frist):
            board = erzeuge_raetsel(schwierigkeit)
            kette = board_zu_kette(board)
            if kette in self.vorhandene:
                continue                              # duplicate
            if klassifiziere(board)[0] != self.band:
                continue                              # wrong band
            self.vorhandene.add(kette)
            self.treffer.emit(self.band, kette)
            gefunden += 1
            self.fortschritt.emit(gefunden, self.anzahl)
        zeit_aus = gefunden < self.anzahl and not self._abbrechen
        self.fertig.emit(gefunden, self._abbrechen, zeit_aus)


class PitWidget(HintergrundWidget):
    """
    Selection screen for the "Into the Pit" mode: seven difficulty bands (Into the Pit
    I-VI + Expert) as cards which - unlike the normal menu - are based on the solving
    technique needed (from the pre-graded stock). Shows for each band how many puzzles
    have not been played yet, plus a "+ mehr" button that produces new puzzles of the
    band live (like "+ more" on the phone; here in a background thread).
    """

    band_gewaehlt = Signal(str)
    zurueck_geklickt = Signal()

    ANZAHL_NACHSCHUB = 20  # new puzzles per "+ mehr" click, in EVERY band

    # There used to be a NACHSCHUB_BAENDER set here that excluded VI (meister) and
    # Experte - "grading them needs AIC/ALS and would be too expensive live". That was
    # outdated: since the AIC/ALS port the phone handles all seven bands, and
    # measurements show VI with a 7.4 % yield to be as cheap as III. Only Experte is
    # really rare at 1.6 % - there the batch often does not fill up, which the final
    # message says honestly. One rule for all, no special cases. (Newly generated VI
    # puzzles have no pre-baked technique hint in `_tags`; Explain shows real steps
    # there by now anyway.)

    # Display names: Into the Pit I-VI + Experte. The short titles (I/II/…) are on the
    # cards (the screen is already called "Into the Pit"); for running text
    # (tooltip/dialogs) _voller_bandname supplies the full name.
    BAND_TITEL = {
        "leicht": "I", "mittel": "II", "schwer": "III", "fortgeschritten": "IV",
        "kette": "V", "meister": "VI", "experte": "Experte",
    }
    # IMPORTANT: no "&" in these texts - they go on cards, and in a QPushButton Qt reads
    # the ampersand as a mnemonic marker and swallows it. That is why the screen used to
    # say "Locked Candidates  Paare" instead of "Locked Candidates & Paare" (same
    # pitfall as in the Killer screen).
    BAND_UNTERTITEL = {
        "leicht": "nur Singles",
        "mittel": "Locked Candidates und Paare",
        "schwer": "X-Wing, XY-Wing, Färbung",
        "fortgeschritten": "Fische, Wings, Unique Rectangle, BUG+1",
        "kette": "X-/XY-Chain und 3D-Medusa",
        "meister": "AIC und ALS – Technik wird benannt, nicht geführt",
        "experte": "Solver gibt auf – Lösung wird gezeigt",
    }

    def _voller_bandname(self, band):
        """Full display name for running text, e.g. 'Into the Pit IV'."""
        if band == "experte":
            return "Into the Pit Experte"
        return f"Into the Pit {self.BAND_TITEL[band]}"

    def __init__(self, vorrat, bild_pfad="assets/images/Metal1.jpg"):
        super().__init__(bild_pfad)
        self.vorrat = vorrat
        self.karten = {}          # band -> card button (to update its text)
        self.mehr_knoepfe = {}    # band -> "+ mehr" button
        self._worker = None
        self._laeuft = False
        self._laufendes_band = None
        self._baue_oberflaeche()

    def _baue_oberflaeche(self):
        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(7)
        layout.setContentsMargins(120, 14, 120, 14)

        # Title in the decorative metal font, but smaller than the menu title (88px), so
        # that "Into the Pit" is sure to fit the width.
        self.schrift_titel = lade_schriften()["titel"]
        self.titel = QLabel("Into the Pit")
        self.titel.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.titel)

        self.unter = QLabel(
            "Die Schwierigkeit richtet sich nach der nötigen Lösetechnik, "
            "nicht nach der Anzahl leerer Felder."
        )
        self.unter.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.unter)

        # 7 cards - more compact (height 54), so that all of them fit the minimum window
        # height (720). Every card has a "+ mehr" button.
        for band in BAENDER:
            zeile = QHBoxLayout()
            zeile.setSpacing(8)
            zeile.addStretch()

            karte = QPushButton(self._karten_text(band))
            karte.setStyleSheet(self._karten_stil(band))
            karte.clicked.connect(
                lambda checked=False, b=band: self._on_karte_clicked(b)
            )
            zeile.addWidget(karte)
            self.karten[band] = karte

            mehr = QPushButton("+ mehr")
            mehr.setToolTip(f"Bis zu {self.ANZAHL_NACHSCHUB} neue Rätsel für "
                            f"{self._voller_bandname(band)} erzeugen")
            mehr.clicked.connect(
                lambda checked=False, b=band: self._on_mehr_clicked(b)
            )
            zeile.addWidget(mehr)
            self.mehr_knoepfe[band] = mehr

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
        """
        Adapt cards, fonts and spacing to the window size - like the game screens. The
        factor comes from styles.karten_faktor, so that this screen and the Killer
        selection look the same.
        """
        if not hasattr(self, "zurueck_button"):
            return
        f = karten_faktor(self.width(), self.height())
        self._faktor = f          # _karten_stil reads it, too
        self.titel.setStyleSheet(
            f'background: transparent; color: #4CAF50; '
            f'font-family: "{self.schrift_titel}"; font-size: {int(52 * f)}px;')
        self.unter.setStyleSheet(
            f"font-size: {int(16 * f)}px; background: transparent; color: #999999;")
        for band, karte in self.karten.items():
            karte.setFixedSize(int(600 * f), int(54 * f))
            karte.setStyleSheet(self._karten_stil(band))
        for knopf in self.mehr_knoepfe.values():
            knopf.setFixedSize(int(110 * f), int(54 * f))
            knopf.setStyleSheet(f"font-size: {int(16 * f)}px; padding: 4px;")
        self.zurueck_button.setFixedSize(int(286 * f), int(46 * f))
        self.zurueck_button.setStyleSheet(f"font-size: {int(19 * f)}px; padding: 4px;")

    # -- Card texts / styles ----------------------------------------------

    def _karten_text(self, band):
        offen = self.vorrat.anzahl_offen(band)
        gesamt = self.vorrat.anzahl_gesamt(band)
        if offen == 0:
            status = f"alle {gesamt} gespielt · ab jetzt Wiederholung"
        else:
            status = f"noch {offen} von {gesamt} neu"
        return f"{self.BAND_TITEL[band]}\n{self.BAND_UNTERTITEL[band]}  ·  {status}"

    def _karten_stil(self, band):
        # Dim the card when everything has been played (as in the single-band view)
        gedaempft = " color: #777777;" if self.vorrat.anzahl_offen(band) == 0 else ""
        groesse = int(17 * getattr(self, "_faktor", 1.0))
        return f"font-size: {groesse}px; padding: 8px;{gedaempft}"

    def _aktualisiere_karte(self, band):
        self.karten[band].setText(self._karten_text(band))
        self.karten[band].setStyleSheet(self._karten_stil(band))

    # -- Choosing a band --------------------------------------------------

    def _on_karte_clicked(self, band):
        # No band choice while new puzzles are being generated (otherwise the screen
        # would change while the worker still points to it). Cancel or let it finish
        # first.
        if self._laeuft:
            return
        self.band_gewaehlt.emit(band)

    # -- New puzzles ------------------------------------------------------

    def _on_mehr_clicked(self, band):
        if self._laeuft:
            # The active button currently is "Abbrechen" (cancel)
            if self._worker is not None:
                self._worker.abbrechen()
            return
        budget = self._zeit_budget()
        box = QMessageBox(self)
        box.setWindowTitle("Nachschub erzeugen")
        box.setText(
            f"Bis zu {self.ANZAHL_NACHSCHUB} neue Rätsel für "
            f"{self._voller_bandname(band)} erzeugen?\n"
            f"Der Lauf dauert rund {round(budget)} Sekunden."
        )
        erzeugen = box.addButton("Erzeugen", QMessageBox.AcceptRole)
        box.addButton("Abbrechen", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is erzeugen:
            self._starte_nachschub(band)

    def _zeit_budget(self):
        """3 seconds per requested puzzle, at least 15 - the same rule as on the phone
        (`pitNachschubBudget` in vorlage.html)."""
        return max(15.0, self.ANZAHL_NACHSCHUB * 3.0)

    def _starte_nachschub(self, band):
        self._laeuft = True
        self._laufendes_band = band
        vorhandene = set(self.vorrat.baender.get(band, []))
        self._worker = _NachschubWorker(band, self.ANZAHL_NACHSCHUB, vorhandene,
                                        self._zeit_budget(), self)
        self._worker.treffer.connect(self._on_treffer)
        self._worker.fortschritt.connect(self._on_fortschritt)
        self._worker.fertig.connect(self._on_fertig)
        # Lock the other "+ mehr" buttons; the active one becomes the cancel button
        for b, knopf in self.mehr_knoepfe.items():
            knopf.setEnabled(b == band)
        self.mehr_knoepfe[band].setText("Abbrechen")
        # Lock "Zurück" (back) while generating: it would remove the PitWidget (and with
        # it the running worker QThread, its child) -> crash ("QThread destroyed while
        # running"). Let it finish/cancel first.
        self.zurueck_button.setEnabled(False)
        self._worker.start()

    def _on_treffer(self, band, kette):
        # Main thread: append to the stock + save permanently
        self.vorrat.ergaenze(band, kette)

    def _on_fortschritt(self, gefunden, anzahl):
        band = self._laufendes_band
        self.karten[band].setText(
            f"{self.BAND_TITEL[band]}\nerzeuge {gefunden} von {anzahl} …"
        )

    def _on_fertig(self, gefunden, abgebrochen, zeit_aus):
        band = self._laufendes_band
        self._laeuft = False
        self._worker = None
        for knopf in self.mehr_knoepfe.values():
            knopf.setEnabled(True)
        self.mehr_knoepfe[band].setText("+ mehr")
        self.zurueck_button.setEnabled(True)   # Leaving is allowed again
        self._aktualisiere_karte(band)
        # Be honest: "Fertig!" (done) only if the batch really filled up.
        if abgebrochen:
            kopf = "Abgebrochen."
        elif zeit_aus:
            kopf = "Zeit um."
        else:
            kopf = "Fertig!"
        text = (f"{kopf} {gefunden} neue Rätsel für "
                f"{self._voller_bandname(band)} hinzugefügt.")
        if zeit_aus:
            text += ("\nIn diesem Band sind neue Rätsel selten - nochmal "
                     "„+ mehr“ sucht weiter.")
        box = QMessageBox(self)
        box.setWindowTitle("Nachschub")
        box.setText(text)
        box.addButton("Alles klar", QMessageBox.AcceptRole)
        box.exec()
