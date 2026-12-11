"""Make bwv543-fugue.musicxml and bwv543-fugue.pdf from Tobis Notenarchiv's engraving of the
Prelude and Fugue in A minor, BWV 543 (www.tobis-notenarchiv.de, CC BY-NC-SA 4.0).

    python make_source.py path/to/BWV_0543.zip path/to/BWV_0543.pdf [path/to/BWV_0543.mid]

The MusicXML (exported from Capella) has the manuals as one part on two staves and the pedal as
another. The fugue is bars 54-204 of the file. The soprano is voice 1 and the pedal is the pedal
part, but the alto and tenor are spread over voices 2, 5 and 6: the engraver gives a voice to
whichever staff it sits on, so voice 5 is the tenor in some passages and the alto in others.
They are put back together by organ_source.inner_voices. With the MIDI file, every note is checked
against Tobis' own MIDI rendering of the same engraving.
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

FIRST, LAST = 54, 204          # the fugue's bars in the file
BAR = F(3)                     # 6/8: three quarter notes
N_BARS = LAST - FIRST + 1      # 151
TITLE = "Fugue in A minor, BWV 543"
INNER = ("P1v2", "P1v5", "P1v6", "P1v3")
USUAL = {"P1v2": "Alto", "P1v6": "Tenor"}  # where a voice goes when nothing else decides


def as_notes(notes):
    """(onset, dur, midi, tie, marks, staff) -> the (onset, dur, midi, tie, marks, sub) of
    organ_source, with LilyPond-style names for the ornaments it understands."""
    return [(o, d, m, t, set(marks), None) for o, d, m, t, marks, _ in notes]


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    src, pdf = Path(sys.argv[1]), Path(sys.argv[2])
    if src.suffix == ".zip":
        with zipfile.ZipFile(src) as z, z.open(next(n for n in z.namelist() if n.endswith(".xml"))) as fh:
            voices = read_musicxml_voices(fh, FIRST, LAST)
    else:
        voices = read_musicxml_voices(src, FIRST, LAST)
    if len(sys.argv) > 3:
        check_against_midi(Path(sys.argv[3]), voices, start=F((FIRST - 1) * 4), bar=BAR)  # prelude: 53 bars of 4/4
    inner = inner_voices(voices, INNER, USUAL)
    parts = [("Soprano", as_notes(voices["P1v1"]), "treble"),
             ("Alto", as_notes(inner["Alto"]), "treble"),
             ("Tenor", as_notes(inner["Tenor"]), "bass"),
             ("Pedal", as_notes(voices["P2v1"]), "bass")]
    write_parts(parts, TITLE, 0, "6/8", N_BARS, HERE / "bwv543-fugue.musicxml")
    cut_pages(pdf, 6, 14, HERE / "bwv543-fugue.pdf", TITLE, keep_from_top=205)


if __name__ == "__main__":
    main()
