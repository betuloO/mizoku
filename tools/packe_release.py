"""
Offline tool: collects all files for a GitHub release in dist/release/.

    MiZoku.apk          the Android app
    MiZoku.html         the game as a single file for the browser

Build first:  powershell -ExecutionPolicy Bypass -File android/baue_apk.ps1
Usage:        python tools/packe_release.py
"""
import shutil
import zipfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
ZIEL = WURZEL / "dist" / "release"


def main():
    apk = WURZEL / "dist" / "MiZoku.apk"
    html = WURZEL / "mobile" / "MiZoku.html"
    for datei in (apk, html):
        if not datei.exists():
            raise SystemExit(f"{datei} fehlt - bitte zuerst bauen.")

    # The APK must not contain an outdated version of the game
    with zipfile.ZipFile(apk) as archiv:
        if archiv.read("assets/MiZoku.html") != html.read_bytes():
            raise SystemExit("Die APK enthält einen anderen Stand als "
                             "mobile/MiZoku.html - bitte neu bauen.")

    ZIEL.mkdir(parents=True, exist_ok=True)
    shutil.copy2(apk, ZIEL)
    shutil.copy2(html, ZIEL)

    for datei in sorted(ZIEL.iterdir()):
        print(f"{datei.name}: {datei.stat().st_size:,} Bytes")


if __name__ == "__main__":
    main()
