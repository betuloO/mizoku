"""
Combination helper for Killer Sudoku.

Killer is all about knowing which digit combinations a cage sum can form at all (e.g.
"15 on 3 cells" -> 1+5+9, 1+6+8, 2+4+9, ...). Doing that by hand is tedious on the PC,
so the helper works it out.

The core function comes from a small earlier tool of our own. Deliberately a small
file of its OWN without any reference to Qt: that way it can be read and tested
independently of the game (`python desktop/killer_helfer.py`).
"""
from itertools import combinations

ZIFFERN = tuple(range(1, 10))


def kombinationen(summe, anzahl, ausgeschlossen=None):
    """
    All valid Killer combinations for `summe` (sum) on `anzahl` (count) cells.

    Rules: every digit 1-9 at most ONCE (no digit may repeat inside a cage), exactly
    `anzahl` digits, total = `summe`. `ausgeschlossen` is a set of digits that must
    not occur (what the player has deselected in the helper).

    Returns: list of tuples in ascending order (e.g. [(1,5,9), (1,6,8)]).
    """
    ausgeschlossen = set() if ausgeschlossen is None else set(ausgeschlossen)

    if not 1 <= anzahl <= 9:
        return []

    erlaubt = [ziffer for ziffer in ZIFFERN if ziffer not in ausgeschlossen]
    if len(erlaubt) < anzahl:
        return []

    return [kombi for kombi in combinations(erlaubt, anzahl)
            if sum(kombi) == summe]


def hinweise(kombis, ausgeschlossen=None):
    """
    The two classic Killer conclusions from a list of combinations.

    Returns: (immer, nie)
        immer (always) = digits that occur in EVERY remaining combination
                -> they MUST be somewhere in this cage
        nie (never)    = digits that occur in NO remaining combination
                -> they cannot occur anywhere in the cage (those excluded by the
                player are left out here, the player knows about them)
    Both are lists in ascending order.
    """
    ausgeschlossen = set() if ausgeschlossen is None else set(ausgeschlossen)
    if not kombis:
        return [], []

    immer = set(ZIFFERN)
    irgendwo = set()
    for kombi in kombis:
        immer &= set(kombi)
        irgendwo |= set(kombi)

    nie = set(ZIFFERN) - irgendwo - ausgeschlossen
    return sorted(immer), sorted(nie)


if __name__ == "__main__":
    # Small manual self-test: python desktop/killer_helfer.py
    assert kombinationen(15, 3) == [(1, 5, 9), (1, 6, 8), (2, 4, 9), (2, 5, 8),
                                    (2, 6, 7), (3, 4, 8), (3, 5, 7), (4, 5, 6)]
    assert kombinationen(6, 3) == [(1, 2, 3)]        # unique combination
    assert kombinationen(45, 9) == [tuple(ZIFFERN)]  # whole box
    assert kombinationen(4, 3) == []                 # impossible
    assert kombinationen(15, 3, {1, 2}) == [(3, 4, 8), (3, 5, 7), (4, 5, 6)]
    assert hinweise(kombinationen(6, 3)) == ([1, 2, 3], [4, 5, 6, 7, 8, 9])
    assert hinweise(kombinationen(15, 3, {1, 2}), {1, 2}) == ([], [9])
    print("killer_helfer: alle Prüfungen bestanden")
