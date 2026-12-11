"""Build bwv542-fugue.musicxml (and the fugue pages as a PDF) from the Mutopia Project edition.

Source: Mutopia Project piece 984, "Fantasia et Fuga in g", BWV 542, typeset by Urs Metzger
from the C. F. Peters edition. Public domain.
  https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=984

The LilyPond file keeps each voice of the fugue separate (soprano, alto, tenor, pedal), so the
notes come straight from it instead of from optical music recognition. The result was checked
note for note against Mutopia's own MIDI file: everything matches apart from unisons that
MIDI merges into one note.

    python make_source.py bwv542.ly bwv542-let.pdf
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
    # The last bar holds the final chord, written g4. with a fermata: hold it for the whole bar.
    organ_source.write_score(ly_path.read_text(encoding="utf-8"), VOICES, "Fugue in G minor, BWV 542",
                             sharps=-2, time_sig="4/4", n_bars=115, out=HERE / "bwv542-fugue.musicxml",
                             hold_last_bar=True)
    # The fugue starts in the last system of page 6.
    organ_source.cut_pages(pdf_path, 6, 15, HERE / "bwv542-fugue.pdf",
                           "Fugue in G minor, BWV 542 (Mutopia Project 984, public domain)",
                           keep_from_top=428)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
