"""Shared data types used by every stage of the pipeline.

Times are measured in quarter notes ("quarter lengths") from the start of the
piece, the same unit music21 uses. Pitches are MIDI numbers (middle C = 60).
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- pitch helpers

_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
_LETTER = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_ACCIDENTAL = {"#": 1, "##": 2, "x": 2, "b": -1, "bb": -2, "-": -1, "--": -2, "n": 0, "": 0}
_PITCH_RE = re.compile(r"^([A-Ga-g])(##|bb|--|#|b|x|-|n)?(-?\d)$")


def pitch_to_midi(name: str) -> int:
    """'C4' -> 60, 'F#3' -> 54, 'Bb4' -> 70."""
    text = name.strip().replace("♯", "#").replace("♭", "b").replace("♮", "n")
    m = _PITCH_RE.match(text)
    if not m:
        raise ValueError(f"Can't understand pitch {name!r} (expected e.g. 'C#4' or 'Bb3')")
    letter, accidental, octave = m.groups()
    return 12 * (int(octave) + 1) + _LETTER[letter.upper()] + _ACCIDENTAL[accidental or ""]


def midi_to_name(midi: int) -> str:
    return f"{_NAMES[midi % 12]}{midi // 12 - 1}"


# ---------------------------------------------------------------- score data


@dataclass
class Event:
    """Everything one line of music does at one moment: a note, a chord, or a rest."""
    offset: float                 # quarter notes from the start of the piece
    duration: float               # quarter notes
    measure: int
    pitches: list[int]            # MIDI numbers; empty = rest
    tied: list[bool] = field(default_factory=list)  # per pitch: held over from the previous note

    @property
    def is_rest(self) -> bool:
        return not self.pitches


@dataclass
class Line:
    """One voice of the score, e.g. staff 1 voice 2."""
    id: str        # "S1V2"
    label: str     # "Staff 1, voice 2"
    events: list[Event]


@dataclass
class MeasureInfo:
    number: int
    offset: float
    length: float          # quarter notes
    time_signature: str    # "4/4"


@dataclass
class Marking:
    """A performance marking: tempo, dynamic, text, fermata, trill or repeat sign."""
    measure: int
    offset: float               # quarter notes from the start of the piece
    kind: str                   # tempo | dynamic | text | fermata | trill | mordent | prall
                                # | repeat-start | repeat-end
    text: str = ""
    line_id: str | None = None  # the voice it belongs to; None = the whole score
    source: str = "homr"        # homr | Gemini | score (read from a MusicXML engraving)


@dataclass
class Score:
    title: str
    key_signature: str
    measures: list[MeasureInfo]
    lines: dict[str, Line]
    source_pages: list[int]                       # 1-based PDF page numbers
    log: list[str] = field(default_factory=list)  # warnings collected along the way
    markings: list[Marking] = field(default_factory=list)
    tempo_bpm: float | None = None                # quarter notes per minute
    tempo_text: str = ""                          # e.g. "Allegro"

    def add_marking(self, mark: Marking) -> bool:
        """Add unless the same marking is already there (homr and Gemini often both see it)."""
        for m in self.markings:
            if (mark.kind in ("trill", "mordent", "prall") and m.line_id and mark.line_id
                    and m.line_id != mark.line_id):
                continue  # an ornament on each of two voices at once: both are kept
            if (m.kind == mark.kind and m.measure == mark.measure and abs(m.offset - mark.offset) < 0.6
                    and (m.text.lower() == mark.text.lower() or mark.kind in ("fermata", "repeat-start",
                                                                              "repeat-end"))):
                if m.kind == "fermata" and m.line_id != mark.line_id and abs(m.offset - mark.offset) < 1e-3:
                    m.line_id = None  # the same fermata in several voices: it's for everyone
                return False
        self.markings.append(mark)
        return True


# ---------------------------------------------------------------- guitar data


@dataclass
class Position:
    string: int   # 0 = lowest (thickest) string
    fret: int


@dataclass
class GuitarPart:
    name: str                      # "Guitar 1"
    line_ids: list[str]            # which score lines it plays
    events: list[Event]            # pitched events only, after octave shifting
    tuning_name: str
    tuning: list[int]              # open-string MIDI numbers, lowest string first
    octave_shift: int = 0
    reason: str = ""               # why it was arranged this way (from the AI, a plan or the fallback)
    max_fret: int = 15
    sources: list[str] = field(default_factory=list)  # readable "what it plays", e.g. "Tenor (bars 37-43)"
    origins: dict[float, list[str]] = field(default_factory=dict)  # onset -> score lines it came from
    cues: list[tuple[float, int, str]] = field(default_factory=list)  # (onset, bar, "tenor"): where it
                                                                   # takes over another voice
    voicings: list[list[Position]] = field(default_factory=list)  # one per event
    hand: list[int | None] = field(default_factory=list)  # index-finger fret per event (None: open strings)
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- finished run


@dataclass
class Result:
    """Where a finished run saved everything (stored as viewer.json in its output folder)."""
    title: str
    source_pdf: Path
    source_pages: list[int]
    tab_pdf: Path
    tab_txt: Path
    part_pdfs: dict[str, Path]
    report: Path
    out_dir: Path
    summary: list[str] = field(default_factory=list)
    settings: dict = field(default_factory=dict)   # what the run was asked for (for Regenerate)

    def save(self, path: Path) -> None:
        data = {k: (str(v) if isinstance(v, Path) else v) for k, v in asdict(self).items()}
        data["part_pdfs"] = {k: str(v) for k, v in self.part_pdfs.items()}
        path.write_text(json.dumps(data, indent=2))

    @classmethod
    def load(cls, path: Path) -> "Result":
        d = json.loads(path.read_text())
        for key in ("source_pdf", "tab_pdf", "tab_txt", "report", "out_dir"):
            d[key] = Path(d[key])
        d["part_pdfs"] = {k: Path(v) for k, v in d["part_pdfs"].items()}
        return cls(**d)
