"""
The entire Sudoku logic (generating, solving, validating, uniqueness) - all our own
code without any external library. Since July 2026 it replaces the previously vendored
py-sudoku library (verified by tests against the old implementation).
"""

from random import shuffle
from time import perf_counter

# Nine set bits: a 1 at position (digit-1) means "digit is possible/taken" - the basis
# of all mask calculations.
_ALLE_ZIFFERN = 0b111111111


def _box_index(zeile, spalte):
    """Number of the 3x3 box (0-8) the cell is in."""
    return (zeile // 3) * 3 + spalte // 3


def _flaches_raster(board):
    """
    Converts a 9x9 grid (values None/0/1-9, freely mixed) into a flat list of 81
    entries, 0 = empty. Anything outside 1-9 counts as empty.
    """
    return [zelle if zelle in range(1, 10) else 0
            for zeile in board for zelle in zeile]


def _baue_masken(raster):
    """
    Builds the masks of taken digits per row/column/box for a flat grid. Returns None
    if the givens themselves already break a rule (same digit twice in a
    row/column/box).
    """
    zeilen_maske = [0] * 9
    spalten_maske = [0] * 9
    box_maske = [0] * 9

    for index, wert in enumerate(raster):
        if not wert:
            continue
        zeile, spalte = divmod(index, 9)
        box = _box_index(zeile, spalte)
        bit = 1 << (wert - 1)
        if (zeilen_maske[zeile] | spalten_maske[spalte] | box_maske[box]) & bit:
            return None  # digit occurs twice -> rule violation
        zeilen_maske[zeile] |= bit
        spalten_maske[spalte] |= bit
        box_maske[box] |= bit

    return zeilen_maske, spalten_maske, box_maske


def _suche(board, obergrenze):
    """
    Core of the entire logic: backtracking search over all empty cells.

    Counts solutions, stops at `obergrenze` (limit) and remembers the first solution
    found. So ONE tested algorithm answers both questions: "how many solutions?"
    (uniqueness) and "what is a solution?" (solving/hint).

    Returns: (count, first solution) - the first solution is a flat grid of 81 or None
    if there is no solution at all.
    """
    raster = _flaches_raster(board)
    masken = _baue_masken(raster)
    if masken is None:
        return 0, None  # contradictory givens -> no solution possible
    zeilen_maske, spalten_maske, box_maske = masken

    leere = [index for index, wert in enumerate(raster) if not wert]
    treffer = 0
    erste_loesung = None

    def backtrack(offene):
        nonlocal treffer, erste_loesung
        if not offene:
            treffer += 1
            if erste_loesung is None:
                erste_loesung = raster[:]
            return

        # cell with the fewest candidates first (strongest pruning)
        bester_index = -1
        beste_maske = 0
        beste_anzahl = 10
        for index in offene:
            zeile, spalte = divmod(index, 9)
            frei = _ALLE_ZIFFERN & ~(
                zeilen_maske[zeile]
                | spalten_maske[spalte]
                | box_maske[_box_index(zeile, spalte)]
            )
            anzahl = frei.bit_count()
            if anzahl == 0:
                return  # dead end, this branch is invalid
            if anzahl < beste_anzahl:
                beste_anzahl = anzahl
                bester_index = index
                beste_maske = frei
                if anzahl == 1:
                    break

        rest = [index for index in offene if index != bester_index]
        zeile, spalte = divmod(bester_index, 9)
        box = _box_index(zeile, spalte)

        maske = beste_maske
        while maske:
            bit = maske & -maske      # lowest set bit
            maske ^= bit
            zeilen_maske[zeile] |= bit
            spalten_maske[spalte] |= bit
            box_maske[box] |= bit
            raster[bester_index] = bit.bit_length()  # bit -> digit

            backtrack(rest)

            zeilen_maske[zeile] ^= bit
            spalten_maske[spalte] ^= bit
            box_maske[box] ^= bit

            if treffer >= obergrenze:
                raster[bester_index] = 0
                return
        raster[bester_index] = 0

    backtrack(leere)
    return treffer, erste_loesung


def _anzahl_loesungen(board, obergrenze=2) -> int:
    """
    Counts exactly how many solutions a Sudoku grid has, but stops as soon as
    `obergrenze` is reached (almost always we only care about "one or more than
    one?").
    """
    return _suche(board, obergrenze)[0]


def hat_eindeutige_loesung(board) -> bool:
    """
    Checks exactly (not heuristically) whether a Sudoku grid has exactly one solution.
    Also used by eingabe_widget.py to warn users about ambiguous puzzles they typed in
    themselves.
    """
    return _anzahl_loesungen(board, obergrenze=2) == 1


def zufaellige_loesung():
    """
    Creates a random, completely filled 9x9 grid that follows the rules: fill cell by
    cell, try each cell's candidate digits in random order, backtrack at dead ends.
    """
    raster = [0] * 81
    zeilen_maske = [0] * 9
    spalten_maske = [0] * 9
    box_maske = [0] * 9

    def fuelle(index):
        if index == 81:
            return True
        zeile, spalte = divmod(index, 9)
        box = _box_index(zeile, spalte)
        frei = _ALLE_ZIFFERN & ~(
            zeilen_maske[zeile] | spalten_maske[spalte] | box_maske[box]
        )
        ziffern = [z for z in range(1, 10) if frei & (1 << (z - 1))]
        shuffle(ziffern)
        for ziffer in ziffern:
            bit = 1 << (ziffer - 1)
            zeilen_maske[zeile] |= bit
            spalten_maske[spalte] |= bit
            box_maske[box] |= bit
            raster[index] = ziffer
            if fuelle(index + 1):
                return True
            zeilen_maske[zeile] ^= bit
            spalten_maske[spalte] ^= bit
            box_maske[box] ^= bit
        raster[index] = 0
        return False

    fuelle(0)
    return [raster[zeile * 9:(zeile + 1) * 9] for zeile in range(9)]


def _grabe_loecher(ziel_leerzellen, frist=None):
    """
    A single hole-digging pass: tentatively empty cells in random order; a hole only
    stays if the puzzle still has exactly one solution afterwards. So the result is a
    valid, unique puzzle at EVERY moment - even when aborted through `frist` (a
    perf_counter time), just with fewer holes. Returns the board and the number of
    cells actually emptied.
    """
    board = zufaellige_loesung()

    positionen = [(zeile, spalte) for zeile in range(9) for spalte in range(9)]
    shuffle(positionen)

    leerzellen = 0

    for zeile, spalte in positionen:
        if leerzellen >= ziel_leerzellen:
            break
        if frist is not None and perf_counter() > frist:
            break
        alter_wert = board[zeile][spalte]
        board[zeile][spalte] = None
        if hat_eindeutige_loesung(board):
            leerzellen += 1
        else:
            board[zeile][spalte] = alter_wert

    return board, leerzellen


def erzeuge_raetsel(schwierigkeit: float, versuche: int = 20,
                    zeit_budget: float = 5.0):
    """
    Generates a new Sudoku puzzle.

    schwierigkeit (difficulty): number between 0.0 (very easy) and 0.9 (very hard).
    Returns a 9x9 grid (list of lists), None = empty cell.

    Removes cells one by one from a completely solved grid ("digging holes") and after
    every single removal checks exactly (not just heuristically) whether the grid
    still has exactly one solution. Only then does the cell stay empty, otherwise the
    value is restored. This guarantees uniqueness - unlike random removal "in one go"
    with a check afterwards, which practically never hits a unique result at higher
    difficulties.

    As a 9x9 Sudoku provably needs at least 17 clues to be uniquely solvable, a single
    pass at very high difficulty can get stuck well below the requested target (the
    random order blocks itself). So the pass is repeated up to `versuche` times and
    the result with the most empty cells is kept; if the target is reached exactly, it
    stops at once.

    zeit_budget (seconds) caps rare outliers (up to ~15 s seen in the past): when it
    runs out, the best puzzle found so far is returned. Because every intermediate
    result of the digging is already a unique puzzle, aborting never costs correctness
    - at worst the puzzle has slightly fewer holes than requested.
    """
    ziel_leerzellen = int(schwierigkeit * 81)
    frist = perf_counter() + zeit_budget if zeit_budget else None

    bestes_board = None
    beste_leerzellen = -1

    for _ in range(versuche):
        board, leerzellen = _grabe_loecher(ziel_leerzellen, frist)
        if leerzellen > beste_leerzellen:
            beste_leerzellen = leerzellen
            bestes_board = board
        if beste_leerzellen >= ziel_leerzellen:
            break
        if frist is not None and perf_counter() > frist:
            break

    return bestes_board


def loese_raetsel(board):
    """
    Solves a Sudoku grid completely.

    board: 9x9 grid (list of lists), 0 or None = empty cell. Returns the solved grid
    (ints 1-9), or None if unsolvable (also if the givens break the rules). If the
    puzzle has several solutions, one of them is returned - which is why
    eingabe_widget.py additionally warns through hat_eindeutige_loesung().
    """
    _, loesung = _suche(board, obergrenze=1)
    if loesung is None:
        return None
    return [loesung[zeile * 9:(zeile + 1) * 9] for zeile in range(9)]


def ist_gueltig(board) -> bool:
    """
    Checks that a grid (even an incomplete one) breaks no rules, i.e. that no digit
    occurs twice in a row/column/3x3 box.
    """
    return _baue_masken(_flaches_raster(board)) is not None
