from PySide6.QtWidgets import (
    QWidget,
    QGridLayout,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QLabel,
    QMessageBox,
)
from PySide6.QtGui import QIntValidator
from PySide6.QtCore import Qt, Signal

from hintergrund_widget import HintergrundWidget
from sudoku_widget import SudokuFeld
from sudoku_logic import ist_gueltig, loese_raetsel, hat_eindeutige_loesung
from styles import lade_schriften


class EingabeWidget(HintergrundWidget):
    zurueck_geklickt = Signal()
    raetsel_uebernommen = Signal(list, list)

    def __init__(self, bild_pfad="assets/images/Metal2.jpg"):
        super().__init__(bild_pfad)

        self.zellen = {}
        self.aktives_feld = None
        self.notizen = {}
        self.notizen_modus = False

        # Metal font family (the same as on the buttons), so that the feedback line
        # matches the rest of the look.
        self.schrift_metal = lade_schriften()["buttons"]

        # Base cell size; recalculated from the window size in _skaliere() (same
        # principle as in SudokuWidget).
        self.zellgroesse = 59

        self._baue_oberflaeche()

    def _baue_oberflaeche(self):
        haupt_layout = QVBoxLayout()
        haupt_layout.setAlignment(Qt.AlignCenter)

        hinweis_label = QLabel("Tippe dein Sudoku ab. Leere Felder bleiben leer.")
        hinweis_label.setAlignment(Qt.AlignCenter)
        hinweis_label.setStyleSheet("background: transparent; font-size: 21px;")
        haupt_layout.addWidget(hinweis_label)

        text_hinweis_label = QLabel(
            "Oder als Text einfügen: 81 Ziffern zeilenweise, 0 = leeres Feld "
            "(Leerzeichen/Umbrüche egal)"
        )
        text_hinweis_label.setAlignment(Qt.AlignCenter)
        text_hinweis_label.setStyleSheet("background: transparent; font-size: 17px; color: #999999;")
        haupt_layout.addWidget(text_hinweis_label)

        text_zeile = QHBoxLayout()

        self.text_eingabe_feld = QLineEdit()
        # The example in the placeholder has exactly ONE solution - an ambiguous example
        # would trigger the "several solutions" warning for no reason when it is
        # applied.
        self.text_eingabe_feld.setPlaceholderText(
            "004690800 593210000 006004093 250760380 800040001 430009706 348026000 072400108 615900000"
        )
        self.text_eingabe_feld.setStyleSheet("font-size: 17px; padding: 5px;")
        text_zeile.addWidget(self.text_eingabe_feld)

        text_uebernehmen_button = QPushButton("Text übernehmen")
        text_uebernehmen_button.clicked.connect(self._on_text_uebernehmen_clicked)
        text_zeile.addWidget(text_uebernehmen_button)

        haupt_layout.addLayout(text_zeile)

        gitter_layout = self._baue_gitter()

        self.gitter_container = QWidget()
        self.gitter_container.setLayout(gitter_layout)
        self.gitter_container.setFixedSize(9 * self.zellgroesse, 9 * self.zellgroesse)
        haupt_layout.addWidget(self.gitter_container, alignment=Qt.AlignCenter)

        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet(
            f'background: transparent; font-size: 21px; color: #ff3b3b; '
            f'font-family: "{self.schrift_metal}";'
        )
        haupt_layout.addWidget(self.status_label)

        uebernehmen_button = QPushButton("Übernehmen")
        uebernehmen_button.clicked.connect(self._on_uebernehmen_clicked)
        haupt_layout.addWidget(uebernehmen_button)

        zurueck_button = QPushButton("Zurück zum Menü")
        zurueck_button.clicked.connect(self.zurueck_geklickt.emit)
        haupt_layout.addWidget(zurueck_button)

        self.setLayout(haupt_layout)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._skaliere()

    def _skaliere(self):
        """
        Adapts grid and cell size to the window size (same principle as
        SudokuWidget._skaliere; the 320px deducted from the height is the space taken
        by hint texts, text field, status and buttons).
        """
        if not hasattr(self, "gitter_container"):
            return

        neue_groesse = min(
            (self.width() - 60) // 9,
            (self.height() - 320) // 9,
        )
        neue_groesse = max(40, min(neue_groesse, 110))

        if neue_groesse == self.zellgroesse:
            return
        self.zellgroesse = neue_groesse

        self.gitter_container.setFixedSize(9 * neue_groesse, 9 * neue_groesse)
        schriftgroesse = max(12, int(neue_groesse * 23 / 59))
        for (zeile, spalte), zelle in self.zellen.items():
            zelle.setFixedSize(neue_groesse, neue_groesse)
            rahmen = self._rahmen_stil(zeile, spalte)
            zelle.setStyleSheet(rahmen + f"font-size: {schriftgroesse}px;")

    def _baue_gitter(self):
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

                rahmen = self._rahmen_stil(zeile, spalte)
                zelle.setStyleSheet(rahmen + "font-size: 23px;")

                layout.addWidget(zelle, zeile, spalte)
                self.zellen[(zeile, spalte)] = zelle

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

    def _aktualisiere_alle_stile(self):
        pass  # No highlighting needed while typing in a puzzle

    def aktuelles_board(self):
        board = []
        for zeile in range(9):
            zeilen_werte = []
            for spalte in range(9):
                text = self.zellen[(zeile, spalte)].text()
                zeilen_werte.append(int(text) if text else 0)
            board.append(zeilen_werte)
        return board

    def _ist_leer(self, board):
        """True if there is not a single digit in the whole grid."""
        return all(wert == 0 for zeile in board for wert in zeile)

    def _on_text_uebernehmen_clicked(self):
        rohtext = self.text_eingabe_feld.text()
        ziffern = "".join(rohtext.split())

        if len(ziffern) != 81 or not ziffern.isdigit():
            self.status_label.setText(
                "Text muss genau 81 Ziffern (0-9) enthalten (9 Zeilen à 9 Ziffern)."
            )
            return False

        for index, zeichen in enumerate(ziffern):
            zeile, spalte = divmod(index, 9)
            self.zellen[(zeile, spalte)].setText(zeichen if zeichen != "0" else "")

        self.text_eingabe_feld.clear()
        self.status_label.setText("Text ins Gitter übernommen.")
        return True

    def _on_uebernehmen_clicked(self):
        # If there is text in the field that has not been transferred to the grid with
        # "Text übernehmen" yet, do it now - otherwise the still empty grid would be
        # evaluated by accident.
        if self.text_eingabe_feld.text().strip():
            if not self._on_text_uebernehmen_clicked():
                return

        board = self.aktuelles_board()

        # An empty grid follows the rules but has "several solutions" - without this
        # check a confusing ambiguity warning would appear here.
        if self._ist_leer(board):
            self.status_label.setText("Bitte erst ein Rätsel eingeben.")
            return

        if not ist_gueltig(board):
            self.status_label.setText("Das ist kein gültiges Sudoku (Regelverstoß).")
            return

        loesung = loese_raetsel(board)

        if loesung is None:
            self.status_label.setText("Konnte keine Lösung finden. Zahlen nochmal prüfen.")
            return

        if not hat_eindeutige_loesung(board):
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("Mehrere Lösungen möglich")
            box.setText(
                "Dieses Sudoku hat mehr als eine gültige Lösung.\n\n"
                "Die Funktionen „Aufdecken“ und „Prüfen“ zeigen dann nur "
                "eine mögliche Lösung an - eine andere, ebenfalls korrekte "
                "Eintragung könnte fälschlich als falsch markiert werden."
            )
            dennoch_button = box.addButton("Dennoch erstellen", QMessageBox.AcceptRole)
            box.addButton("Abbrechen", QMessageBox.RejectRole)
            box.exec()

            if box.clickedButton() != dennoch_button:
                self.status_label.setText("Rätsel nicht übernommen - mehrere Lösungen möglich.")
                return

        raetsel_board = [
            [wert if wert != 0 else None for wert in zeile]
            for zeile in board
        ]

        self.raetsel_uebernommen.emit(raetsel_board, loesung)
