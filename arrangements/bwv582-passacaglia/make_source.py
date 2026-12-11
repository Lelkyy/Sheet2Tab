"""Build bwv582-passacaglia.musicxml (and the organ score as a PDF) from the Mutopia Project
edition of the Passacaglia and Fugue in C minor, BWV 582.

Source: Mutopia Project piece 741, "Passacaglia", BWV 582, typeset by Urs Metzger from the
C. F. Peters edition (plate 8656). Public domain.
  https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=741

The LilyPond file keeps each line separate: three voices on the upper manual staff (soprano,
alto and a second alto that only appears in variation 16), two on the lower (tenor and a lower
"bass" voice) and the pedal. The piece starts on an upbeat (the pedal's C), written here as a
one-beat bar 0, so the bar numbers match the organ score: the passacaglia is bars 1-168, the
fugue ("Thema fugatum") bars 169-292.

Every note was checked against Mutopia's own MIDI file (see README.md). The two grace notes
(an appoggiatura before bar 146 in the alto and before bar 148 in the bass) are left out.

    python make_source.py bwv582.ly bwv582-let.pdf
"""
from __future__ import annotations

import sys
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # the shared code lives in arrangements/
import lilypond_reader as ly  # noqa: E402
import organ_source  # noqa: E402

TITLE = "Passacaglia and Fugue in C minor, BWV 582"
VOICES = [("Soprano", "sopran", "treble"), ("Alto", "alt", "treble"),
          ("Second alto", "altzwei", "treble"), ("Tenor", "tenor", "bass"),
          ("Manual bass", "bass", "bass"), ("Pedal", "pedal", "bass")]


def main(ly_path: Path, pdf_path: Path) -> None:
    text = ly_path.read_text(encoding="utf-8")
    parts = [(name, ly.read_variable(text, var)[0], clef_name) for name, var, clef_name in VOICES]
    organ_source.write_parts(parts, TITLE, sharps=-3, time_sig="3/4", n_bars=292,
                             out=HERE / "bwv582-passacaglia.musicxml", pickup=F(1))
    organ_source.cut_pages(pdf_path, 1, 20, HERE / "bwv582-passacaglia.pdf",
                           "Passacaglia and Fugue in C minor, BWV 582 (Mutopia Project 741, public domain)")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
