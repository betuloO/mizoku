# -*- coding: utf-8 -*-
"""Offline tool: creates the images for the itch.io page.

Usage:   python tools/mache_itch_bilder.py [name ...]      (no argument: all)
Result:  dist/itch/*.png  (dist/ is in .gitignore - the images can be recreated at any
time, they do not have to be in the repository)

    titelbild    630x500, the cover image of the page
    1_spiel      the classic game with notes and highlighting
    2_killer     Killer MiZoku with the cage helper opened
    3_erklaeren  the lightbulb with a real XY-Wing
    4_stufen     the level window: all modes at a glance
    5_ueben      "Practise techniques" with an X-Wing position
    6_eigenes    "Your own puzzle" after a photo, uncertain cells marked

The game images are taken from the built `mobile/MiZoku.html`: a temporary copy in
which the self-test switch is off and an appended script sets up the desired state. So
run `mobile/baue_index.py` first, otherwise you photograph an old version.

The pictures are taken in ENGLISH, because the itch.io page is, too.

TWO pitfalls, both learned the hard way:

1. Headless Edge always LAYS OUT the game page 492 px wide, no matter what
   --window-size says. The screenshot canvas, however, has the requested size - at 412
   px you therefore get a CUT-OFF section, not a narrower layout. That is why the
   pictures are taken at 492 px: canvas and layout match. This does not apply to the
   cover image (a separate page without a viewport meta tag), 630x500 is right there -
   it is still checked, using the PNG header.

2. A picture should show WHAT a feature is good for. For Explain this means: do not
   pre-fill. Just five correct digits remove the bottleneck of a tier 3 puzzle, the
   rest of the path is then nothing but "naked single" - and the picture advertises
   nothing.

Redistributable fonts only: Griffy and Metal Mania are under the SIL Open Font
License.
"""
import base64
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
ZIEL_ORDNER = WURZEL / "dist" / "itch"
ARBEIT = Path(tempfile.gettempdir()) / "mizoku_itch"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

BREITE, HOEHE = 492, 1000        # Game images (see pitfall 1)
TITEL_GROESSE = (630, 500)       # itch.io: aspect ratio 315:250

# Virtual time per image; the trainer first has to generate a practice position
BUDGET = {"5_ueben": 70000, "titelbild": 8000}


# ===================== The game images ===============================

# Common preamble: end the tour, set English, fill helper
VORSPANN = """
  tourBeende();
  try { localStorage.setItem("mizoku_tour_gesehen", "1");
        localStorage.setItem("mizoku_killer_erklaert", "1"); } catch (e) {}
  setzeSprache("en");
  const warte = ms => new Promise(r => setTimeout(r, ms));
  // Shuffle the order, otherwise the loop only fills the upper rows
  const gemischt = () => {
    const a = [...Array(81).keys()];
    for (let i = 80; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [a[i], a[j]] = [a[j], a[i]];
    }
    return a;
  };
  const fuelle = (anzahl) => {
    let gesetzt = 0;
    for (const i of gemischt()) {
      if (gesetzt >= anzahl) break;
      if (original[i] === 0 && eingaben[i] === 0) {
        eingaben[i] = loesung[i]; gesetzt++;
      }
    }
  };
  // REAL candidates only: anyone who plays Sudoku spots an impossible note at
  // once. "123" computes them; in Killer the cage combinations narrow them
  // down further (otherwise almost every cell would be full of digits).
  const notizen_streuen = (anzahl) => {
    notizenFuellen();
    const alle = notizen;
    notizen = {};
    let gesetzt = 0;
    for (const i of gemischt()) {
      if (gesetzt >= anzahl) break;
      let menge = alle[i] || [];
      if (killerAktiv) {
        const [summe, zellen] = killerKaefige[killerGeo.kaefigVon[i]];
        const fest = zellen.map(z => original[z] || eingaben[z]).filter(w => w);
        const kombis = kombinationen(summe, zellen.length, new Set())
          .filter(k => fest.every(w => k.includes(w)));
        menge = menge.filter(d => kombis.some(k => k.includes(d)));
      }
      if (menge.length >= 2 && menge.length <= 4) { notizen[i] = menge; gesetzt++; }
    }
    verlauf = [];
  };
"""

