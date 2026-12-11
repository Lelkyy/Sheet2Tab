"""Step 5 - FINGER: decide where on the neck each note (or chord) is played.

No AI here. Every pitch can be played in a few places, so each event gets a list
of candidate voicings and a shortest-path (Viterbi) search picks the sequence that
keeps the fretting hand still, avoids big stretches and favours lower positions.
"""
from __future__ import annotations

import itertools
import math

from models import Event, GuitarPart, Position, midi_to_name

# Open-string MIDI numbers (sounding pitch), lowest string first.
TUNINGS = {
    "standard": [40, 45, 50, 55, 59, 64],  # E A D G B E
    "drop-d":   [38, 45, 50, 55, 59, 64],  # D A D G B E
    "dadgad":   [38, 45, 50, 55, 57, 62],
    "open-g":   [38, 43, 50, 55, 59, 62],
}
BASS_TUNINGS = {
    "bass":        [28, 33, 38, 43],       # E A D G, an octave below a guitar's lowest four
    "bass-drop-d": [26, 33, 38, 43],       # D A D G
    "bass-5":      [23, 28, 33, 38, 43],   # B E A D G
}
ALL_TUNINGS = {**TUNINGS, **BASS_TUNINGS}
TUNING_TITLES = {"standard": "standard tuning", "drop-d": "drop D", "dadgad": "DADGAD",
                 "open-g": "open G", "bass": "standard tuning", "bass-drop-d": "drop D",
                 "bass-5": "5-string"}
_NOTE = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

MAX_SPAN = 4             # frets one hand can cover in a chord
MAX_CANDIDATES = 40      # voicings kept per event, best first


def string_names(tuning: list[int]) -> list[str]:
    """Lowest string first, e.g. ['E', 'A', 'D', 'G', 'B', 'e'] (a bass: ['E', 'A', 'D', 'G'])."""
    names = [_NOTE[m % 12] for m in tuning]
    if len(tuning) >= 6:
        names[-1] = names[-1].lower()
    return names


def is_bass(tuning_name: str) -> bool:
    return tuning_name in BASS_TUNINGS


def tuning_title(tuning_name: str) -> str:
    """'drop-d' -> 'drop D', for headings."""
    return TUNING_TITLES.get(tuning_name, f"{tuning_name} tuning")


def tuning_label(tuning: list[int]) -> str:
    return " ".join(_NOTE[m % 12] for m in tuning)


# ---------------------------------------------------------------- range


def playable(midi: int, tuning: list[int], max_fret: int) -> bool:
    return min(tuning) <= midi <= max(tuning) + max_fret


def best_octave_shift(event_lists: list[list[Event]], tuning: list[int], max_fret: int) -> int:
    """One shift (in octaves) for the whole ensemble, so the parts keep their
    relationship. Prefers the shift with fewest unplayable notes, then lower frets."""
    pitches = [p for events in event_lists for e in events for p in e.pitches]
    if not pitches:
        return 0

    def cost(shift: int) -> float:
        moved = [p + 12 * shift for p in pitches]
        out = sum(not playable(p, tuning, max_fret) for p in moved)
        lowest_fret = [min((p - o for o in tuning if 0 <= p - o <= max_fret), default=max_fret)
                       for p in moved]
        return out * 100 + sum(lowest_fret) / len(lowest_fret) + abs(shift) * 0.5

    return min((-1, 0, 1), key=cost)


