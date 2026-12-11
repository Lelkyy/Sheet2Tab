"""Make bwv578-fugue.musicxml and bwv578-fugue.pdf from Tobis Notenarchiv's engraving of the
Fugue in G minor, BWV 578, the "Little" (www.tobis-notenarchiv.de, CC BY-NC-SA 4.0).

    python make_source.py path/to/BWV_0578.zip path/to/BWV_0578.pdf [path/to/BWV_0578.mid]

The MusicXML (exported from Capella) has the manuals as one part on two staves and the pedal as
another. Voice 1 is the soprano, 2 the alto, 3 the tenor; a short fourth voice on the lower
staff (bars 56-58) is given to whichever inner line it continues (organ_source.inner_voices).
With the MIDI file, every note is checked against Tobis' own MIDI rendering of the engraving.
"""
from __future__ import annotations

import sys
import zipfile
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from organ_source import (check_against_midi, cut_pages, inner_voices,  # noqa: E402
                          read_musicxml_voices, write_parts)

N_BARS = 68
BAR = F(4)
TITLE = "Fugue in G minor, BWV 578"
INNER = ("P1v2", "P1v3", "P1v4")
USUAL = {"P1v2": "Alto", "P1v3": "Tenor"}


def as_notes(notes):
    return [(o, d, m, t, set(marks), None) for o, d, m, t, marks, _ in notes]


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    src, pdf = Path(sys.argv[1]), Path(sys.argv[2])
    if src.suffix == ".zip":
        with zipfile.ZipFile(src) as z, z.open(next(n for n in z.namelist() if n.endswith(".xml"))) as fh:
            voices = read_musicxml_voices(fh, 1, N_BARS)
    else:
        voices = read_musicxml_voices(src, 1, N_BARS)
    if len(sys.argv) > 3:
        check_against_midi(Path(sys.argv[3]), voices, start=F(0), bar=BAR)
    inner = inner_voices(voices, INNER, USUAL)
    parts = [("Soprano", as_notes(voices["P1v1"]), "treble"),
             ("Alto", as_notes(inner["Alto"]), "treble"),
             ("Tenor", as_notes(inner["Tenor"]), "bass"),
             ("Pedal", as_notes(voices["P2v1"]), "bass")]
    write_parts(parts, TITLE, -2, "4/4", N_BARS, HERE / "bwv578-fugue.musicxml")
    cut_pages(pdf, 1, PDF_LAST_PAGE, HERE / "bwv578-fugue.pdf", TITLE)


PDF_LAST_PAGE = 8

if __name__ == "__main__":
    main()