SPIEL_BILDER = {
    "1_spiel": """
  starteNeuesSpiel(6);
  await warte(3000);
  fuelle(26); notizen_streuen(14);
  // Highlight the digit that occurs in most notes, so that cells light up
  const haeufig = d => Object.values(notizen).filter(n => n.includes(d)).length;
  const ziffer = [1, 2, 3, 4, 5, 6, 7, 8, 9]
    .reduce((a, b) => haeufig(b) > haeufig(a) ? b : a);
  notizenModus = true; hervorgehoben.clear(); hervorgehoben.add(ziffer);
  gewaehlteZelle = 40;
  zeichne();
""",
    "2_killer": """
  starteNeuesSpiel("killer-mittel");
  await warte(1200);
  fuelle(14); notizen_streuen(10);
  // NOT tippeZelle: that opens the digit popup on top of the grid - exactly
  // what the image is meant to show. Select the cell directly.
  // And take a cage with several combinations: one with only a single
  // combination does not show what the helper is for.
  gewaehlteZelle = 30;
  for (let i = 0; i < 81; i++) {
    const nr = killerGeo.kaefigVon[i];
    const [summe, zellen] = killerKaefige[nr];
    const anzahl = kombinationen(summe, zellen.length, new Set()).length;
    if (anzahl >= 4 && anzahl <= 6) { gewaehlteZelle = i; break; }
  }
  zeichne();
  oeffneHelfer();
""",
    "3_erklaeren": """
  starteNeuesSpiel("pit-schwer");
  await warte(1500);
  // Do NOT pre-fill (see pitfall 2 at the top of the file)
  oeffneHilfe();
  await warte(400);
  // Show the hardest step - and among those the one with the FEWEST cells.
  // Colouring across eleven cells is just as much tier 3 as an XY-Wing
  // across three, but turns the card into a wall of text.
  let best = 0;
  for (let i = 0; i < hilfeSchritte.length; i++) {
    const a = hilfeSchritte[i], b = hilfeSchritte[best];
    if (a.stufe > b.stufe
        || (a.stufe === b.stufe && a.zellen.length < b.zellen.length)) best = i;
  }
  hilfeIndex = best;
  hilfeZeigeIndex();
  hilfeMehr(); hilfeMehr();   // where -> technique -> answer
  await warte(200);
""",
    "4_stufen": """
  starteNeuesSpiel(4);
  await warte(3000);
  fuelle(24);
  oeffneStufenWahl();
  await warte(300);
""",
    "5_ueben": """
  starteNeuesSpiel(3);
  await warte(3000);
  oeffneTraining();             // also hides the game below
  document.getElementById("trainingWahl").value = "X-Wing";
  await trainingNeuesRaetsel(); // real practice position instead of an empty grid
  // If the explanation strip is open, collapse it - otherwise the text
  // pushes the grid out of the picture.
  if (trainingPanelOffen) trainingPanelUmschalten();
  await warte(300);
""",
    "6_eigenes": """
  starteNeuesSpiel(5);
  await warte(3000);
  fuelle(20);
  oeffneEigenes();
  // Recreate the state AFTER a photo has been read: a real puzzle from the
  // stock, two cells marked as uncertain. Do not use a real photo - pages
  // from puzzle magazines are not ours to publish.
  eigenesRaster = [...RAETSEL_VORRAT["leicht"][3]].map(z => Number(z) || 0);
  const belegt = [];
  for (let i = 0; i < 81; i++) if (eigenesRaster[i] !== 0) belegt.push(i);
  eigenesUnsicher = new Set([belegt[Math.floor(belegt.length / 3)],
                             belegt[Math.floor(belegt.length * 2 / 3)]]);
  eigenesFeld = null;
  zeichneEigenes();
  eigenesStatus(tf("{0} Ziffern gelesen, {1} davon unsicher (markiert) - bitte diese prüfen.",
                   belegt.length, 2));
  await warte(300);
""",
}


def baue_spielseite(name, js):
    quelle = (WURZEL / "mobile" / "MiZoku.html").read_text(encoding="utf-8")
    quelle = quelle.replace('if (location.search.includes("selbsttest")) {',
                            "if (false) {")
    skript = ("\n<script>\nsetTimeout(async function () {\n"
              + VORSPANN + js + "\n}, 300);\n</script>\n")
    seite = ARBEIT / f"bild_{name}.html"
    seite.write_text(quelle.replace("</body>", skript + "</body>"),
                     encoding="utf-8")
    return seite


# ===================== The cover image ===============================

