"""Shared by the make_source.py scripts: turn the voices of an organ fugue engraved in LilyPond
(Mutopia) or MusicXML (Tobis Notenarchiv) into MusicXML with one part per voice, and cut the
fugue's pages out of the edition's PDF to show next to the tab.
"""
from __future__ import annotations

from fractions import Fraction as F
from pathlib import Path

import xml.etree.ElementTree as ET

import pymupdf
from music21 import chord, clef, expressions, key, metadata, meter, note, stream, tie

import lilypond_reader as ly

TRILLS = {"trill?", "prall?", "prallprall", "trill", "prall", "trill-mark"}  # "tr" in the tab
MORDENTS = {"mordent": expressions.Mordent, "inverted-mordent": expressions.InvertedMordent}
CLEFS = {"treble": clef.TrebleClef, "bass": clef.BassClef}


def events_of(notes):
    """Notes of one voice (with its extra inner voices) -> chords by onset, each lasting until
    the next one at most."""
    by_onset: dict[F, dict] = {}
    for onset, dur, midi, tie_next, marks, sub in notes:
        if midi is None:
            continue
        ev = by_onset.setdefault(onset, {"dur": dur, "pitches": [], "ties": [], "marks": set()})
        ev["dur"] = min(ev["dur"], dur)
        if midi not in ev["pitches"]:
            ev["pitches"].append(midi)
            ev["ties"].append(tie_next)
        ev["marks"] |= set(marks)
    events = dict(sorted(by_onset.items()))
    # One stream of chords can't hold a long note under moving inner voices (BWV 544, last
    # bar: the tenor holds D while another voice runs in sixteenths), so a chord ends where
    # the next one starts.
    onsets = list(events)
    for here, after in zip(onsets, onsets[1:]):
        events[here]["dur"] = min(events[here]["dur"], after - here)
    return events


def build_part(name: str, notes, clef_name: str, sharps: int, time_sig: str, n_bars: int,
               hold_last_bar: bool = False, pickup: F = F(0)) -> stream.Part:
    """One voice as a music21 part of n_bars bars.

    hold_last_bar: the final chord is written short with a fermata (e.g. g4.): hold it to the
    end of the bar and put the fermata on every voice.
    pickup: the length of an upbeat before bar 1 (BWV 582 starts on its last beat), written
    as a short bar 0; the notes' times count from the start of the upbeat.
    """
    beats, unit = (int(x) for x in time_sig.split("/"))
    bar = F(beats * 4, unit)
    events = events_of(notes)
    last_start = pickup + (n_bars - 1) * bar
    if hold_last_bar:
        for onset, ev in events.items():
            if onset >= last_start:
                ev["dur"] = bar - (onset - last_start)
    part = stream.Part(id=name)
    part.partName = name
    held = set()  # pitches tied over from the previous note
    for number in range(0 if pickup else 1, n_bars + 1):
        m = stream.Measure(number=number)
        if number == (0 if pickup else 1):
            m.insert(0, CLEFS[clef_name]())
            m.insert(0, key.KeySignature(sharps))
            m.insert(0, meter.TimeSignature(time_sig))
        start = F(0) if number == 0 else pickup + (number - 1) * bar
        length = pickup if number == 0 else bar
        if number == 0:
            m.paddingLeft = float(bar - pickup)
        t = start
        for onset, ev in [(o, e) for o, e in events.items() if start <= o < start + length]:
            if onset > t:
                m.insert(float(t - start), note.Rest(quarterLength=onset - t))
            pitches = sorted(ev["pitches"], reverse=True)
            ties = [ev["ties"][ev["pitches"].index(p)] for p in pitches]
            n = note.Note(pitches[0]) if len(pitches) == 1 else chord.Chord(pitches)
            n.quarterLength = ev["dur"]
            targets = [n] if len(pitches) == 1 else list(n.notes)
            for sub_note, p, tie_next in zip(targets, pitches, ties):
                if p in held and tie_next:
                    sub_note.tie = tie.Tie("continue")
                elif p in held:
                    sub_note.tie = tie.Tie("stop")
                elif tie_next:
                    sub_note.tie = tie.Tie("start")
            held = {p for p, tn in zip(pitches, ties) if tn}
            if ev["marks"] & TRILLS:
                n.expressions.append(expressions.Trill())
            for mark in sorted(ev["marks"] & set(MORDENTS)):
                n.expressions.append(MORDENTS[mark]())
            if "fermata" in ev["marks"] or (hold_last_bar and number == n_bars):
                n.expressions.append(expressions.Fermata())
            m.insert(float(onset - start), n)
            t = onset + ev["dur"]
        if t < start + length:
            m.insert(float(t - start), note.Rest(quarterLength=start + length - t))
        part.append(m)
    return part


