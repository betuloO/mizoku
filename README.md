# MiZoku

Sudoku, Killer Sudoku and a solver that explains every single step.
Offline, no ads, no account.

<p align="center">
  <img src="docs/images/classic.png" alt="Classic Sudoku with notes and a highlighted digit" width="260">&nbsp;
  <img src="docs/images/killer.png" alt="Killer Sudoku with the cage helper" width="260">&nbsp;
  <img src="docs/images/explain.png" alt="The solver explaining an XY-Wing" width="260">
</p>

MiZoku started as a birthday present and grew into three game modes, two
human-style solvers and a photo importer.

## Play

| | | Language |
|---|---|---|
| **Browser** | [Play on itch.io](https://mizoku666.itch.io/mizoku) – nothing to install | English / German |
| **Android** | `MiZoku.apk` from [Releases](https://github.com/betuloO/mizoku/releases/latest) or itch.io, Android 7 or newer | English / German |
| **Offline file** | `MiZoku.html` from [Releases](https://github.com/betuloO/mizoku/releases/latest) – one file, opens in any current browser | English / German |

The browser and Android version is the main one. It follows your device
language; the badge at the top right switches it. The app does not come from
a store, so Android may ask you to confirm before installing it.

There is also the original desktop version for Windows, in German only. It is
not offered as a download, but you can [run it from source](#building).

## How it came about

I'm not a programmer. I'm also not much of a Sudoku player. So naturally,
I built a Sudoku game.

It was a birthday present for someone who loves three things that matter
here: Sudoku, metal and the colour green. Hence black and green, skulls and
gothic lettering instead of pastel tiles.

The plan was one small game. Then the feedback started: *this is too easy.
That is fiddly. Why can't it explain this step?* Every answer led to the next
question, and one summer of evenings later there were three game modes, two
solvers that think like people, an Android app and a camera that reads
Sudokus out of puzzle books. In numbers: about 180 commits in two months,
roughly 20,000 lines of code – and almost 2,000 lines of notes, purely so I'd
still know a week later why something is the way it is.

I've played it myself – not very well, honestly. The game can now
teach you seventeen solving techniques; I can reliably use about three. Judging the
hard levels was left to the person it was made for, who took that job very
seriously.

And the code? I hardly wrote a line of it myself – everything was built
together with Claude.

The part I'm proudest of is **Killer MiZoku**. Killer Sudoku is hard to get
into: there are no starting numbers, and you need the "rule of 45" before the
first digit falls. So the levels here are built as a ladder – the easier ones
hand you a few digits and many cages with only one possible combination,
the hard ones are classic Killer with nothing given. And the **cage helper**
sits right next to the grid: pick a cell, and it shows every combination its
cage can still hold, lets you strike out the impossible ones and tells you
what follows from the rest – the bookkeeping that otherwise fills every cell
with pencil marks. The helper began life as a small tool of its own before
it moved into the game. I haven't seen Killer done quite like this anywhere
else.

## What's inside

- **MiZoku 1–9** – classic Sudoku, a fresh puzzle every time, always exactly
  one solution.
- **Into the Pit** – over 5000 puzzles sorted by the hardest technique you
  actually need, from singles to chains and beyond.
- **Never run out** – Into the Pit and Killer ship with a stock of puzzles,
  and when a level runs dry, "+ more" creates fresh ones of the same level
  right on your device, on the phone too. That can take a few seconds, but
  every new puzzle is graded by the same solver as the built-in ones.
- **Killer MiZoku** – cages with sums, five levels from a beginner ladder with
  a few free digits up to classic Killer, a cage helper beside the grid, and a
  lightbulb that knows cage combinations and the rule of 45.
- **The lightbulb** – works out the solving path from your current board and
  walks you through it step by step: where, which technique, why.
- **Practise techniques** – sets up a puzzle right where a chosen technique
  applies (X-Wing, XY-Wing, colouring, chains, …).
- **Bring your own puzzle** – type it, paste 81 digits, or photograph it.
  Photos are read on your device and never uploaded. The camera permission is
  optional and used for nothing else.

All puzzle logic is our own code – generator, exact uniqueness proof and both
solvers use no third-party library.

## Where things are

| Folder | Contents |
|---|---|
| `mobile/` | Browser/Android version. `vorlage.html` is the source, `MiZoku.html` is generated from it |
| `android/` | Thin Android wrapper around `MiZoku.html` |
| `desktop/` | Original desktop version in Python/PySide6, with the original puzzle logic and solvers |
| `data/` | The built-in puzzle stock, shared by both versions |
| `assets/` | Fonts, images and icons, shared by both versions |
| `tools/` | Offline scripts: create the puzzle stock, screenshots and release files |

**Comments are in English, but names in the code and the desktop interface are
in German** – the language the project was made in. `CONTRIBUTING.md` has a
small glossary.

## Building

```
git clone https://github.com/betuloO/mizoku.git
cd mizoku
```

**Desktop** – needs Python; the only library is PySide6. Developed and tested
with Python 3.14 and 3.15 on Windows. Python 3.10+ should work; macOS and
Linux are untested (Shift+digit highlighting relies on Windows key codes).

```
python -m venv .venv
.venv\Scripts\pip install -r desktop\requirements.txt
.venv\Scripts\python desktop\main.py
```

To pack it into a single exe for yourself:
`.venv\Scripts\pyinstaller.exe desktop\MiZoku.spec --noconfirm`

**Browser version:** edit `mobile/vorlage.html`, then run
`python mobile/baue_index.py` – it embeds images, fonts and the puzzle stock
and writes `mobile/MiZoku.html`. Never edit the generated file.

(On macOS/Linux the paths are `.venv/bin/…` instead of `.venv\Scripts\…`.)

**Mobile self-test:** open `mobile/MiZoku.html?selbsttest` in a browser; the
result appears in the page title.

**Android APK** – needs:

- JDK 17 (`JAVA_HOME` or on the `PATH`)
- Android SDK with Platform 34 – set `ANDROID_HOME`, or create
  `android/local.properties` with `sdk.dir=<path to your SDK>`

Gradle itself is downloaded by the included wrapper. No third-party Android
libraries are used.

```
powershell -ExecutionPolicy Bypass -File android\baue_apk.ps1
```

builds the HTML and the app and puts the result in `dist/MiZoku.apk`. On
macOS/Linux:

```
python3 mobile/baue_index.py
cd android && ./gradlew assembleRelease
```

(result in `android/app/build/outputs/apk/release/`). Without
`android/schluessel.properties` the APK is signed with a debug key – it runs,
but cannot update the official app. The official signing key is not part of
this repository; to use your own, see the comment in
`android/app/build.gradle`. If you publish a fork, please give it its own
`applicationId` and name.

The reasoning behind most decisions is documented in the comments right next
to the code.

## License

Copyright © 2026 betuloO

- Code: **GNU General Public License v3.0** – see [LICENSE](LICENSE). You may
  use, study, change and share it; if you distribute a modified version, its
  source must be available under the same license.
- Fonts: Griffy and Metal Mania are under the **SIL Open Font License 1.1**
  – see `assets/fonts/OFL-*.txt`.
- The background images were generated with ChatGPT and Google Gemini. The
  code was written with Claude (see above).
- Third-party components are listed in
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Feedback

Bugs and ideas: open an [issue](https://github.com/betuloO/mizoku/issues) or
write to **MiZoku@web.de** – in English or German.
