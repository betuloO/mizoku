"""
Training mode (positioned + INTERACTIVE): choose a technique -> the game shows a
puzzle solved up to exactly the point where this technique is the next step needed
(with the correct notes). The task: recognise the technique AND apply it yourself -

  - For techniques that PLACE a number (BUG+1): enter the right digit in the right
    cell.
  - For techniques that ELIMINATE candidates (all others): strike out the right note
    digits in the right cells.

The game checks every input against the known solving step (from
technik_solver.trainingsposition, which also supplies the machine-readable target
action). "Tipp" (hint) marks the cells involved, "Auflösen" (show answer) demonstrates
the step and shows the explanation (giving up).

Controls:
  - Choosing a cell/note: CLICKING directly on a note digit in a cell applies the
    action to this digit (eliminate or place); a click on an empty part of the cell
    only selects it (for the keyboard). Alternatively select a cell with the ARROW
    KEYS and type the digit (1-9).
  - Note highlighting as in the main game: the digit bar (1-9) colours all cells with
    this note digit violet (click again = off); the same through Shift+1..9. Purely a
    visual aid for recognising patterns, it changes nothing on the board.

Purely a practice workshop, independent of the normal game. The puzzles are generated
in the background (technique-forcing, see technik_solver.erzwingt + trainingsposition)
- for rare techniques this can take a moment.
"""
from PySide6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton, QComboBox, QWidget,
    QScrollArea, QSizePolicy, QMessageBox,
)
from PySide6.QtGui import QPainter, QColor, QFont, QPen
from PySide6.QtCore import Qt, Signal, QThread, QRect

from hintergrund_widget import HintergrundWidget
from sudoku_logic import erzeuge_raetsel, loese_raetsel
from technik_solver import trainingsposition

# Techniques that can be practised (without the basics), in ascending difficulty - same
# order as the solver catalogue (technik_solver._katalog). Important: 3D Medusa comes
# AFTER the chains (harder than XY-Chain).
UEBBARE_TECHNIKEN = [
    "X-Wing", "XY-Wing", "W-Wing", "Swordfish", "XYZ-Wing", "Jellyfish",
    "Färbung", "Unique Rectangle", "BUG+1",
    "X-Chain", "XY-Chain", "3D-Medusa", "AIC",
    "ALS-XZ", "ALS-XY-Wing", "Death Blossom", "Sue de Coq",
]

# Positioning is LOOSE (basics stuck + target technique applies, see trainingsposition
# streng=False) - that takes a puzzle with many holes, so that the basic techniques get
# stuck at all. At 0.68 practically every technique can be generated within seconds
# (measured); strict pre-baking is unnecessary.
TRAININGS_SCHWIERIGKEIT = 0.68

# Colour of the note highlighting - the same violet as in the main game.
HERVOR_VIOLETT = "#4A1A80"

# Placeholder in the explanation panel as long as nothing has been shown.
PANEL_PLATZHALTER = ("Klicke auf „Wie funktioniert das?“, um die Erklärung der "
                     "gewählten Technik hier dauerhaft anzuzeigen.")

