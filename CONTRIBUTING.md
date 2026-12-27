# Contributing to MiZoku

Bug reports, ideas and pull requests are welcome, in English or German. This
is a hobby project by a non-programmer, so answers may take a while.

## Reporting a bug

Open an [issue](https://github.com/betuloO/mizoku/issues) and tell us the
version (shown at the end of the "?" help), your device and browser, what you
did and what happened. For a wrong puzzle or explanation, a screenshot helps
most.

## Things to know before changing code

- **Names in the code are German, comments are English.** Please keep existing
  names. The glossary below helps.
- **Edit `mobile/vorlage.html`, never `mobile/MiZoku.html`.** Run
  `python mobile/baue_index.py` afterwards and commit both files.
- **The two versions share no code.** The JavaScript in `mobile/` is a port of
  the Python in `desktop/`. A change to puzzle logic or a solver usually has
  to be made in both, otherwise the levels drift apart.
- **Mobile texts:** the German text is the key, its English translation is in
  the table `EN`. The self-test reports missing translations.
- **No third-party libraries** for puzzle logic, the HTML file or the Android
  app.
- **Only assets that may be redistributed** belong in `assets/`.

## Checks

- Browser version: serve or open `mobile/MiZoku.html?selbsttest` and read the
  page title. No entry may say `false`.
- Desktop: start `desktop/main.py`, and run `python desktop/killer_helfer.py`.

## Glossary

| German | English |
|---|---|
| Rätsel / Vorrat | puzzle / puzzle stock |
| Lösung, Löser | solution, solver |
| Zeile / Spalte / Zelle | row / column / cell |
| Käfig | cage (Killer Sudoku) |
| Vorgaben / Starthilfen | givens / free starting digits |
| Stufe / Band | level / difficulty band |
| benoten, klassifizieren | grade, classify |
| Kette / Färbung | chain / colouring |
| Aufdecken / Prüfen / Erklären | reveal / check / explain |
| Nachschub | newly generated puzzles ("+ more") |
| baue / erzeuge | build / generate |
| Vorlage | template |

## Releasing (maintainer)

1. Raise `versionCode` and `versionName` in `android/app/build.gradle` and add
   a `CHANGELOG.md` entry.
2. Build the app: `powershell -ExecutionPolicy Bypass -File android\baue_apk.ps1`
3. Collect the files: `.venv\Scripts\python tools\packe_release.py`
4. Create a GitHub release with the tag `vX.Y` and attach everything from
   `dist/release/`.
