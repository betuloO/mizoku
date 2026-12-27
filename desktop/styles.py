from functools import lru_cache

from PySide6.QtGui import QFontDatabase

from pfade import ressourcen_pfad


# Colours (metal theme: black + muted green)
FARBE_HINTERGRUND = "#0d0d0d"
FARBE_AKZENT = "#4CAF50"
FARBE_TEXT = "#e6e6e6"
FARBE_FEHLER = "#ff3b3b"
FARBE_RICHTIG = "#4CAF50"


@lru_cache(maxsize=None)
def lade_schriften():
    """
    Loads the embedded font files and returns a dictionary with the actual font family
    names.

    Only the FIRST call really loads them (lru_cache): the menu is rebuilt on every
    return and asks for the fonts each time - without the cache Qt would register the
    same files over and over. The result must therefore not be modified.
    """
    # Both fonts are under the SIL Open Font License 1.1 and may be redistributed
    # (license texts in assets/fonts/OFL-*.txt). Write file names EXACTLY as on disk:
    # Windows forgives wrong upper/lower case, Linux and macOS do not - the font would
    # silently fall back to Arial there.
    pfade = {
        "titel": "assets/fonts/Griffy-Regular.ttf",
        "buttons": "assets/fonts/METALMANIA-REGULAR.TTF",
    }

    familien = {}
    for schluessel, pfad in pfade.items():
        font_id = QFontDatabase.addApplicationFont(ressourcen_pfad(pfad))
        namen = QFontDatabase.applicationFontFamilies(font_id)
        familien[schluessel] = namen[0] if namen else "Arial"

    return familien


def karten_faktor(breite, hoehe):
    """
    Scaling factor for the two selection screens (Into the Pit, Killer MiZoku), which
    consist of cards stacked on top of each other.

    They used to have fixed 600x54 cards and were the only screens that did NOT grow
    with the window - on a 3440x1440 display a small stack of cards sat in a lot of
    emptiness, while the game screens grew. The reference size is 1300x910, as in the
    game. Limited at the bottom so that the cards stay readable in the minimum window
    (900x720), and at the top so that they do not turn into posters on very wide
    screens.

    ONE formula for both screens - they are deliberately twins, and this way their
    looks cannot drift apart.
    """
    faktor = min(breite / 1300, hoehe / 910)
    return max(0.78, min(faktor, 1.55))


def baue_stylesheet(schrift_titel, schrift_buttons):
    return f"""
        QWidget {{
            background-color: {FARBE_HINTERGRUND};
            color: {FARBE_TEXT};
        }}

        QLabel#titel {{
            font-family: "{schrift_titel}";
            font-size: 88px;
            color: {FARBE_AKZENT};
        }}

        QPushButton {{
            font-family: "{schrift_buttons}";
            font-size: 21px;
            background-color: #1a1a1a;
            color: {FARBE_AKZENT};
            border: 3px solid {FARBE_AKZENT};
            border-radius: 5px;
            padding: 13px;
        }}

        QPushButton:hover {{
            background-color: {FARBE_AKZENT};
            color: #0d0d0d;
        }}

        QComboBox {{
            background-color: #1a1a1a;
            color: {FARBE_TEXT};
            border: 1px solid {FARBE_AKZENT};
            padding: 4px;
        }}

        QLineEdit {{
            background-color: #1a1a1a;
            color: {FARBE_TEXT};
            border: 1px solid #333333;
            font-weight: bold;
        }}
    """