# Short learner-friendly explanation per technique ("how do you solve this?") - for the
# "Wie funktioniert das?" (how does this work?) button. Deliberately in everyday
# language, not like a code comment (the exact mechanics are in technik_solver.py).
TECHNIK_ERKLAERUNG = {
    "X-Wing":
        "Eine Ziffer, zwei Zeilen, zwei Spalten.\n\n"
        "Kommt eine Ziffer in zwei Zeilen jeweils nur in DENSELBEN zwei Spalten "
        "als Kandidat vor, bilden diese vier Zellen ein Rechteck. In jeder der "
        "beiden Zeilen muss die Ziffer in eine der zwei Spalten – über Kreuz "
        "belegen sie am Ende genau diese beiden Spalten.\n\n"
        "Folge: In diesen zwei Spalten kann die Ziffer aus ALLEN anderen Zeilen "
        "gestrichen werden. Das Ganze funktioniert genauso mit vertauschten "
        "Rollen (zwei Spalten, die dieselben zwei Zeilen teilen).",
    "Swordfish":
        "Wie ein X-Wing, nur mit DREI Zeilen und drei Spalten.\n\n"
        "Eine Ziffer ist in drei Zeilen auf insgesamt nur drei Spalten verteilt "
        "(je Zeile 2–3 Kandidaten). Dann müssen sich diese drei Zeilen die drei "
        "Spalten untereinander aufteilen.\n\n"
        "Folge: In genau diesen drei Spalten fällt die Ziffer in allen anderen "
        "Zeilen weg (Zeilen und Spalten sind vertauschbar).",
    "Jellyfish":
        "Derselbe Fisch-Gedanke wie X-Wing/Swordfish, nur mit VIER Zeilen und "
        "vier Spalten.\n\n"
        "Verteilt sich eine Ziffer in vier Zeilen auf nur vier Spalten, kann sie "
        "in diesen vier Spalten aus allen anderen Zeilen gestrichen werden "
        "(oder mit vertauschten Rollen).",
    "XY-Wing":
        "Drei Zellen mit je genau ZWEI Kandidaten.\n\n"
        "Ein 'Dreh'-Feld {X,Y} und zwei 'Fühler' {X,Z} und {Y,Z}, die beide das "
        "Drehfeld sehen. Egal ob das Drehfeld am Ende X oder Y wird – einer der "
        "beiden Fühler wird dadurch zwangsläufig Z.\n\n"
        "Folge: Z kann aus jeder Zelle weg, die BEIDE Fühler sieht.",
    "XYZ-Wing":
        "Wie der XY-Wing, aber das Drehfeld hat DREI Kandidaten {X,Y,Z}, die "
        "Fühler {X,Z} und {Y,Z}.\n\n"
        "Jetzt trägt eines der DREI Felder (Drehfeld oder ein Fühler) das Z.\n\n"
        "Folge: Z entfällt in jeder Zelle, die alle drei Felder sieht.",
    "W-Wing":
        "Zwei Zellen mit demselben Paar {X,Y}, die sich NICHT sehen.\n\n"
        "Sie sind über eine 'starke' X-Verbindung verbunden: irgendeine Einheit "
        "hat X nur an zwei Stellen, und die eine sieht die erste, die andere die "
        "zweite {X,Y}-Zelle. Dann muss eine der beiden {X,Y}-Zellen am Ende Y "
        "sein.\n\n"
        "Folge: Y entfällt in jeder Zelle, die beide {X,Y}-Zellen sieht.",
    "Färbung":
        "Einfache Färbung (Simple Coloring) für EINE Ziffer.\n\n"
        "Überall, wo die Ziffer in einer Einheit nur noch an zwei Stellen kann, "
        "färbt man diese beiden gegensätzlich (die eine 'an' → die andere 'aus'). "
        "So entstehen zwei Farbketten.\n\n"
        "Zwei Schlüsse:\n"
        "• Sehen sich zwei GLEICHfarbige Zellen, ist diese Farbe unmöglich → die "
        "Ziffer fällt in allen Zellen dieser Farbe weg.\n"
        "• Sieht eine unbeteiligte Zelle BEIDE Farben, fällt die Ziffer dort weg.",
    "3D-Medusa":
        "Wie die Färbung, aber über ALLE Ziffern gleichzeitig.\n\n"
        "'Knoten' sind einzelne Kandidaten (Zelle + Ziffer), verbunden über "
        "zweiwertige Zellen und über Einheiten, in denen eine Ziffer nur zwei "
        "Plätze hat. Man färbt wieder in zwei Farben.\n\n"
        "• Widerspricht sich eine Farbe (dieselbe Farbe zweimal in einer Zelle "
        "oder in sich sehenden Zellen), ist sie komplett falsch → alle ihre "
        "Kandidaten weg.\n"
        "• Jeder ungefärbte Kandidat, der beide Farben derselben Ziffer sieht, "
        "fällt ebenfalls weg.",
    "Unique Rectangle":
        "Nutzt, dass das Rätsel nur EINE Lösung hat.\n\n"
        "Vier Zellen in 2 Zeilen × 2 Spalten, die genau zwei Boxen berühren, "
        "dürfen nicht alle vier dasselbe Paar {X,Y} tragen – das wäre ein "
        "'tödliches Muster' mit zwei Lösungen.\n\n"
        "Daraus folgt: In der 'überflüssigen' Ecke müssen X und Y weg (Typ 1) "
        "bzw. die dort zusätzliche Ziffer wird anderswo gestrichen (Typ 2), damit "
        "das verbotene Muster gar nicht erst entstehen kann.",
    "BUG+1":
        "Auch ein Eindeutigkeits-Trick (nur eine Lösung).\n\n"
        "Wären am Ende alle offenen Zellen zweiwertig und jede Ziffer in jeder "
        "Einheit genau zweimal möglich, hätte das Rätsel zwei Lösungen – das darf "
        "nicht sein.\n\n"
        "Ist nur noch EINE Zelle mit drei Kandidaten übrig, muss dort die Ziffer "
        "stehen, die in ihrer Box dreimal (ungerade) vorkommt – sonst entstünde "
        "genau dieses verbotene Muster.",
    "X-Chain":
        "Eine Kette für eine EINZIGE Ziffer.\n\n"
        "Sie benutzt abwechselnd 'starke' Glieder (eine Einheit hat die Ziffer "
        "nur an zwei Stellen: ist es nicht die eine, dann die andere) und "
        "'schwache' Glieder (zwei sich sehende Zellen: nicht beide), und beginnt "
        "und endet stark.\n\n"
        "Ergebnis: Einer der beiden Kettenenden trägt die Ziffer → sie fällt in "
        "jeder Zelle weg, die beide Enden sieht. Verallgemeinert die Färbung "
        "(fängt u. a. Skyscraper und Two-String-Kite).",
    "XY-Chain":
        "Eine Kette aus lauter ZWEIWERTIGEN Zellen, durch die eine Ziffer Z "
        "durchgereicht wird.\n\n"
        "Start- und Endzelle haben Z als Kandidat; die Kette erzwingt, dass "
        "mindestens eine der beiden am Ende Z ist.\n\n"
        "Folge: Z entfällt in jeder Zelle, die beide Enden sieht. (Der XY-Wing "
        "ist die kürzeste XY-Chain.)",
    "AIC":
        "Alternating Inference Chain – die allgemeine Kette.\n\n"
        "Knoten sind Kandidaten (Zelle + Ziffer), verbunden abwechselnd über "
        "'starke' und 'schwache' Schlüsse. Anders als X-/XY-Chain darf sie dabei "
        "verschiedene Ziffern MISCHEN.\n\n"
        "Weil Anfang oder Ende der Kette wahr ist, fällt jeder Kandidat, der "
        "beide Enden 'schwach' sieht, weg. Damit lassen sich viele Muster "
        "erschlagen, die einzeln keinen Namen haben.",
    "ALS-XZ":
        "ALS = 'fast fertige Gruppe': N Zellen einer Einheit mit N+1 Kandidaten "
        "(es fehlt nur eine Ziffer zum vollständig festgelegten Set).\n\n"
        "Zwei solche Gruppen teilen sich zwei Ziffern X und Z, wobei X "
        "'eingeschränkt' ist (alle X-Kandidaten der einen sehen alle der anderen "
        "→ X liegt in höchstens einer Gruppe). Dann liegt Z sicher in einer der "
        "beiden Gruppen.\n\n"
        "Folge: Z entfällt in jeder Zelle, die alle Z-Kandidaten beider Gruppen "
        "sieht.",
    "ALS-XY-Wing":
        "Drei ALS wie ein XY-Wing verschaltet.\n\n"
        "Ein Pivot-ALS ist über je eine eingeschränkte Ziffer mit zwei "
        "Fühler-ALS verbunden. Teilen die beiden Fühler noch eine weitere Ziffer "
        "Z, liegt Z am Ende sicher in einem der beiden Fühler.\n\n"
        "Folge: Z entfällt in jeder Zelle, die alle Z-Kandidaten beider Fühler "
        "sieht.",
    "Death Blossom":
        "Ein 'Stamm'-Feld mit 2–3 Kandidaten und zu jedem Kandidaten ein "
        "passendes ALS-'Blütenblatt'.\n\n"
        "Welchen Wert der Stamm auch annimmt – das zugehörige Blatt wird "
        "festgelegt ('locked'). Eine Ziffer Z, die alle Blätter gemeinsam haben "
        "(und die kein Stamm-Wert ist), liegt dann sicher in einem Blatt.\n\n"
        "Folge: Z entfällt in jeder Zelle, die alle Z-Kandidaten aller Blätter "
        "sieht.",
    "Sue de Coq":
        "Im Schnittfeld einer Box und einer Linie (Zeile/Spalte) liegen 2–3 "
        "Zellen mit zwei 'Extra'-Kandidaten.\n\n"
        "Ergänzt um je ein ALS im Box-Rest und im Linien-Rest bilden sie "
        "zusammen ein 'Locked Set' (Zellenzahl = Kandidatenzahl). Damit ist jede "
        "beteiligte Ziffer fest auf ihre Zellen in diesem Verbund verteilt.\n\n"
        "Folge: Jede dieser Ziffern fällt außerhalb des Verbunds dort weg, wo sie "
        "alle zugehörigen Zellen sieht.",
}


