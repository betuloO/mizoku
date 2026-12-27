from PySide6.QtWidgets import QWidget
from PySide6.QtGui import QPixmap, QPainter
from PySide6.QtCore import Qt

from pfade import ressourcen_pfad


class HintergrundWidget(QWidget):
    """A widget that shows an image as its background, cropped like 'background-size:
       cover'."""

    def __init__(self, bild_pfad, parent=None):
        super().__init__(parent)
        self.pixmap = QPixmap(ressourcen_pfad(bild_pfad))

    def paintEvent(self, event):
        painter = QPainter(self)
        skaliert = self.pixmap.scaled(
            self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        )
        x = (self.width() - skaliert.width()) // 2
        y = (self.height() - skaliert.height()) // 2
        painter.drawPixmap(x, y, skaliert)
        super().paintEvent(event)