import sys
import json
import os

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QFrame,
    QLabel,
    QComboBox,
    QPushButton,
    QMessageBox,
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon

from sudoku_logic import erzeuge_raetsel, loese_raetsel
from sudoku_widget import SudokuWidget, spielstand_pfad
from eingabe_widget import EingabeWidget
from pit_widget import PitWidget
from training_widget import TrainingsWidget
from raetsel_pool import Vorrat, kette_zu_board
from killer_widget import KillerWidget
from killer_auswahl import KillerAuswahl
from killer_pool import hole_raetsel, vorrat as killer_vorrat
from killer_logic import KillerRaetsel
from styles import lade_schriften, baue_stylesheet
from hintergrund_widget import HintergrundWidget
from pfade import ressourcen_pfad, speicher_pfad


class _RaetselWorker(QThread):
    """
    Generates a puzzle in the background, so that the UI does not freeze during hole
    digging (can take over a second at high difficulty).
    """
    fertig = Signal(list, list)

    def __init__(self, schwierigkeit, parent=None):
        super().__init__(parent)
        self.schwierigkeit = schwierigkeit

    def run(self):
        board = erzeuge_raetsel(self.schwierigkeit)
        loesung = loese_raetsel(board)
        self.fertig.emit(board, loesung)


class _KillerWorker(QThread):
    """Draws/generates a Killer puzzle in the background (Schwer/Experte can take several
    seconds live)."""
    fertig = Signal(object)

    def __init__(self, stufe, parent=None):
        super().__init__(parent)
        self.stufe = stufe

    def run(self):
        self.fertig.emit(hole_raetsel(self.stufe))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MiZoku")
        self.setWindowIcon(QIcon(ressourcen_pfad("assets/icon.ico")))
        # Minimum size: below this the grid would become too small to read (the widgets
        # scale their content dynamically, see _skaliere() in sudoku_widget.py /
        # eingabe_widget.py)
        self.setMinimumSize(900, 720)
        self.resize(1300, 910)

        schriften = lade_schriften()
        self.setStyleSheet(baue_stylesheet(schriften["titel"], schriften["buttons"]))

        self.letzte_schwierigkeit = 0.5
        self._lade_einstellungen()

        # "Into the Pit": the puzzle stock is only loaded when the mode is entered
        # (lazy). aktuelles_pit_band remembers whether the running game is a Pit puzzle
        # ("Neues Spiel" then draws a new one from the same band instead of generating a
        # hole-based one).
        self.vorrat = None
        self.aktuelles_pit_band = None

        self._build_menu()

    def _lade_einstellungen(self):
        """
        Reads the last chosen difficulty from einstellungen.json (stored next to the
        .exe like the save games). If the file is missing or broken, the default (5)
        stays - same idea as on the phone, where the level is part of the save game.
        """
        try:
            with open(speicher_pfad("einstellungen.json"), "r", encoding="utf-8") as datei:
                daten = json.load(datei)
            stufe = int(daten.get("letzte_stufe", 5))
            if 1 <= stufe <= 9:
                self.letzte_schwierigkeit = stufe / 10
        except (OSError, ValueError, json.JSONDecodeError):
            pass

    def _speichere_einstellungen(self):
        try:
            with open(speicher_pfad("einstellungen.json"), "w", encoding="utf-8") as datei:
                json.dump(
                    {"letzte_stufe": round(self.letzte_schwierigkeit * 10)},
                    datei,
                )
        except OSError:
            pass  # e.g. a write-protected folder - then simply without remembering

    def closeEvent(self, event):
        """
        Closing the window while a background thread is running ("+ mehr", puzzle
        generation, practice position): without intervention Python removes the
        QThread object on exit while the thread is still computing - Qt then aborts
        the whole process ("QThread destroyed while running", reproduced: exit code
        127 instead of 0). So ask every running thread to stop and wait for it. That
        can take as long as one attempt (a few seconds) - so the window disappears
        first and the waiting happens unseen.
        """
        self.hide()
        faeden = set(self.findChildren(QThread))
        for name in ("_raetsel_worker", "_killer_worker"):
            faden = getattr(self, name, None)
            if faden is not None:
                faeden.add(faden)
        for faden in faeden:
            if faden.isRunning():
                abbrechen = getattr(faden, "abbrechen", None)
                if abbrechen is not None:
                    abbrechen()
                faden.wait()
        super().closeEvent(event)

    def _build_menu(self):
        container = HintergrundWidget("assets/images/Metal1.jpg")
        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(31)
        layout.setContentsMargins(130, 40, 130, 40)

        title_label = QLabel("MiZoku")
        title_label.setObjectName("titel")
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet("background: transparent;")
        layout.addWidget(title_label)

        # Button area as a grid: the four main actions left-aligned below each other,
        # the difficulty dropdown to the RIGHT of "Spiel starten" - it ONLY applies to
        # the quick game (it used to sit misleadingly at the very top above all buttons,
        # although Into the Pit / Eigenes Rätsel / Techniken üben do not use it at all).
        # Order: what starts a game on top (Spiel starten, Into the Pit, Eigenes
        # Rätsel), "Techniken üben" set apart by a divider as a practice mode.
        button_raster = QGridLayout()
        button_raster.setHorizontalSpacing(16)
        button_raster.setVerticalSpacing(16)

        def _menue_button(text, slot):
            knopf = QPushButton(text)
            knopf.clicked.connect(slot)
            knopf.setFixedSize(286, 65)
            knopf.setStyleSheet("font-size: 23px;")
            return knopf

        button_raster.addWidget(
            _menue_button("Spiel starten", self._on_start_clicked), 0, 0)

        # Difficulty to its right - a small "Stufe" dropdown, visibly belonging to
        # "Spiel starten".
        stufe_zeile = QHBoxLayout()
        stufe_zeile.setSpacing(8)
        # Label and dropdown get the buttons' metal font: they were the only spot in the
        # menu using the system font and looked out of place.
        schrift_buttons = lade_schriften()["buttons"]
        stufe_label = QLabel("Stufe")
        stufe_label.setStyleSheet(
            f'font-family: "{schrift_buttons}"; font-size: 21px; '
            f'color: #4CAF50; background: transparent;')
        stufe_zeile.addWidget(stufe_label)
        self.difficulty_box = QComboBox()
        self.difficulty_box.addItems([str(stufe) for stufe in range(1, 10)])
        # Preselect the last level played (from einstellungen.json or from this
        # session); on the very first start that is 5
        self.difficulty_box.setCurrentText(str(round(self.letzte_schwierigkeit * 10)))
        self.difficulty_box.setFixedWidth(96)
        self.difficulty_box.setStyleSheet(
            f'font-family: "{schrift_buttons}"; font-size: 21px; '
            f'color: #4CAF50; padding: 8px;')
        stufe_zeile.addWidget(self.difficulty_box)
        button_raster.addLayout(stufe_zeile, 0, 1,
                                alignment=Qt.AlignLeft | Qt.AlignVCenter)

        button_raster.addWidget(
            _menue_button("Into the Pit", self._on_pit_clicked), 1, 0)
        button_raster.addWidget(
            _menue_button("Eigenes Rätsel", self._on_eigenes_raetsel_clicked), 2, 0)

        # Killer Sudoku (extra mode). Since the selection screen exists, the level
        # choice lives there (with stock count and new puzzles) - no dropdown needed
        # here any more.
        button_raster.addWidget(
            _menue_button("Killer-MiZoku", self._on_killer_clicked), 3, 0)

        # Thin divider: "Techniken üben" is a practice mode, it does not start a game
        trennlinie = QFrame()
        trennlinie.setFrameShape(QFrame.HLine)
        trennlinie.setFixedWidth(286)
        trennlinie.setStyleSheet("background: #2e6b35; max-height: 2px; border: none;")
        button_raster.addWidget(trennlinie, 4, 0, alignment=Qt.AlignHCenter)

        button_raster.addWidget(
            _menue_button("Techniken üben", self._on_training_clicked), 5, 0)

        raster_container = QWidget()
        # IMPORTANT: scope by #objectName - otherwise a bare "background: transparent"
        # also hits the child buttons (makes them see-through), a known pitfall (see
        # training_widget).
        raster_container.setObjectName("menueRaster")
        raster_container.setStyleSheet("#menueRaster { background: transparent; }")
        raster_container.setLayout(button_raster)
        layout.addWidget(raster_container, alignment=Qt.AlignCenter)

        laden_zeile = QHBoxLayout()
        for slot in (1, 2, 3):
            laden_button = QPushButton(f"Laden Slot {slot}")
            laden_button.setFixedSize(195, 52)
            laden_button.setEnabled(os.path.exists(spielstand_pfad(slot)))
            laden_button.clicked.connect(lambda checked=False, s=slot: self._on_laden_clicked(s))
            laden_zeile.addWidget(laden_button)
        layout.addLayout(laden_zeile)

        container.setLayout(layout)
        self.setCentralWidget(container)

    def _on_start_clicked(self):
        stufe = int(self.difficulty_box.currentText())
        self.letzte_schwierigkeit = stufe / 10
        self._speichere_einstellungen()
        self.aktuelles_pit_band = None  # hole-based game, not a Pit puzzle
        self._starte_raetsel_erzeugung(self.letzte_schwierigkeit)

    def _on_pit_clicked(self):
        if self.vorrat is None:
            try:
                self.vorrat = Vorrat()
            except (OSError, ValueError):
                QMessageBox.warning(
                    self,
                    "Into the Pit",
                    "Der Rätsel-Vorrat (data/raetsel_vorrat.json) wurde nicht "
                    "gefunden. Er wird mit baue_raetsel_vorrat.py erzeugt.",
                )
                return
        self.pit_widget = PitWidget(self.vorrat)
        self.setCentralWidget(self.pit_widget)
        self.pit_widget.zurueck_geklickt.connect(self._build_menu)
        self.pit_widget.band_gewaehlt.connect(self._starte_pit_raetsel)

    def _on_training_clicked(self):
        self.training_widget = TrainingsWidget()
        self.setCentralWidget(self.training_widget)
        self.training_widget.zurueck_geklickt.connect(self._build_menu)

    # -- Killer Sudoku ----------------------------------------------------

    def _on_killer_clicked(self):
        """Show the Killer selection: level cards with stock count and new puzzles (the
        counterpart of PitWidget in classic mode)."""
        self.killer_auswahl = KillerAuswahl(killer_vorrat())
        self.setCentralWidget(self.killer_auswahl)
        self.killer_auswahl.zurueck_geklickt.connect(self._build_menu)
        self.killer_auswahl.stufe_gewaehlt.connect(self._on_killer_stufe_gewaehlt)

    def _on_killer_stufe_gewaehlt(self, stufe):
        self.aktuelle_killer_stufe = stufe
        self._starte_killer_erzeugung()

    def _starte_killer_erzeugung(self):
        lade_label = QLabel("Killer-Rätsel wird erzeugt …")
        lade_label.setAlignment(Qt.AlignCenter)
        lade_label.setStyleSheet("font-size: 26px;")
        self.setCentralWidget(lade_label)
        self._killer_worker = _KillerWorker(self.aktuelle_killer_stufe)
        self._killer_worker.fertig.connect(self._on_killer_erzeugt)
        self._killer_worker.start()

    def _on_killer_erzeugt(self, raetsel):
        self.killer_widget = KillerWidget(raetsel, self.aktuelle_killer_stufe)
        self.setCentralWidget(self.killer_widget)
        self.killer_widget.zurueck_geklickt.connect(self._build_menu)
        self.killer_widget.neues_spiel_angefordert.connect(self._starte_killer_erzeugung)

    def _starte_pit_raetsel(self, band):
        kette = self.vorrat.ziehe(band)
        if kette is None:
            return  # Band empty - should never happen with a filled stock
        self.aktuelles_pit_band = band
        board = kette_zu_board(kette)
        loesung = loese_raetsel(board)
        # Meister puzzles (Into the Pit VI) carry a pre-baked name hint (which hard
        # technique); Explain shows it when it gets stuck.
        self._zeige_sudoku_widget(board, loesung,
                                  pit_hinweis=self.vorrat.hinweis(kette))

    @staticmethod
    def _ist_gitter(wert, leer_erlaubt=True):
        """
        Is this a 9x9 grid of numbers? Good enough as a shape check for a loaded save
        game. The content (does the solution match the board?) is deliberately NOT
        checked - this is only about the file having the right shape, so that the game
        does not stumble halfway through building the screen.
        """
        if not isinstance(wert, list) or len(wert) != 9:
            return False
        for zeile in wert:
            if not isinstance(zeile, list) or len(zeile) != 9:
                return False
            for feld in zeile:
                if feld is None and leer_erlaubt:
                    continue
                if not isinstance(feld, int) or isinstance(feld, bool):
                    return False
                if not 0 <= feld <= 9:
                    return False
        return True

    def _on_laden_clicked(self, slot):
        # Load robustly: a corrupt or incomplete save game must NOT crash the app -
        # rather show a message and stay in the menu (same safeguard as in the other
        # loaders _lade_einstellungen / Vorrat).
        try:
            with open(spielstand_pfad(slot), "r", encoding="utf-8") as datei:
                daten = json.load(datei)
        except (OSError, ValueError):
            self._lade_fehler(slot)
            return

        # Valid JSON does not mean a usable save game: a file with a list instead of an
        # object used to get this far and then broke the following .get().
        if not isinstance(daten, dict):
            self._lade_fehler(slot)
            return

        # Killer save games (field "modus": "killer") share the same slots -> load them
        # into the Killer screen. Old non-Killer saves do not have the field.
        if daten.get("modus") == "killer":
            self._lade_killer(daten, slot)
            return

        try:
            board = daten["original_board"]
            loesung = daten["loesung"]
            eingaben = daten["eingaben"]
        except (KeyError, TypeError):
            self._lade_fehler(slot)
            return

        # Check the shape of the three grids. Without this, a save game with e.g. a
        # string under "eingaben" only hit an IndexError while filling the grid - in the
        # middle of building, with a half-finished screen.
        if not (self._ist_gitter(board) and self._ist_gitter(loesung)
                and self._ist_gitter(eingaben)):
            self._lade_fehler(slot)
            return

        start_sekunden = daten.get("sekunden", 0)
        notizen_liste = daten.get("notizen", [])

        self.aktuelles_pit_band = None  # a loaded game counts as generic
        self._zeige_sudoku_widget(board, loesung, start_sekunden)
        self.sudoku_widget.lade_eingaben(eingaben)
        self.sudoku_widget.lade_notizen(notizen_liste)
        # .get: old save games without the notepad/marker field must not crash
        self.sudoku_widget.lade_merkzettel(daten.get("merkzettel", ""))
        self.sudoku_widget.lade_markierungen(daten.get("markierungen", []))

    def _lade_fehler(self, slot):
        QMessageBox.warning(
            self, "Laden fehlgeschlagen",
            f"Spielstand {slot} konnte nicht geladen werden "
            "(Datei fehlt oder ist beschädigt).")

    def _lade_killer(self, daten, slot):
        try:
            raetsel = KillerRaetsel.from_dict(daten)
            eingaben = daten["eingaben"]
            stufe = daten.get("stufe", "leicht")
        except (KeyError, TypeError, ValueError):
            self._lade_fehler(slot)
            return
        # Same shape check as for the classic save (see there)
        if not self._ist_gitter(eingaben) or not isinstance(stufe, str):
            self._lade_fehler(slot)
            return
        self.aktuelle_killer_stufe = stufe
        self.killer_widget = KillerWidget(
            raetsel, stufe, start_sekunden=daten.get("sekunden", 0))
        self.setCentralWidget(self.killer_widget)
        self.killer_widget.zurueck_geklickt.connect(self._build_menu)
        self.killer_widget.neues_spiel_angefordert.connect(self._starte_killer_erzeugung)
        self.killer_widget.lade_eingaben(eingaben)
        self.killer_widget.lade_notizen(daten.get("notizen", []))
        self.killer_widget.lade_markierungen(daten.get("markierungen", []))
        # .get: Killer saves from before the combination helper do not have the field
        # yet.
        self.killer_widget.lade_helfer(daten.get("helfer", []))

    def _on_eigenes_raetsel_clicked(self):
        self.eingabe_widget = EingabeWidget()
        self.setCentralWidget(self.eingabe_widget)
        self.eingabe_widget.zurueck_geklickt.connect(self._build_menu)
        self.eingabe_widget.raetsel_uebernommen.connect(self._on_eigenes_raetsel_uebernommen)

    def _on_eigenes_raetsel_uebernommen(self, board, loesung):
        self.aktuelles_pit_band = None  # your own puzzle, not a Pit puzzle
        self._zeige_sudoku_widget(board, loesung)

    def _on_neues_spiel_angefordert(self):
        # In Pit mode "Neues Spiel" draws a new puzzle from the same band; otherwise a
        # hole-based puzzle is generated as usual.
        if self.aktuelles_pit_band:
            self._starte_pit_raetsel(self.aktuelles_pit_band)
        else:
            self._starte_raetsel_erzeugung(self.letzte_schwierigkeit)

    def _starte_raetsel_erzeugung(self, schwierigkeit):
        lade_label = QLabel("Rätsel wird erzeugt …")
        lade_label.setAlignment(Qt.AlignCenter)
        lade_label.setStyleSheet("font-size: 26px;")
        self.setCentralWidget(lade_label)

        self._raetsel_worker = _RaetselWorker(schwierigkeit)
        self._raetsel_worker.fertig.connect(self._on_raetsel_erzeugt)
        self._raetsel_worker.start()

    def _on_raetsel_erzeugt(self, board, loesung):
        self._zeige_sudoku_widget(board, loesung)

    def _zeige_sudoku_widget(self, board, loesung, start_sekunden=0, pit_hinweis=None):
        self.sudoku_widget = SudokuWidget(board, loesung, start_sekunden=start_sekunden,
                                          pit_hinweis=pit_hinweis)
        self.setCentralWidget(self.sudoku_widget)
        self.sudoku_widget.zurueck_geklickt.connect(self._build_menu)
        self.sudoku_widget.neues_spiel_angefordert.connect(self._on_neues_spiel_angefordert)


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()