def write_score(ly_text: str, voices: list[tuple[str, str, str]], title: str, sharps: int,
                time_sig: str, n_bars: int, out: Path, hold_last_bar: bool = False) -> None:
    """voices: [(part name, LilyPond variable, "treble" | "bass"), ...] from top to bottom."""
    write_parts([(name, ly.read_variable(ly_text, var)[0], clef_name)
                 for name, var, clef_name in voices],
                title, sharps, time_sig, n_bars, out, hold_last_bar)


def write_parts(voices, title: str, sharps: int, time_sig: str, n_bars: int, out: Path,
                hold_last_bar: bool = False, pickup: F = F(0)) -> None:
    """voices: [(part name, notes, "treble" | "bass"), ...] from top to bottom; notes as
    (onset, duration, midi, tied to the next, marks, sub-voice), times in quarter notes."""
    score = stream.Score()
    score.metadata = metadata.Metadata()
    score.metadata.title = title
    score.metadata.composer = "Johann Sebastian Bach"
    for name, notes, clef_name in voices:
        score.insert(0, build_part(name, notes, clef_name, sharps, time_sig, n_bars, hold_last_bar,
                                   pickup))
    score.write("musicxml", fp=str(out))
    print("wrote", out)


_STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def read_musicxml_voices(path, first_bar: int, last_bar: int) -> dict[str, list[tuple]]:
    """The notes of bars first_bar..last_bar of a MusicXML file (a path or an open file), by part and voice
    ("P1v2": part 1, voice 2), as (onset, duration, midi, tied to the next, marks, staff),
    with times in quarter notes from the start of first_bar. Each voice is placed by its own
    running time, so the file's <backup> elements aren't needed; <forward> moves its voice on."""
    root = ET.parse(path).getroot()
    voices: dict[str, list[tuple]] = {}
    for pi, part in enumerate(root.findall("part"), start=1):
        divisions, bar_start = 1, F(0)
        for m in part.findall("measure"):
            attrs = m.find("attributes")
            if attrs is not None and attrs.find("divisions") is not None:
                divisions = int(attrs.findtext("divisions"))
            number = int(m.get("number"))
            if not first_bar <= number <= last_bar:
                continue
            cursor: dict[str, F] = {}
            last_onset: dict[str, F] = {}
            longest = F(0)
            for el in m:
                if el.tag == "forward":
                    v = f"P{pi}v{el.findtext('voice') or '1'}"
                    cursor[v] = cursor.get(v, F(0)) + F(int(el.findtext("duration")), divisions)
                    continue
                if el.tag != "note" or el.find("grace") is not None:
                    continue
                v = f"P{pi}v{el.findtext('voice') or '1'}"
                dur = F(int(el.findtext("duration") or 0), divisions)
                if el.find("chord") is not None:
                    onset = last_onset[v]
                else:
                    onset = cursor.get(v, F(0))
                    cursor[v] = onset + dur
                    last_onset[v] = onset
                    longest = max(longest, cursor[v])
                if el.find("rest") is not None:
                    continue
                p = el.find("pitch")
                midi = ((int(p.findtext("octave")) + 1) * 12 + _STEPS[p.findtext("step")]
                        + int(float(p.findtext("alter") or 0)))
                ties = {t.get("type") for t in el.findall("tie")}
                marks = [o.tag for o in el.findall("notations/ornaments/*")]
                if el.find("notations/fermata") is not None:
                    marks.append("fermata")
                voices.setdefault(v, []).append(
                    (bar_start + onset, dur, midi, "start" in ties, tuple(marks), el.findtext("staff") or "1"))
            bar_start += longest
    return voices


