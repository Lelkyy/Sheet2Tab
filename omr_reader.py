"""Step 2-3 - READ + PARSE: homr turns page images into MusicXML, music21 turns
MusicXML into Lines of Events (one Line per staff + voice)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import music21

from models import Event, Line, Marking, MeasureInfo, Score


class HomrError(RuntimeError):
    pass


def homr_command() -> list[str]:
    exe = shutil.which("homr")
    return [exe] if exe else [sys.executable, "-m", "homr.main"]


class HomrCancelled(HomrError):
    pass


def run_homr(image: Path, refresh: bool = False, cancel=None, threads: int | None = None) -> Path:
    """Run homr on one page image; returns the MusicXML path (cached next to the image).

    Safe to call from several threads at once: each call is its own homr process.
    `cancel` (a threading.Event) stops the process early.
    """
    xml = image.with_suffix(".musicxml")
    if xml.exists() and not refresh:
        return xml
    if refresh and xml.exists():
        xml.unlink()
    log = image.with_suffix(".homr.log")
    with log.open("w") as fh:
        env = None
        if threads:  # several homr processes share the CPU: give each its share of the cores
            env = dict(os.environ, OMP_NUM_THREADS=str(threads))
        proc = subprocess.Popen(homr_command() + [str(image)], stdout=fh, stderr=subprocess.STDOUT, env=env)
        while True:
            try:
                code = proc.wait(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                if cancel is not None and cancel.is_set():
                    proc.kill()
                    proc.wait()
                    raise HomrCancelled("stopped")
    if code != 0 or not xml.exists():
        raise HomrError(f"homr couldn't read {image.name} (details in {log.name})")
    return xml


# ---------------------------------------------------------------- parsing


@dataclass
class PageReading:
    page: int
    measures: list[MeasureInfo]
    lines: dict[str, list[Event]]
    key_signature: str = ""
    warnings: list[str] = field(default_factory=list)
    markings: list[Marking] = field(default_factory=list)
    tempo_bpm: float | None = None
    tempo_text: str = ""
    labels: dict[str, str] = field(default_factory=dict)  # line id -> name, when the parts have names


def _key_name(ks) -> str:
    if ks is None or ks.sharps == 0:
        return "no sharps or flats"
    n = abs(ks.sharps)
    return f"{n} {'sharp' if ks.sharps > 0 else 'flat'}{'s' if n > 1 else ''}"


ORNAMENTS = {"mordent": ("mordent", "mordent"), "invertedmordent": ("prall", "upper mordent")}


def parse_page(xml_path: Path, page: int, first_measure: int, start_offset: float,
               source: str = "homr") -> PageReading:
    """Read one homr MusicXML page. Measure numbers and offsets continue from earlier pages.
    source: who the markings come from ("homr", or "score" for a MusicXML engraving)."""
    score = music21.converter.parse(str(xml_path))
    reading = PageReading(page=page, measures=[], lines={})
    # Name lines after their parts ("Soprano", "Pedal") when every part has its own name;
    # homr calls every staff "Piano", so its lines keep "Staff 1, voice 1" style labels.
    names = [(p.partName or "").strip() for p in score.parts]
    named = all(names) and len(set(names)) == len(names)

    for staff_index, part in enumerate(score.parts, start=1):
        measures = list(part.getElementsByClass("Measure"))
        # homr numbers voices across the whole system (e.g. 5 and 6 on the lower staff);
        # renumber them 1, 2, ... within each staff, top voice first.
        raw_ids = sorted({str(v.id) for m in measures for v in m.voices},
                         key=lambda x: (not x.isdigit(), int(x) if x.isdigit() else 0, x))
        voice_number = {raw: n for n, raw in enumerate(raw_ids, start=1)}
        offset = start_offset
        # An engraved score may open with an upbeat bar, numbered 0 and shorter than the rest
        # (BWV 582 starts on its last beat): keep its number and its real length.
        pickup = (source == "score" and bool(measures) and measures[0].number == 0
                  and 0 < measures[0].duration.quarterLength < _bar_length(measures[0]))
        for i, meas in enumerate(measures):
            ts = meas.timeSignature or meas.getContextByClass("TimeSignature")
            length = ts.barDuration.quarterLength if ts else meas.duration.quarterLength
            number = first_measure + i - (1 if pickup else 0)
            if pickup and i == 0:
                length = meas.duration.quarterLength
            if staff_index == 1:
                reading.measures.append(MeasureInfo(number, offset, float(length),
                                                    ts.ratioString if ts else "4/4"))
                if i == 0:
                    reading.key_signature = _key_name(meas.keySignature or meas.getContextByClass("KeySignature"))
            _collect_measure_markings(reading, meas, number, offset, float(length), staff_index)
            voices = list(meas.voices) or [meas]
            for voice in voices:
                vid = voice_number.get(str(voice.id), 1) if voice is not meas else 1
                line_id = f"S{staff_index}V{vid}"
                if named:
                    name = names[staff_index - 1]
                    reading.labels[line_id] = name if vid == 1 else f"{name}, voice {vid}"
                for item in voice.notesAndRests:
                    if item.quarterLength == 0:  # grace notes have no time of their own
                        continue
                    if item.isRest:
                        pitches, tied = [], []
                    else:
                        notes = list(item.notes) if item.isChord else [item]
                        pitches = [n.pitch.midi for n in notes]
                        tied = [bool(n.tie and n.tie.type in ("stop", "continue")) for n in notes]
                        for expr in item.expressions:  # fermatas and ornaments sit on notes
                            kind = type(expr).__name__.lower()
                            at = round(offset + float(item.offset), 4)
                            if kind == "fermata" or "trill" in kind:
                                reading.markings.append(Marking(
                                    number, at, "fermata" if kind == "fermata" else "trill",
                                    "" if kind == "fermata" else "tr", line_id, source))
                            elif kind in ORNAMENTS:
                                reading.markings.append(Marking(
                                    number, at, *ORNAMENTS[kind], line_id, source))
                    reading.lines.setdefault(line_id, []).append(Event(
                        offset=round(offset + float(item.offset), 4),
                        duration=float(item.quarterLength),
                        measure=number, pitches=pitches, tied=tied))
            offset += float(length)
    return reading


def _bar_length(meas) -> float:
    ts = meas.timeSignature or meas.getContextByClass("TimeSignature")
    return ts.barDuration.quarterLength if ts else 4.0


def _collect_measure_markings(reading: PageReading, meas, number: int, offset: float,
                              length: float, staff: int) -> None:
    for el in meas.recurse().getElementsByClass(("Dynamic", "TextExpression", "MetronomeMark")):
        at = round(offset + float(el.getOffsetInHierarchy(meas)), 4)
        name = type(el).__name__
        if name == "Dynamic":
            reading.markings.append(Marking(number, at, "dynamic", el.value))
        elif name == "TextExpression" and el.content.strip():
            reading.markings.append(Marking(number, at, "text", el.content.strip()))
        elif name == "MetronomeMark":
            if el.number and reading.tempo_bpm is None and number == reading.measures[0].number:
                reading.tempo_bpm = float(el.getQuarterBPM() or el.number)
                reading.tempo_text = el.text or ""
            elif el.number:
                reading.markings.append(Marking(number, at, "tempo", f"♩ = {el.getQuarterBPM():g}"))
    if staff == 1:  # repeat signs: read once, from the top staff
        for side, kind, at in (("leftBarline", "repeat-start", offset),
                               ("rightBarline", "repeat-end", offset + length)):
            bar = getattr(meas, side)
            if bar is not None and type(bar).__name__ == "Repeat":
                reading.markings.append(Marking(number, at if kind == "repeat-start" else offset, kind))


def _carry_time_signatures(readings: list[PageReading]) -> None:
    """Music usually prints the time signature only on the first page, and homr assumes 4/4
    when none is printed. If a page 'changes' time signature but its bars are the same
    length (2/2 vs 4/4), it's really the previous signature continuing."""
    for prev, page in zip(readings, readings[1:]):
        if not prev.measures or not page.measures:
            continue
        before, first = prev.measures[-1], page.measures[0]
        if first.time_signature != before.time_signature and abs(first.length - before.length) < 1e-6:
            guessed = first.time_signature
            for m in page.measures:
                if m.time_signature != guessed:
                    break  # a real change printed on this page
                m.time_signature = before.time_signature