def fit_to_range(part: GuitarPart, max_fret: int) -> None:
    """Move notes the instrument can't reach by whole octaves, with a warning.

    Two ways are tried for a beat with a note out of range: move the whole beat, so a figure
    such as an arpeggio keeps its shape, or move only the notes that are out of range, so the
    rest of the line stays where it is (a low pedal note under a rising line, a single low
    note in a run). Whichever leaves the smaller leaps in the line is used."""
    low, high = min(part.tuning), max(part.tuning) + max_fret
    inside = lambda p: low <= p <= high  # noqa: E731
    what = "bass" if len(part.tuning) < 6 else "guitar"

    def into_range(p: int) -> int:
        while p < low:
            p += 12
        while p > high:
            p -= 12
        return p

    def motion(tops: list[int]) -> int:
        return sum(abs(b - a) for a, b in zip(tops, tops[1:]))

    beats: dict[int, list[Event]] = {}
    for event in part.events:
        beats.setdefault(math.floor(event.offset + 1e-6), []).append(event)
    order = {id(e): k for k, e in enumerate(part.events)}
    for events in beats.values():
        pitches = [p for e in events for p in e.pitches]
        out = [p for p in pitches if not inside(p)]
        if not out:
            continue
        first, last = order[id(events[0])], order[id(events[-1])]
        before = [max(part.events[first - 1].pitches)] if first > 0 else []
        after = [into_range(max(part.events[last + 1].pitches))] if last + 1 < len(part.events) else []
        alone = [[into_range(p) for p in e.pitches] for e in events]
        shift = next((k for k in (12, -12, 24, -24) if all(inside(p + k) for p in pitches)), None)
        whole = None if shift is None else [[p + shift for p in e.pitches] for e in events]
        notes = ", ".join(midi_to_name(p) for p in out)
        verb = "is" if len(out) == 1 else "are"
        if whole is not None and (motion(before + [max(c) for c in whole] + after)
                                  <= motion(before + [max(c) for c in alone] + after)):
            for e, c in zip(events, whole):
                e.pitches = c
            part.warnings.append(
                f"m.{events[0].measure}: {notes} {verb} outside the {what}'s range; "
                f"{'that beat' if len(events) > 1 else 'the note'} is played an octave "
                f"{'higher' if shift > 0 else 'lower'}" + (" (two octaves)" if abs(shift) == 24 else ""))
            continue
        for e, c in zip(events, alone):  # a note moved onto another note of its chord goes
            keep = [k for k, q in enumerate(c) if q not in c[:k]]
            e.pitches = [c[k] for k in keep]
            if e.tied:
                e.tied = [e.tied[k] for k in keep]
        up = all(p < low for p in out)
        part.warnings.append(
            f"m.{events[0].measure}: {notes} {verb} outside the {what}'s range; "
            + ("played" if len(out) > 1 else "the note is played") + " an octave "
            + ("higher" if up else "lower") + " and the rest of the beat stays where it is")
    # a note only stays tied if the note before it still has the same pitch
    for prev, event in zip(part.events, part.events[1:]):
        if event.tied:
            event.tied = [t and p in prev.pitches for p, t in zip(event.pitches, event.tied)]


# ---------------------------------------------------------------- voicings


def _static_cost(voicing: tuple[Position, ...]) -> float:
    fretted = [p.fret for p in voicing if p.fret > 0]
    span = max(fretted) - min(fretted) if fretted else 0
    return 0.12 * sum(p.fret for p in voicing) / len(voicing) + 0.6 * span


def candidate_voicings(pitches: list[int], tuning: list[int], max_fret: int) -> list[tuple[Position, ...]]:
    options = [[Position(s, p - o) for s, o in enumerate(tuning) if 0 <= p - o <= max_fret]
               for p in pitches]
    found = []
    for combo in itertools.product(*options):
        strings = [pos.string for pos in combo]
        if len(set(strings)) != len(strings):
            continue  # two notes can't share a string
        fretted = [pos.fret for pos in combo if pos.fret > 0]
        if fretted and max(fretted) - min(fretted) > MAX_SPAN:
            continue
        found.append(combo)
    found.sort(key=_static_cost)
    return found[:MAX_CANDIDATES]


REACH = 3     # frets the hand covers without moving: index finger at p, little finger at p + 3
STRETCH = 4   # one fret further is possible, with a stretch
CHORD_CANDIDATES = 12  # chord voicings kept per event for the hand-position search


def _positions(voicing, max_fret: int) -> list[int] | None:
    """Index-finger frets from which every fretted note of the voicing is in reach.
    None for open strings only: the hand can stay wherever it is."""
    fretted = [p.fret for p in voicing if p.fret > 0]
    if not fretted:
        return None
    lo, hi = min(fretted), max(fretted)
    return list(range(max(1, hi - STRETCH), lo + 1))


def _note_cost(voicing, pos: int | None) -> float:
    fretted = [p.fret for p in voicing if p.fret > 0]
    cost = 0.1 * sum(p.fret for p in voicing) / len(voicing)  # lower on the neck reads and plays easier
    if fretted and pos is not None:
        if max(fretted) - pos >= STRETCH:
            cost += 1.5
        cost += 0.08 * (min(fretted) - pos)  # notes under the index finger are the comfortable ones
    if len(voicing) > 1:
        cost += 0.6 * ((max(fretted) - min(fretted)) if fretted else 0)
    return cost