def cut_pages(pdf_path: Path, first: int, last: int, out: Path, title: str,
              keep_from_top: float | None = None) -> None:
    """Pages first..last (1-based) of the edition. keep_from_top crops the first page to what
    lies below that height, as the page is displayed (pages may be stored rotated)."""
    src = pymupdf.open(pdf_path)
    doc = pymupdf.open()
    doc.insert_pdf(src, from_page=first - 1, to_page=last - 1)
    if keep_from_top is not None:
        page = doc[0]
        keep = pymupdf.Rect(0, keep_from_top, page.rect.width, page.rect.height)
        page.set_cropbox(keep * page.derotation_matrix)
    doc.set_metadata({"title": title, "author": "J. S. Bach"})
    doc.save(out)
    print("wrote", out)


# ---------------------------------------------------------------- alto and tenor


def segments(notes):
    """A voice's notes split at its rests: [(start, end, notes), ...]."""
    out, cur, end = [], [], F(0)
    for n in sorted(notes):
        if cur and n[0] > end:
            out.append((cur[0][0], end, cur))
            cur = []
        end = max(end, n[0] + n[1]) if cur else n[0] + n[1]
        cur.append(n)
    if cur:
        out.append((cur[0][0], end, cur))
    return out


def inner_voices(voices, inner, usual):
    """The staff-voices that carry the alto and tenor (e.g. "P1v2", "P1v5", "P1v6") -> the two
    lines {"Alto": notes, "Tenor": notes}. Engravers number voices by staff, so one staff-voice
    can be the tenor in one passage and the alto in another.

    Each unbroken stretch of a staff-voice goes as a whole. Where it sounds together with
    another inner stretch, the higher one is the alto and the lower the tenor (by how long
    each order lasts). A stretch sounding on its own continues the line it lies closest to,
    leaning to its usual line (usual: {key: line}).

    A stretch that lies above one inner voice and below another is cut where those voices
    start and stop, and each piece is judged the same way: that is a voice running on while
    its partners change (it may be the alto against one and the tenor against the next).
    Where a piece is still between two others at once (a third inner voice at a cadence or
    in the free close), its notes go to whichever line they are nearest.
    """
    stretches = [(s, e, notes, key) for key in inner for s, e, notes in segments(voices.get(key, []))]

    def mean_pitch(notes, lo, hi):
        ps = [n[2] for n in notes if n[0] < hi and n[0] + n[1] > lo]
        return sum(ps) / len(ps) if ps else None

    def judge(s, e, notes, key):
        above = below = F(0)
        others = 0
        for s2, e2, notes2, key2 in stretches:
            if key2 == key:
                continue
            lo, hi = max(s, s2), min(e, e2)
            if hi <= lo:
                continue
            mine, theirs = mean_pitch(notes, lo, hi), mean_pitch(notes2, lo, hi)
            if mine is None or theirs is None:
                continue
            others += 1
            if mine >= theirs:
                above += hi - lo
            else:
                below += hi - lo
        if others >= 2 and above and below:
            return "extra"
        if above or below:
            return "Alto" if above >= below else "Tenor"
        return None

    cuts = sorted({t for s, e, _, _ in stretches for t in (s, e)})
    segs = []  # (start, end, notes, key, stretch number, role)
    for k, (s, e, notes, key) in enumerate(stretches):
        role = judge(s, e, notes, key)
        if role != "extra":
            segs.append((s, e, notes, key, k, role))
            continue
        bounds = [s] + [t for t in cuts if s < t < e] + [e]
        for lo, hi in zip(bounds, bounds[1:]):
            ns = [n for n in notes if lo <= n[0] < hi]
            if ns:
                end = max(n[0] + n[1] for n in ns)
                segs.append((ns[0][0], end, ns, key, k, judge(ns[0][0], end, ns, key)))
    segs.sort(key=lambda x: (x[0], x[3]))

    lines = {"Alto": [], "Tenor": []}
    last = {"Alto": None, "Tenor": None}
    went = {}  # stretch number -> the line its last piece went to
    for s, e, notes, key, k, r in segs:
        if r is None and went.get(k) in lines:  # on its own, mid-stretch: carry on
            r = went[k]
        elif r is None:  # on its own: continue the nearest line
            first = notes[0][2]
            def cost(line):
                gap = 0 if last[line] is None else abs(first - last[line])
                return gap - (5 if usual.get(key) == line else 0)
            r = min(("Alto", "Tenor"), key=cost)
        went[k] = r
        if r == "extra":
            for n in notes:
                near = min(("Alto", "Tenor"), key=lambda line: abs(n[2] - (last[line] or n[2])))
                lines[near].append(n)
            continue
        lines[r].extend(notes)
        last[r] = notes[-1][2]
    return {name: sorted(ns) for name, ns in lines.items()}


