# Builds mobile/MiZoku.html from mobile/vorlage.html:
# The placeholders in the template are replaced by the Base64-encoded raw data of the
# background images, fonts and app icon, so that the finished file is completely
# self-contained (a single HTML file, nothing else needed - it can simply be copied to a
# phone).
#
# Usage (from the project root):  python mobile/baue_index.py

import base64
import re
from pathlib import Path

PROJEKT_ORDNER = Path(__file__).resolve().parent.parent
MOBIL_ORDNER = PROJEKT_ORDNER / "mobile"

# Placeholder in the template -> file whose content (Base64) is inserted
ERSETZUNGEN = {
    # Two backgrounds, chosen by a CSS orientation switch: landscape (desktop browser,
    # rotated phone) -> full original, portrait (phone upright) -> section with
    # runes/owl/skull (otherwise background-size:cover would zoom/crop the wrong image
    # beyond use)
    "__BILD64__": PROJEKT_ORDNER / "assets" / "images" / "Metal2.jpg",
    "__BILD_HOCH64__": PROJEKT_ORDNER / "assets" / "images" / "Metal2_hoch.jpg",
    # Both fonts are under the SIL Open Font License 1.1 - they may be redistributed and
    # embedded (license texts in assets/fonts/OFL-*.txt, notice at the end of the "?"
    # help).
    "__SCHRIFT_TITEL64__": PROJEKT_ORDNER / "assets" / "fonts" / "Griffy-Regular.ttf",
    "__SCHRIFT_BUTTONS64__": PROJEKT_ORDNER / "assets" / "fonts" / "METALMANIA-REGULAR.TTF",
    "__ICON64__": PROJEKT_ORDNER / "assets" / "icon_192.png",
}



def lies_version():
    """Version name from android/app/build.gradle.

    ONE source for Android AND the HTML: the version is kept where the Android project
    keeps it anyway. Two places maintained separately drift apart sooner or later, and
    then nobody knows which APK is actually in circulation.
    """
    gradle = (PROJEKT_ORDNER / "android" / "app" / "build.gradle").read_text(
        encoding="utf-8")
    treffer = re.search(r'versionName\s+"([^"]+)"', gradle)
    if not treffer:
        raise SystemExit("versionName nicht in android/app/build.gradle gefunden!")
    return treffer.group(1)


def main():
    html = (MOBIL_ORDNER / "vorlage.html").read_text(encoding="utf-8")

    for platzhalter, datei in ERSETZUNGEN.items():
        if platzhalter not in html:
            raise SystemExit(f"Platzhalter {platzhalter} fehlt in vorlage.html!")
        kodiert = base64.b64encode(datei.read_bytes()).decode("ascii")
        html = html.replace(platzhalter, kodiert)

    # Insert the two puzzle stocks as RAW JSON (no Base64): the files are already valid
    # JSON = a valid JS object literal, so they are embedded directly as `const
    # RAETSEL_VORRAT = {...}`.
    #   __VORRAT__        -> raetsel_vorrat.json  ("Into the Pit", ~514 KB)
    #   __KILLER_VORRAT__ -> killer_vorrat.json   (Killer MiZoku, ~341 KB)
    for platzhalter, datei in (("__VORRAT__", "raetsel_vorrat.json"),
                               ("__KILLER_VORRAT__", "killer_vorrat.json")):
        if platzhalter not in html:
            raise SystemExit(f"Platzhalter {platzhalter} fehlt in vorlage.html!")
        html = html.replace(
            platzhalter, (PROJEKT_ORDNER / "data" / datei).read_text(encoding="utf-8"))

    # Version number (shown in the "?" help) - see lies_version()
    if "__VERSION__" not in html:
        raise SystemExit("Platzhalter __VERSION__ fehlt in der Vorlage!")
    html = html.replace("__VERSION__", lies_version())

    ziel = MOBIL_ORDNER / "MiZoku.html"
    ziel.write_text(html, encoding="utf-8")
    print(f"OK: {ziel} geschrieben ({ziel.stat().st_size:,} Bytes)")


if __name__ == "__main__":
    main()