def _koord(i):
    """Readable cell name 'Z3S5' (1-based) for the feedback."""
    return f"Z{i // 9 + 1}S{i % 9 + 1}"


class TrainingsFeld(QWidget):
    """A display/click cell: large value, otherwise notes in a 3x3 sub-raster. The
    background can show the technique hint (teal) or the note highlighting (violet), a
    frame the selection. Box borders slightly thicker. A click reports row/column AND
    (if a note digit was hit) this digit to the parent widget."""

    geklickt = Signal(int, int, int)   # row, column, digit (0 = no note)

    def __init__(self, zeile, spalte):
        super().__init__()
        self.zeile = zeile
        self.spalte = spalte
        self.wert = 0
        self.notizen = set()
        self.entfernt = set()      # note digits eliminated by the technique -> red +
                                   # struck through (instead of gone)
        self.vorgabe = False       # given/pre-solved number (green/bold)
        self.geloest = False       # number correctly set by the player (light)
        self.hervor = False        # technique hint (teal background)
        self.violett = False       # note highlighting (violet background)
        self.auswahl = False       # currently selected cell (yellow frame)
        self.setFixedSize(56, 56)

    def setze(self, wert, notizen, vorgabe, geloest=False, entfernt=()):
        self.wert = wert
        self.notizen = set(notizen)
        self.entfernt = set(entfernt)
        self.vorgabe = vorgabe
        self.geloest = geloest
        self.update()

    def setze_hervor(self, an):
        self.hervor = an
        self.update()

    def setze_violett(self, an):
        self.violett = an
        self.update()

    def setze_auswahl(self, an):
        self.auswahl = an
        self.update()

    def _ziffer_an_position(self, x, y):
        """Which note digit is at the clicked position? 0 = none (filled cell, or there
        is no note at that spot)."""
        if self.wert != 0 or not self.notizen:
            return 0
        spalte = min(2, max(0, int(x // (self.width() / 3))))
        zeile = min(2, max(0, int(y // (self.height() / 3))))
        ziffer = zeile * 3 + spalte + 1
        return ziffer if ziffer in self.notizen else 0

    def mousePressEvent(self, event):
        pos = event.position()   # QPointF (Qt6)
        ziffer = self._ziffer_an_position(pos.x(), pos.y())
        self.geklickt.emit(self.zeile, self.spalte, ziffer)

    def paintEvent(self, event):
        p = QPainter(self)
        r = self.rect()
        # The technique hint (teal) takes precedence over the note highlighting
        # (violet), so that "Tipp" shows the cells involved even while highlighting is
        # active.
        if self.hervor:
            bg = QColor("#0d5b73")
        elif self.violett:
            bg = QColor(HERVOR_VIOLETT)
        else:
            bg = QColor("#141414")
        p.fillRect(r, bg)
        # thin cell borders + thicker box borders
        p.setPen(QPen(QColor("#2e6b35"), 1))
        p.drawRect(r.adjusted(0, 0, -1, -1))
        p.setPen(QPen(QColor("#4CAF50"), 3))
        if self.spalte % 3 == 0:
            p.drawLine(r.topLeft(), r.bottomLeft())
        if self.zeile % 3 == 0:
            p.drawLine(r.topLeft(), r.topRight())
        if self.spalte == 8:
            p.drawLine(r.topRight(), r.bottomRight())
        if self.zeile == 8:
            p.drawLine(r.bottomLeft(), r.bottomRight())
        if self.wert:
            f = QFont(self.font())
            f.setPointSize(max(12, int(self.height() * 0.42)))
            f.setBold(self.vorgabe)
            p.setFont(f)
            if self.vorgabe:
                p.setPen(QColor("#4CAF50"))       # given: strong green
            elif self.geloest:
                p.setPen(QColor("#8be08f"))       # set by the player: light green
            else:
                p.setPen(QColor("#e0e0e0"))
            p.drawText(r, Qt.AlignCenter, str(self.wert))
        elif self.notizen:
            f = QFont(self.font())
            f.setPointSize(max(6, int(self.height() * 9 / 59)))
            p.setFont(f)
            sb, sh = r.width() / 3, r.height() / 3
            for d in self.notizen:
                idx = d - 1
                sr = QRect(int(r.x() + (idx % 3) * sb), int(r.y() + (idx // 3) * sh),
                           int(sb), int(sh))
                if d in self.entfernt:
                    # eliminated by the technique: red + struck through
                    p.setPen(QColor("#e06666"))
                    p.drawText(sr, Qt.AlignCenter, str(d))
                    p.drawLine(sr.left() + 3, sr.center().y(),
                               sr.right() - 3, sr.center().y())
                else:
                    p.setPen(QColor("#bdbdbd"))
                    p.drawText(sr, Qt.AlignCenter, str(d))
        # selection frame last (on top of everything)
        if self.auswahl:
            p.setPen(QPen(QColor("#d4b106"), 3))
            p.drawRect(r.adjusted(2, 2, -3, -3))
        p.end()


class _ErzeugerWorker(QThread):
    """Generates a training position for `ziel` (target) in the background
    (technique-forcing). Reports the position or None (nothing found within the time
    budget)."""
    fertig = Signal(object)

    def __init__(self, ziel, budget_s=20, parent=None):
        super().__init__(parent)
        self.ziel = ziel
        self.budget_s = budget_s
        self._abbrechen = False

    def abbrechen(self):
        self._abbrechen = True

    def run(self):
        import time
        start = time.time()
        while not self._abbrechen and time.time() - start < self.budget_s:
            board = erzeuge_raetsel(TRAININGS_SCHWIERIGKEIT)
            pos = trainingsposition(board, self.ziel, streng=False)
            if pos is not None:
                if not self._abbrechen:
                    self.fertig.emit(pos)
                return
        if not self._abbrechen:
            self.fertig.emit(None)


class TrainingsWidget(HintergrundWidget):
    zurueck_geklickt = Signal()

    def __init__(self, bild_pfad="assets/images/Metal2.jpg"):
        super().__init__(bild_pfad)
        self.felder = {}          # (row, column) -> TrainingsFeld
        self.werte = [0] * 81     # current board (0 = empty)
        self.kandidaten = [set() for _ in range(81)]  # current notes
        # There can be SEVERAL valid applications of the target technique at this point
        # (e.g. three Swordfish for digits 1/4/6) - the trainer accepts EACH, not just
        # the first. Hence all instances.
        self.instanzen = []       # list of (aktion, schritt), all valid ones
        self.modus = None         # "setzen" (place) or "streichen" (eliminate)
        self.gueltig = set()      # for "streichen": union of all (i,d)
        self.gestrichen = set()   # for "streichen": (i,d) already eliminated
        self.eliminiert = set()   # eliminated (i,d) that stay RED in the grid (instead
                                  # of disappearing - easier to follow)
        self.setz_ziele = {}      # for "setzen": {(i,d): schritt}
        self.gesetzt_zellen = set()   # cells filled by the player (light green)
        self.gewaehlt = None      # currently selected cell (row, column)
        self.hervor_ziffer = None  # note digit currently highlighted in violet
        # Do NOT lock after the technique has been recognised - you may finish the
        # puzzle (full game input). technik_erkannt = technique applied once (coaching
        # off), geloest = whole puzzle done (only then locked).
        self.technik_erkannt = False
        self.geloest = False
        self.notiz_modus = False  # input: False = set value, True = toggle note
        self.loesung = None       # full solution (for detecting "solved")
        self.panel_offen = False  # explanation panel already shown? (it then follows
                                  # the technique selection)
        # Current cell size (base 56). The grid grows with the window as in the main
        # game (resizeEvent -> _skaliere), down to the minimum size.
        self.zellgroesse = self.ZELL_BASIS
        self._ziffer_fontgroesse = 20
        self._skaliere_bf = 15    # current button font/padding (for the notes button style)
        self._skaliere_bp = 9
        self._worker = None
        self.setFocusPolicy(Qt.StrongFocus)
        self._baue_oberflaeche()

    # Base cell size (at medium window size). The grid scales from there with the window
    # (range ZELL_MIN..ZELL_MAX). SPIELBREITE = initial width of the game column
    # (status/answer), set to 9*cell size when scaling.
    ZELL_BASIS = 56
    ZELL_MIN = 40
    ZELL_MAX = 90
    SPIELBREITE = 9 * 56

    def _baue_oberflaeche(self):
        # Everything hangs on ONE grid layout with two columns: column 0 = game column
        # (grid width), column 1 = explanation panel. Title/technique selection/back are
        # in column 0 -> they align with the grid (instead of the window). The panel
        # spans the rows of digit bar + grid, so it is exactly as tall as these two
        # together.
        raster = QGridLayout()
        raster.setHorizontalSpacing(22)
        raster.setVerticalSpacing(4)

        # -- Header: title + "?" guide + technique selection (column 0) -------
        titel_zeile = QHBoxLayout()
        titel_zeile.setAlignment(Qt.AlignCenter)
        titel_zeile.setSpacing(12)
        self.titel = QLabel("Techniken üben")
        self.titel.setStyleSheet("font-size: 30px; color: #4CAF50; background: transparent;")
        titel_zeile.addWidget(self.titel)
        # Small grey "?" as in the main game: short explanation of the controls.
        self.anleitung_button = QPushButton("?")
        self.anleitung_button.setFixedSize(34, 34)
        self.anleitung_button.setFont(QFont("Arial", 14))
        self.anleitung_button.setStyleSheet(
            "padding: 2px; color: #999999; border-color: #999999;")
        self.anleitung_button.setToolTip("Was ist das?")
        self.anleitung_button.clicked.connect(self._on_anleitung_clicked)
        titel_zeile.addWidget(self.anleitung_button)
        raster.addLayout(titel_zeile, 0, 0)

        # No "Technik:" label any more (the title already says it); selection and "Neues
        # Rätsel" side by side with some space.
        wahl_zeile = QHBoxLayout()
        wahl_zeile.setAlignment(Qt.AlignCenter)
        self.wahl = QComboBox()
        self.wahl.addItems(UEBBARE_TECHNIKEN)
        self.wahl.setFixedWidth(230)
        self.wahl.currentTextChanged.connect(self._on_technik_gewechselt)
        wahl_zeile.addWidget(self.wahl)
        wahl_zeile.addSpacing(28)
        neu = QPushButton("Neues Rätsel")
        neu.setFixedWidth(170)
        neu.clicked.connect(self._neues_raetsel)
        wahl_zeile.addWidget(neu)
        self.neu_button = neu
        raster.addLayout(wahl_zeile, 1, 0)

        # -- Hint line + digit bar ABOVE the grid (as in the main game) --------
        self.hinweis = QLabel("Ziffern 1-9: Notizen hervorheben (oder Shift+Zahl)")
        self.hinweis.setAlignment(Qt.AlignCenter)
        self.hinweis.setStyleSheet("font-size: 13px; background: transparent; color: #999999;")
        raster.addWidget(self.hinweis, 2, 0, alignment=Qt.AlignHCenter)

        ziffer_zeile = QHBoxLayout()
        ziffer_zeile.setAlignment(Qt.AlignCenter)
        ziffer_zeile.setSpacing(4)
        self.ziffer_buttons = {}
        for d in range(1, 10):
            b = QPushButton(str(d))
            b.setFixedSize(44, 44)
            # small buttons: override the global padding (otherwise mangled)
            b.setStyleSheet("font-size: 20px; padding: 2px;")
            b.clicked.connect(lambda checked=False, ziffer=d: self._on_hervorheben(ziffer))
            self.ziffer_buttons[d] = b
            ziffer_zeile.addWidget(b)
        raster.addLayout(ziffer_zeile, 3, 0)

        # -- Grid --------------------------------------------------------------
        gitter = QGridLayout()
        gitter.setSpacing(0)
        gitter.setAlignment(Qt.AlignCenter)
        for z in range(9):
            for s in range(9):
                feld = TrainingsFeld(z, s)
                feld.geklickt.connect(self._zelle_geklickt)
                self.felder[(z, s)] = feld
                gitter.addWidget(feld, z, s)
        gitter_box = QWidget()
        gitter_box.setObjectName("gitterBox")
        gitter_box.setLayout(gitter)
        gitter_box.setStyleSheet("#gitterBox { background: transparent; }")
        raster.addWidget(gitter_box, 4, 0, alignment=Qt.AlignHCenter)

        # -- Explanation panel on the right: spans digit bar (3) + grid (4) ----
        raster.addWidget(self._baue_erklaer_panel(), 3, 1, 2, 1)

        # -- Status, concrete answer, hint/show answer (column 0, below grid) --
        # FIXED height (like the answer line), so that messages of varying length do not
        # shift the grid/panel.
        self.status = QLabel("Wähle eine Technik und starte mit „Neues Rätsel“.")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setWordWrap(True)
        self.status.setFixedSize(self.SPIELBREITE, 42)
        self.status.setStyleSheet("font-size: 16px; background: transparent; color: #cccccc;")
        raster.addWidget(self.status, 5, 0, alignment=Qt.AlignHCenter)

        # FIXED height: the concrete step text gets longer after "Auflösen" - with a
        # fixed height this no longer shifts/squeezes grid and panel (the eliminations
        # themselves are shown in red in the grid anyway).
        self.aufloesung = QLabel("")
        self.aufloesung.setAlignment(Qt.AlignCenter)
        self.aufloesung.setWordWrap(True)
        self.aufloesung.setFixedSize(self.SPIELBREITE, 52)
        self.aufloesung.setStyleSheet("font-size: 14px; background: transparent; color: #dddddd;")
        raster.addWidget(self.aufloesung, 6, 0, alignment=Qt.AlignHCenter)

        knopf_zeile = QHBoxLayout()
        knopf_zeile.setAlignment(Qt.AlignCenter)
        self.tipp_button = QPushButton("Tipp (Zellen zeigen)")
        self.tipp_button.clicked.connect(self._tipp)
        self.aufloesen_button = QPushButton("Auflösen")
        self.aufloesen_button.clicked.connect(self._aufloesen)
        # Notes on/off (as in the main game): controls whether a typed digit SETS a
        # value (off) or TOGGLES/eliminates a note (on). For the technique's
        # eliminations + for solving on after the technique.
        self.notizen_button = QPushButton("Notizen: Aus")
        self.notizen_button.clicked.connect(self._on_notizen_toggle)
        for b in (self.tipp_button, self.aufloesen_button, self.notizen_button):
            b.setFixedWidth(180)
            knopf_zeile.addWidget(b)
        raster.addLayout(knopf_zeile, 7, 0)

        self.zurueck_button = QPushButton("Zurück zum Menü")
        self.zurueck_button.setFixedWidth(220)
        self.zurueck_button.clicked.connect(self._on_zurueck_clicked)
        raster.addWidget(self.zurueck_button, 8, 0, alignment=Qt.AlignHCenter)

        # Put the layout into a container, so that the whole block sits centred in the
        # window as a unit (the container is only as wide as necessary).
        raster_box = QWidget()
        raster_box.setObjectName("rasterBox")
        raster_box.setStyleSheet("#rasterBox { background: transparent; }")
        raster_box.setLayout(raster)

        haupt = QVBoxLayout()
        haupt.setAlignment(Qt.AlignCenter)
        haupt.setContentsMargins(30, 4, 30, 4)
        haupt.addWidget(raster_box)

        self._setze_aktiv(False)
        self.setLayout(haupt)
        # The buttons should not steal the keyboard focus (otherwise the digit/arrow
        # keys no longer reach the trainer). Must run after setLayout, so that all child
        # widgets exist.
        for b in (self.neu_button, self.panel_button, self.tipp_button,
                  self.aufloesen_button, self.notizen_button, self.anleitung_button,
                  self.zurueck_button, *self.ziffer_buttons.values()):
            b.setFocusPolicy(Qt.NoFocus)

    def _baue_erklaer_panel(self):
        """Right column: explanation card with technique name, "Wie funktioniert das?"
        button (full width) and the permanently visible, scrollable explanation text.
        Returns the container widget."""
        box = QWidget()
        box.setObjectName("erklaerKarte")
        box.setFixedWidth(360)
        # fixed width, but grows in height (fills the height of the playing area)
        box.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        box.setStyleSheet(
            "#erklaerKarte { background: rgba(0,0,0,0.4); "
            "border: 1px solid #2e6b35; border-radius: 8px; }")
        v = QVBoxLayout(box)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(10)

        self.panel_name = QLabel(self.wahl.currentText())
        self.panel_name.setWordWrap(True)
        self.panel_name.setStyleSheet(
            "font-size: 20px; font-weight: bold; color: #4CAF50; background: transparent;")
        v.addWidget(self.panel_name)

        self.panel_button = QPushButton("Wie funktioniert das?")
        self.panel_button.clicked.connect(self._zeige_technik_erklaerung)
        v.addWidget(self.panel_button)

        self.panel_text = QLabel(PANEL_PLATZHALTER)
        self.panel_text.setWordWrap(True)
        self.panel_text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.panel_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.panel_text.setStyleSheet(
            "font-size: 15px; color: #cfcfcf; background: transparent;")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.panel_text)
        scroll.setFocusPolicy(Qt.NoFocus)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        v.addWidget(scroll, stretch=1)
        return box

    # -- Flow --------------------------------------------------------------

    def _setze_aktiv(self, an):
        """Hint/show answer/notes/digits are only usable when a puzzle is loaded."""
        self.tipp_button.setEnabled(an)
        self.aufloesen_button.setEnabled(an)
        self.notizen_button.setEnabled(an)
        for b in self.ziffer_buttons.values():
            b.setEnabled(an)

    def _etwas_angefangen(self):
        """
        Has the player already worked on the current position? Only then is a
        confirmation worthwhile. In the trainer you press "Neues Rätsel" all the time
        - asking on EVERY click would be annoying, unlike in the main game.
        """
        return bool(self.instanzen) and (
            self.technik_erkannt or self.gestrichen or self.gesetzt_zellen
            or self.eliminiert)

    def _frage_ja_nein(self, titel, text):
        """Confirmation with German buttons (same pattern as in the main game;
        QMessageBox.question would bring English Yes/No buttons)."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(titel)
        box.setText(text)
        ja = box.addButton("Ja", QMessageBox.YesRole)
        box.addButton("Nein", QMessageBox.NoRole)
        box.exec()
        return box.clickedButton() == ja

    def _on_zurueck_clicked(self):
        if self._etwas_angefangen() and not self._frage_ja_nein(
                "Zurück zum Menü",
                "Wirklich zurück zum Menü? Die aktuelle Übungsstellung geht "
                "verloren."):
            return
        # Abort a search that is still running - otherwise it keeps computing unseen for
        # up to 20 s, for an exercise nobody sees any more.
        if self._worker is not None:
            self._worker.abbrechen()
        self.zurueck_geklickt.emit()

    def _neues_raetsel(self):
        if self._worker is not None:
            return
        if self._etwas_angefangen() and not self._frage_ja_nein(
                "Neues Rätsel",
                "Wirklich ein neues Rätsel erzeugen? Die aktuelle "
                "Übungsstellung geht verloren."):
            return
        ziel = self.wahl.currentText()
        self._leere_gitter()
        self.aufloesung.setText("")
        self.instanzen = []
        self.modus = None
        self.gueltig = set()
        self.gestrichen = set()
        self.eliminiert = set()
        self.setz_ziele = {}
        self.gesetzt_zellen = set()
        self.gewaehlt = None
        self.hervor_ziffer = None
        self.technik_erkannt = False
        self.geloest = False
        self.loesung = None
        self._setze_aktiv(False)
        self._aktualisiere_ziffer_buttons()
        self.status.setText(f"Erzeuge ein {ziel}-Rätsel …")
        self.neu_button.setEnabled(False)
        self.wahl.setEnabled(False)
        self._worker = _ErzeugerWorker(ziel, parent=self)
        self._worker.fertig.connect(self._auf_fertig)
        self._worker.start()

    def _auf_fertig(self, pos):
        ziel = self.wahl.currentText()
        self._worker = None
        self.neu_button.setEnabled(True)
        self.wahl.setEnabled(True)
        if pos is None:
            self.status.setText(
                f"Für {ziel} gerade keins gefunden – nochmal „Neues Rätsel“ "
                f"(seltene Techniken brauchen Geduld).")
            return
        werte, kandidaten, instanzen = pos
        self.werte = list(werte)
        self.kandidaten = [set(k) for k in kandidaten]
        self.instanzen = instanzen
        self.technik_erkannt = False
        self.geloest = False
        self.gewaehlt = None
        self.gesetzt_zellen = set()
        self.gestrichen = set()
        self.eliminiert = set()
        self.hervor_ziffer = None
        # Remember the full solution (for "puzzle solved" when solving on). The
        # positioned state has a unique solution.
        board = [self.werte[r * 9:(r + 1) * 9] for r in range(9)]
        loesung_board = loese_raetsel(board)
        self.loesung = ([w for zeile in loesung_board for w in zeile]
                        if loesung_board is not None else None)
        # Mode from the first instance (all instances of a technique are alike: either
        # all "setzen" or all "streichen").
        self.modus = instanzen[0][0][0]
        # Elimination techniques need notes mode (click a candidate away) -> on; placing
        # techniques (BUG+1) value mode -> off. Can be switched at any time.
        self.notiz_modus = (self.modus == "streichen")
        self._aktualisiere_notizen_button()
        if self.modus == "setzen":
            self.setz_ziele = {(akt[1], akt[2]): schr for (akt, schr) in instanzen}
            self.gueltig = set()
            self.status.setText(
                f"Finde den {ziel}: die richtige Ziffer in die richtige Zelle setzen "
                f"(Zelle wählen, Ziffer tippen).")
        else:
            self.setz_ziele = {}
            self.gueltig = set()
            for (akt, _schr) in instanzen:
                self.gueltig |= set(akt[1])
            zusatz = " Mehrere möglich – einer genügt." if len(instanzen) > 1 else ""
            self.status.setText(
                f"Finde den {ziel}: die Kandidaten wegklicken (Notizen sind an)."
                f"{zusatz}")
        # Show the board
        for i in range(81):
            self._zeige_feld(i)
        self._aktualisiere_ziffer_buttons()
        self._setze_aktiv(True)
        self.setFocus()

    # -- Display helpers ---------------------------------------------------

    def _zeige_feld(self, i):
        """Redraws a cell (value/notes + red eliminations + violet highlighting)."""
        z, s = i // 9, i % 9
        feld = self.felder[(z, s)]
        entfernt = {d for d in self.kandidaten[i] if (i, d) in self.eliminiert}
        # Given = filled in the position (green/bold); set by the player = light green
        vorgabe = self.werte[i] != 0 and i not in self.gesetzt_zellen
        feld.setze(self.werte[i], self.kandidaten[i], vorgabe,
                   i in self.gesetzt_zellen, entfernt)
        feld.setze_violett(self.hervor_ziffer is not None and self.werte[i] == 0
                           and self.hervor_ziffer in self.kandidaten[i])

    def _waehle(self, z, s):
        if self.gewaehlt is not None:
            self.felder[self.gewaehlt].setze_auswahl(False)
        self.gewaehlt = (z, s)
        self.felder[(z, s)].setze_auswahl(True)

    def _zelle_geklickt(self, z, s, ziffer):
        if not self.instanzen:
            return
        self._waehle(z, s)
        self.setFocus()
        # Clicked directly on a note digit -> apply the action to it (notiz_modus
        # decides in _aktion_versuch: eliminate or set a value).
        if ziffer and not self.geloest:
            self._aktion_versuch(z, s, ziffer)

    # -- Note highlighting (as in the main game) ---------------------------

    def _on_hervorheben(self, d):
        if not self.instanzen:
            return
        # Toggle: the same digit again -> off.
        self.hervor_ziffer = None if self.hervor_ziffer == d else d
        for i in range(81):
            self._zeige_feld(i)
        self._aktualisiere_ziffer_buttons()

    def _aktualisiere_ziffer_buttons(self):
        # The font size follows the scaling (_ziffer_fontgroesse); the active digit
        # additionally gets a violet background. IMPORTANT: _skaliere calls this method
        # after resizing, otherwise the active colour would be gone.
        fs = self._ziffer_fontgroesse
        for d, b in self.ziffer_buttons.items():
            if d == self.hervor_ziffer:
                b.setStyleSheet(
                    f"font-size: {fs}px; padding: 2px; background: {HERVOR_VIOLETT};")
            else:
                b.setStyleSheet(f"font-size: {fs}px; padding: 2px;")

    # -- Scaling (the grid grows with the window, as in the main game) -----

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._skaliere()

    def _skaliere(self):
        """
        Adapts the cell size to the window size (width AND height), analogous to
        _skaliere in the main game. Note/value fonts in the grid depend on the cell
        height (TrainingsFeld.paintEvent) and therefore grow automatically. Width: 9*z
        + panel (360) + spacing. Height: above/below the grid sit
        title/selection/digit bar/status/answer/buttons, the rest is for the grid. The
        cell size stays within [ZELL_MIN, ZELL_MAX].
        """
        if not self.felder:
            return  # during construction
        # Height: the space needed ABOVE/BELOW the grid grows with z (buttons, digit
        # bar, fonts scale) - measured ~ 14.5*z + 80. Solved for z (with a safety
        # margin): z <= (H - 90) / 15. With a fixed deduction the bottom grid row used
        # to be squeezed at MEDIUM window sizes (the frame cut off at the bottom) -
        # min/max happened to be fine. Width: 9*z + panel(360) + spacing(~82).
        z = min((self.width() - 450) // 9, (self.height() - 90) // 15)
        z = max(self.ZELL_MIN, min(z, self.ZELL_MAX))
        if z == self.zellgroesse:
            return
        self.zellgroesse = z
        f = z / self.ZELL_BASIS
        for feld in self.felder.values():
            feld.setFixedSize(z, z)
        breite = 9 * z
        self.status.setFixedSize(breite, int(42 * f))
        self.status.setStyleSheet(
            f"font-size: {max(11, int(16 * f))}px; background: transparent; color: #cccccc;")
        self.aufloesung.setFixedSize(breite, int(52 * f))
        self.aufloesung.setStyleSheet(
            f"font-size: {max(10, int(14 * f))}px; background: transparent; color: #dddddd;")
        self.titel.setStyleSheet(
            f"font-size: {int(30 * f)}px; color: #4CAF50; background: transparent;")
        self.hinweis.setStyleSheet(
            f"font-size: {max(10, int(13 * f))}px; background: transparent; color: #999999;")
        self._ziffer_fontgroesse = max(12, int(20 * f))
        for b in self.ziffer_buttons.values():
            b.setFixedSize(int(44 * f), int(44 * f))
        self._aktualisiere_ziffer_buttons()
        # Scale control buttons + technique selection, too (font/padding/width).
        # IMPORTANT: without a smaller padding the global QSS padding fixes the buttons
        # at ~58px height - in the smallest window the bottom row of buttons would then
        # be cut off.
        bf = max(10, int(15 * f))
        bp = max(3, int(9 * f))
        for b, basisbreite in ((self.neu_button, 170), (self.tipp_button, 180),
                               (self.aufloesen_button, 180), (self.notizen_button, 180),
                               (self.zurueck_button, 220)):
            b.setStyleSheet(f"font-size: {bf}px; padding: {bp}px;")
            b.setFixedWidth(int(basisbreite * f))
        self.wahl.setFixedWidth(max(160, int(230 * f)))
        self._skaliere_bf = bf  # remember font/padding (for the notes button style)
        self._skaliere_bp = bp
        self._aktualisiere_notizen_button()  # active background after restyling

    # -- Player input (checking the action) --------------------------------

    def _aktion_versuch(self, z, s, d):
        """Apply a typed/clicked digit to a cell. notiz_modus decides: set a value (off)
        or toggle/eliminate a note (on)."""
        if self.geloest or not self.instanzen:
            return
        i = z * 9 + s
        if self.notiz_modus:
            self._notiz_toggle(i, d)
        else:
            self._wert_setzen(i, d)

    def _wert_setzen(self, i, d):
        """Enters a value (free input / placing technique). Positioned givens stay
        untouched; cells set by the player can be changed."""
        if self.werte[i] != 0 and i not in self.gesetzt_zellen:
            return  # positioned given - do not overwrite
        self.werte[i] = d
        self.gesetzt_zellen.add(i)
        self._zeige_feld(i)
        if not self.technik_erkannt and self.modus == "setzen":
            self._pruefe_setz_technik(i, d)
        self._pruefe_geloest()

    def _notiz_toggle(self, i, d):
        """Note on/off. Existing note -> eliminate in red (or take the elimination back);
        missing one -> add as a free note. Only on empty cells."""
        if self.werte[i] != 0:
            return
        if d in self.kandidaten[i]:
            if (i, d) in self.eliminiert:          # undo the elimination
                self.eliminiert.discard((i, d))
                self.gestrichen.discard((i, d))
            else:                                   # eliminate (mark red)
                self.gestrichen.add((i, d))
                self.eliminiert.add((i, d))
                if not self.technik_erkannt and self.modus == "streichen":
                    self._pruefe_streich_technik(i, d)
        else:                                       # add a free note
            self.kandidaten[i].add(d)
        self._zeige_feld(i)

    def _pruefe_setz_technik(self, i, d):
        """Coaching for placing techniques (e.g. BUG+1): are cell + digit right?"""
        schritt = self.setz_ziele.get((i, d))
        if schritt is not None:
            self._technik_geschafft(schritt)
        elif any(zi == i for (zi, zd) in self.setz_ziele):
            self.status.setText(
                f"In {_koord(i)} ist {d} nicht die gesuchte Ziffer – überleg noch mal.")
        else:
            self.status.setText(
                f"{_koord(i)} ist nicht die Zelle, die diese Technik füllt.")

    def _pruefe_streich_technik(self, i, d):
        """Coaching for elimination techniques: does the elimination belong to the
        technique? If a complete pattern has been reached -> success."""
        ziel = self.wahl.currentText()
        if (i, d) in self.gueltig:
            fertige = [schr for (akt, schr) in self.instanzen
                       if set(akt[1]) <= self.gestrichen]
            if fertige:
                self._technik_geschafft(fertige[0])
                return
            offen = [len(set(akt[1]) - self.gestrichen)
                     for (akt, _schr) in self.instanzen
                     if self.gestrichen <= set(akt[1])]
            if offen:
                self.status.setText(
                    f"Richtig gestrichen! Noch {min(offen)} für einen "
                    f"vollständigen {ziel}.")
            else:
                self.status.setText(
                    "Gültige Streichung – aber vervollständige EIN Muster "
                    "(nicht zwei mischen).")
        else:
            self.status.setText(
                f"{d} in {_koord(i)} entfällt hier nicht durch {ziel} "
                f"(erlaubt, aber führt nicht zum Ziel).")

    def _technik_geschafft(self, schritt):
        """Target technique recognised once: praise, but do NOT lock - solving on is
           possible."""
        self.technik_erkannt = True
        _, name, ort, text, zellen = schritt
        self._hebe_hervor(zellen)
        self.status.setText(
            f"Richtig! {name} angewendet – du kannst weiterlösen oder ein "
            f"neues Rätsel wählen.")
        self.aufloesung.setText(f"{name} – {ort}\n{text}")

    def _pruefe_geloest(self):
        """Is the whole puzzle filled correctly? -> win (then locked). All cells full but
        something wrong -> message."""
        if self.geloest or self.loesung is None:
            return
        if any(w == 0 for w in self.werte):
            return
        if self.werte == self.loesung:
            self.geloest = True
            self.status.setText("🤘 Rätsel vollständig gelöst!")
            # As on the other screens: a win is celebrated, not just noted in the status
            # line. self.geloest prevents the message from appearing several times.
            QMessageBox.information(
                self, "Geschafft!",
                "Rätsel vollständig gelöst! 🤘\n\n"
                "Mit „Neues Rätsel“ geht es zur nächsten Übungsstellung.")
        else:
            self.status.setText(
                "Alle Felder gefüllt – aber irgendwo steckt noch ein Fehler.")

    def _loesche_wert(self, i):
        """Remove a value set by the player (Backspace/Delete)."""
        if i in self.gesetzt_zellen:
            self.werte[i] = 0
            self.gesetzt_zellen.discard(i)
            self._zeige_feld(i)

    def _on_anleitung_clicked(self):
        """Short guide to the trainer (the small "?" next to the title), analogous to the
        main game through a QMessageBox with its own "Alles klar" button."""
        box = QMessageBox(self)
        box.setWindowTitle("Techniken üben")
        box.setText(
            "<b>Techniken üben</b><br><br>"
            "• Wähle oben eine <b>Technik</b>. Das Rätsel steht dann an einer "
            "Stelle, wo diese Technik als Nächstes greift – erkenne sie und wende "
            "sie selbst an. Es geht ums <b>Erkennen und Anwenden</b> der Technik; "
            "an dieser Stelle wäre manchmal auch ein einfacherer Zug möglich – "
            "das ist fürs Üben nicht wichtig.<br><br>"
            "• <b>Streichen</b>: die Notiz-Ziffer direkt anklicken (bei "
            "Streich-Techniken sind die Notizen an). Oder eine Zelle wählen "
            "(Klick / Pfeiltasten) und die Ziffer tippen.<br><br>"
            "• <b>Notizen: An/Aus</b> schaltet um, ob eine getippte Ziffer eine "
            "<b>Notiz</b> setzt bzw. streicht (An) oder einen <b>Wert</b> einträgt "
            "(Aus); die Rücktaste löscht einen gesetzten Wert.<br><br>"
            "• <b>Ziffernleiste 1–9</b> (oder Shift+Zahl): hebt alle Zellen mit "
            "dieser Notiz hervor – reine Sehhilfe fürs Muster.<br><br>"
            "• <b>Tipp</b> markiert die beteiligten Zellen. <b>Auflösen</b> macht "
            "den Schritt vor (gestrichene Notizen erscheinen rot).<br><br>"
            "• <b>Wie funktioniert das?</b> (rechts) erklärt die gewählte Technik "
            "grundsätzlich – der Text bleibt stehen und folgt der Auswahl.<br><br>"
            "• Ist die Technik angewendet, kannst du <b>weiterlösen</b> – füllst du "
            "das ganze Rätsel richtig, kommt „Rätsel gelöst“."
        )
        box.addButton("Alles klar", QMessageBox.AcceptRole)
        box.exec()

    def _on_notizen_toggle(self):
        self.notiz_modus = not self.notiz_modus
        self._aktualisiere_notizen_button()

    def _aktualisiere_notizen_button(self):
        """Label + active background of the notes button (violet when on), analogous to
        the main game. Also called after _skaliere (which resets the style)."""
        an = self.notiz_modus
        self.notizen_button.setText("Notizen: An" if an else "Notizen: Aus")
        bf = getattr(self, "_skaliere_bf", 15)
        bp = getattr(self, "_skaliere_bp", 9)
        hg = f" background: {HERVOR_VIOLETT};" if an else ""
        self.notizen_button.setStyleSheet(f"font-size: {bf}px; padding: {bp}px;{hg}")

    # -- Help / giving up -------------------------------------------------

    def _zeige_technik_erklaerung(self):
        """Permanently shows the general explanation of the chosen technique in the right
        panel (stays visible while practising). Always available, even without a
        puzzle loaded - you can read up in advance."""
        ziel = self.wahl.currentText()
        self.panel_offen = True
        self.panel_text.setStyleSheet(
            "font-size: 15px; color: #e6e6e6; background: rgba(0,0,0,0.55); "
            "padding: 12px; border-radius: 6px;")
        self.panel_text.setText(TECHNIK_ERKLAERUNG.get(
            ziel, "Für diese Technik ist noch keine Erklärung hinterlegt."))

    def _on_technik_gewechselt(self, name):
        """When the technique in the dropdown changes, the panel follows: the name at the
        top is updated, and if the explanation is already shown, it is rewritten for
        the new technique (no outdated text)."""
        self.panel_name.setText(name)
        if self.panel_offen:
            self._zeige_technik_erklaerung()

    def _tipp(self):
        if not self.instanzen:
            return
        # Show one concrete instance (the first) - there may be several.
        self._hebe_hervor(self.instanzen[0][1][4])

    def _aufloesen(self):
        """Give up: demonstrate and explain ONE instance (the first). The board stays
        playable afterwards (solving on)."""
        if not self.instanzen or self.geloest:
            return
        aktion, schritt = self.instanzen[0]
        if aktion[0] == "setzen":
            _, i, d = aktion
            self.werte[i] = d
            self.kandidaten[i] = set()
            self.gesetzt_zellen.add(i)
            self._zeige_feld(i)
        else:
            for (i, d) in aktion[1]:
                self.gestrichen.add((i, d))
                self.eliminiert.add((i, d))  # mark red instead of deleting
                self._zeige_feld(i)
        self.technik_erkannt = True
        _, name, ort, text, zellen = schritt
        self._hebe_hervor(zellen)
        self.status.setText(
            f"Auflösung: {name}. Du kannst weiterlösen oder ein neues Rätsel wählen.")
        self.aufloesung.setText(f"{name} – {ort}\n{text}")
        # When giving up, also bring the general explanation of the technique into the
        # panel (the concrete step alone often does not say WHY the technique works).
        # Stays visible, no dialog.
        self._zeige_technik_erklaerung()
        self._pruefe_geloest()

    def _hebe_hervor(self, zellen_flach):
        markiert = {(i // 9, i % 9) for i in zellen_flach}
        for (z, s), feld in self.felder.items():
            feld.setze_hervor((z, s) in markiert)

    def _leere_gitter(self):
        for feld in self.felder.values():
            feld.setze(0, set(), False)
            feld.setze_hervor(False)
            feld.setze_violett(False)
            feld.setze_auswahl(False)

    # -- Keyboard ----------------------------------------------------------

    def keyPressEvent(self, event):
        if not self.instanzen:
            super().keyPressEvent(event)
            return
        taste = event.key()
        # Arrow keys: move the selection (starts in the middle if there is none)
        if taste in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            z, s = self.gewaehlt if self.gewaehlt is not None else (4, 4)
            if taste == Qt.Key_Left:
                s = (s - 1) % 9
            elif taste == Qt.Key_Right:
                s = (s + 1) % 9
            elif taste == Qt.Key_Up:
                z = (z - 1) % 9
            else:
                z = (z + 1) % 9
            self._waehle(z, s)
            return
        # Shift+1..9: note highlighting. While Shift is held, event.key()/text() returns
        # a special character depending on the layout - nativeVirtualKey, however,
        # reliably gives VK_1..VK_9 (0x31..0x39). Same pattern as in the main game
        # (sudoku_widget._on_ziffer_hervorheben).
        vk = event.nativeVirtualKey()
        if (event.modifiers() & Qt.ShiftModifier) and 0x31 <= vk <= 0x39:
            self._on_hervorheben(vk - 0x30)
            return
        # Backspace/Delete: delete a value you set yourself in the selected cell.
        if taste in (Qt.Key_Backspace, Qt.Key_Delete) and not self.geloest:
            if self.gewaehlt is not None:
                z, s = self.gewaehlt
                self._loesche_wert(z * 9 + s)
            return
        # Plain digit 1-9: apply the action to the selected cell.
        text = event.text()
        if text in "123456789" and not self.geloest:
            if self.gewaehlt is None:
                self.status.setText("Wähle zuerst eine Zelle.")
            else:
                z, s = self.gewaehlt
                self._aktion_versuch(z, s, int(text))
            return
        super().keyPressEvent(event)