# ---------------------------------------------------------------- checking


def check_against_midi(midi_path: Path, voices, start: F, bar: F) -> None:
    """Every note struck in the engraving against the edition's own MIDI file, by onset and
    pitch. start: where the piece begins in the MIDI file (quarter notes); bar: bar length.
    Unisons (two voices on one note) are struck once in MIDI; ornaments are played out."""
    from collections import Counter
    from music21 import midi as m21midi
    mf = m21midi.MidiFile()
    mf.open(str(midi_path))
    mf.read()
    mf.close()
    tpq = mf.ticksPerQuarterNote
    heard = Counter()
    for track in mf.tracks:
        t = 0
        for ev in track.events:
            if isinstance(ev, m21midi.DeltaTime):
                t += ev.time
            elif ev.type == m21midi.ChannelVoiceMessages.NOTE_ON and ev.velocity:
                if F(t, tpq) >= start:
                    heard[(F(t, tpq) - start, ev.pitch)] += 1
    struck = Counter()
    for notes in voices.values():
        held = {(o + d, m) for o, d, m, tied, *_ in notes if tied}
        for o, d, m, *_ in notes:
            if (o, m) not in held:
                struck[(o, m)] += 1
    missing, extra = struck - heard, heard - struck
    unisons = sum(c for k, c in missing.items() if struck[k] > 1 and heard[k] >= 1)
    ornamented = [o for notes in voices.values() for o, d, m, tied, marks, *_ in notes
                  if set(marks) - {"fermata"}]
    played_out = sum(c for (o, p), c in extra.items() if any(abs(o - q) <= bar / 2 for q in ornamented))
    print(f"MIDI check: {sum(struck.values())} notes struck in the engraving, {sum(heard.values())} "
          f"in the MIDI; only in the engraving {sum(missing.values())} ({unisons} unisons), "
          f"only in the MIDI {sum(extra.values())} ({played_out} next to an ornament)")
    for (o, p), c in sorted(missing.items()):
        if not (struck[(o, p)] > 1 and heard[(o, p)] >= 1):
            print("   only in the engraving: bar", int(o // bar) + 1, "pitch", p)
    for (o, p), c in sorted(extra.items()):
        if not any(abs(o - q) <= bar / 2 for q in ornamented):
            print("   only in the MIDI: bar", int(o // bar) + 1, "pitch", p)

