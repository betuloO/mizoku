import json
import os

from PySide6.QtWidgets import (
    QWidget,
    QGridLayout,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QLabel,
    QMessageBox,
    QDialog,
    QTextEdit,
)
from PySide6.QtGui import QIntValidator, QPainter, QColor, QFont, QPen
from PySide6.QtCore import Qt, Signal, QTimer, QRect, QPoint

from hintergrund_widget import HintergrundWidget
from technik_solver import benote
from raetsel_pool import LIVE_ZUSATZ, MEISTER_TECHNIKEN


from pfade import speicher_pfad


def spielstand_pfad(slot):
    return speicher_pfad(f"spielstand_{slot}.json")


def _mit_tastenkuerzel(text, buchstabe=None):
    """
    Permanently underlines the shortcut letter of a button text (not only while Alt is
    held, as with Qt's "&" mnemonic), as a hint at the keyboard shortcut of the same
    name. Uses the Unicode combining character "combining low line" (U+0332). Without
    `buchstabe` the first letter is marked, otherwise its first occurrence (e.g. the
    "z" in "Merkzettel" for the shortcut Z).
    """
    position = 0 if buchstabe is None else max(0, text.find(buchstabe))
    return text[:position + 1] + "̲" + text[position + 1:]


# Colours of the 2 manual cell markers - earthy/muted, as on the phone (sienna + slate
# blue-grey), deliberately away from green/red/teal/violet.
MARKER_FARBEN = {1: "#a0522d", 2: "#5f7d8c"}

# Width of the two panels left and right of the grid (workbench layout). Also used by
# the Killer mode, so that both screens are equally wide.
PANEL_BREITE = 240


# --- Mouse mode / stamp: used by SudokuWidget AND KillerWidget -------------
#
# Deliberately free functions with the game widget as first parameter instead of
# methods: both classes have the same attributes (notizen_modus, zellen, zellgroesse,
# hervorgehobene_notiz_ziffern) and the same note methods, but no common base class for
# the game. This way the logic exists ONCE - a change to the stamping immediately takes
# effect in both screens.

def stempel_ziffer(spiel):
    """
    The active stamp digit in mouse mode, otherwise None: mouse mode ON, notes ON and
    exactly ONE digit highlighted in the bar. Needs no state of its own - the stamp
    simply is "the one highlighted digit" (so highlighting several still works, it
    just does not stamp).
    """
    if (spiel.maus_modus and spiel.notizen_modus
            and len(spiel.hervorgehobene_notiz_ziffern) == 1):
        return next(iter(spiel.hervorgehobene_notiz_ziffern))
    return None


def aktualisiere_stempel_hinweis(spiel):
    """Shows the stamp above the digit bar as soon as it is active."""
    ziffer = stempel_ziffer(spiel)
    if ziffer is not None:
        spiel.ziffer_leiste_label.setText(
            f"Stempel {ziffer}: leere Felder anklicken")
    else:
        spiel.ziffer_leiste_label.setText("Notiz-Ziffer hervorheben:")


def zeige_ziffern_popup(spiel, zelle):
    """Small 3x3 digit pad below the clicked cell (mouse mode)."""
    # Stamp mode: notes on + exactly ONE digit highlighted in the bar -> clicking an
    # EMPTY cell sets/removes this note directly, without a popup (one click per cell).
    # Filled cells still open the popup (change the value). Only in mouse mode, because
    # only then does this function run.
    stempel = stempel_ziffer(spiel)
    if stempel is not None and zelle.text() == "" and not zelle.isReadOnly():
        spiel._notiz_umschalten(zelle.zeile, zelle.spalte, stempel)
        return

    # With notes mode active AND an empty cell, the popup digits should toggle notes
    # just like the keyboard does, instead of setting the real value (see the
    # notizen_aktiv logic in SudokuFeld.keyPressEvent).
    notizen_ziel = spiel.notizen_modus and zelle.text() == ""

    popup = QWidget(spiel, Qt.Popup)
    popup.setStyleSheet("background-color: #1a1a1a; border: 3px solid #4CAF50;")
    layout = QGridLayout(popup)
    layout.setSpacing(4)
    layout.setContentsMargins(8, 8, 8, 8)

    def waehle(ziffer):
        if notizen_ziel:
            if ziffer == 0:
                spiel._loesche_notizen(zelle.zeile, zelle.spalte)
            else:
                spiel._notiz_umschalten(zelle.zeile, zelle.spalte, ziffer)
        elif not zelle.isReadOnly():
            zelle.setText(str(ziffer) if ziffer else "")
        popup.close()

    faktor = spiel.zellgroesse / 59
    for ziffer in range(1, 10):
        ziffer_button = QPushButton(str(ziffer))
        ziffer_button.setFixedSize(int(46 * faktor), int(46 * faktor))
        # Override the padding: with such small fixed buttons the global QPushButton
        # padding (13px) hardly leaves room for the digit - the result looked like
        # mangled/wrong characters (not a font problem, purely a lack of space).
        ziffer_button.setStyleSheet(f"font-size: {int(18 * faktor)}px; padding: 2px;")
        ziffer_button.clicked.connect(lambda checked=False, z=ziffer: waehle(z))
        zeile_i, spalte_i = divmod(ziffer - 1, 3)
        layout.addWidget(ziffer_button, zeile_i, spalte_i)

    leeren_button = QPushButton("Leeren")
    leeren_button.clicked.connect(lambda checked=False: waehle(0))
    layout.addWidget(leeren_button, 3, 0, 1, 3)

    popup.move(zelle.mapToGlobal(zelle.rect().bottomLeft()))
    popup.show()


class MerkzettelFeld(QTextEdit):
    """
    The text field of the notepad panel. The only addition to QTextEdit: Escape
    returns the keyboard focus to the grid. Without it you would be stuck after
    writing - digits and arrow keys would keep going into the text, and you would have
    to click a cell first.
    """

    def __init__(self, spiel_widget):
        super().__init__()
        self.spiel_widget = spiel_widget

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.spiel_widget.fokussiere_gitter()
            return
        super().keyPressEvent(event)