def _move_cost(prev_pos: int | None, pos: int | None, prev_duration: float,
               after_open: bool = False) -> float:
    """Moving the hand along the neck: free if it doesn't move, dearer the further it goes and
    the less time there is (shifting out of a sixteenth is harder than out of a half note).
    Shifting while an open string sounds is easiest: the hand is free and nothing is cut short."""
    if prev_pos is None or pos is None or prev_pos == pos:
        return 0.0
    d = abs(pos - prev_pos)
    cost = 1.2 + 0.6 * d + (0.8 * (d - 5) if d > 5 else 0.0)
    if after_open:
        return cost * 0.6
    return cost * (1.4 if prev_duration <= 0.25 + 1e-6 else 1.0)


def _crossing_cost(prev, cur) -> float:
    centre = lambda v: sum(p.string for p in v) / len(v)  # noqa: E731
    return 0.25 * abs(centre(prev) - centre(cur))


def assign_frets(part: GuitarPart, max_fret: int) -> None:
    """Fill part.voicings with one voicing per event.

    A shortest-path search over (voicing, hand position) pairs: the hand covers four frets,
    so notes within reach cost nothing extra; moving the hand costs more the further it goes
    and the faster the music is; lower positions and fewer string jumps are preferred."""
    layers = []
    for event in part.events:
        pitches = sorted(event.pitches, reverse=True)[:len(part.tuning)]
        voicings = candidate_voicings(pitches, part.tuning, max_fret)
        dropped = []
        while not voicings and len(pitches) > 1:  # chord impossible: drop the lowest note
            dropped.append(pitches.pop())
            voicings = candidate_voicings(pitches, part.tuning, max_fret)
        if dropped:
            part.warnings.append(f"m.{event.measure}: chord too wide for one hand, left out "
                                 + ", ".join(midi_to_name(p) for p in dropped))
        event.pitches = pitches
        if len(pitches) > 1:
            voicings = voicings[:CHORD_CANDIDATES]
        layers.append(voicings or [tuple()])

    if not layers:
        part.voicings, part.hand = [], []
        return

    # states of one layer: list of (voicing, position); costs and back-pointers alongside
    states = []
    for v in layers[0]:
        for pos in (_positions(v, max_fret) or [None]):
            states.append((v, pos))
    costs = [_note_cost(v, pos) for v, pos in states]
    history = [states]
    back = []
    for k in range(1, len(layers)):
        ev, prev_ev = part.events[k], part.events[k - 1]
        held = bool(ev.tied) and all(ev.tied) and sorted(ev.pitches) == sorted(prev_ev.pitches)
        prev_states = history[-1]
        carried = sorted({pos for _, pos in prev_states}, key=lambda x: (x is None, x or 0))
        new_states, new_costs, pointers = [], [], []
        for v in layers[k]:
            options = _positions(v, max_fret)
            for pos in (options if options is not None else carried):
                best, best_j = float("inf"), 0
                base = _note_cost(v, pos)
                for j, (pv, ppos) in enumerate(prev_states):
                    if options is None and ppos != pos:
                        continue  # open strings: the hand just stays where it was
                    if held:
                        step_cost = 0.0 if (pv == v and ppos == pos) else 50.0
                    elif not v or not pv:
                        step_cost = base
                    else:
                        step_cost = (base + _move_cost(ppos, pos, prev_ev.duration,
                                                       all(q.fret == 0 for q in pv))
                                     + _crossing_cost(pv, v))
                    total = costs[j] + step_cost
                    if total < best:
                        best, best_j = total, j
                if best < float("inf"):
                    new_states.append((v, pos))
                    new_costs.append(best)
                    pointers.append(best_j)
        history.append(new_states)
        costs = new_costs
        back.append(pointers)

    j = min(range(len(costs)), key=costs.__getitem__)
    chosen, hand = [None] * len(layers), [None] * len(layers)
    for k in range(len(layers) - 1, -1, -1):
        chosen[k] = list(history[k][j][0])
        hand[k] = history[k][j][1]
        if k:
            j = back[k - 1][j]
    part.voicings = chosen
    part.hand = hand
