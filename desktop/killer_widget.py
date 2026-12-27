"""
Killer Sudoku game screen (PC). An extra mode in MiZoku - self-contained, but it
reuses SudokuFeld (the cell) and the metal look.

Killer peculiarity in rendering: the grid is divided into cages. Every cage gets a
thin DASHED outline (along the cage borders, slightly inset) and a small SUM in the
top left of its top-left cell. KillerFeld.paintEvent draws both on top of the normal
cell.

The sum sits in the top left - exactly where the first note digit of the 3x3 raster
is. Solved through SUMME_STIL = "streifen" (further down): the sum gets a strip of its
own at the top, the notes move below it.
"""
import json
import os

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QMessageBox, QDialog, QTextEdit,
)
from PySide6.QtGui import QPainter, QPen, QColor, QFont, QIntValidator
from PySide6.QtCore import Qt, Signal, QTimer, QRect

from hintergrund_widget import HintergrundWidget
from sudoku_widget import (SudokuFeld, spielstand_pfad, MARKER_FARBEN,
                           PANEL_BREITE, _mit_tastenkuerzel, stempel_ziffer,
                           aktualisiere_stempel_hinweis, zeige_ziffern_popup)
from killer_solver import benote_killer_schritte
from killer_helfer import kombinationen, hinweise

HERVOR = "#0d5b73"   # Teal, like the help marker in the main game


AKZENT = "#4CAF50"
KAEFIG_LINIE = "#a0a0a0"   # Cage outline in subtle grey, the sum stays green
KAEFIG_AKTIV = "rgba(38,72,40,0.75)"   # subtle green background: the helper's cage

# Where the cage sum sits in the cell. It is in the top left - exactly where the digit 1
# sits in the 3x3 note raster. Three variants for comparison:
#   "ecke"     = top left (corner; overlaps the 1 when notes are full)
#   "streifen" = top left, the whole note raster moves below it (strip; no
#                overlap, but the notes are a little flatter)
#   "zwischen" = top centre on the border between note digits 1 and 2
#                (between; put the sum in the gap, notes unchanged)
# Chosen: "streifen". Compared in screenshots (full notes 1-9, cells of 56px and 40px):
# with "ecke" the sum lies unreadably on note digit 1, with "zwischen" a two-digit sum
# squeezes between 1 and 2 and touches both in small windows. "streifen" separates
# cleanly - the notes only move down a little.
SUMME_STIL = "streifen"

# The width of the two panels (buttons on the left, combination helper on the right)
# comes from sudoku_widget - main game and Killer build their workbench equally wide.


def kaefig_geometrie(kaefige):
    """
    Prepares the cage display. Returns per cell (0..80):
        raender[i] = (top, bottom, left, right)  - True = cage BORDER (dashed)
        summe[i]   = int or None (only set in the top-left cell of a cage)
    """
    kaefig_von = [0] * 81
    for cid, (_summe, zellen) in enumerate(kaefige):
        for z in zellen:
            kaefig_von[z] = cid
    raender = {}
    for i in range(81):
        z, s = divmod(i, 9)
        cid = kaefig_von[i]
        oben = z == 0 or kaefig_von[i - 9] != cid
        unten = z == 8 or kaefig_von[i + 9] != cid
        links = s == 0 or kaefig_von[i - 1] != cid
        rechts = s == 8 or kaefig_von[i + 1] != cid
        raender[i] = (oben, unten, links, rechts)
    summe = {}
    for _summe, zellen in kaefige:
        kopf = min(zellen)          # top-left cell (smallest index)
        summe[kopf] = _summe
    return raender, summe


