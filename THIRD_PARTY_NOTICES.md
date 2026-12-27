# Third-party notices

MiZoku itself is licensed under the GNU GPL v3 (see `LICENSE`).

## Fonts (all versions)

Used unmodified under the SIL Open Font License 1.1. The license texts are in
`assets/fonts/`.

| Font | Use |
|---|---|
| Griffy | Title |
| Metal Mania | Buttons |

## Desktop version

Not part of this repository, but installed through
`desktop/requirements.txt`:

| Component | License |
|---|---|
| [Qt for Python (PySide6 / Shiboken6)](https://www.qt.io/qt-for-python) and the Qt libraries it contains | GNU LGPL v3 |

If you pack the desktop version into an exe with
[PyInstaller](https://pyinstaller.org/) and pass it on, the exe contains Qt,
the Python runtime and the PyInstaller bootloader. Their license terms then
apply to you as well.

## Android app

No third-party libraries. The Gradle wrapper in `android/` is used only for
building (Apache License 2.0).