class SudokuFeld(QLineEdit):
    """A single input cell that tells its 'parent' component when it is clicked."""

    def __init__(self, zeile, spalte, eltern_widget):
        super().__init__()
        self.zeile = zeile
        self.spalte = spalte
        self.eltern_widget = eltern_widget

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.eltern_widget.aktives_feld = (self.zeile, self.spalte)
        self.eltern_widget._aktualisiere_alle_stile()

    def mousePressEvent(self, event):
        # Colour marker mode first: if a marker colour is active, a left click
        # sets/removes this cell's colour frame INSTEAD of focusing it for typing. Works
        # on EVERY cell (including givens) - pure annotation. getattr, because
        # EingabeWidget does not know these attributes.
        if event.button() == Qt.LeftButton and getattr(self.eltern_widget, "markier_farbe", 0):
            loeschen = getattr(self.eltern_widget, "_loesche_hilfe_hervorhebung", None)
            if loeschen is not None:
                loeschen()
            markieren = getattr(self.eltern_widget, "_zelle_markieren", None)
            if markieren is not None:
                markieren(self.zeile, self.spalte)
                return

        super().mousePressEvent(event)

        # Clicking a cell is the "next action" -> the help marking, which stays after
        # the explanation is closed, is now cleared.
        loeschen = getattr(self.eltern_widget, "_loesche_hilfe_hervorhebung", None)
        if loeschen is not None:
            loeschen()

        if event.button() != Qt.LeftButton or self.isReadOnly():
            return

        if getattr(self.eltern_widget, "maus_modus", False):
            zeige_popup = getattr(self.eltern_widget, "_zeige_ziffern_popup", None)
            if zeige_popup is not None:
                zeige_popup(self)

    def keyPressEvent(self, event):
        # Every key press in the grid (navigation, digit, shortcut) clears the help
        # marking; with shortcut E, Explain sets it anew.
        loeschen = getattr(self.eltern_widget, "_loesche_hilfe_hervorhebung", None)
        if loeschen is not None:
            loeschen()

        bewegungen = {
            Qt.Key_Up: (-1, 0),
            Qt.Key_Down: (1, 0),
            Qt.Key_Left: (0, -1),
            Qt.Key_Right: (0, 1),
        }

        if event.key() in bewegungen:
            dz, ds = bewegungen[event.key()]
            ziel = self.eltern_widget.zellen.get((self.zeile + dz, self.spalte + ds))
            if ziel is not None:
                ziel.setFocus()
                ziel.selectAll()
            return

        tastenkuerzel = {
            Qt.Key_A: "_on_aufdecken_clicked",
            Qt.Key_P: "_on_pruefen_clicked",
            Qt.Key_N: "_on_notizen_umschalten",
            Qt.Key_U: "_on_undo_clicked",
            Qt.Key_M: "_on_maus_modus_umschalten",
            Qt.Key_Z: "_on_merkzettel_clicked",
            Qt.Key_E: "_on_erklaeren_clicked",
        }
        if event.key() in tastenkuerzel:
            aktion = getattr(self.eltern_widget, tastenkuerzel[event.key()], None)
            if aktion is not None:
                aktion()
            return

        # Detect Shift+digit: while Shift is held, event.key() returns the symbol
        # produced by the keyboard layout (e.g. "!" instead of "1"), NOT
        # Qt.Key_1..Key_9. The native virtual key code (VK_1..VK_9 = 0x31..0x39),
        # however, is independent of the layout and always matches the physical digit
        # key.
        nativer_code = event.nativeVirtualKey()
        if event.modifiers() & Qt.ShiftModifier and 0x31 <= nativer_code <= 0x39:
            ziffer = nativer_code - 0x30
            aktion = getattr(self.eltern_widget, "_on_ziffer_hervorheben", None)
            if aktion is not None:
                aktion(ziffer)
            return

        notizen_aktiv = self.eltern_widget.notizen_modus and not self.isReadOnly() and self.text() == ""

        if notizen_aktiv and event.key() in (Qt.Key_Backspace, Qt.Key_Delete):
            loeschen = getattr(self.eltern_widget, "_loesche_notizen", None)
            if loeschen is not None:
                loeschen(self.zeile, self.spalte)
            return

        text = event.text()
        if notizen_aktiv and text != "" and text in "123456789":
            umschalten = getattr(self.eltern_widget, "_notiz_umschalten", None)
            if umschalten is not None:
                umschalten(self.zeile, self.spalte, int(text))
            return

        super().keyPressEvent(event)

    def _notiz_bereich(self, rect):
        """
        Area in which the 3x3 note raster is drawn - in the main game the whole cell.
        Only here as a hook for subclasses: KillerFeld can keep a strip free at the
        top, so that the cage sum does not land on note digit 1.
        """
        return rect

    def paintEvent(self, event):
        super().paintEvent(event)

        # Manual colour marker: thin frame INSIDE the cell, but ONLY while its colour is
        # active (as on the phone - only one colour visible at a time). Before the notes
        # branch, so that the frame also shows on filled cells. getattr because of
        # EingabeWidget.
        farbe_nr = getattr(self.eltern_widget, "markier_farbe", 0)
        markierungen = getattr(self.eltern_widget, "markierungen", None)
        if farbe_nr and markierungen and markierungen.get((self.zeile, self.spalte)) == farbe_nr:
            maler = QPainter(self)
            stift = QPen(QColor(MARKER_FARBEN[farbe_nr]))
            stift.setWidth(3)
            maler.setPen(stift)
            maler.drawRect(self.rect().adjusted(2, 2, -3, -3))
            maler.end()

        if self.text() != "":
            return

        notizen = self.eltern_widget.notizen.get((self.zeile, self.spalte))
        if not notizen:
            return

        painter = QPainter(self)
        painter.setPen(QColor("#999999"))
        schrift = QFont(self.font())
        # Note font proportional to the cell size (9pt at a 59px cell)
        schrift.setPointSize(max(6, int(self.height() * 9 / 59)))
        painter.setFont(schrift)

        rect = self._notiz_bereich(self.rect())
        sub_breite = rect.width() / 3
        sub_hoehe = rect.height() / 3

        for ziffer in notizen:
            index = ziffer - 1
            spalte_index = index % 3
            zeile_index = index // 3

            sub_rect = QRect(
                int(rect.x() + spalte_index * sub_breite),
                int(rect.y() + zeile_index * sub_hoehe),
                int(sub_breite),
                int(sub_hoehe),
            )
            painter.drawText(sub_rect, Qt.AlignCenter, str(ziffer))


