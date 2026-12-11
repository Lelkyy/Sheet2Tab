"""Light music analysis for engraved editions: where a fugue subject enters, and in what key.

No AI here. The subject is given as a stretch of one line (e.g. the soprano's first 14 notes)
and its key; an entry is any place in any line with the same rhythm and the same melodic steps
(each interval within a semitone, so tonal answers and major/minor versions still match). An
entry's key is the subject's key moved by the interval most of its notes are moved by, major
or minor according to the third of that key in the subject.
"""
from __future__ import annotations

from collections import Counter

from models import Event, Score

def line_by_name(score: Score, ref: str) -> str:
    """'Soprano' or 'S1V1' -> the line id."""
    for lid, line in score.lines.items():
        if ref in (lid, line.label) or ref.lower() == line.label.lower():
            return lid
    raise ValueError(f"the score has no line called {ref!r}")


def parse_key(text: str) -> tuple[int, str]:
    """'B-flat major', 'F# minor', 'Bb minor' -> (pitch class, 'major' | 'minor')."""
    name, _, mode = text.strip().rpartition(" ")
    if mode not in ("major", "minor") or not name:
        raise ValueError(f"not a key: {text!r} (write e.g. \"B minor\" or \"B-flat major\")")
    letter, accidental = name[0].upper(), name[1:].lower().lstrip("-")
    pc = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}.get(letter)
    shift = {"": 0, "flat": -1, "b": -1, "sharp": 1, "#": 1}.get(accidental)
    if pc is None or shift is None:
        raise ValueError(f"not a key: {text!r}")
    return (pc + shift) % 12, mode


def subject_entries(score: Score, spec: dict) -> list[dict]:
    """Entries for an edition's {"line": "Soprano", "at": "1:2.5", "notes": 14, "key": "G minor"}.
    "loose": true also finds entries whose rhythm is simplified after the opening (see find_entries).
    "also": entries to add by hand, for ones the search can't follow, such as an entry one voice
    begins and another finishes: [{"line": "Tenor", "at": "25:1", "key": "G minor",
    "then": "Soprano", "from": "26:3"}] ("then"/"from": who carries it on, and where)."""
    home = parse_key(spec["key"]) if spec.get("key") else None
    entries = find_entries(score, line_by_name(score, spec["line"]),
                           point_to_offset(score, spec["at"]), int(spec.get("notes", 12)), home,
                           loose=bool(spec.get("loose")))
    for extra in spec.get("also", []):
        line, t = line_by_name(score, extra["line"]), point_to_offset(score, extra["at"])
        if any(e["line"] == line and abs(e["offset"] - t) < 1e-6 for e in entries):
            continue
        bar, beat = bar_and_beat(score, t)
        e = {"line": line, "offset": t, "bar": bar, "beat": beat, "key": extra.get("key", "")}
        if extra.get("then"):
            e["then"] = line_by_name(score, extra["then"])
            e["then_offset"] = point_to_offset(score, extra["from"])
        entries.append(e)
    if spec.get("within"):
        # only entries in these bars, e.g. "169-292" for a fugue whose subject also opens the
        # passacaglia's theme (BWV 582)
        first, _, last = str(spec["within"]).partition("-")
        lo = point_to_offset(score, first)
        stop = next((m for m in score.measures if m.number == int(last or first)), None)
        hi = stop.offset + stop.length if stop else float("inf")
        entries = [e for e in entries if lo - 1e-6 <= e["offset"] < hi - 1e-6]
    return sorted(entries, key=lambda e: e["offset"])


def point_to_offset(score: Score, spec: str) -> float:
    """'37:2' -> the time of bar 37 beat 2 (beats are quarter notes); '44' -> start of bar 44."""
    bar, _, beat = str(spec).partition(":")
    m = next((m for m in score.measures if m.number == int(bar)), None)
    if m is None:
        raise ValueError(f"the score has no bar {bar}")
    return m.offset + (float(beat) - 1 if beat else 0.0)


def bar_and_beat(score: Score, offset: float) -> tuple[int, float]:
    m = max((m for m in score.measures if m.offset <= offset + 1e-6), key=lambda m: m.offset)
    return m.number, round(offset - m.offset + 1, 3)


def _notes(score: Score, line_id: str) -> list[Event]:
    return [e for e in score.lines[line_id].events if not e.is_rest]