class KillerFeld(SudokuFeld):
    """SudokuFeld + cage rendering (dashed borders + sum)."""

    def __init__(self, zeile, spalte, eltern_widget):
        super().__init__(zeile, spalte, eltern_widget)
        self.kaefig_raender = (False, False, False, False)
        self.kaefig_summe = None

    def _notiz_bereich(self, rect):
        # Variant "streifen": the note raster slides completely below the sum instead of
        # overlapping it (costs a little height per note row).
        if SUMME_STIL == "streifen":
            return rect.adjusted(0, int(rect.height() * 0.24), 0, 0)
        return rect

    def paintEvent(self, event):
        super().paintEvent(event)   # value + notes (+ marker, unused here)
        maler = QPainter(self)
        w, h = self.width(), self.height()
        pad = max(2, int(h * 3 / 59))

        stift = QPen(QColor(KAEFIG_LINIE))
        stift.setWidth(1)
        stift.setStyle(Qt.DashLine)
        maler.setPen(stift)
        oben, unten, links, rechts = self.kaefig_raender
        if oben:
            maler.drawLine(pad, pad, w - pad, pad)
        if unten:
            maler.drawLine(pad, h - pad, w - pad, h - pad)
        if links:
            maler.drawLine(pad, pad, pad, h - pad)
        if rechts:
            maler.drawLine(w - pad, pad, w - pad, h - pad)

        if self.kaefig_summe is not None:
            schrift = QFont("Arial")
            schrift.setBold(True)
            # "zwischen" has to fit through the gap between two note digits and is
            # therefore a touch smaller.
            anteil = 7 if SUMME_STIL == "zwischen" else 8
            schrift.setPointSize(max(6, int(h * anteil / 59)))
            maler.setFont(schrift)
            maler.setPen(QColor(AKZENT))
            if SUMME_STIL == "zwischen":
                # Horizontally centred on the border of note columns 1 and 2 (at w/3),
                # vertically in the top note row.
                feld = QRect(int(w / 6), pad, int(w / 3), int(h / 3))
                maler.drawText(feld, Qt.AlignHCenter | Qt.AlignVCenter,
                               str(self.kaefig_summe))
            else:
                maler.drawText(QRect(pad + 2, pad, w - pad, h // 3),
                               Qt.AlignLeft | Qt.AlignTop, str(self.kaefig_summe))
        maler.end()


class KillerWidget(HintergrundWidget):
    zurueck_geklickt = Signal()
    neues_spiel_angefordert = Signal()

    # ZELL_MAX is a little higher than in the main game: Killer lives on many notes per
    # cell, and on a 1440 monitor a third of the height stayed unused otherwise. At 118
    # the grid fills ~1060 px there.
    ZELL_MIN, ZELL_MAX, ZELL_BASIS = 34, 118, 59

    STUFEN_NAME = {"einsteiger": "Einsteiger", "leicht": "Leicht",
                   "mittel": "Mittel", "schwer": "Schwer", "experte": "Experte"}

    # Short guide behind the "?" in the Explain dialog (counterpart of HILFE_INTRO in
    # the main game, but geared to the Killer techniques).
    HILFE_INTRO = (
        "„Weiter“ und „Zurück“ blättern durch den Lösungsweg ab dem aktuellen "
        "Stand.\n"
        "Jeder Schritt zeigt zuerst, WO es weitergeht; „Mehr verraten“ enthüllt "
        "dann die Technik und die vollständige Auflösung.\n\n"
        "So arbeitet „Erklären“: Es rechnet die Kandidaten selbst aus den "
        "gesetzten Zahlen und den Käfig-Summen aus - deine eigenen Notizen und "
        "den Kombinations-Helfer liest es NICHT mit. Daraus sucht es den "
        "Lösungsweg mit benannten Techniken, von leicht nach schwer und nie "
        "durch Raten: Käfig-Kombinationen, Regel der 45 (Innies & Outies), "
        "Einzelfelder, Locked Candidates, Paare/Tripel, Wings, Färbung.\n\n"
        "Neu gerechnet wird der Weg erst, wenn du eine Ziffer einträgst oder "
        "löschst. Schließen und erneutes Öffnen zeigt also wieder den Schritt, "
        "bei dem du warst - zum Weiterkommen drücke „Weiter“.\n\n"
        "Killer-Eigenheit: die allermeisten Schritte STREICHEN nur Kandidaten, "
        "füllen also keine Zelle. Bis die erste Zahl fällt, sind das oft mehr "
        "als zwanzig Streich-Schritte, und ein ganzes Rätsel hat schnell über "
        "hundert. Das ist normal - es liegt daran, dass ein Killer-Gitter ohne "
        "Vorgaben startet."
    )

    def __init__(self, raetsel, stufe, bild_pfad="assets/images/Metal2.jpg",
                 start_sekunden=0):
        super().__init__(bild_pfad)
        self.kaefige = raetsel.kaefige
        self.loesung = list(raetsel.loesung)          # 81 ints, row by row
        # Free starting digits of the easier levels (81 values, 0 = empty). They are
        # fixed in the grid, read-only and survive "Neu starten" - on the other levels
        # the list is empty.
        self.vorgaben = list(getattr(raetsel, "vorgaben", None) or [0] * 81)
        self.stufe = stufe
        self.raender, self.summen = kaefig_geometrie(self.kaefige)

        # Attributes expected by SudokuFeld (direct access, not getattr):
        self.zellen = {}
        self.aktives_feld = None
        self.notizen = {}
        self.notizen_modus = False
        # Mouse mode as in the main game: clicking a cell opens a digit popup; together
        # with notes on + exactly ONE highlighted digit in the bar it becomes the stamp
        # (a click sets the note directly). Killer in particular lives on many notes -
        # this is where it pays off most. The logic is in sudoku_widget (shared).
        self.maus_modus = False
        # Flat indices of digits given away by "Aufdecken" (reveal) - they get their own
        # colour, so that in the end it stays visible what you solved yourself (same
        # idea as zell_status "hinweis" in the main game).
        self.aufgedeckt = set()
        # Note highlighting (digit bar / Shift+number) + colour markers (as in the main
        # game). markier_farbe: 0 = off, otherwise 1/2; markierungen: (r,c)->colour.
        self.hervorgehobene_notiz_ziffern = set()
        self.markier_farbe = 0
        self.markierungen = {}

        # Combination helper (side panel): which cage belongs to which cell, which cage
        # is current, and what has the player already excluded per cage. helfer_zustand:
        # cage no. -> {"aus": set of excluded digits, "ab": set of ticked-off
        # combinations}.
        self.kaefig_von = [0] * 81
        for cid, (_summe, zellen) in enumerate(self.kaefige):
            for i in zellen:
                self.kaefig_von[i] = cid
        self.aktiver_kaefig = None
        self.helfer_kaefig = -1        # last DRAWN cage (-1 = none yet)
        self.helfer_zustand = {}

        # Undo - exactly as in the main game: ONE history with TYPED entries, so that
        # values and notes are taken back in their real chronological order.
        # letzte_werte remembers the last known value per cell (textChanged only
        # supplies the new one). _verlauf_aktiv switches recording off while Undo itself
        # resets something - otherwise the reset would immediately create a new entry.
        self.verlauf = []
        self.letzte_werte = {}
        self._verlauf_aktiv = True
        self.spiel_gewonnen = False

        self.zellgroesse = self.ZELL_BASIS
        self.sekunden = start_sekunden
        # Explain: the solving path is computed ONCE and browsed by index. hilfe_board
        # is the state of the numbers it applies to - as long as that does not change,
        # the index stays put (continue where you were). hilfe_stufe 1-3 = how much has
        # been revealed.
        self.hilfe_hervor = set()      # flat indices of the marked cells
        self.hilfe_dialog = None
        self.hilfe_schritte = []
        self.hilfe_index = 0
        self.hilfe_board = None
        self.hilfe_schritt = None
        self.hilfe_stufe = 1
        self._baue_oberflaeche()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)

    # -- Layout -----------------------------------------------------------

    def _baue_oberflaeche(self):
        # "layout" is the GAME COLUMN (header, grid, buttons). In the end it hangs in a
        # horizontal bracket together with the panels - see below. No setAlignment here:
        # the column should fill the height, the bracket's stretches centre it
        # horizontally.
        layout = QVBoxLayout()
        # Stretch at the top AND bottom (see end of the method): on a tall screen the
        # workbench is thus vertically centred instead of sticking to the top and
        # leaving a hole at the bottom.
        layout.addStretch(1)

        kopf = QLabel(f"Killer-MiZoku · {self.STUFEN_NAME.get(self.stufe, self.stufe)}")
        kopf.setAlignment(Qt.AlignCenter)
        kopf.setStyleSheet(f"background: transparent; font-size: 22px; color: {AKZENT};")
        layout.addWidget(kopf)

        self.timer_label = QLabel(f"{self.sekunden // 60:02d}:{self.sekunden % 60:02d}")
        self.timer_label.setAlignment(Qt.AlignCenter)
        self.timer_label.setStyleSheet(f"background: transparent; font-size: 20px; color: {AKZENT};")
        layout.addWidget(self.timer_label)

        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("background: transparent; font-size: 16px; color: #cccccc;")
        layout.addWidget(self.status_label)

        # Note digit bar (1-9) for highlighting + 2 colour markers + "?", above the grid
        # - as in the main game. Digit bar and label sit ABOVE the grid but exactly as
        # wide as the grid - so they get the same offset on the left and right as the
        # two panels (see the row further down). Otherwise they would be centred over
        # the whole workbench instead of over the puzzle.
        versatz = PANEL_BREITE + 16

        beschriftung_zeile = QHBoxLayout()
        beschriftung_zeile.addSpacing(versatz)
        self.ziffer_leiste_label = QLabel("Notiz-Ziffer hervorheben:")
        self.ziffer_leiste_label.setAlignment(Qt.AlignCenter)
        self.ziffer_leiste_label.setStyleSheet(
            "background: transparent; font-size: 14px; color: #999999;")
        beschriftung_zeile.addWidget(self.ziffer_leiste_label, 1)
        beschriftung_zeile.addSpacing(versatz)
        layout.addLayout(beschriftung_zeile)

        self.ziffer_leiste_buttons = {}
        for ziffer in range(1, 10):
            knopf = QPushButton(str(ziffer))
            knopf.clicked.connect(
                lambda checked=False, z=ziffer: self._on_ziffer_hervorheben(z))
            self.ziffer_leiste_buttons[ziffer] = knopf

        self.marker_buttons = {}
        for farbe in (1, 2):
            knopf = QPushButton()
            knopf.setToolTip(f"Markierfarbe {farbe} (Zelle markieren)")
            knopf.clicked.connect(
                lambda checked=False, f=farbe: self._on_markier_farbe_clicked(f))
            self.marker_buttons[farbe] = knopf

        self.anleitung_button = QPushButton("?")
        self.anleitung_button.setToolTip("Anleitung anzeigen")
        self.anleitung_button.clicked.connect(self._on_anleitung_clicked)

        # The bar spans the WIDTH OF THE GRID: a stretch between any two buttons, the
        # panel offset outside. This aligns the "1" with the left and the "?" with the
        # right edge of the grid, and when enlarging the window the row gets airier
        # instead of merely wider. The button size itself follows the cell size through
        # _skaliere_ziffernleiste (a fixed 40px looked tiny above a 1000px grid).
        self.leisten_knoepfe = (list(self.ziffer_leiste_buttons.values())
                                + list(self.marker_buttons.values())
                                + [self.anleitung_button])
        ziffer_leiste = QHBoxLayout()
        ziffer_leiste.setSpacing(0)
        ziffer_leiste.addSpacing(versatz)
        for nr, knopf in enumerate(self.leisten_knoepfe):
            if nr:
                ziffer_leiste.addStretch(1)
            ziffer_leiste.addWidget(knopf)
        ziffer_leiste.addSpacing(versatz)
        layout.addLayout(ziffer_leiste)

        self._skaliere_ziffernleiste()
        self._aktualisiere_marker_buttons()
        self._aktualisiere_ziffer_leiste()

        gitter = QGridLayout()
        gitter.setSpacing(0)
        gitter.setContentsMargins(0, 0, 0, 0)
        for z in range(9):
            for s in range(9):
                zelle = KillerFeld(z, s, self)
                zelle.setFixedSize(self.zellgroesse, self.zellgroesse)
                zelle.setAlignment(Qt.AlignCenter)
                zelle.setMaxLength(1)
                zelle.setValidator(QIntValidator(1, 9))
                zelle.setStyleSheet(self._zelle_stil(z, s))
                i = z * 9 + s
                zelle.kaefig_raender = self.raender[i]
                zelle.kaefig_summe = self.summen.get(i)
                # Set the free digit BEFORE connecting textChanged, so that it does not
                # end up as the first move in the undo history.
                if self.vorgaben[i]:
                    zelle.setText(str(self.vorgaben[i]))
                    zelle.setReadOnly(True)
                zelle.textChanged.connect(
                    lambda _t, zz=z, ss=s: self._on_zelle_geaendert(zz, ss))
                gitter.addWidget(zelle, z, s)
                self.zellen[(z, s)] = zelle

        self.gitter_container = QWidget()
        self.gitter_container.setLayout(gitter)
        self.gitter_container.setFixedSize(9 * self.zellgroesse, 9 * self.zellgroesse)

        # THE ROW: buttons | grid | helper, all aligned at the top. Because they are in
        # ONE horizontal row, the top edge of both panels automatically lines up with
        # the top edge of the grid - that is the line holding everything together. In
        # _skaliere the button panel gets the grid height as its minimum height, then
        # the bottom edge lines up, too.
        layout.addSpacing(12)
        reihe = QHBoxLayout()
        reihe.setSpacing(16)
        reihe.addWidget(self._baue_bedien_panel(), 0, Qt.AlignTop)
        reihe.addWidget(self.gitter_container, 0, Qt.AlignTop)
        reihe.addWidget(self._baue_helfer_panel(), 0, Qt.AlignTop)
        layout.addLayout(reihe)

        layout.addStretch(1)   # Counterpart of the stretch at the top -> vertically centred

        # WORKBENCH: the whole column (header, digit bar, row) is centred as a block -
        # the stretches are on the OUTSIDE. If they were inside between the panels, they
        # would push these to the window edges: the larger the screen, the longer the
        # way from cell to button (absurdly long on a 3440 monitor).
        aussen = QHBoxLayout()
        aussen.addStretch(1)
        aussen.addLayout(layout)
        aussen.addStretch(1)
        self.setLayout(aussen)

        for button in self.findChildren(QPushButton):
            button.setFocusPolicy(Qt.NoFocus)

    def _zelle_stil(self, zeile, spalte):
        dick = f"2px solid {AKZENT}"
        duenn = "1px solid #444444"
        oben = dick if zeile % 3 == 0 else duenn
        links = dick if spalte % 3 == 0 else duenn
        unten = dick if zeile == 8 else duenn
        rechts = dick if spalte == 8 else duenn
        f = max(12, int(self.zellgroesse * 23 / 59))
        # Background priority: help marker (teal) > note highlighting (violet, when a
        # highlighted digit is a note in this empty cell) > the helper's active cage
        # (subtle green) > default.
        i = zeile * 9 + spalte
        zelle = self.zellen.get((zeile, spalte))
        notizen = self.notizen.get((zeile, spalte))
        note_hervor = (zelle is not None and zelle.text() == "" and notizen
                       and (notizen & self.hervorgehobene_notiz_ziffern))
        if i in self.hilfe_hervor:
            bg = HERVOR
        elif note_hervor:
            bg = "#4A1A80"
        elif (self.aktiver_kaefig is not None
              and self.kaefig_von[i] == self.aktiver_kaefig):
            bg = KAEFIG_AKTIV
        else:
            bg = "rgba(0,0,0,0.35)"
        # Free starting digits like the givens in the main game: green and bold, so that
        # it is immediately clear what is fixed and what you set yourself. Digits given
        # away by "Aufdecken" get yellow (like the status "hinweis" in the main game) -
        # in the end it should stay visible what you solved yourself.
        if self.vorgaben[i]:
            farbe = AKZENT
        elif i in self.aufgedeckt:
            farbe = "#ffcc00"
        else:
            farbe = "#e0e0e0"
        fett = "font-weight: bold;" if self.vorgaben[i] else ""
        return (f"border-top:{oben}; border-left:{links}; border-bottom:{unten}; "
                f"border-right:{rechts}; font-size:{f}px; color:{farbe}; {fett}"
                f"background: {bg};")

    # -- Combination helper (panel next to the grid) ----------------------

    def _baue_helfer_panel(self):
        """
        Builds the helper panel. It ALWAYS shows the cage of the currently selected
        cell: sum and cell count are fixed (they come from the puzzle, so nothing has
        to be typed), and the player can exclude digits or tick off single
        combinations. Both are remembered PER CAGE (self.helfer_zustand) and saved
        along.
        """
        panel = QWidget()
        panel.setObjectName("helferPanel")
        panel.setFixedWidth(PANEL_BREITE)
        # Minimum height, so that the panel does not jump in height when switching
        # between cages with different numbers of combinations (it is vertically
        # centred).
        panel.setMinimumHeight(360)
        # #objectName in front, otherwise the background hits all child widgets
        # (transparency pitfall).
        panel.setStyleSheet("#helferPanel { background: rgba(0,0,0,0.55); "
                            "border: 1px solid #333333; border-radius: 6px; }")
        klar = "background: transparent;"

        lay = QVBoxLayout()
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)

        titel = QLabel("Kombinations-Helfer")
        titel.setAlignment(Qt.AlignCenter)
        titel.setStyleSheet(f"{klar} font-size: 15px; color: {AKZENT};")
        lay.addWidget(titel)

        self.helfer_kopf = QLabel("")
        self.helfer_kopf.setWordWrap(True)
        self.helfer_kopf.setAlignment(Qt.AlignCenter)
        self.helfer_kopf.setStyleSheet(f"{klar} font-size: 13px; color: #e0e0e0;")
        lay.addWidget(self.helfer_kopf)

        aus_label = QLabel("Ziffern ausschließen:")
        aus_label.setStyleSheet(f"{klar} font-size: 12px; color: #999999;")
        lay.addWidget(aus_label)

        # 1-9 in two rows of five, bottom right the ↺ to reset.
        raster = QGridLayout()
        raster.setSpacing(3)
        self.helfer_aus_buttons = {}
        for ziffer in range(1, 10):
            knopf = QPushButton(str(ziffer))
            knopf.setFixedSize(38, 28)
            knopf.setFont(QFont("Arial", 12))
            knopf.clicked.connect(
                lambda checked=False, z=ziffer: self._helfer_ziffer_umschalten(z))
            raster.addWidget(knopf, (ziffer - 1) // 5, (ziffer - 1) % 5)
            self.helfer_aus_buttons[ziffer] = knopf
        zurueck = QPushButton("↺")
        zurueck.setFixedSize(38, 28)
        zurueck.setFont(QFont("Arial", 12))
        zurueck.setStyleSheet("padding: 2px;")
        zurueck.setToolTip("Diesen Käfig im Helfer zurücksetzen")
        zurueck.clicked.connect(self._helfer_zuruecksetzen)
        raster.addWidget(zurueck, 1, 4)
        lay.addLayout(raster)

        self.helfer_anzahl = QLabel("")
        self.helfer_anzahl.setStyleSheet(f"{klar} font-size: 12px; color: #999999;")
        lay.addWidget(self.helfer_anzahl)

        self.helfer_kombi_container = QWidget()
        self.helfer_kombi_container.setStyleSheet(klar)
        self.helfer_kombi_layout = QGridLayout()
        self.helfer_kombi_layout.setSpacing(3)
        self.helfer_kombi_layout.setContentsMargins(0, 0, 0, 0)
        self.helfer_kombi_container.setLayout(self.helfer_kombi_layout)
        lay.addWidget(self.helfer_kombi_container)

        self.helfer_tipp = QLabel("")
        self.helfer_tipp.setWordWrap(True)
        self.helfer_tipp.setStyleSheet(f"{klar} font-size: 12px; color: {AKZENT};")
        lay.addWidget(self.helfer_tipp)

        lay.addStretch(1)
        panel.setLayout(lay)
        self._helfer_zeichne()
        self.helfer_panel = panel
        return panel

    # -- Control panel (column) -------------------------------------------

    def _baue_bedien_panel(self):
        """
        All buttons in one COLUMN beside the grid instead of three rows below it. On a
        16:9 monitor height is scarce and width plentiful - stacked at the bottom, the
        three rows squeezed the grid, while an empty placeholder sat at the side (it
        kept the grid centred). Now this column carries the controls AND the centring.
        """
        panel = QWidget()
        panel.setObjectName("bedienPanel")
        panel.setFixedWidth(PANEL_BREITE)
        panel.setStyleSheet("#bedienPanel { background: rgba(0,0,0,0.55); "
                            "border: 1px solid #333333; border-radius: 6px; }")
        lay = QVBoxLayout()
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)

        def knopf(text, aktion, leise=False):
            """`leise` (quiet) = rarely needed: smaller, thinner border, muted text. This
            way the eye finds the game actions at once instead of wandering through
            eleven equally loud buttons.

            The height is a RANGE, not a fixed value: on a tall grid the buttons grow
            up to the cap (fills the column without them getting silly), and only the
            rest goes into the gaps. For this every button needs stretch factor 1 -
            otherwise the stretches between the groups swallow all the space."""
            b = QPushButton(text)
            # Same dimensions as in the main game. The lower limit is tight, because at
            # the minimum window height (720) all twelve buttons have to fit below each
            # other.
            b.setMinimumHeight(28 if leise else 38)
            b.setMaximumHeight(44 if leise else 56)
            b.setStyleSheet(
                "font-size: 14px; padding: 2px; color: #8aa98c; "
                "border: 1px solid #3d6640;" if leise
                else "font-size: 18px; padding: 4px;")
            b.clicked.connect(aktion)
            lay.addWidget(b, 1)
            return b

        def ueberschrift(text, oben=10):
            lay.addSpacing(oben)
            label = QLabel(text)
            label.setStyleSheet(
                "background: transparent; font-size: 11px; color: #7d867e; "
                "letter-spacing: 1px;")
            lay.addWidget(label)

        # The shortcut letters are permanently underlined (as in the main game):
        # A/P/N/U/M/E always worked here - SudokuFeld looks up the methods on the parent
        # widget -, the buttons just did not show it.
        ueberschrift("AKTIONEN", 0)
        knopf(_mit_tastenkuerzel("Aufdecken"), self._on_aufdecken_clicked)
        knopf(_mit_tastenkuerzel("Prüfen"), self._on_pruefen_clicked)
        self.notizen_button = knopf(_mit_tastenkuerzel("Notizen: Aus"),
                                    self._on_notizen_umschalten)
        knopf(_mit_tastenkuerzel("Undo"), self._on_undo_clicked)
        self.maus_modus_button = knopf(_mit_tastenkuerzel("Maus-Modus: Aus"),
                                       self._on_maus_modus_umschalten)
        knopf(_mit_tastenkuerzel("Erklären"), self._on_erklaeren_clicked)
        # Stretches between the groups: the first button sits flush with the top edge of
        # the grid, the last with the bottom edge, and the space is distributed in
        # between. Deliberately the GAPS grow, not the buttons - otherwise five actions
        # on 1000px of grid height would be 200px tall each.
        lay.addStretch(1)

        # From here on: rarely needed -> quiet. The save slots are the same three as in
        # the main game (the save carries "modus": "killer", so that
        # main._on_laden_clicked loads it correctly).
        ueberschrift("SPEICHERN")
        for slot in (1, 2, 3):
            knopf(f"Slot {slot}",
                  lambda checked=False, s=slot: self._on_speichern_clicked(s),
                  leise=True)
        lay.addStretch(1)

        ueberschrift("SPIEL")
        knopf("Neu starten", self._on_neu_starten, leise=True)
        knopf("Neues Spiel", self._on_neues_spiel, leise=True)
        knopf("Zurück zum Menü", self._on_zurueck, leise=True)

        panel.setLayout(lay)
        self.bedien_panel = panel
        return panel

    def _helfer_state(self, kaefig_nr):
        """Remembered state of this cage (created on first access)."""
        return self.helfer_zustand.setdefault(kaefig_nr, {"aus": set(), "ab": set()})

    def _helfer_zeichne(self):
        """Rebuild the panel content completely (cage changed or something was
        selected/deselected). Recreating the few tiles each time is cheaper than
        managing them - a dozen at most."""
        self.helfer_kaefig = self.aktiver_kaefig
        while self.helfer_kombi_layout.count():
            eintrag = self.helfer_kombi_layout.takeAt(0)
            widget = eintrag.widget()
            if widget is not None:
                widget.deleteLater()

        kaefig_nr = self.aktiver_kaefig
        if kaefig_nr is None:
            self.helfer_kopf.setText("Zelle anklicken - dann zeigt der Helfer "
                                     "den Käfig dazu.")
            self.helfer_anzahl.setText("")
            self.helfer_tipp.setText("")
            for knopf in self.helfer_aus_buttons.values():
                knopf.setEnabled(False)
            return

        summe, zellen = self.kaefige[kaefig_nr]
        anzahl = len(zellen)
        # READ only - no setdefault: otherwise merely clicking through the cages would
        # create an (empty) entry for each of them.
        zustand = self.helfer_zustand.get(kaefig_nr) or {"aus": set(), "ab": set()}
        self.helfer_kopf.setText(f"Käfig: Summe <b>{summe}</b> auf "
                                 f"<b>{anzahl}</b> Feldern")

        for ziffer, knopf in self.helfer_aus_buttons.items():
            knopf.setEnabled(True)
            if ziffer in zustand["aus"]:
                knopf.setStyleSheet("padding: 2px; background-color: #5a1a1a; "
                                    "color: #ff9a9a; border-color: #8a3a3a;")
            else:
                knopf.setStyleSheet("padding: 2px;")

        alle = kombinationen(summe, anzahl, zustand["aus"])
        offen = [kombi for kombi in alle if kombi not in zustand["ab"]]
        if len(offen) == len(alle):
            self.helfer_anzahl.setText(
                f"{len(alle)} mögliche Kombination" + ("en:" if len(alle) != 1 else ":"))
        else:
            self.helfer_anzahl.setText(f"{len(offen)} von {len(alle)} übrig:")

        spalten = 2 if anzahl <= 5 else 1
        for nr, kombi in enumerate(alle):
            knopf = QPushButton(" ".join(str(ziffer) for ziffer in kombi))
            knopf.setFixedHeight(24)
            knopf.setFont(QFont("Arial", 11))
            knopf.setFocusPolicy(Qt.NoFocus)
            knopf.setToolTip("Anklicken = ausschließen (nochmal = zurück)")
            if kombi in zustand["ab"]:
                knopf.setStyleSheet("padding: 2px; color: #666666; "
                                    "border-color: #444444; text-decoration: line-through;")
            else:
                knopf.setStyleSheet("padding: 2px; color: #e0e0e0; "
                                    "border-color: #4a4a4a; background-color: #161616;")
            knopf.clicked.connect(
                lambda checked=False, k=kombi: self._helfer_kombi_umschalten(k))
            self.helfer_kombi_layout.addWidget(knopf, nr // spalten, nr % spalten)

        self.helfer_tipp.setText(self._helfer_tipp_text(offen, zustand["aus"]))

    def _helfer_tipp_text(self, offen, ausgeschlossen):
        """The two Killer conclusions in words (deduction hint)."""
        if not offen:
            return ("Keine Kombination mehr möglich - da ist eine Ziffer zu "
                    "viel ausgeschlossen.")
        if len(offen) == 1:
            return "Nur noch eine Möglichkeit: " + \
                   " + ".join(str(ziffer) for ziffer in offen[0]) + "."
        immer, nie = hinweise(offen, ausgeschlossen)
        zeilen = []
        if immer:
            zeilen.append("Sicher im Käfig: "
                          + ", ".join(str(ziffer) for ziffer in immer))
        if nie:
            zeilen.append("Kommt hier nicht vor: "
                          + ", ".join(str(ziffer) for ziffer in nie))
        if not zeilen:
            if ausgeschlossen:
                return ("Daraus folgt noch nichts Festes - schließe weitere "
                        "Ziffern aus.")
            return ("Schließe Ziffern aus, die in diesem Käfig unmöglich sind - "
                    "dann wird die Liste schnell kurz.")
        return "\n".join(zeilen)

    def _helfer_ziffer_umschalten(self, ziffer):
        if self.aktiver_kaefig is None:
            return
        aus = self._helfer_state(self.aktiver_kaefig)["aus"]
        if ziffer in aus:
            aus.discard(ziffer)
        else:
            aus.add(ziffer)
        self._helfer_zeichne()

    def _helfer_kombi_umschalten(self, kombi):
        if self.aktiver_kaefig is None:
            return
        ab = self._helfer_state(self.aktiver_kaefig)["ab"]
        if kombi in ab:
            ab.discard(kombi)
        else:
            ab.add(kombi)
        self._helfer_zeichne()

    def _helfer_zuruecksetzen(self):
        if self.aktiver_kaefig is None:
            return
        self.helfer_zustand.pop(self.aktiver_kaefig, None)
        self._helfer_zeichne()

    def lade_helfer(self, helfer_liste):
        """From the save game: [[cage_no, [excluded], [[combination], ...]], ...]"""
        for eintrag in helfer_liste:
            kaefig_nr, aus = eintrag[0], eintrag[1]
            ab = eintrag[2] if len(eintrag) > 2 else []
            self.helfer_zustand[kaefig_nr] = {"aus": set(aus),
                                              "ab": {tuple(k) for k in ab}}
        self._helfer_zeichne()

    # -- Expected by SudokuFeld -------------------------------------------

    def _aktualisiere_alle_stile(self):
        # SudokuFeld.focusInEvent calls this after EVERY change of cell - this is where
        # the combination helper hooks in: first remember which cage is current (the
        # cell styles need that already), then paint, then update the panel.
        if self.aktives_feld is None:
            self.aktiver_kaefig = None
        else:
            z, s = self.aktives_feld
            self.aktiver_kaefig = self.kaefig_von[z * 9 + s]
        for (z, s), zelle in self.zellen.items():
            zelle.setStyleSheet(self._zelle_stil(z, s))
        if self.aktiver_kaefig != self.helfer_kaefig:
            self._helfer_zeichne()

    # -- Note highlighting / colour markers (as in the main game) ---------

    def _on_ziffer_hervorheben(self, ziffer):
        if ziffer in self.hervorgehobene_notiz_ziffern:
            self.hervorgehobene_notiz_ziffern.remove(ziffer)
        else:
            self.hervorgehobene_notiz_ziffern.add(ziffer)
        self._aktualisiere_alle_stile()
        self._aktualisiere_ziffer_leiste()
        self._aktualisiere_stempel_hinweis()

    def _aktualisiere_ziffer_leiste(self):
        # Grey out completed digits (all 9 placed); violet background for active
        # highlighting.
        anzahl = {ziffer: 0 for ziffer in range(1, 10)}
        for zelle in self.zellen.values():
            t = zelle.text()
            if t in "123456789" and t != "":
                anzahl[int(t)] += 1
        # The font size MUST go into the stylesheet: a value set by setFont is overruled
        # by the global QSS (font-size: 21px) - the digits would stay small no matter
        # how big the button gets.
        grund = f"padding: 2px; font-size: {self.leisten_schrift}px;"
        for ziffer, knopf in self.ziffer_leiste_buttons.items():
            stil = grund
            if ziffer in self.hervorgehobene_notiz_ziffern:
                stil += " background-color: #4A1A80; font-weight: bold;"
            if anzahl[ziffer] >= 9:
                stil += " color: #555555; border-color: #555555;"
            knopf.setStyleSheet(stil)
        self.anleitung_button.setStyleSheet(
            grund + " color: #999999; border-color: #999999;")

    def _skaliere_ziffernleiste(self):
        """Couple the size of the bar buttons to the cell size - they should match the
        grid, not look lost beside it. Capped at 64px, so that they do not become
        blocks on very large screens."""
        # 12 buttons have to fit into the grid width (9 cells), otherwise the bar would
        # stick out beyond the grid: 12*kante <= 9*zellgroesse means kante <=
        # 0.75*zellgroesse - 0.70 leaves room for the stretches in between.
        kante = max(26, min(64, int(self.zellgroesse * 0.70)))
        # _aktualisiere_ziffer_leiste sets the font size through the stylesheet (only
        # then does it prevail over the global QSS).
        self.leisten_schrift = max(15, int(kante * 0.46))
        for knopf in self.leisten_knoepfe:
            knopf.setFixedSize(kante, kante)

    def _aktualisiere_marker_buttons(self):
        for farbe, knopf in self.marker_buttons.items():
            aktiv = self.markier_farbe == farbe
            rand = "#ffffff" if aktiv else "#555555"
            breite = 3 if aktiv else 2
            knopf.setStyleSheet(
                f"background-color: {MARKER_FARBEN[farbe]}; "
                f"border: {breite}px solid {rand}; border-radius: 6px; padding: 0;")

    def _on_markier_farbe_clicked(self, farbe):
        self.markier_farbe = 0 if self.markier_farbe == farbe else farbe
        self._aktualisiere_marker_buttons()
        for zelle in self.zellen.values():
            zelle.update()

    def _zelle_markieren(self, zeile, spalte):
        """
        Called by SudokuFeld.mousePressEvent when a marker colour is active (getattr
        hook). Sets/removes this cell's colour marker.

        If the stamp is active as well (mouse mode + notes + exactly one highlighted
        digit), the note follows the colour - as on the phone and in the main game:
        colour on -> note on, colour off -> note off. Otherwise, with both active, the
        colour would swallow the note.
        """
        if self.markier_farbe == 0:
            return
        zelle = self.zellen[(zeile, spalte)]
        stempel = self._stempel_ziffer()
        leer = zelle.text() == "" and not zelle.isReadOnly()
        hat_notiz = stempel in self.notizen.get((zeile, spalte), set())
        if self.markierungen.get((zeile, spalte)) == self.markier_farbe:
            del self.markierungen[(zeile, spalte)]
            if stempel is not None and leer and hat_notiz:
                self._notiz_umschalten(zeile, spalte, stempel)
        else:
            self.markierungen[(zeile, spalte)] = self.markier_farbe
            if stempel is not None and leer and not hat_notiz:
                self._notiz_umschalten(zeile, spalte, stempel)
        zelle.update()

    def _on_anleitung_clicked(self):
        """Short guide for Killer MiZoku (the "?" in the digit bar) - for Killer ALL
        explanations (rules + controls) are here."""
        box = QMessageBox(self)
        box.setWindowTitle("Killer-MiZoku - Anleitung")
        box.setText(
            "<b>Killer-Sudoku - die Regeln</b><br>"
            "Normales Sudoku: in jede Zeile, Spalte und 3x3-Box gehört jede "
            "Ziffer 1-9 genau einmal. Es gibt KEINE vorgegebenen Zahlen - "
            "stattdessen ist das Gitter in <b>Käfige</b> zerlegt (grau "
            "gestrichelt umrandet). Die Zahlen eines Käfigs ergeben zusammen die "
            "kleine <b>Summe</b> oben links, und innerhalb eines Käfigs darf "
            "KEINE Ziffer doppelt vorkommen.<br>"
            "Der wichtigste Einstieg ist die <b>Regel der 45</b>: weil in jeder "
            "Zeile, Spalte und Box jede Ziffer genau einmal steht, ergeben sie "
            "immer zusammen 45. Liegen die Käfige einer Box bis auf ein "
            "einzelnes Feld ganz in ihr, kennst du dessen Wert - 45 minus die "
            "Summen der übrigen Käfige.<br><br>"
            "<b>Bedienung</b><br>"
            "• Zelle anklicken und Ziffer tippen; mit den Pfeiltasten "
            "navigieren, Entf/Rücktaste löscht. Die unterstrichenen Buchstaben "
            "auf den Knöpfen sind Tastenkürzel: <b>A</b>ufdecken, "
            "<b>P</b>rüfen, <b>N</b>otizen, <b>U</b>ndo, <b>M</b>aus-Modus, "
            "<b>E</b>rklären.<br>"
            "• <b>Aufdecken</b> (A): deckt die richtige Ziffer der gewählten "
            "Zelle auf; sie steht danach gelb da, damit erkennbar bleibt, was "
            "du selbst gelöst hast. <b>Prüfen</b> (P): färbt falsche Eingaben "
            "rot, richtige grün, und sagt darüber, wie viele nicht stimmen.<br>"
            "• <b>Maus-Modus</b> (M): ein Klick auf eine Zelle öffnet ein "
            "kleines Ziffernfeld zum Anklicken, statt tippen zu müssen. "
            "<b>Stempeln</b>: Maus-Modus AN, Notizen AN und genau EINE Ziffer "
            "in der Leiste hervorgehoben - dann setzt ein Klick auf ein leeres "
            "Feld sofort diese eine Notiz (kein Popup). Damit verteilt man eine "
            "Ziffer schnell übers Gitter; die Hinweiszeile über der Leiste "
            "zeigt dann „Stempel N“.<br>"
            "• <b>Notizen</b> (N): getippte Ziffern landen als kleine Merkzahlen "
            "in der Zelle statt als Wert. Sie bleiben im Hintergrund erhalten, "
            "wenn du die Zelle mit einer Zahl überschreibst, und tauchen beim "
            "Löschen der Zahl wieder auf.<br>"
            "• <b>Undo</b> (U): nimmt den letzten Zug zurück - Werte UND "
            "Notizen, in der Reihenfolge, in der du sie gemacht hast. Geht bis "
            "zum Spielbeginn zurück.<br>"
            "• <b>Ziffernleiste 1-9</b> (oder Shift+Zahl): hebt alle Zellen "
            "hervor, deren Notizen diese Ziffer enthalten (violett). Vollständig "
            "verbaute Ziffern werden in der Leiste ausgegraut.<br>"
            "• <b>Farbknöpfe</b> (rotbraun / blau): Farbe anklicken, dann Zellen "
            "anklicken - jede bekommt einen farbigen Rahmen zum Merken (nochmal "
            "anklicken entfernt ihn). Nur sichtbar, solange die Farbe aktiv ist. "
            "Ist gleichzeitig der Stempel aktiv, setzt ein Klick beides - Farbe "
            "und Notiz.<br>"
            "• <b>Kombinations-Helfer</b> (links): zeigt für den Käfig der "
            "gerade gewählten Zelle alle Ziffern-Kombinationen, die seine Summe "
            "bilden können - Summe und Feldzahl kommen automatisch aus dem "
            "Rätsel, der aktive Käfig ist im Gitter grün hinterlegt. Über "
            "<b>Ziffern ausschließen</b> (1-9) fliegen alle Kombinationen mit "
            "dieser Ziffer raus; eine einzelne <b>Kombination anklicken</b> hakt "
            "sie ab (durchgestrichen), ↺ setzt den Käfig zurück. Darunter steht "
            "der Schluss daraus: welche Ziffer in JEDER verbliebenen "
            "Kombination steckt (muss also im Käfig sein) und welche in KEINER "
            "mehr vorkommt. Das Ganze wird pro Käfig gemerkt und mitgespeichert "
            "- unabhängig von den Notizen in den Zellen.<br>"
            "• <b>Erklären</b>: erklärt Schritt für Schritt den nächsten "
            "logischen Zug (Käfig-Kombinationen, die <b>Regel der 45</b> / Innies "
            "& Outies, Singles, Locked Candidates, Subsets, Wings, Färbung). "
            "„Weiter“/„Zurück“ blättern; die betroffenen Zellen werden markiert. "
            "Verraten wird gestuft: erst WO, dann per „Mehr verraten“ die "
            "Technik und die Auflösung. Beim erneuten Öffnen geht es dort "
            "weiter, wo du warst. Beachte: die meisten Schritte streichen nur "
            "Kandidaten, füllen also keine Zelle - Näheres hinter dem „?“ im "
            "Erklären-Fenster.<br>"
            "• <b>Speichern</b>: drei Slots, geteilt mit dem Hauptspiel - Laden "
            "über das Hauptmenü.<br><br>"
            "<b>Stufen</b><br>"
            "Die Stufen unterscheiden sich in ZWEI Dingen: wie viele "
            "<b>Starthilfe-Ziffern</b> schon feststehen (grün, nicht "
            "änderbar) und welche Technik du zum Lösen brauchst.<br>"
            "<b>Einsteiger</b>: drei Starthilfen, so gewählt, dass "
            "Käfig-Kombinationen und Singles reichen - die Regel der 45 "
            "brauchst du gar nicht.<br>"
            "<b>Leicht</b>: zwei Starthilfen, dazu die Regel der 45, aber "
            "höchstens <b>zweimal</b>.<br>"
            "<b>Mittel</b>: eine Starthilfe, dazu mehrzellige 45 und Locked "
            "Candidates.<br>"
            "<b>Schwer</b>: keine Starthilfe mehr, dafür Subsets und Wings. "
            "Ohne vorgegebene Zahlen streichen die ersten rund zwanzig "
            "Schritte nur Kandidaten, bis die erste Ziffer fällt - das ist "
            "hier normal.<br>"
            "<b>Experte</b>: ebenfalls ohne Starthilfe, die härtesten Muster "
            "(Färbung und darüber hinaus)."
        )
        box.addButton("Alles klar", QMessageBox.AcceptRole)
        box.exec()

    # All note changes go through these three methods, so that each of them ends up in
    # the undo history (pattern from the main game).

    def _setze_notizen(self, zeile, spalte, menge):
        """Sets a cell's notes directly - WITHOUT a history entry."""
        if menge:
            self.notizen[(zeile, spalte)] = set(menge)
        else:
            self.notizen.pop((zeile, spalte), None)
        # setStyleSheet updates the note highlighting (violet); repaint draws the note.
        self.zellen[(zeile, spalte)].setStyleSheet(self._zelle_stil(zeile, spalte))

    def _notiz_umschalten(self, zeile, spalte, ziffer):
        alte = set(self.notizen.get((zeile, spalte), set()))
        neue = set(alte)
        if ziffer in neue:
            neue.discard(ziffer)
        else:
            neue.add(ziffer)
        if self._verlauf_aktiv and alte != neue:
            self.verlauf.append(("notiz", zeile, spalte, alte, neue))
        self._setze_notizen(zeile, spalte, neue)

    def _loesche_notizen(self, zeile, spalte):
        alte = set(self.notizen.get((zeile, spalte), set()))
        if not alte:
            return
        if self._verlauf_aktiv:
            self.verlauf.append(("notiz", zeile, spalte, alte, set()))
        self._setze_notizen(zeile, spalte, set())

    def _on_undo_clicked(self):
        """Takes back the last move - value OR note, depending on the entry."""
        if not self.verlauf:
            self.status_label.setText("Nichts mehr zurückzunehmen.")
            return
        eintrag = self.verlauf.pop()
        self._verlauf_aktiv = False
        if eintrag[0] == "wert":
            _typ, zeile, spalte, alter_wert, _neu = eintrag
            self.zellen[(zeile, spalte)].setText(alter_wert)
            self.letzte_werte[(zeile, spalte)] = alter_wert
        else:                                   # ("notiz", r, c, old, new)
            _typ, zeile, spalte, alte_menge, _neu = eintrag
            self._setze_notizen(zeile, spalte, alte_menge)
        self._verlauf_aktiv = True
        self._aktualisiere_alle_stile()
        self._aktualisiere_ziffer_leiste()

    # -- Game logic -------------------------------------------------------

    def _on_zelle_geaendert(self, zeile, spalte):
        self.status_label.setText("")
        zelle = self.zellen[(zeile, spalte)]
        # Every value change goes into the history (covers typing AND "Aufdecken", both
        # only set the text). The cell's notes are kept on purpose - as in the main
        # game: they are only hidden while a number is in the cell and reappear when it
        # is deleted.
        if self._verlauf_aktiv:
            alter_wert = self.letzte_werte.get((zeile, spalte), "")
            if alter_wert != zelle.text():
                self.verlauf.append(("wert", zeile, spalte, alter_wert, zelle.text()))
                self.letzte_werte[(zeile, spalte)] = zelle.text()
        # Renew the style (clears a check colour/note highlighting of this cell); update
        # the digit bar (grey out completed digits).
        zelle.setStyleSheet(self._zelle_stil(zeile, spalte))
        self._aktualisiere_ziffer_leiste()
        self._pruefe_sieg()

    def _on_notizen_umschalten(self):
        self.notizen_modus = not self.notizen_modus
        self.notizen_button.setText(_mit_tastenkuerzel(
            "Notizen: An" if self.notizen_modus else "Notizen: Aus"))
        self._aktualisiere_modus_buttons()
        self._aktualisiere_stempel_hinweis()

    def _on_maus_modus_umschalten(self):
        self.maus_modus = not self.maus_modus
        self.maus_modus_button.setText(_mit_tastenkuerzel(
            "Maus-Modus: An" if self.maus_modus else "Maus-Modus: Aus"))
        self._aktualisiere_modus_buttons()
        self._aktualisiere_stempel_hinweis()

    def _aktualisiere_modus_buttons(self):
        """
        Colours the toggle buttons violet when active - the same "active" signal as in
        the digit bar.

        IMPORTANT: always set the WHOLE style, not just the background. setStyleSheet
        replaces the stylesheet completely - if it only said "background: …" here,
        font size and padding would be lost, the global padding of 13px from styles.py
        would apply again and the text in the button would be cut off.
        """
        for knopf, aktiv in ((self.notizen_button, self.notizen_modus),
                             (self.maus_modus_button, self.maus_modus)):
            knopf.setStyleSheet(
                "font-size: 18px; padding: 4px;"
                + (" background-color: #4A1A80;" if aktiv else ""))

    # Mouse mode / stamp: the logic is shared in sudoku_widget, so that main game and
    # Killer do not develop apart.
    def _stempel_ziffer(self):
        return stempel_ziffer(self)

    def _aktualisiere_stempel_hinweis(self):
        aktualisiere_stempel_hinweis(self)

    def _zeige_ziffern_popup(self, zelle):
        zeige_ziffern_popup(self, zelle)

    def _on_aufdecken_clicked(self):
        if self.aktives_feld is None:
            self.status_label.setText("Erst eine Zelle wählen, dann Aufdecken.")
            return
        z, s = self.aktives_feld
        if self.zellen[(z, s)].isReadOnly():
            self.status_label.setText("Das ist eine Starthilfe - die steht schon fest.")
            return
        # Remember that this digit was given away (gets its own colour)
        self.aufgedeckt.add(z * 9 + s)
        self.zellen[(z, s)].setText(str(self.loesung[z * 9 + s]))
        self.zellen[(z, s)].setStyleSheet(self._zelle_stil(z, s))

    def _on_pruefen_clicked(self):
        falsch = 0
        for (z, s), zelle in self.zellen.items():
            if zelle.isReadOnly():          # starting digits are not player input
                continue
            if zelle.text():
                richtig = int(zelle.text()) == self.loesung[z * 9 + s]
                zelle.setStyleSheet(self._zelle_stil(z, s)
                                    + f"color: {'#4CAF50' if richtig else '#ff3b3b'};")
                if not richtig:
                    falsch += 1
        self.status_label.setText("Alles korrekt so weit!" if falsch == 0
                                  else f"{falsch} Feld(er) stimmen nicht.")

    def _frage_ja_nein(self, titel, text):
        """
        Confirmation dialog with German buttons (same pattern as in the main game):
        QMessageBox.question would bring Qt's own Yes/No buttons, which are labelled
        in English unless a Qt translation is loaded.
        """
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(titel)
        box.setText(text)
        ja_button = box.addButton("Ja", QMessageBox.YesRole)
        box.addButton("Nein", QMessageBox.NoRole)
        box.exec()
        return box.clickedButton() == ja_button

    def _on_neues_spiel(self):
        if self._frage_ja_nein(
                "Neues Spiel",
                "Wirklich ein neues Rätsel starten? Der aktuelle Fortschritt "
                "geht verloren, falls nicht gespeichert."):
            self.neues_spiel_angefordert.emit()

    def _on_zurueck(self):
        if self._frage_ja_nein(
                "Zurück zum Menü",
                "Wirklich zurück zum Menü? Der aktuelle Fortschritt geht "
                "verloren, falls nicht gespeichert."):
            self.zurueck_geklickt.emit()

    def _on_neu_starten(self):
        if not self._frage_ja_nein(
                "Neu starten",
                "Wirklich das aktuelle Rätsel neu starten? Der aktuelle "
                "Fortschritt geht verloren, falls nicht gespeichert."):
            return
        self.notizen.clear()
        self.hervorgehobene_notiz_ziffern.clear()
        self.markierungen.clear()
        self.markier_farbe = 0
        self.hilfe_hervor = set()
        self.hilfe_board = None      # discard the solving path (the board is about to be new)
        self.aufgedeckt.clear()      # nothing given away any more
        # The helper state is the player's own thinking about the puzzle (like notes and
        # markers) - so "Neu starten" clears it, too.
        self.helfer_zustand.clear()
        self.spiel_gewonnen = False
        self._verlauf_aktiv = False          # clearing itself is not a move
        for (z, s), zelle in self.zellen.items():
            if not zelle.isReadOnly():       # starting digits stay
                zelle.setText("")
        self._verlauf_aktiv = True
        self.verlauf.clear()
        self.letzte_werte.clear()
        self._aktualisiere_alle_stile()
        self._helfer_zeichne()
        self._aktualisiere_ziffer_leiste()
        self._aktualisiere_marker_buttons()
        self.status_label.setText("")
        self.sekunden = 0
        self.timer_label.setText("00:00")
        self.timer.start(1000)

    # -- Saving / loading (same slots as the main game) -------------------

    def aktuelles_board(self):
        return [[int(self.zellen[(z, s)].text() or 0) for s in range(9)]
                for z in range(9)]

    def lade_eingaben(self, eingaben):
        for z in range(9):
            for s in range(9):
                if eingaben[z][s] != 0:
                    self.zellen[(z, s)].setText(str(eingaben[z][s]))

    def lade_notizen(self, notizen_liste):
        for z, s, ziffern in notizen_liste:
            self.notizen[(z, s)] = set(ziffern)
            self.zellen[(z, s)].update()

    def lade_markierungen(self, markierungen_liste):
        for z, s, farbe in markierungen_liste:
            self.markierungen[(z, s)] = farbe
        for zelle in self.zellen.values():
            zelle.update()

    def _on_speichern_clicked(self, slot):
        if os.path.exists(spielstand_pfad(slot)):
            if not self._frage_ja_nein(
                    "Spielstand überschreiben",
                    f"In Slot {slot} liegt bereits ein Spielstand. "
                    "Wirklich überschreiben?"):
                return
        daten = {
            "modus": "killer",
            "stufe": self.stufe,
            "kaefige": [[summe, list(zellen)] for summe, zellen in self.kaefige],
            "loesung": "".join(str(z) for z in self.loesung),
            "vorgaben": "".join(str(v) for v in self.vorgaben),
            "eingaben": self.aktuelles_board(),
            "notizen": [[z, s, sorted(ziffern)]
                        for (z, s), ziffern in self.notizen.items() if ziffern],
            "markierungen": [[z, s, farbe]
                             for (z, s), farbe in self.markierungen.items()],
            # Combination helper per cage (only what the player has touched). The cage
            # index is stable, because the list of cages is saved along and comes back
            # in the same order on loading.
            "helfer": [[kaefig_nr, sorted(zustand["aus"]),
                        [list(kombi) for kombi in sorted(zustand["ab"])]]
                       for kaefig_nr, zustand in sorted(self.helfer_zustand.items())
                       if zustand["aus"] or zustand["ab"]],
            "sekunden": self.sekunden,
        }
        # Write-protected folder, full disk: better a message than a silent failure (in
        # the exe without a console you would see nothing - and believe the game was
        # saved).
        try:
            with open(spielstand_pfad(slot), "w", encoding="utf-8") as datei:
                json.dump(daten, datei)
        except OSError:
            self.status_label.setText(f"Slot {slot} konnte nicht gespeichert werden.")
            return
        self.status_label.setText(f"In Slot {slot} gespeichert.")

    # -- Explain ----------------------------------------------------------

    def _setze_hilfe_hervor(self, zellen):
        self.hilfe_hervor = set(zellen)
        for (z, s), zelle in self.zellen.items():
            zelle.setStyleSheet(self._zelle_stil(z, s))

    def _loesche_hilfe_hervorhebung(self):
        # Called by SudokuFeld on every cell interaction (getattr hook).
        if self.hilfe_hervor:
            self._setze_hilfe_hervor(set())

    def _erster_fehler(self):
        """True if an entered number differs from the solution. Any technique explanation
        would then be misleading (the puzzle is unsolvable from here)."""
        for (z, s), zelle in self.zellen.items():
            if zelle.text() and int(zelle.text()) != self.loesung[z * 9 + s]:
                return True
        return False

    def _on_erklaeren_clicked(self):
        if self.hilfe_dialog is None:
            self._baue_hilfe_dialog()
        self.hilfe_dialog.show()
        self.hilfe_dialog.raise_()
        if self._erster_fehler():
            self._hilfe_fehlermeldung()
            return
        # On opening, continue where you were (see _hilfe_sync_board)
        self._hilfe_sync_board()
        self._hilfe_zeige()

    def _baue_hilfe_dialog(self):
        self.hilfe_dialog = QDialog(self)
        self.hilfe_dialog.setWindowTitle("Erklären")
        self.hilfe_dialog.setModal(False)   # look at the grid while thinking
        self.hilfe_dialog.resize(480, 460)
        lay = QVBoxLayout()

        # Small "?" in the top right: toggles the short guide (same UX as in the main
        # game and on the phone - the step comes at once, the guide only on request).
        kopf = QHBoxLayout()
        kopf.addStretch()
        info = QPushButton("?")
        info.setFixedSize(28, 28)
        info.setToolTip("Was zeigen die Knöpfe?")
        info.setStyleSheet("padding: 2px; color: #999999; border-color: #999999;")
        info.clicked.connect(self._zeige_hilfe_intro)
        kopf.addWidget(info)
        lay.addLayout(kopf)

        # QTextEdit instead of QLabel: the short guide is long, a label could not scroll
        # and would bloat the dialog.
        self.hilfe_ansicht = QTextEdit()
        self.hilfe_ansicht.setReadOnly(True)
        self.hilfe_ansicht.setMinimumHeight(170)
        self.hilfe_ansicht.setStyleSheet(
            "font-size: 16px; background-color: #1a1a1a; color: #e6e6e6;")
        # Stretch factor 1: the text gets all additional space. Without it the four
        # button rows (global QSS: 21px + 13px padding) eat almost the whole dialog, and
        # the answer could only be read by scrolling.
        lay.addWidget(self.hilfe_ansicht, 1)

        # Separate, smaller button font - the dialog has four rows of them, with the
        # large decorative font less than 100px would remain for the text.
        knopf_stil = "font-size: 16px; padding: 6px;"

        knoepfe = QHBoxLayout()
        self.hilfe_zurueck_btn = QPushButton("Zurück")
        self.hilfe_zurueck_btn.clicked.connect(self._hilfe_zurueck)
        self.hilfe_weiter_btn = QPushButton("Weiter")
        self.hilfe_weiter_btn.clicked.connect(self._hilfe_weiter)
        knoepfe.addWidget(self.hilfe_zurueck_btn)
        knoepfe.addWidget(self.hilfe_weiter_btn)
        lay.addLayout(knoepfe)

        self.hilfe_mehr_btn = QPushButton("Mehr verraten")
        self.hilfe_mehr_btn.clicked.connect(self._hilfe_mehr)
        lay.addWidget(self.hilfe_mehr_btn)

        schliessen = QPushButton("Schließen")
        # Deliberately do NOT clear the marking in the grid - it stays until the
        # player's next action in the grid (as in the main game).
        schliessen.clicked.connect(self.hilfe_dialog.hide)
        lay.addWidget(schliessen)

        for knopf in (self.hilfe_zurueck_btn, self.hilfe_weiter_btn,
                      self.hilfe_mehr_btn, schliessen):
            knopf.setStyleSheet(knopf_stil)

        self.hilfe_dialog.setLayout(lay)

    def _zeige_hilfe_intro(self):
        """Toggle: short guide on - clicking again leads back to the step."""
        if self.hilfe_ansicht.toPlainText() == self.HILFE_INTRO:
            self._hilfe_zeige()
        else:
            self.hilfe_ansicht.setPlainText(self.HILFE_INTRO)

    def _hilfe_fehlermeldung(self):
        self.hilfe_schritt = None
        self.hilfe_board = None      # compute afresh after the correction
        self._setze_hilfe_hervor(set())
        self.hilfe_ansicht.setPlainText(
            "Da stimmt etwas nicht - eine eingetragene Zahl weicht von der "
            "Lösung ab. Mit „Prüfen“ findest du die falschen Felder.")
        for knopf in (self.hilfe_mehr_btn, self.hilfe_zurueck_btn,
                      self.hilfe_weiter_btn):
            knopf.setEnabled(False)

    def _hilfe_sync_board(self):
        """
        Recomputes the solving path ONLY if the entered numbers have changed since
        last time - then from the start (step 1). Otherwise the index stays, so
        "Erklären" (Explain) continues where you were. This is especially important in
        Killer: a puzzle quickly has over a hundred steps, and closing the dialog used
        to cost the whole path. Returns True if it was recomputed.
        """
        stand = tuple(int(self.zellen[(i // 9, i % 9)].text() or 0)
                      for i in range(81))
        if self.hilfe_board == stand:
            return False
        self.hilfe_board = stand
        self.hilfe_schritte = benote_killer_schritte(self.kaefige, list(stand))
        self.hilfe_index = 0
        return True

    def _hilfe_ort(self, zellen):
        """"Where?" text from the affected cells. Killer eliminations often hit many
        cells at once - then name only the first six plus the total (ALL of them are
        marked in the grid anyway)."""
        namen = [f"Z{i // 9 + 1}S{i % 9 + 1}" for i in sorted(zellen)]
        if not namen:
            return "das ganze Gitter"
        if len(namen) > 6:
            return ", ".join(namen[:6]) + f" … ({len(namen)} Felder)"
        return ", ".join(namen)

    def _hilfe_zeige(self):
        self.hilfe_stufe = 1
        n = len(self.hilfe_schritte)
        if n == 0:
            self.hilfe_schritt = None
            self.hilfe_ansicht.setPlainText(
                "Von hier aus finden unsere Techniken keinen weiteren logischen "
                "Schritt. (Bei „Experte“ kann das vorkommen - dann hilft "
                "„Aufdecken“.)")
            self._setze_hilfe_hervor(set())
            for knopf in (self.hilfe_mehr_btn, self.hilfe_zurueck_btn,
                          self.hilfe_weiter_btn):
                knopf.setEnabled(False)
            return
        self.hilfe_index = max(0, min(self.hilfe_index, n - 1))
        self.hilfe_schritt = self.hilfe_schritte[self.hilfe_index]
        self._setze_hilfe_hervor(self.hilfe_schritt[1])
        self.hilfe_mehr_btn.setEnabled(True)
        self._zeige_hilfe_stufe()
        self.hilfe_zurueck_btn.setEnabled(self.hilfe_index > 0)
        self.hilfe_weiter_btn.setEnabled(self.hilfe_index < n - 1)

    def _zeige_hilfe_stufe(self):
        """Staged reveal as in the main game: where -> technique -> answer."""
        name, zellen, text = self.hilfe_schritt
        # The solver text starts with "<technique>: ..." - for the staging the name must
        # go, otherwise the technique would already be visible in stage 1.
        aufloesung = text[len(name) + 2:] if text.startswith(name + ": ") else text
        zeilen = [f"Schritt {self.hilfe_index + 1} von {len(self.hilfe_schritte)}",
                  "",
                  f"Schau auf: {self._hilfe_ort(zellen)}"]
        if self.hilfe_stufe >= 2:
            zeilen.append(f"Technik: {name}")
        if self.hilfe_stufe >= 3:
            zeilen.append(f"Auflösung: {aufloesung}")
            # Most Killer steps only eliminate candidates - without this note you wonder
            # why nothing happens on the board.
            if "entfällt in" in text:
                zeilen += ["",
                           "(Streicht nur Kandidaten - füllt keine Zelle. "
                           "Mit „Weiter“ zum nächsten Schritt.)"]
        else:
            zeilen += ["", "(„Mehr verraten“ für die nächste Stufe)"]
        self.hilfe_ansicht.setPlainText("\n".join(zeilen))

    def _hilfe_mehr(self):
        if self.hilfe_schritt is None:
            return
        if self.hilfe_stufe < 3:
            self.hilfe_stufe += 1
            self._zeige_hilfe_stufe()
        self.hilfe_mehr_btn.setEnabled(self.hilfe_stufe < 3)

    def _hilfe_weiter(self):
        if self._erster_fehler():
            self._hilfe_fehlermeldung()
            return
        # If the board has changed, the path is new anyway (from step 1); otherwise one
        # step further.
        if not self._hilfe_sync_board():
            self.hilfe_index = min(self.hilfe_index + 1,
                                   max(0, len(self.hilfe_schritte) - 1))
        self._hilfe_zeige()

    def _hilfe_zurueck(self):
        if self._erster_fehler():
            self._hilfe_fehlermeldung()
            return
        if not self._hilfe_sync_board():
            self.hilfe_index = max(0, self.hilfe_index - 1)
        self._hilfe_zeige()

    def _pruefe_sieg(self):
        if self.spiel_gewonnen:
            return
        for (z, s), zelle in self.zellen.items():
            if not zelle.text() or int(zelle.text()) != self.loesung[z * 9 + s]:
                return
        self.spiel_gewonnen = True
        self.timer.stop()
        self.status_label.setText("🤘 Gelöst!")
        # As in the main game: a win is celebrated, not just noted in the status line.
        # spiel_gewonnen prevents the message from appearing several times (every
        # further cell change calls _pruefe_sieg again).
        QMessageBox.information(
            self, "Geschafft!",
            f"Killer-Rätsel gelöst in {self.sekunden // 60:02d}:"
            f"{self.sekunden % 60:02d}! 🤘")

    # -- Timer / scaling --------------------------------------------------

    def _tick(self):
        self.sekunden += 1
        self.timer_label.setText(f"{self.sekunden // 60:02d}:{self.sekunden % 60:02d}")

    def showEvent(self, event):
        super().showEvent(event)
        mitte = self.zellen.get((4, 4))
        if mitte is not None:
            mitte.setFocus()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._skaliere()

    def _skaliere(self):
        if not hasattr(self, "gitter_container"):
            return
        # Height reserve = everything above/below the grid in the MIDDLE COLUMN: header
        # + timer + status + note digit bar (label + buttons) + spacing. The buttons no
        # longer count, since they are at the side - so the grid may be correspondingly
        # larger. Rather a bit generous than overlapping. Width: one panel on the left,
        # one on the right.
        z = min((self.width() - 60 - 2 * PANEL_BREITE) // 9,
                (self.height() - 245) // 9)
        z = max(self.ZELL_MIN, min(z, self.ZELL_MAX))
        if z == self.zellgroesse:
            return
        self.zellgroesse = z
        self.gitter_container.setFixedSize(9 * z, 9 * z)
        # Button panel as tall as the grid -> the stretches inside distribute the
        # buttons between top and bottom edge. Minimum height instead of a fixed one: if
        # the grid height is not enough for all buttons (very small window), the panel
        # may get taller instead of cutting them off.
        if hasattr(self, "bedien_panel"):
            self.bedien_panel.setMinimumHeight(9 * z)
        if hasattr(self, "leisten_knoepfe"):
            self._skaliere_ziffernleiste()
            self._aktualisiere_ziffer_leiste()   # update the style (padding!)
            self._aktualisiere_marker_buttons()
        for (zz, ss), zelle in self.zellen.items():
            zelle.setFixedSize(z, z)
            zelle.setStyleSheet(self._zelle_stil(zz, ss))