class SudokuWidget(HintergrundWidget):
    zurueck_geklickt = Signal()
    neues_spiel_angefordert = Signal()

    # Short guide in the help window (behind the "?" in the top right).
    HILFE_INTRO = (
        "„Weiter“ und „Zurück“ blättern durch den Lösungsweg ab dem "
        "aktuellen Stand.\n"
        "Jeder Schritt zeigt zuerst, WO es weitergeht; „Mehr verraten“ "
        "enthüllt dann die Technik und die vollständige Auflösung.\n\n"
        "So arbeitet „Erklären“: Ausgehend vom aktuellen Brettstand sucht es "
        "den schnellsten Lösungsweg bis zum (aktuellen) Ende - mit benannten "
        "Techniken, von leicht nach schwer, nie durch Raten: Einzelfelder, "
        "Locked Candidates, Paare/Tripel, X-Wing, XY-Wing, Färbung, Fische, "
        "Ketten, bis hin zu AIC/ALS.\n\n"
        "Grenzen: Fast jeder Schritt wird erklärt - auch die härtesten Muster "
        "(AIC/ALS, Into the Pit „Meister“). Bei diesen markieren wir die "
        "beteiligten Zellen und sagen, WAS entfällt (z. B. „4 entfällt in Z1S9 "
        "durch AIC“), gehen aber nicht ins tiefe „warum“. Nur bei „Experte“ "
        "(jenseits unserer Techniken) kommt „Erklären“ schließlich nicht mehr "
        "weiter - dann hilft der „Aufdecken“-Knopf.\n\n"
        "Wichtig: „Erklären“ rechnet die Kandidaten selbst aus den gesetzten "
        "Zahlen aus (deine eigenen Notizen liest es nicht mit) und berechnet "
        "daraus den kompletten Lösungsweg. „Weiter“/„Zurück“ blättern durch "
        "diesen Weg. NEU berechnet wird er erst, wenn du eine Ziffer einträgst "
        "oder löschst - dann kann ein anderer Weg entstehen. Ein Schritt, der "
        "nur Kandidaten/Notizen streicht, ändert die Zahlen NICHT: Schließen "
        "und erneutes Öffnen zeigt deshalb wieder denselben Schritt, nicht den "
        "nächsten - zum Weiterkommen drücke „Weiter“."
    )

    def __init__(self, board, loesung, bild_pfad="assets/images/Metal2.jpg",
                 start_sekunden=0, pit_hinweis=None):
        super().__init__(bild_pfad)

        self.zellen = {}
        self.aktives_feld = None
        self.loesung = loesung
        self.original_board = board
        # Pre-baked name hint for Meister puzzles (Into the Pit VI): which hard
        # technique (AIC/ALS) is needed. Explain shows it when it gets stuck instead of
        # guiding step by step (see _hilfe_zeige_index). None for all other puzzles.
        self.pit_hinweis = pit_hinweis
        self.zell_status = {}
        self.notizen = {}
        self.notizen_modus = False
        self.maus_modus = False
        self.hervorgehobene_notiz_ziffern = set()
        # Manual colour marker (as on the phone): markier_farbe = active colour (0 =
        # off, otherwise 1..2), markierungen maps (row, column) to the colour number.
        # SudokuFeld.paintEvent shows the frames, but only for the currently active
        # colour. Saved along with the game.
        self.markier_farbe = 0
        self.markierungen = {}
        self.sekunden = start_sekunden
        self.spiel_gewonnen = False

        # Undo history: list of typed entries - ("wert", row, column, old, new) for
        # values and ("notiz", row, column, old, new) for notes. letzte_werte remembers
        # the last known value per cell, so that _on_zelle_geaendert knows the "old"
        # value (textChanged only supplies the new one). _verlauf_aktiv is briefly set
        # to False while an undo step is applied, so that the reset itself creates no
        # new entry.
        self.verlauf = []
        self.letzte_werte = {}
        self._verlauf_aktiv = True

        # Free-text notepad (e.g. ideas for solving); belongs to the puzzle and is
        # therefore saved in the slots along with it. It is a panel to the right of the
        # grid (formerly a window of its own behind a button) - merkzettel_feld is set
        # in _baue_merkzettel_panel.
        self.merkzettel_text = ""
        self.merkzettel_feld = None

        # Help window (technique explanation): created on the first click on "Erklären".
        # _hilfe_schritt holds the step currently shown in stages (tier, name, where,
        # text), _hilfe_stufe the reveal stage (1 = only where, 2 = + technique, 3 = +
        # answer).
        self.hilfe_dialog = None
        self.hilfe_ansicht = None
        self.hilfe_mehr_button = None
        self._hilfe_schritt = None
        self._hilfe_stufe = 0
        # Cells (row, column) the current help step highlights in the grid ("where?").
        # Evaluated in _zelle_stil.
        self.hilfe_hervorhebung = set()
        # The solving path for the current board, computed ONCE, which "Weiter" steps
        # through by index (so that eliminations, which do not change the board, move on
        # instead of repeating). hilfe_board = the board the path applies to (recomputed
        # as soon as the board changes).
        self.hilfe_schritte = []
        self.hilfe_index = 0
        self.hilfe_board = None
        self.hilfe_geloest = False

        # Base cell size; recalculated from the window size in _skaliere() whenever the
        # window is resized.
        self.zellgroesse = 59

        self._baue_oberflaeche(board)
        self._starte_timer()

    def showEvent(self, event):
        """
        Focuses the middle cell when shown, so that you can navigate with the arrow
        keys right away. IMPORTANT: this has to happen here and NOT in the constructor
        - there the widget is not part of the window yet (setCentralWidget only comes
        later), and a focus request of a widget without a window gets lost. The cell
        did look focused (QLineEdit paints its selection even without focus), but the
        arrow keys ended up elsewhere.
        """
        super().showEvent(event)
        self.fokussiere_gitter()

    def fokussiere_gitter(self):
        """Keyboard focus back to the grid (last selected cell, otherwise the middle).
        Called when shown, after "Neu starten" and from the notepad through Escape."""
        zelle = self.zellen.get(self.aktives_feld) or self.zellen[(4, 4)]
        zelle.setFocus()
        zelle.selectAll()

    def _baue_oberflaeche(self, board):
        """
        WORKBENCH layout (adopted from the Killer mode): [buttons] [grid] [notepad] in
        ONE horizontal row, the whole block centred as a unit. The three rows of
        buttons used to be below the grid - on a 16:9 monitor height is scarce and
        width plentiful, there they squeezed the grid for no reason.

        The stretches are on the OUTSIDE. If they were between the columns, the panels
        would be pushed to the window edges: the wider the monitor, the longer the way
        from cell to button.
        """
        spalte = QVBoxLayout()
        # Stretch at the top AND bottom -> the workbench is vertically centred instead
        # of sticking to the top and leaving a hole at the bottom.
        spalte.addStretch(1)

        self.timer_label = QLabel(self._formatiere_zeit())
        self.timer_label.setAlignment(Qt.AlignCenter)
        self.timer_label.setStyleSheet("background: transparent; font-size: 23px; color: #4CAF50;")
        spalte.addWidget(self.timer_label)

        # Status line (pattern from the Killer screen): short feedback that does not
        # deserve a window of its own - "saved", the result of "Prüfen" (check),
        # "nothing left to undo". Saving, for example, used to be completely silent, you
        # did not know whether it had worked. It is cleared on the next cell change.
        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet(
            "background: transparent; font-size: 16px; color: #cccccc;")
        spalte.addWidget(self.status_label)

        # Hint line and digit bar sit above the grid but should be exactly as wide as
        # the GRID - so they get the same offset on the left and right as the two
        # panels. Otherwise they would be centred over the whole workbench instead of
        # over the puzzle.
        versatz = PANEL_BREITE + 16

        beschriftung_zeile = QHBoxLayout()
        beschriftung_zeile.addSpacing(versatz)
        self.ziffer_leiste_label = QLabel("Notiz-Ziffer hervorheben:")
        self.ziffer_leiste_label.setAlignment(Qt.AlignCenter)
        self.ziffer_leiste_label.setStyleSheet("background: transparent; font-size: 14px; color: #999999;")
        beschriftung_zeile.addWidget(self.ziffer_leiste_label, 1)
        beschriftung_zeile.addSpacing(versatz)
        spalte.addLayout(beschriftung_zeile)

        self.ziffer_leiste_buttons = {}
        for ziffer in range(1, 10):
            ziffer_leiste_button = QPushButton(str(ziffer))
            ziffer_leiste_button.clicked.connect(
                lambda checked=False, z=ziffer: self._on_ziffer_hervorheben(z)
            )
            self.ziffer_leiste_buttons[ziffer] = ziffer_leiste_button

        # Two colour marker buttons (manual cell marking, as on the phone). In the same
        # row as the note digits. A click selects the colour (again = off); after that a
        # click into the grid marks (see SudokuFeld.mousePressEvent). Frames are only
        # visible while active.
        self.marker_buttons = {}
        for farbe in (1, 2):
            marker_button = QPushButton()
            marker_button.setToolTip(f"Markierfarbe {farbe}")
            marker_button.clicked.connect(
                lambda checked=False, f=farbe: self._on_markier_farbe_clicked(f)
            )
            self.marker_buttons[farbe] = marker_button

        # Small "?" at the end of the bar opens the short guide. Set apart in grey, so
        # that it does not look like a tenth note digit.
        self.anleitung_button = QPushButton("?")
        self.anleitung_button.setToolTip("Anleitung anzeigen")
        self.anleitung_button.clicked.connect(self._on_anleitung_clicked)

        # The bar spans the WIDTH OF THE GRID: a stretch between any two buttons, the
        # panel offset outside. This aligns the "1" with the left and the "?" with the
        # right edge of the grid, and when enlarging the window the row gets airier
        # instead of merely wider. The button size follows the cell size through
        # _skaliere_ziffernleiste (a fixed 40px looked tiny above a large grid).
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
        spalte.addLayout(ziffer_leiste)

        self._skaliere_ziffernleiste()
        self._aktualisiere_marker_buttons()
        self._aktualisiere_ziffer_leiste()

        gitter_layout = self._baue_gitter(board)

        self.gitter_container = QWidget()
        self.gitter_container.setLayout(gitter_layout)
        self.gitter_container.setFixedSize(9 * self.zellgroesse, 9 * self.zellgroesse)

        # THE ROW: buttons | grid | notepad, all aligned at the top. Because they are in
        # ONE horizontal row, the top edge of both panels automatically lines up with
        # the top edge of the grid - that is the line holding everything together. In
        # _skaliere the button panel gets the grid height as its minimum height, then
        # the bottom edge lines up, too.
        spalte.addSpacing(12)
        reihe = QHBoxLayout()
        reihe.setSpacing(16)
        reihe.addWidget(self._baue_bedien_panel(), 0, Qt.AlignTop)
        reihe.addWidget(self.gitter_container, 0, Qt.AlignTop)
        # The notepad DELIBERATELY gets no AlignTop: this way it fills the height of the
        # row. In the smallest window the button column is taller than the grid - a
        # top-aligned notepad would then end halfway down and the block would look
        # crooked. It lines up at the top anyway.
        reihe.addWidget(self._baue_merkzettel_panel())
        spalte.addLayout(reihe)

        spalte.addStretch(1)   # Counterpart of the stretch at the top

        aussen = QHBoxLayout()
        aussen.setContentsMargins(8, 4, 8, 4)
        aussen.addStretch(1)
        aussen.addLayout(spalte)
        aussen.addStretch(1)
        self.setLayout(aussen)

        # No button may take the focus away from the keyboard: after a click on e.g.
        # "Prüfen", arrow keys and shortcuts should keep working in the grid without
        # having to click a cell first. (Must come AFTER setLayout - only that turns the
        # buttons into child widgets that findChildren finds.)
        for button in self.findChildren(QPushButton):
            button.setFocusPolicy(Qt.NoFocus)

        # Now that the givens are in the grid, update the counts in the bar (while the
        # givens were set, textChanged was not connected yet, so the early call above
        # only saw empty cells)
        self._aktualisiere_ziffer_leiste()

    def _baue_bedien_panel(self):
        """
        All buttons in ONE column to the left of the grid, in three groups: actions
        (loud), saving and game (quiet). This way the eye finds the game actions at
        once instead of wandering through twelve equally loud buttons.
        """
        panel = QWidget()
        panel.setObjectName("bedienPanel")
        panel.setFixedWidth(PANEL_BREITE)
        panel.setStyleSheet("#bedienPanel { background: rgba(0,0,0,0.55); "
                            "border: 1px solid #333333; border-radius: 6px; }")
        lay = QVBoxLayout()
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(5)

        def knopf(text, aktion, leise=False):
            """`leise` (quiet) = rarely needed: smaller, thinner border, muted.

            The height is a RANGE, not a fixed value: on a tall grid the buttons grow
            up to the cap, only the rest goes into the gaps. For this EVERY button
            needs stretch factor 1 - otherwise the stretches between the groups
            swallow all the space. The font size MUST go into the stylesheet: a value
            set by setFont is overruled by the global QSS from styles.py.
            """
            b = QPushButton(text)
            b.setMinimumHeight(28 if leise else 38)
            b.setMaximumHeight(44 if leise else 56)
            b.setStyleSheet(
                "font-size: 14px; padding: 2px; color: #8aa98c; "
                "border: 1px solid #3d6640;" if leise
                else "font-size: 18px; padding: 4px;")
            b.clicked.connect(aktion)
            lay.addWidget(b, 1)
            return b

        def ueberschrift(text, oben=8):
            lay.addSpacing(oben)
            label = QLabel(text)
            label.setStyleSheet(
                "background: transparent; font-size: 11px; color: #7d867e; "
                "letter-spacing: 1px;")
            lay.addWidget(label)

        ueberschrift("AKTIONEN", 0)
        knopf(_mit_tastenkuerzel("Aufdecken"), self._on_aufdecken_clicked)
        knopf(_mit_tastenkuerzel("Prüfen"), self._on_pruefen_clicked)
        self.notizen_button = knopf(_mit_tastenkuerzel("Notizen: Aus"),
                                    self._on_notizen_umschalten)
        knopf(_mit_tastenkuerzel("Undo"), self._on_undo_clicked)
        self.maus_modus_button = knopf(_mit_tastenkuerzel("Maus-Modus: Aus"),
                                       self._on_maus_modus_umschalten)
        knopf(_mit_tastenkuerzel("Erklären"), self._on_erklaeren_clicked)
        # Stretch between the groups: the first button sits flush with the top edge of
        # the grid, the last with the bottom edge, the space is distributed in between.
        lay.addStretch(1)

        ueberschrift("SPEICHERN")
        for slot in (1, 2, 3):
            knopf(f"Slot {slot}",
                  lambda checked=False, s=slot: self._on_speichern_clicked(s),
                  leise=True)
        lay.addStretch(1)

        ueberschrift("SPIEL")
        knopf("Neu starten", self._on_neu_starten_button, leise=True)
        knopf("Neues Spiel", self._on_neues_spiel_button, leise=True)
        knopf("Zurück zum Menü", self._on_zurueck_button, leise=True)

        panel.setLayout(lay)
        self.bedien_panel = panel
        return panel

    def _baue_merkzettel_panel(self):
        """
        The notepad as a fixed panel to the right of the grid (formerly a window of
        its own behind a button). It is the counterpart of the combination helper in
        the Killer mode: always visible, always with the puzzle. The text belongs to
        the puzzle and is saved in the slots along with it.
        """
        panel = QWidget()
        panel.setObjectName("merkPanel")
        panel.setFixedWidth(PANEL_BREITE)
        panel.setStyleSheet("#merkPanel { background: rgba(0,0,0,0.55); "
                            "border: 1px solid #333333; border-radius: 6px; }")
        lay = QVBoxLayout()
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(5)

        titel = QLabel(_mit_tastenkuerzel("MERKZETTEL", "Z"))
        titel.setStyleSheet(
            "background: transparent; font-size: 11px; color: #7d867e; "
            "letter-spacing: 1px;")
        lay.addWidget(titel)

        self.merkzettel_feld = MerkzettelFeld(self)
        self.merkzettel_feld.setPlaceholderText(
            "Platz für Gedanken zum Rätsel …\n\n"
            "(Z springt hierher, Esc zurück ins Gitter)")
        self.merkzettel_feld.setPlainText(self.merkzettel_text)
        self.merkzettel_feld.setStyleSheet(
            "font-size: 14px; background-color: #141414; color: #e0e0e0; "
            "border: 1px solid #333333;")
        self.merkzettel_feld.textChanged.connect(self._on_merkzettel_geaendert)
        lay.addWidget(self.merkzettel_feld, 1)

        panel.setLayout(lay)
        self.merkzettel_panel = panel
        return panel

    def _skaliere_ziffernleiste(self):
        """Couple the size of the bar buttons to the cell size - they should match the
        grid, not look lost beside it. Capped at 64px, so that they do not become
        blocks on large screens.

        12 buttons have to fit into the grid width (9 cells): 12*kante <=
        9*zellgroesse means kante <= 0.75*zellgroesse - 0.70 leaves room for the
        stretches in between.
        """
        kante = max(26, min(64, int(self.zellgroesse * 0.70)))
        # _aktualisiere_ziffer_leiste sets the font size through the stylesheet (only
        # then does it prevail over the global QSS).
        self.leisten_schrift = max(15, int(kante * 0.46))
        for knopf in self.leisten_knoepfe:
            knopf.setFixedSize(kante, kante)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._skaliere()

    # Cell size: the lower limit is slightly smaller than before (40), because the two
    # 240px panels on the left and right cost width - at the minimum window width of 900
    # the grid has to fit between them (2*240 + 60 + 9*36 = 864). Upper limit 118 as in
    # the Killer mode: with the old cap of 100 a third of the height stayed unused on a
    # 1440 screen, and the grid was visibly smaller than the Killer one (measured 62 %
    # versus 73 % of the window height at 3440x1440).
    ZELL_MIN, ZELL_MAX = 36, 118

    def _skaliere(self):
        """
        Recalculates the cell size from the current window size. Called on every
        resize of the window (resizeEvent).

        Since the workbench layout the buttons are NEXT TO the grid, not below it - so
        the height only has to carry timer, status line, hint line and digit bar (the
        bar grows along but is capped at 64px). Hence a fixed deduction of 200 instead
        of the earlier formula solved for z. The width additionally has to carry both
        panels.
        """
        if not hasattr(self, "gitter_container"):
            return  # called while the UI is being built - nothing to do yet

        neue_groesse = min(
            (self.width() - 60 - 2 * PANEL_BREITE) // 9,
            (self.height() - 200) // 9,
        )
        neue_groesse = max(self.ZELL_MIN, min(neue_groesse, self.ZELL_MAX))

        if neue_groesse == self.zellgroesse:
            return
        self.zellgroesse = neue_groesse
        faktor = neue_groesse / 59

        self.gitter_container.setFixedSize(9 * neue_groesse, 9 * neue_groesse)
        for zelle in self.zellen.values():
            zelle.setFixedSize(neue_groesse, neue_groesse)

        # Button panel as tall as the grid -> the stretches inside distribute the
        # buttons between top and bottom edge. MINIMUM, not fixed height: if the grid
        # height is not enough for all buttons (small window), the panel may get taller
        # instead of cutting them off.
        self.bedien_panel.setMinimumHeight(9 * neue_groesse)
        self.merkzettel_panel.setMinimumHeight(9 * neue_groesse)

        self.timer_label.setStyleSheet(
            f"background: transparent; font-size: {int(23 * faktor)}px; color: #4CAF50;"
        )
        # The status line has to grow along with timer and hint line - otherwise a large
        # screen shows a tiny message below a huge timer.
        self.status_label.setStyleSheet(
            f"background: transparent; font-size: {max(12, int(16 * faktor))}px; color: #cccccc;"
        )
        self.ziffer_leiste_label.setStyleSheet(
            f"background: transparent; font-size: {max(10, int(14 * faktor))}px; color: #999999;"
        )
        self._skaliere_ziffernleiste()

        self._aktualisiere_alle_stile()
        self._aktualisiere_ziffer_leiste()   # update the style (padding!)
        self._aktualisiere_marker_buttons()

    def _baue_gitter(self, board):
        layout = QGridLayout()
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        for zeile in range(9):
            for spalte in range(9):
                zelle = SudokuFeld(zeile, spalte, self)
                zelle.setFixedSize(self.zellgroesse, self.zellgroesse)
                zelle.setAlignment(Qt.AlignCenter)
                zelle.setMaxLength(1)
                zelle.setValidator(QIntValidator(1, 9))

                wert = board[zeile][spalte]
                if wert is not None:
                    zelle.setText(str(wert))
                    zelle.setReadOnly(True)

                zelle.textChanged.connect(
                    lambda text, z=zeile, s=spalte: self._on_zelle_geaendert(z, s, text)
                )

                layout.addWidget(zelle, zeile, spalte)
                self.zellen[(zeile, spalte)] = zelle

        self._aktualisiere_alle_stile()
        return layout

    def _rahmen_stil(self, zeile, spalte):
        dick = "3px solid #4CAF50"
        duenn = "1px solid #444444"

        oben = dick if zeile % 3 == 0 else duenn
        links = dick if spalte % 3 == 0 else duenn
        unten = dick if zeile == 8 else duenn
        rechts = dick if spalte == 8 else duenn

        return (
            f"border-top: {oben}; "
            f"border-left: {links}; "
            f"border-bottom: {unten}; "
            f"border-right: {rechts}; "
        )

    def _ist_hervorgehoben(self, zeile, spalte):
        if self.aktives_feld is None:
            return False
        az, aspalte = self.aktives_feld
        if zeile == az or spalte == aspalte:
            return True
        return (zeile // 3, spalte // 3) == (az // 3, aspalte // 3)

    def _zelle_stil(self, zeile, spalte):
        zelle = self.zellen[(zeile, spalte)]
        rahmen = self._rahmen_stil(zeile, spalte)
        hervorgehoben = self._ist_hervorgehoben(zeile, spalte)
        schriftgroesse = max(12, int(self.zellgroesse * 23 / 59))
        # "Where?" cell marked by the help window (teal, stands out from the other
        # signal colours green/violet/red).
        hilfe = (zeile, spalte) in self.hilfe_hervorhebung

        if zelle.isReadOnly():
            if hilfe:
                hintergrund = "#0d5b73"
            else:
                hintergrund = "#254025" if hervorgehoben else "#1a1a1a"
            return rahmen + f"color: #4CAF50; font-weight: bold; background-color: {hintergrund}; font-size: {schriftgroesse}px;"

        status = self.zell_status.get((zeile, spalte))
        if status == "hinweis":
            farbe = "#ffcc00"
        elif status == "richtig":
            farbe = "#4CAF50"
        elif status == "falsch":
            farbe = "#ff3b3b"
        else:
            farbe = "#e6e6e6"

        notizen = self.notizen.get((zeile, spalte))
        ziffer_hervorgehoben = (
            zelle.text() == "" and notizen and notizen & self.hervorgehobene_notiz_ziffern
        )

        if hilfe:
            hintergrund = "#0d5b73"
        elif ziffer_hervorgehoben:
            hintergrund = "#4A1A80"
        else:
            hintergrund = "#1a2a1a" if hervorgehoben else "#0d0d0d"
        return (
            rahmen
            + f"color: {farbe}; font-weight: bold; font-size: {schriftgroesse}px; background-color: {hintergrund};"
        )

    def _aktualisiere_alle_stile(self):
        for (zeile, spalte), zelle in self.zellen.items():
            zelle.setStyleSheet(self._zelle_stil(zeile, spalte))

    def aktuelles_board(self):
        board = []
        for zeile in range(9):
            zeilen_werte = []
            for spalte in range(9):
                text = self.zellen[(zeile, spalte)].text()
                zeilen_werte.append(int(text) if text else 0)
            board.append(zeilen_werte)
        return board

    def lade_eingaben(self, eingaben):
        for zeile in range(9):
            for spalte in range(9):
                zelle = self.zellen[(zeile, spalte)]
                if zelle.isReadOnly():
                    continue
                wert = eingaben[zeile][spalte]
                if wert != 0:
                    zelle.setText(str(wert))

    def lade_notizen(self, notizen_liste):
        for zeile, spalte, ziffern in notizen_liste:
            self.notizen[(zeile, spalte)] = set(ziffern)
        self._aktualisiere_alle_stile()

    def lade_markierungen(self, markierungen_liste):
        for zeile, spalte, farbe in markierungen_liste:
            self.markierungen[(zeile, spalte)] = farbe
        for zelle in self.zellen.values():
            zelle.update()                

    def _on_aufdecken_clicked(self):
        """Reveals the correct digit of the selected cell (formerly called "Hinweis"
        (hint) - the button gives the solution of the cell, so it is more than a
        hint)."""
        if self.aktives_feld is None:
            self.status_label.setText("Erst eine Zelle wählen, dann Aufdecken.")
            return

        zeile, spalte = self.aktives_feld
        zelle = self.zellen[(zeile, spalte)]

        if zelle.isReadOnly():
            self.status_label.setText("Diese Zahl war schon vorgegeben.")
            return

        zelle.setText(str(self.loesung[zeile][spalte]))
        self.zell_status[(zeile, spalte)] = "hinweis"
        self._aktualisiere_alle_stile()

    def _on_pruefen_clicked(self):
        falsch = 0
        geprueft = 0
        for zeile in range(9):
            for spalte in range(9):
                zelle = self.zellen[(zeile, spalte)]

                if zelle.isReadOnly() or zelle.text() == "":
                    continue

                richtige_zahl = self.loesung[zeile][spalte]
                eingegebene_zahl = int(zelle.text())
                geprueft += 1

                if eingegebene_zahl != richtige_zahl:
                    self.zell_status[(zeile, spalte)] = "falsch"
                    falsch += 1
                else:
                    self.zell_status[(zeile, spalte)] = "richtig"

        self._aktualisiere_alle_stile()
        # In addition to the colouring, a number in the status line (as in Killer): in a
        # full grid a single red cell is easily missed.
        if geprueft == 0:
            self.status_label.setText("Noch nichts eingetragen zum Prüfen.")
        elif falsch == 0:
            self.status_label.setText("Alles korrekt so weit!")
        else:
            self.status_label.setText(f"{falsch} Feld(er) stimmen nicht.")

    def _on_notizen_umschalten(self):
        self.notizen_modus = not self.notizen_modus
        text = "An" if self.notizen_modus else "Aus"
        self.notizen_button.setText(_mit_tastenkuerzel(f"Notizen: {text}"))
        self._aktualisiere_modus_buttons()
        self._aktualisiere_stempel_hinweis()

    def _on_maus_modus_umschalten(self):
        self.maus_modus = not self.maus_modus
        text = "An" if self.maus_modus else "Aus"
        self.maus_modus_button.setText(_mit_tastenkuerzel(f"Maus-Modus: {text}"))
        self._aktualisiere_modus_buttons()
        self._aktualisiere_stempel_hinweis()

    def _aktualisiere_modus_buttons(self):
        """
        Colours the toggle buttons (notes, mouse mode) violet when active - the same
        "active" signal as in the digit bar and the mobile version, so that you notice
        the state out of the corner of your eye. Sets font size and background in ONE
        stylesheet, because _skaliere rewrites the button stylesheets when scaling and
        a background colour set separately would get lost (that is why _skaliere also
        calls this method at its end).
        """
        for button, aktiv in (
            (self.notizen_button, self.notizen_modus),
            (self.maus_modus_button, self.maus_modus),
        ):
            hintergrund = " background-color: #4A1A80;" if aktiv else ""
            # Always set the WHOLE style (font + padding + background): setStyleSheet
            # replaces the stylesheet completely; if it only said "background: …" here,
            # font size and padding would be lost and the global padding of 13px would
            # cut off the text in the button.
            button.setStyleSheet(f"font-size: 18px; padding: 4px;{hintergrund}")

    def _aktualisiere_marker_buttons(self):
        """Colours the 2 colour buttons; the active one gets a light border."""
        for farbe, button in self.marker_buttons.items():
            aktiv = self.markier_farbe == farbe
            rand = "#ffffff" if aktiv else "#555555"
            breite = 3 if aktiv else 2
            button.setStyleSheet(
                f"background-color: {MARKER_FARBEN[farbe]}; "
                f"border: {breite}px solid {rand}; border-radius: 6px; padding: 0;"
            )

    def _on_markier_farbe_clicked(self, farbe):
        # Select a colour or switch it off again. Then redraw ALL cells, because the
        # visibility of the frames depends on the active colour.
        self.markier_farbe = 0 if self.markier_farbe == farbe else farbe
        self._aktualisiere_marker_buttons()
        for zelle in self.zellen.values():
            zelle.update()

    def _zelle_markieren(self, zeile, spalte):
        """
        Sets/removes the marker of the active colour. If stamp mode is active as well
        (mouse mode + notes + exactly one digit in the bar), the note follows the
        colour - as on the phone: colour on -> note on, colour off -> note off. With
        both active, one click thus does BOTH instead of the colour swallowing the
        note. On filled cells only the colour takes effect (there are no notes there).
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
                self._notiz_umschalten(zeile, spalte, stempel)   # note follows: off
        else:
            self.markierungen[(zeile, spalte)] = self.markier_farbe
            if stempel is not None and leer and not hat_notiz:
                self._notiz_umschalten(zeile, spalte, stempel)   # note follows: on
        zelle.update()

    # The three mouse mode methods pass through to the shared functions above (the
    # Killer screen uses the same ones).
    def _stempel_ziffer(self):
        return stempel_ziffer(self)

    def _aktualisiere_stempel_hinweis(self):
        aktualisiere_stempel_hinweis(self)

    def _zeige_ziffern_popup(self, zelle):
        zeige_ziffern_popup(self, zelle)

    def _on_ziffer_hervorheben(self, ziffer):
        if ziffer in self.hervorgehobene_notiz_ziffern:
            self.hervorgehobene_notiz_ziffern.remove(ziffer)
        else:
            self.hervorgehobene_notiz_ziffern.add(ziffer)
        self._aktualisiere_alle_stile()
        self._aktualisiere_ziffer_leiste()
        self._aktualisiere_stempel_hinweis()

    def _aktualisiere_ziffer_leiste(self):
        # Count completed digits (all 9 placed, whether correct or not) to grey out
        # their buttons in the bar - so you see which digits are "done" without keeping
        # count yourself.
        anzahl = {ziffer: 0 for ziffer in range(1, 10)}
        for zelle in self.zellen.values():
            text = zelle.text()
            if text != "" and text in "123456789":
                anzahl[int(text)] += 1

        # The font size MUST go into the stylesheet: a value set by setFont is overruled
        # by the global QSS (font-size: 21px) - the digits would stay small no matter
        # how big the button gets. And without a padding of its own, the global one
        # (13px) eats up the digit on small buttons.
        grund = f"padding: 2px; font-size: {self.leisten_schrift}px;"
        for ziffer, button in self.ziffer_leiste_buttons.items():
            stil = grund
            if ziffer in self.hervorgehobene_notiz_ziffern:
                stil += " background-color: #4A1A80; font-weight: bold;"
            if anzahl[ziffer] >= 9:
                stil += " color: #555555; border-color: #555555;"
            button.setStyleSheet(stil)
        self.anleitung_button.setStyleSheet(
            grund + " color: #999999; border-color: #999999;")

    def _on_zelle_geaendert(self, zeile, spalte, text):
        self.status_label.setText("")   # the old message no longer applies
        if self._verlauf_aktiv:
            alter_wert = self.letzte_werte.get((zeile, spalte), "")
            if alter_wert != text:
                self.verlauf.append(("wert", zeile, spalte, alter_wert, text))
                self.letzte_werte[(zeile, spalte)] = text

        if text != "":
            self.zell_status.pop((zeile, spalte), None)

        # Keep the counts in the bar up to date (greying out completed digits)
        self._aktualisiere_ziffer_leiste()

        self._pruefe_sieg()

    def _on_undo_clicked(self):
        if not self.verlauf:
            self.status_label.setText("Nichts mehr zurückzunehmen.")
            return

        eintrag = self.verlauf.pop()
        self._verlauf_aktiv = False

        if eintrag[0] == "wert":
            _, zeile, spalte, alter_wert, _ = eintrag
            self.zellen[(zeile, spalte)].setText(alter_wert)
            self.letzte_werte[(zeile, spalte)] = alter_wert
            self.zell_status.pop((zeile, spalte), None)
        else:  # ("notiz", row, column, old set, new set)
            _, zeile, spalte, alte_menge, _ = eintrag
            self._setze_notizen(zeile, spalte, alte_menge)

        self._verlauf_aktiv = True
        self._aktualisiere_alle_stile()

    # -- Notes (central, so that every change ends up in the undo history) --

    def _setze_notizen(self, zeile, spalte, menge):
        """Sets a cell's notes directly (without a history entry)."""
        if menge:
            self.notizen[(zeile, spalte)] = set(menge)
        else:
            self.notizen.pop((zeile, spalte), None)
        self.zellen[(zeile, spalte)].update()

    def _notiz_umschalten(self, zeile, spalte, ziffer):
        """Toggles a note digit and records it in the history."""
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
        """Deletes all notes of a cell and records it in the history."""
        alte = set(self.notizen.get((zeile, spalte), set()))
        if not alte:
            return
        if self._verlauf_aktiv:
            self.verlauf.append(("notiz", zeile, spalte, alte, set()))
        self._setze_notizen(zeile, spalte, set())

    def _pruefe_sieg(self):
        if self.spiel_gewonnen:
            return

        board = self.aktuelles_board()
        for zeile in board:
            if 0 in zeile:
                return

        if board == self.loesung:
            self._on_sieg()

    def _on_sieg(self):
        self.spiel_gewonnen = True
        self.timer.stop()

        QMessageBox.information(
            self,
            "Geschafft!",
            f"Rätsel gelöst in {self._formatiere_zeit()}! 🤘",
        )

    def _on_merkzettel_clicked(self):
        """
        Shortcut Z: jumps to the notepad to the right of the grid (Escape there leads
        back to the grid). Since the workbench layout the notepad is a fixed panel -
        it needs neither a window nor a button of its own any more, only this jump.
        """
        if self.merkzettel_feld is not None:
            self.merkzettel_feld.setFocus()

    def _on_merkzettel_geaendert(self):
        self.merkzettel_text = self.merkzettel_feld.toPlainText()

    def lade_merkzettel(self, text):
        """Take over the notepad from a loaded save game."""
        self.merkzettel_text = text
        if self.merkzettel_feld is not None:
            self.merkzettel_feld.setPlainText(text)

    # -- Help / technique explanation in the running game -----------------

    def _on_erklaeren_clicked(self):
        """
        Opens the help window (NON-modal, so that you can look at the grid while
        thinking) and IMMEDIATELY shows the next logical step for the CURRENT state
        (including your own entries). The short guide "what the buttons do" is behind
        the "?" in the top right.
        """
        if self.hilfe_dialog is None:
            self._baue_hilfe_dialog()

        # Place it in the top left corner (instead of centred over the grid), so that
        # the "where?" cell marked in the grid stays visible. The window is non-modal,
        # so it can be moved if necessary.
        self.hilfe_dialog.move(self.mapToGlobal(QPoint(20, 20)))
        self.hilfe_dialog.show()
        self.hilfe_dialog.raise_()
        self.hilfe_dialog.activateWindow()

        # On opening, show the current step again (continue where you were); if the
        # board has changed, the path is recomputed.
        if self._erster_fehler():
            self._hilfe_fehlermeldung()
            return
        self._hilfe_sync_board()
        self._hilfe_zeige_index()

    def _baue_hilfe_dialog(self):
        self.hilfe_dialog = QDialog(self)
        self.hilfe_dialog.setWindowTitle("Hilfe")
        self.hilfe_dialog.resize(480, 460)
        layout = QVBoxLayout()

        # Small "?" in the top right: shows the short guide to what the buttons do (this
        # text used to appear automatically on opening - now the next step comes at
        # once, the guide only on request).
        kopf_zeile = QHBoxLayout()
        kopf_zeile.addStretch()
        info_button = QPushButton("?")
        info_button.setFixedSize(28, 28)
        info_button.setToolTip("Was zeigen die Knöpfe?")
        info_button.setStyleSheet(
            "padding: 2px; color: #999999; border-color: #999999;"
        )
        info_button.clicked.connect(self._zeige_hilfe_intro)
        kopf_zeile.addWidget(info_button)
        layout.addLayout(kopf_zeile)

        self.hilfe_ansicht = QTextEdit()
        self.hilfe_ansicht.setReadOnly(True)
        self.hilfe_ansicht.setMinimumHeight(170)
        self.hilfe_ansicht.setStyleSheet(
            "font-size: 16px; background-color: #1a1a1a; color: #e6e6e6;"
        )
        # Stretch factor 1: the text gets all additional space. Without it the four
        # button rows (global QSS: 21px + 13px padding) eat almost the whole dialog, and
        # long steps could only be read by scrolling.
        layout.addWidget(self.hilfe_ansicht, 1)

        knopf_zeile = QHBoxLayout()
        self.hilfe_zurueck_button = QPushButton("Zurück")
        self.hilfe_zurueck_button.clicked.connect(self._on_hilfe_zurueck)
        knopf_zeile.addWidget(self.hilfe_zurueck_button)
        self.hilfe_weiter_button = QPushButton("Weiter")
        self.hilfe_weiter_button.clicked.connect(self._on_hilfe_weiter)
        knopf_zeile.addWidget(self.hilfe_weiter_button)
        layout.addLayout(knopf_zeile)

        self.hilfe_mehr_button = QPushButton("Mehr verraten")
        self.hilfe_mehr_button.clicked.connect(self._on_hilfe_mehr)
        layout.addWidget(self.hilfe_mehr_button)

        schliessen_button = QPushButton("Schließen")
        schliessen_button.clicked.connect(self._hilfe_schliessen)
        layout.addWidget(schliessen_button)

        # Separate, smaller button font - the dialog has four rows of them, with the
        # large decorative font less than 100px would remain for the text.
        for knopf in (self.hilfe_zurueck_button, self.hilfe_weiter_button,
                      self.hilfe_mehr_button, schliessen_button):
            knopf.setStyleSheet("font-size: 16px; padding: 6px;")

        self.hilfe_dialog.setLayout(layout)

    def _zeige_hilfe_intro(self):
        """
        The "?" in the top right: toggles the short guide - clicking again leads back
        to the current step (or recomputes it).
        """
        if self.hilfe_ansicht.toPlainText() == self.HILFE_INTRO:
            self._hilfe_zeige_index()
        else:
            self.hilfe_ansicht.setPlainText(self.HILFE_INTRO)

    def _setze_hilfe_hervorhebung(self, zellen):
        """Sets the help cells marked in the grid and redraws."""
        self.hilfe_hervorhebung = set(zellen)
        self._aktualisiere_alle_stile()

    def _loesche_hilfe_hervorhebung(self):
        """
        Clears the help marking - called on the user's next action in the grid
        (click/key). So after closing the explanation the marking only stays until the
        next action.
        """
        if self.hilfe_hervorhebung:
            self._setze_hilfe_hervorhebung(set())

    def _hilfe_schliessen(self):
        # Deliberately do NOT clear the marking - it stays until the user's next action
        # in the grid (_loesche_hilfe_hervorhebung).
        self.hilfe_dialog.hide()

    def _erster_fehler(self):
        """
        True if any entered (not given) number differs from the known solution. The
        puzzle is then unsolvable from here, and technique help would be misleading.
        """
        for zeile in range(9):
            for spalte in range(9):
                zelle = self.zellen[(zeile, spalte)]
                if zelle.isReadOnly() or zelle.text() == "":
                    continue
                if int(zelle.text()) != self.loesung[zeile][spalte]:
                    return True
        return False

    def _hilfe_fehlermeldung(self):
        self._hilfe_schritt = None
        self.hilfe_mehr_button.setEnabled(False)
        self._setze_hilfe_hervorhebung(set())
        self.hilfe_ansicht.setPlainText(
            "Da stimmt etwas nicht - mindestens eine eingetragene Zahl ist "
            "falsch. Mit „Prüfen“ findest du die falschen Felder."
        )

    def _hilfe_sync_board(self):
        """
        Recomputes the solving path if the board has changed since last time (a digit
        was entered) and sets the index to 0. Returns True if it was recomputed. The
        path is computed ONCE and then browsed by index (so that eliminations, which
        do not change the board, move on, too).
        """
        board = self.aktuelles_board()
        schluessel = tuple(w for zeile in board for w in zeile)
        if self.hilfe_board != schluessel:
            # ketten=True: explain chain puzzles (Into the Pit V), too.
            # zusatz=LIVE_ZUSATZ: also explain the "Fortgeschritten" techniques (Into
            # the Pit IV: fish/wings/UR/BUG+1) AND 3D Medusa live - cheap (< 0.6
            # ms/call) and never triggered in easier puzzles (they are solved before
            # that). ketten_kuerzeste=True: show the shortest chain. +
            # MEISTER_TECHNIKEN: also show Meister steps (AIC/ALS) - NOT explained in
            # depth, but the cells involved are marked and it says "… -> X entfällt in
            # …" (this makes Into the Pit VI explainable).
            ergebnis = benote(board, ketten=True, ketten_kuerzeste=True,
                              zusatz=LIVE_ZUSATZ | MEISTER_TECHNIKEN)
            self.hilfe_schritte = ergebnis.schritte
            self.hilfe_geloest = ergebnis.geloest
            self.hilfe_index = 0
            self.hilfe_board = schluessel
            return True
        return False

    def _on_hilfe_weiter(self):
        if self._erster_fehler():
            self._hilfe_fehlermeldung()
            self.hilfe_board = None
            return
        if not self._hilfe_sync_board():  # board unchanged -> one further
            self.hilfe_index = min(self.hilfe_index + 1, len(self.hilfe_schritte))
        self._hilfe_zeige_index()

    def _on_hilfe_zurueck(self):
        if self._erster_fehler():
            self._hilfe_fehlermeldung()
            self.hilfe_board = None
            return
        if not self._hilfe_sync_board():  # board unchanged -> one back
            self.hilfe_index = max(self.hilfe_index - 1, 0)
        self._hilfe_zeige_index()

    def _hilfe_zeige_index(self):
        """Shows the step at self.hilfe_index (or the closing message)."""
        self._hilfe_stufe = 1
        if self.hilfe_index < len(self.hilfe_schritte):
            schritt = self.hilfe_schritte[self.hilfe_index]
            self._hilfe_schritt = schritt
            self.hilfe_mehr_button.setEnabled(True)
            # Mark the "where?" cells (flat index -> row, column)
            self._setze_hilfe_hervorhebung({(i // 9, i % 9) for i in schritt[4]})
            self._zeige_hilfe_stufe()
        else:
            self._hilfe_schritt = None
            self.hilfe_mehr_button.setEnabled(False)
            self._setze_hilfe_hervorhebung(set())
            if self.hilfe_geloest:
                self.hilfe_ansicht.setPlainText(
                    "Alle logischen Schritte sind durch - das Rätsel ist rein "
                    "logisch gelöst. 🤘"
                )
            elif self.pit_hinweis:
                # Meister band (Into the Pit VI): not solvable with chains, but we know
                # the hard technique needed (pre-baked). Name it instead of guiding step
                # by step (Explain does not show those).
                techniken = ", ".join(self.pit_hinweis)
                self.hilfe_ansicht.setPlainText(
                    f"Ab hier braucht es fortgeschrittene Logik: {techniken}.\n\n"
                    "Diese Technik(en) führen wir nicht Schritt für Schritt vor - "
                    "sie sind als Muster gemeint, das du selbst aufspürst.\n\n"
                    "Tipp: „Aufdecken“ (A) füllt trotzdem eine gewählte Zelle."
                )
            else:
                self.hilfe_ansicht.setPlainText(
                    "Ab hier reichen unsere Techniken (bis hin zu Ketten) nicht "
                    "mehr aus - hier braucht es noch schwerere Logik.\n\n"
                    "Tipp: „Aufdecken“ (A) füllt trotzdem eine gewählte Zelle."
                )
        self.hilfe_zurueck_button.setEnabled(self.hilfe_index > 0)
        self.hilfe_weiter_button.setEnabled(
            self.hilfe_index < len(self.hilfe_schritte))

    def _zeige_hilfe_stufe(self):
        _, name, ort, text, _ = self._hilfe_schritt
        zeilen = [f"Schau auf: {ort}"]
        if self._hilfe_stufe >= 2:
            zeilen.append(f"Technik: {name}")
        if self._hilfe_stufe >= 3:
            zeilen.append(f"Auflösung: {text}")
            # Elimination steps (locked candidates, subsets, X-Wing, ...) fill NO cell,
            # they only remove a candidate - their text then contains "entfällt in" (is
            # eliminated in). Make that clear, so that the player does not wonder why
            # nothing happens on the board.
            if "entfällt in" in text:
                zeilen.append("")
                zeilen.append("(Streicht nur Kandidaten – füllt keine Zelle. "
                              "Mit „Weiter“ zum nächsten Schritt.)")
        if self._hilfe_stufe < 3:
            zeilen.append("")
            zeilen.append("(„Mehr verraten“ für die nächste Stufe)")
        self.hilfe_ansicht.setPlainText("\n".join(zeilen))

    def _on_hilfe_mehr(self):
        if self._hilfe_schritt is None:
            return
        if self._hilfe_stufe < 3:
            self._hilfe_stufe += 1
            self._zeige_hilfe_stufe()
        if self._hilfe_stufe >= 3:
            self.hilfe_mehr_button.setEnabled(False)

    def _on_anleitung_clicked(self):
        """Short guide to the controls (the small "?" in the digit bar)."""
        box = QMessageBox(self)
        box.setWindowTitle("Anleitung")
        box.setText(
            "Zelle anklicken und Ziffer tippen. Mit den Pfeiltasten\n"
            "navigieren, Entf/Rücktaste löscht.\n"
            "\n"
            "Aufdecken (A): deckt die richtige Ziffer der gewählten Zelle auf.\n"
            "Prüfen (P): markiert richtige Eingaben grün, falsche rot.\n"
            "Notizen (N): getippte Ziffern landen als kleine Merkzahlen\n"
            "in der Zelle, statt sie auszufüllen.\n"
            "Undo (U): nimmt die letzte Eingabe zurück.\n"
            "Maus-Modus (M): Klick auf eine Zelle öffnet ein Ziffern-Feld\n"
            "zum Anklicken. Stempeln: Notizen an + genau EINE Leisten-Ziffer\n"
            "hervorgehoben -> Klick stempelt diese Notiz direkt auf leere\n"
            "Felder (kein Popup).\n"
            "Erklären (E): berechnet aus dem aktuellen Zahlen-Brett den ganzen\n"
            "Lösungsweg und zeigt gestuft den nächsten Schritt (wo → Technik →\n"
            "Auflösung); mit Weiter/Zurück blätterst du durch.\n"
            "So arbeitet der Solver: neu gerechnet wird erst, wenn du eine Ziffer\n"
            "einträgst oder löschst. Ein Schritt, der nur Kandidaten streicht,\n"
            "ändert die Zahlen nicht - darum zeigt Schließen + erneut Öffnen\n"
            "denselben Schritt; zum Weiterkommen einfach Weiter drücken. Deine\n"
            "eigenen Notizen liest Erklären dabei nicht mit.\n"
            "\n"
            "Shift+1-9 oder die Leiste über dem Gitter: hebt alle Zellen\n"
            "hervor, deren Notizen diese Ziffer enthalten. Vollständig\n"
            "verbaute Ziffern werden in der Leiste ausgegraut.\n"
            "\n"
            "Farbknöpfe (in der Ziffernleiste): eine der 2 Farben anklicken,\n"
            "dann Zellen anklicken - jede bekommt einen farbigen Rahmen\n"
            "(nochmal anklicken entfernt ihn). Nur sichtbar, solange die\n"
            "Farbe aktiv ist; nochmal auf den Farbknopf beendet das Markieren.\n"
            "\n"
            "Merkzettel (rechts neben dem Gitter): Platz für freie Gedanken zum\n"
            "Rätsel (z. B. Lösungsansätze) - wird mitgespeichert. Z springt\n"
            "hinein, Esc wieder zurück ins Gitter.\n"
            "\n"
            "Speichern: drei Slots (Knopf-Spalte links) - Laden geht über das\n"
            "Hauptmenü.\n"
            "\n"
            "Into the Pit (im Hauptmenü): Rätsel nach nötiger Lösetechnik\n"
            "sortiert, nicht nach der Zahl der Vorgaben. Jedes Band enthält\n"
            "alles Einfachere plus seine härteste Technik:\n"
            "  I       - nur Einzelfelder (Singles)\n"
            "  II      - dazu Locked Candidates, Nackte/Versteckte Paare & Tripel\n"
            "  III     - dazu X-Wing, XY-Wing, Färbung\n"
            "  IV      - dazu Fische, XYZ-/W-Wing, Unique Rectangle, BUG+1\n"
            "  V       - dazu Ketten (X-Chain, XY-Chain) und 3D-Medusa;\n"
            "            Erklären zeigt die kürzeste Kette\n"
            "  VI      - noch härtere Logik (AIC/ALS); Erklären benennt die\n"
            "            Technik, führt sie aber nicht Schritt für Schritt vor\n"
            "  Experte - jenseits unserer Techniken; Erklären zeigt nur die Lösung"
        )
        box.addButton("Alles klar", QMessageBox.AcceptRole)
        box.exec()

    def _frage_ja_nein(self, titel, text):
        """
        Confirmation dialog with German buttons. QMessageBox.question would have
        built-in Yes/No buttons whose labels come from Qt - and those are English
        unless a Qt translation is loaded. Hence our own buttons through addButton
        (same pattern as the "Dennoch erstellen" dialog in eingabe_widget.py).
        """
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(titel)
        box.setText(text)
        ja_button = box.addButton("Ja", QMessageBox.YesRole)
        box.addButton("Nein", QMessageBox.NoRole)
        box.exec()
        return box.clickedButton() == ja_button

    def _on_speichern_clicked(self, slot):
        if os.path.exists(spielstand_pfad(slot)):
            if not self._frage_ja_nein(
                "Spielstand überschreiben",
                f"In Slot {slot} liegt bereits ein Spielstand. Wirklich überschreiben?",
            ):
                return

        notizen_liste = [
            [zeile, spalte, sorted(ziffern)]
            for (zeile, spalte), ziffern in self.notizen.items()
        ]
        markierungen_liste = [
            [zeile, spalte, farbe]
            for (zeile, spalte), farbe in self.markierungen.items()
        ]

        daten = {
            "original_board": self.original_board,
            "loesung": self.loesung,
            "eingaben": self.aktuelles_board(),
            "sekunden": self.sekunden,
            "notizen": notizen_liste,
            "merkzettel": self.merkzettel_text,
            "markierungen": markierungen_liste,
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

    def _on_neu_starten_button(self):
        if not self._frage_ja_nein(
            "Neu starten",
            "Wirklich das aktuelle Rätsel neu starten? Der aktuelle Fortschritt geht verloren, falls nicht gespeichert.",
        ):
            return

        self._verlauf_aktiv = False
        for zelle in self.zellen.values():
            if not zelle.isReadOnly():
                zelle.setText("")
        self._verlauf_aktiv = True

        self.notizen.clear()
        self.zell_status.clear()
        self.hervorgehobene_notiz_ziffern.clear()
        self.markierungen.clear()
        self.markier_farbe = 0
        self._aktualisiere_marker_buttons()
        self.hilfe_hervorhebung.clear()
        self.hilfe_board = None  # discard the walk through the solving path
        self.verlauf.clear()
        self.letzte_werte.clear()
        self.spiel_gewonnen = False
        self.sekunden = 0
        self.timer_label.setText(self._formatiere_zeit())
        self.status_label.setText("")
        self.timer.start(1000)

        self._aktualisiere_alle_stile()
        self.fokussiere_gitter()

    def _on_neues_spiel_button(self):
        if self._frage_ja_nein(
            "Neues Spiel",
            "Wirklich ein neues Rätsel starten? Der aktuelle Fortschritt geht verloren, falls nicht gespeichert.",
        ):
            self.neues_spiel_angefordert.emit()

    def _on_zurueck_button(self):
        if self._frage_ja_nein(
            "Zurück zum Menü",
            "Wirklich zurück zum Menü? Der aktuelle Fortschritt geht verloren, falls nicht gespeichert.",
        ):
            self.zurueck_geklickt.emit()

    def _starte_timer(self):
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._timer_tick)
        self.timer.start(1000)

    def _timer_tick(self):
        self.sekunden += 1
        self.timer_label.setText(self._formatiere_zeit())

    def _formatiere_zeit(self):
        minuten = self.sekunden // 60
        sekunden = self.sekunden % 60
        return f"{minuten:02d}:{sekunden:02d}"