def find_entries(score: Score, line_id: str, start: float, length: int,
                 home: tuple[int, str] | None = None, loose: bool = False) -> list[dict]:
    """Every entry of the subject that starts in `line_id` at `start` and runs `length` notes.

    The first note is treated as an upbeat (its length may differ: a quaver or a semiquaver).
    home: the subject's own key, (pitch class, mode); without it entries get no key.
    loose: also accept an entry whose first five notes match exactly but whose rhythm is then
    simplified, as organ pedal parts often do (BWV 543): the rest is compared on a grid of the
    first note's length, by pitch class, so octave leaps are allowed. At most two grid points
    may be a semitone off, and at most two in the second half may differ further.
    Returns [{"line": id, "offset": upbeat time, "bar": n, "beat": b, "key": "G minor"}, ...].
    """
    notes = _notes(score, line_id)
    first = next(i for i, e in enumerate(notes) if e.offset >= start - 1e-6)
    subject = notes[first:first + length]
    body = subject[1:]
    reference = [max(e.pitches) for e in body]
    steps = [b - a for a, b in zip(reference, reference[1:])]
    rhythm = [e.duration for e in body]
    entries = []
    for lid in score.lines:
        ev = _notes(score, lid)
        for i in range(1, len(ev) - len(body) + 1):
            seg = ev[i:i + len(body)]
            if [e.duration for e in seg] != rhythm:
                continue
            if any(b.offset - (a.offset + a.duration) > 1e-6 for a, b in zip(seg, seg[1:])):
                continue
            found = [max(b.pitches) - max(a.pitches) for a, b in zip(seg, seg[1:])]
            if any(abs(x - y) > 1 for x, y in zip(steps, found)):
                continue
            upbeat = ev[i - 1]
            if seg[0].offset - (upbeat.offset + upbeat.duration) > 1e-6:
                continue
            bar, beat = bar_and_beat(score, upbeat.offset)
            key = _key_of(reference, [max(e.pitches) for e in seg], home) if home else ""
            entries.append({"line": lid, "offset": upbeat.offset, "bar": bar, "beat": beat, "key": key})
    if loose:
        found = {(e["line"], round(e["offset"], 4)) for e in entries}
        for e in _loose_entries(score, subject, home):
            if (e["line"], round(e["offset"], 4)) not in found:
                entries.append(e)
    entries.sort(key=lambda e: e["offset"])
    return entries


def _sounding(events: list[Event], t: float) -> int | None:
    """The top pitch sounding at time t in one line (None in a rest)."""
    for e in events:
        if e.offset - 1e-6 <= t < e.offset + e.duration - 1e-6:
            return max(e.pitches)
    return None


def _loose_entries(score: Score, subject: list[Event], home) -> list[dict]:
    head = subject[:5]
    head_rhythm = [e.duration for e in head]
    head_steps = [max(b.pitches) - max(a.pitches) for a, b in zip(head, head[1:])]
    grid = subject[0].duration
    t0 = subject[0].offset
    span = subject[-1].offset + subject[-1].duration - t0
    points = [k * grid for k in range(int(span / grid + 1e-6))]
    outline = [_sounding(subject, t0 + t) for t in points]
    entries = []
    for lid in score.lines:
        ev = _notes(score, lid)
        for i in range(len(ev) - len(head) + 1):
            seg = ev[i:i + len(head)]
            if [e.duration for e in seg] != head_rhythm:
                continue
            if any(b.offset - (a.offset + a.duration) > 1e-6 for a, b in zip(seg, seg[1:])):
                continue
            if [max(b.pitches) - max(a.pitches) for a, b in zip(seg, seg[1:])] != head_steps:
                continue
            shift = max(seg[0].pitches) - max(head[0].pitches)
            found = [_sounding(ev[i:], seg[0].offset + t) for t in points]
            near = far = 0  # grid points a semitone off / further off (second half only)
            for k, (want, got) in enumerate(zip(outline, found)):
                if want is None or got is None:
                    far += 99 if (want is None) != (got is None) else 0
                    continue
                d = (got - want - shift) % 12
                if d in (1, 11):
                    near += 1
                elif d:
                    far += 1 if 2 * k >= len(points) else 99
            if near > 2 or far > 2:
                continue
            bar, beat = bar_and_beat(score, seg[0].offset)
            key = (_key_of([max(e.pitches) for e in head], [max(e.pitches) for e in seg], home)
                   if home else "")
            entries.append({"line": lid, "offset": seg[0].offset, "bar": bar, "beat": beat, "key": key})
    return entries


def _key_of(reference: list[int], found: list[int], home: tuple[int, str]) -> str:
    """The key of an entry, from how far it is moved from the subject (in its home key)."""
    tonic0, mode = home
    shift = Counter((f - r) % 12 for r, f in zip(reference, found)).most_common(1)[0][0]
    tonic = (tonic0 + shift) % 12
    for r, f in zip(reference, found):  # the subject's third decides major or minor
        if (r - tonic0) % 12 in (3, 4) and (f - tonic) % 12 in (3, 4):
            mode = "minor" if (f - tonic) % 12 == 3 else "major"
            break
    return f"{key_name(tonic, mode, home)} {mode}"


_SHARP = ["C", "C-sharp", "D", "D-sharp", "E", "F", "F-sharp", "G", "G-sharp", "A", "A-sharp", "B"]
_FLAT = ["C", "D-flat", "D", "E-flat", "E", "F", "G-flat", "G", "A-flat", "A", "B-flat", "B"]


def key_name(tonic: int, mode: str, home: tuple[int, str] | None = None) -> str:
    """Spell a key the usual way: with the smaller key signature (C-sharp minor, D-flat major,
    B-flat minor), but on the home key's side of the circle of fifths when that's still at
    most 7 sharps or flats (C-sharp major in B minor, G-flat major in E-flat minor)."""
    def sharps(t: int, m: str) -> int:  # 0..11 sharps going round the circle of fifths
        return (((t if m == "major" else (t + 3) % 12)) * 7) % 12
    s = sharps(tonic, mode)
    if home is not None:
        home_s = sharps(*home)
        if 1 <= home_s <= 6 and s <= 7:
            return _SHARP[tonic]
        if home_s >= 6 and 12 - s <= 7:
            return _FLAT[tonic]
    return _SHARP[tonic] if s <= 6 else _FLAT[tonic]