TITELSEITE = """<!doctype html>
<html><head><meta charset="utf-8"><style>
  @font-face { font-family: "Titel"; src: url(data:font/ttf;base64,__T__); }
  @font-face { font-family: "Knopf"; src: url(data:font/ttf;base64,__K__); }
  html, body { margin: 0; padding: 0; }
  body {
    width: 630px; height: 500px; overflow: hidden;
    background: url(data:image/jpeg;base64,__B__) center/cover no-repeat #000;
  }
  /* Dimming: the image is busy at the bottom (skull, dice), the text needs a
     calm area. Lighter from the centre outwards, so that the motif can still
     be seen at the edges. */
  .schleier {
    width: 100%; height: 100%; box-sizing: border-box;
    display: flex; flex-direction: column;
    align-items: center; justify-content: center;
    background: radial-gradient(ellipse at center,
                rgba(0,0,0,0.82) 0%, rgba(0,0,0,0.62) 55%, rgba(0,0,0,0.35) 100%);
  }
  /* Large enough to stay readable in the halved list view (315x250) - every
     number here is halved there. */
  .titel {
    font-family: "Titel", serif;
    font-size: 118px; line-height: 1;
    color: #4CAF50;
    text-shadow: 0 0 18px rgba(76,175,80,0.55), 0 3px 6px #000;
    letter-spacing: 2px;
  }
  .unter {
    font-family: "Knopf", Arial, sans-serif;
    font-size: 31px; letter-spacing: 1px;
    color: #e8e8e8; margin-top: 16px;
    text-shadow: 0 2px 5px #000;
  }
  .fuss {
    font-family: "Knopf", Arial, sans-serif;
    font-size: 22px; color: #9ccf9e; margin-top: 26px;
    text-shadow: 0 2px 5px #000;
  }
</style></head><body>
  <div class="schleier">
    <div class="titel">MiZoku</div>
    <div class="unter">Sudoku &middot; Killer &middot; Into the Pit</div>
    <div class="fuss">plays in your browser &middot; offline &middot; free</div>
  </div>
</body></html>
"""


def baue_titelseite():
    def b64(*teile):
        return base64.b64encode(
            WURZEL.joinpath(*teile).read_bytes()).decode("ascii")

    seite = ARBEIT / "titelbild.html"
    seite.write_text(
        TITELSEITE
        .replace("__T__", b64("assets", "fonts", "Griffy-Regular.ttf"))
        .replace("__K__", b64("assets", "fonts", "METALMANIA-REGULAR.TTF"))
        .replace("__B__", b64("assets", "images", "Metal2.jpg")),
        encoding="utf-8")
    return seite


# ===================== Taking the pictures ===========================

def png_groesse(pfad):
    """Width/height from the PNG header (IHDR) - without an image library."""
    return struct.unpack(">II", pfad.read_bytes()[16:24])


def fotografiere(name, seite, breite, hoehe):
    ziel = ZIEL_ORDNER / f"{name}.png"
    if ziel.exists():
        ziel.unlink()
    profil = ARBEIT / f"profil_{name}"
    subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"Remove-Item -Recurse -Force '{profil}' -ErrorAction SilentlyContinue"],
        capture_output=True)
    subprocess.run(
        [EDGE, "--headless=new", "--disable-gpu", f"--screenshot={ziel}",
         f"--window-size={breite},{hoehe}", f"--user-data-dir={profil}",
         f"--virtual-time-budget={BUDGET.get(name, 20000)}",
         seite.resolve().as_uri()],
        capture_output=True, timeout=300)
    if not ziel.exists():
        print(f"{name}: FEHLT")
        return
    b, h = png_groesse(ziel)
    print(f"{name}: {b}x{h} px, {ziel.stat().st_size} Bytes")


ARBEIT.mkdir(parents=True, exist_ok=True)
ZIEL_ORDNER.mkdir(parents=True, exist_ok=True)
gewuenscht = sys.argv[1:] or ["titelbild", *SPIEL_BILDER]
for name in gewuenscht:
    if name == "titelbild":
        fotografiere(name, baue_titelseite(), *TITEL_GROESSE)
    else:
        fotografiere(name, baue_spielseite(name, SPIEL_BILDER[name]),
                     BREITE, HOEHE)
    time.sleep(1)
print(f"\nBilder liegen in {ZIEL_ORDNER}")
