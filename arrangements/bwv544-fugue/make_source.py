"""Build bwv544-fugue.musicxml (and the fugue pages as a PDF) from the Mutopia Project edition.

Source: Mutopia Project piece 1624, "Praeludium et Fuga b minor", BWV 544, typeset by Urs
Metzger from Edition Peters 8657. Creative Commons Attribution-ShareAlike 3.0.
  https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=1624

The LilyPond file keeps each voice of the fugue separate (soprano, alto, tenor, pedal), so the
notes come straight from it instead of from optical music recognition. The result was checked
note for note against Mutopia's own MIDI file of the fugue: everything matches apart from
unisons that MIDI merges into one note.

    python make_source.py bwv544.ly bwv544-let.pdf
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # the shared code lives in arrangements/
import organ_source  # noqa: E402

VOICES = [("Soprano", "sopranFuga", "treble"), ("Alto", "altFuga", "treble"),
          ("Tenor", "tenorFuga", "bass"), ("Pedal", "pedalFuga", "bass")]


def main(ly_path: Path, pdf_path: Path) -> None:
    organ_source.write_score(ly_path.read_text(encoding="utf-8"), VOICES, "Fugue in B minor, BWV 544",
                             sharps=2, time_sig="4/4", n_bars=88, out=HERE / "bwv544-fugue.musicxml")
    # The fugue ("Fuge") fills pages 10 to 16.
    organ_source.cut_pages(pdf_path, 10, 16, HERE / "bwv544-fugue.pdf",
                           "Fugue in B minor, BWV 544 (Mutopia Project 1624, CC BY-SA 3.0)")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