def combine_pages(readings: list[PageReading], title: str) -> Score:
    _carry_time_signatures(readings)
    measures = [m for r in readings for m in r.measures]
    lines: dict[str, Line] = {}
    for r in readings:
        for line_id, events in r.lines.items():
            if line_id not in lines:
                staff, voice = line_id[1:].split("V")
                lines[line_id] = Line(line_id, r.labels.get(line_id) or f"Staff {staff}, voice {voice}", [])
            lines[line_id].events.extend(events)
    # Drop lines that never play a note (e.g. placeholder voices full of rests).
    lines = {k: v for k, v in lines.items() if any(not e.is_rest for e in v.events)}
    key = next((r.key_signature for r in readings if r.key_signature), "")
    score = Score(title, key, measures, lines, [r.page for r in readings])
    for r in readings:
        score.log.extend(r.warnings)
        for m in r.markings:
            score.add_marking(m)
    first = next((r for r in readings if r.tempo_bpm), None)
    if first:
        score.tempo_bpm, score.tempo_text = first.tempo_bpm, first.tempo_text
    return score


def trim_measures(score: Score, first: int, last: int) -> None:
    """Keep only measures first..last (e.g. when the last page starts the next piece)."""
    score.measures = [m for m in score.measures if first <= m.number <= last]
    for line in score.lines.values():
        line.events = [e for e in line.events if first <= e.measure <= last]
    score.lines = {k: v for k, v in score.lines.items() if any(not e.is_rest for e in v.events)}
    score.markings = [m for m in score.markings if first <= m.measure <= last]
