import sys
import os

# The project's root folder (when started normally with Python) - one level above
# desktop/, because desktop and mobile share assets/ and data/. Deliberately NOT the
# current working directory ("."): anyone starting the game from another folder (e.g.
# "python mizoku/desktop/main.py") would find neither images nor fonts nor the puzzle
# stock, and the save games would end up in some unrelated folder.
PROJEKT_ORDNER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ressourcen_pfad(relativer_pfad):
    """
    Returns the correct path to a bundled file (images, fonts, puzzle stock) - works
    both when started normally with 'python desktop/main.py' and in the finished .exe.
    """
    basis = getattr(sys, "_MEIPASS", PROJEKT_ORDNER)
    return os.path.join(basis, relativer_pfad)


def speicher_pfad(dateiname):
    """
    Returns the correct path for save games - they belong NEXT TO the .exe, not in its
    internal (temporary) area.
    """
    if getattr(sys, "frozen", False):
        basis = os.path.dirname(sys.executable)
    else:
        basis = PROJEKT_ORDNER
    return os.path.join(basis, dateiname)
