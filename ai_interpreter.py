"""Step 4 - INTERPRET: an AI model checks homr's reading and arranges the guitar parts.

Two calls:
  review_page()  page image + homr's notes -> corrections, measure by measure
  arrange()      summary of every line     -> which lines each guitar plays

Uses Google Gemini (free tier available). Gemini is asked for JSON that matches a fixed
schema, so the answer can be applied directly.
Without an API key (or with --no-ai) the program uses default_arrangement() and skips
the review, so the pipeline still runs.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from models import Event, GuitarPart, Line, Marking, Score, midi_to_name, pitch_to_midi

DEFAULT_MODEL = "gemini-3.8-flash"
API_KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")

_model = DEFAULT_MODEL


class AIUnavailable(RuntimeError):
    pass


def configure(model: str | None = None) -> None:
    global _model
    _model = model or DEFAULT_MODEL


def current_model() -> str:
    return _model


def check_available() -> None:
    """Raise AIUnavailable with a readable reason if Gemini can't be used."""
    if not any(os.environ.get(k) for k in API_KEYS):
        raise AIUnavailable(f"{' or '.join(API_KEYS)} is not set")
    try:
        from google import genai  # noqa: F401
    except ImportError as exc:
        raise AIUnavailable(f"the {exc.name} package isn't installed (pip install -r requirements.txt)") from exc


MIN_GAP_S = 13.0          # free tier allows about 5 requests a minute
_last_call = 0.0
_pace_lock = threading.Lock()   # requests may come from several threads; they start one by one
CANCEL = threading.Event()      # set by the app's Stop button


class Cancelled(RuntimeError):
    pass


def _sleep(seconds: float) -> None:
    """time.sleep that wakes up at once when CANCEL is set."""
    if CANCEL.wait(max(seconds, 0)):
        raise Cancelled("stopped")


def _short(exc: Exception) -> str:
    """Google's error message, trimmed to something readable in the console."""
    text = getattr(exc, "message", None) or str(exc)
    text = " ".join(str(text).split())
    return text[:220] + ("..." if len(text) > 220 else "")


def _retryable(exc: Exception) -> bool:
    from google.genai import errors
    if isinstance(exc, errors.APIError):
        return exc.code in (429, 500, 502, 503, 504)
    # dropped connections, timeouts, DNS hiccups
    name = type(exc).__name__.lower()
    return isinstance(exc, (ConnectionError, TimeoutError, OSError)) or any(
        word in name for word in ("connect", "timeout", "protocol", "network", "readerror"))


def _call(images: list[bytes], prompt: str, schema: dict, max_tokens: int = 16000) -> dict:
    """Send images + prompt to Gemini; return JSON matching `schema`."""
    global _last_call
    from google import genai
    from google.genai import errors, types

    client = genai.Client()  # reads GEMINI_API_KEY / GOOGLE_API_KEY
    parts = [types.Part.from_bytes(data=img, mime_type="image/png") for img in images] + [prompt]
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_json_schema=schema,
        max_output_tokens=max(max_tokens, 32000),  # thinking counts towards this limit
    )
    attempts = 6
    for attempt in range(1, attempts + 1):
        with _pace_lock:  # pace request *starts* for the free tier; answers can overlap
            wait = MIN_GAP_S - (time.time() - _last_call)
            if wait > 0:
                _sleep(wait)
            _last_call = time.time()
        try:
            response = client.models.generate_content(model=_model, contents=parts, config=config)
            if not response.text:
                raise RuntimeError("Gemini returned an empty answer")
            return json.loads(response.text)
        except json.JSONDecodeError as exc:
            if attempt == attempts:
                raise RuntimeError("Gemini's answer wasn't valid JSON") from exc
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            if isinstance(exc, errors.APIError) and exc.code == 404:
                raise RuntimeError(f"model {_model!r} not found; pick a current one with --model "
                                   "(see ai.google.dev/gemini-api/docs/models)") from exc
            if isinstance(exc, errors.APIError) and exc.code in (400, 401, 403):
                raise RuntimeError(f"Gemini refused the request: {_short(exc)}") from exc
            if not _retryable(exc) or attempt == attempts:
                raise RuntimeError(_short(exc)) from exc
            delay = min(15 * attempt, 60)
            reason = ("rate limited" if isinstance(exc, errors.APIError) and exc.code == 429
                      else "connection problem")
            print(f"      Gemini {reason}, retrying in {delay}s ({attempt}/{attempts - 1})"
                  + (f"\n        Google says: {_short(exc)}" if attempt == 1 else ""), flush=True)
            _sleep(delay)
    raise RuntimeError("Gemini kept failing")


# ---------------------------------------------------------------- page review


def _fmt_dur(q: float) -> str:
    return f"{q:g}"


def describe_page(score: Score, page_measures: set[int]) -> str:
    """homr's reading of one page as compact text, one line per voice per measure."""
    out = []
    for line in score.lines.values():
        by_measure: dict[int, list[str]] = {}
        for e in line.events:
            if e.measure in page_measures:
                token = ("rest" if e.is_rest else "+".join(midi_to_name(p) for p in e.pitches))
                by_measure.setdefault(e.measure, []).append(f"{token}/{_fmt_dur(e.duration)}")
        for m in sorted(by_measure):
            out.append(f"{line.id} m{m}: " + " ".join(by_measure[m]))
    return "\n".join(out)


REVIEW_PROMPT = """This page of sheet music was read by homr, an optical music recognition \
model. Its reading is below: one row per voice per measure. Voice ids are S<staff>V<voice> \
(staff 1 = top staff). Each note is PITCH/DURATION, durations in quarter notes \
(2 = half, 1 = quarter, 0.5 = eighth, 1.5 = dotted quarter). Chords are joined with "+". \
Measure numbers continue from earlier pages.

Compare the reading with the image and correct it so it can be turned into guitar tab:
- Fix wrong pitches, missing accidentals (remember the key signature and accidentals that \
carry through a measure), wrong octaves, wrong durations, and missing or invented notes.
- Ignore fingering numbers, slurs, ornaments and dynamics; they are not notes.
- Only return measures you change. For each, give the complete corrected contents of that \
voice in that measure, in order, durations adding up to the measure length.
- Pitches in scientific pitch notation (middle C = C4), e.g. "F#4", "Bb3". \
An empty pitches list is a rest.
- If you are unsure, prefer leaving the measure alone and add a warning instead.

Also report the performance markings printed on this page, so they can be copied into the tab:
- tempo: the tempo word (e.g. "Allegro") and the metronome mark in quarter notes per minute if one is printed. Never estimate a BPM that is not printed; leave bpm out.
- markings: dynamics (p, mf, f, cresc. ...), expression or tempo-change text (rit., a tempo, dolce ...), fermatas, and repeat barlines, each with its measure and beat (1 = first beat, counted in quarter notes; 2.5 = halfway through beat 2).
- remove_markings: markings homr reported (listed below) that are NOT on the page.

homr's reading ({time_sig}, key: {key}):
{reading}

Markings homr reported on this page:
{marks}"""

_MARK = {
    "type": "object",
    "properties": {
        "measure": {"type": "integer"},
        "beat": {"type": "number"},
        "kind": {"type": "string", "enum": ["dynamic", "text", "tempo", "fermata",
                                            "repeat-start", "repeat-end"]},
        "text": {"type": "string"},
    },
    "required": ["measure", "kind"],
}

REVIEW_SCHEMA = {
        "type": "object",
        "properties": {
            "corrections": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "line": {"type": "string", "description": "Voice id, e.g. S1V2"},
                        "measure": {"type": "integer"},
                        "events": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "pitches": {"type": "array", "items": {"type": "string"}},
                                    "duration": {"type": "number"},
                                },
                                "required": ["pitches", "duration"],
                            },
                        },
                        "reason": {"type": "string"},
                    },
                    "required": ["line", "measure", "events", "reason"],
                },
            },
            "warnings": {"type": "array", "items": {"type": "string"}},
            "tempo": {
                "type": "object",
                "properties": {"text": {"type": "string"}, "bpm": {"type": "number"}},
            },
            "markings": {"type": "array", "items": _MARK},
            "remove_markings": {"type": "array", "items": _MARK},
        },
    "required": ["corrections"],
}


def review_page(image: Path, score: Score, page_measures: set[int]) -> dict:
    reading = describe_page(score, page_measures)
    if not reading:
        return {"corrections": [], "warnings": []}
    ts = next((m.time_signature for m in score.measures if m.number in page_measures), "4/4")
    marks = "\n".join(f"m{m.measure} beat {m.offset - _measure_start(score, m.measure) + 1:g}: {m.kind}"
                      + (f" {m.text!r}" if m.text else "") for m in score.markings
                      if m.measure in page_measures) or "(none)"
    prompt = REVIEW_PROMPT.format(time_sig=ts, key=score.key_signature or "unknown", reading=reading,
                                  marks=marks)
    return _call([image.read_bytes()], prompt, REVIEW_SCHEMA)


def _measure_start(score: Score, number: int) -> float:
    return next((m.offset for m in score.measures if m.number == number), 0.0)


def apply_markings(score: Score, review: dict) -> list[str]:
    """Apply the tempo and markings Gemini read from the page."""
    log = []
    measures = {m.number: m for m in score.measures}
    tempo = review.get("tempo") or {}
    if tempo.get("bpm") and score.tempo_bpm is None:
        score.tempo_bpm = float(tempo["bpm"])
        log.append(f"tempo: {score.tempo_bpm:g} BPM")
    if (tempo.get("text") or "").strip() and not score.tempo_text:
        score.tempo_text = tempo["text"].strip()
        log.append(f"tempo text: {score.tempo_text}")
    for item in review.get("remove_markings", []) or []:
        before = len(score.markings)
        score.markings = [m for m in score.markings
                          if not (m.measure == item.get("measure") and m.kind == item.get("kind"))]
        if len(score.markings) < before:
            log.append(f"removed {item.get('kind')} in m.{item.get('measure')} (not on the page)")
    for item in review.get("markings", []) or []:
        m = measures.get(item.get("measure"))
        if m is None:
            continue
        beat = float(item.get("beat") or 1)
        at = round(m.offset + min(max(beat - 1, 0), m.length - 0.01), 4)
        mark = Marking(m.number, at, item["kind"], (item.get("text") or "").strip(), source="Gemini")
        if score.add_marking(mark):
            log.append(f"added {mark.kind}{' ' + repr(mark.text) if mark.text else ''} in m.{m.number}")
    return log


def apply_review(score: Score, review: dict) -> list[str]:
    """Apply Gemini's corrections to the score. Returns a log of what changed."""
    log = []
    measures = {m.number: m for m in score.measures}
    for fix in review.get("corrections", []):
        line_id, number = fix.get("line", ""), fix.get("measure")
        measure = measures.get(number)
        if measure is None:
            log.append(f"skipped a correction for unknown measure {number}")
            continue
        try:
            new_events, t = [], measure.offset
            for item in fix.get("events", []):
                pitches = [pitch_to_midi(p) for p in item.get("pitches", [])]
                duration = float(item["duration"])
                new_events.append(Event(round(t, 4), duration, number, pitches, [False] * len(pitches)))
                t += duration
        except (ValueError, KeyError, TypeError) as exc:
            log.append(f"skipped {line_id} m.{number}: {exc}")
            continue
        if abs((t - measure.offset) - measure.length) > 0.01:
            log.append(f"note: {line_id} m.{number} correction lasts {t - measure.offset:g} "
                       f"quarters, the bar is {measure.length:g}")
        if line_id not in score.lines:
            staff, _, voice = line_id[1:].partition("V")
            score.lines[line_id] = Line(line_id, f"Staff {staff}, voice {voice}", [])
        line = score.lines[line_id]
        before = " ".join("rest" if e.is_rest else "+".join(midi_to_name(p) for p in e.pitches)
                          for e in line.events if e.measure == number)
        line.events = sorted([e for e in line.events if e.measure != number] + new_events,
                             key=lambda e: e.offset)
        after = " ".join("rest" if e.is_rest else "+".join(midi_to_name(p) for p in e.pitches)
                         for e in new_events)
        log.append(f"{line_id} m.{number}: {before or '(nothing)'}  ->  {after}   "
                   f"({fix.get('reason', '').strip()})")
    log.extend(f"marking: {line}" for line in apply_markings(score, review))
    log.extend(f"warning: {w}" for w in review.get("warnings", []) or [])
    return log


# ---------------------------------------------------------------- arrangement


def describe_lines(score: Score) -> str:
    rows = []
    for line in score.lines.values():
        notes = [p for e in line.events for p in e.pitches]
        first = next(e.measure for e in line.events if not e.is_rest)
        avg = sum(notes) / len(notes)
        chords = sum(len(e.pitches) > 1 for e in line.events)
        rows.append(f"{line.id} ({line.label}): {len(notes)} notes, range "
                    f"{midi_to_name(min(notes))}-{midi_to_name(max(notes))}, average "
                    f"{midi_to_name(round(avg))}, first note in m.{first}, {chords} chords")
    return "\n".join(rows)


ARRANGE_PROMPT = """Arrange this piece ("{title}", {n_measures} measures, key: {key}) \
for a guitar ensemble of at most {max_guitars} guitars in {tuning} tuning \
(lowest open string {low}, highest playable note about {high}).

The score's lines, read from sheet music:
{lines}

Decide which lines each guitar plays. Rules:
- Every line must be played by exactly one guitar.
- Use one guitar per line when there are enough guitars; otherwise combine lines that sit \
close together in register, so the combined part stays playable by one hand.
- Order guitars from highest part (Guitar 1) to lowest.
- octave_shift moves a guitar's part by whole octaves. Prefer the same shift for every \
guitar so the voices keep their order; only differ when a part would be unplayable.
- Explain each choice in one short sentence."""

ARRANGE_SCHEMA = {
        "type": "object",
        "properties": {
            "guitars": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "lines": {"type": "array", "items": {"type": "string"}},
                        "octave_shift": {"type": "integer", "minimum": -2, "maximum": 2},
                        "reason": {"type": "string"},
                    },
                    "required": ["name", "lines", "octave_shift", "reason"],
                },
            },
        },
    "required": ["guitars"],
}


def arrange(score: Score, max_guitars: int, tuning_name: str, tuning: list[int],
            max_fret: int) -> list[dict]:
    prompt = ARRANGE_PROMPT.format(
        title=score.title, n_measures=len(score.measures), key=score.key_signature or "unknown",
        max_guitars=max_guitars, tuning=tuning_name, low=midi_to_name(min(tuning)),
        high=midi_to_name(max(tuning) + max_fret), lines=describe_lines(score))
    plan = _call([], prompt, ARRANGE_SCHEMA, max_tokens=4000)
    return validate_arrangement(plan.get("guitars", []), score, max_guitars)


def validate_arrangement(guitars: list[dict], score: Score, max_guitars: int) -> list[dict]:
    """Make sure every line is used exactly once; fall back to defaults if not."""
    seen, cleaned = set(), []
    for g in guitars[:max_guitars]:
        lines = [l for l in g.get("lines", []) if l in score.lines and l not in seen]
        seen.update(lines)
        if lines:
            cleaned.append({**g, "lines": lines})
    missing = [l for l in score.lines if l not in seen]
    if not cleaned:
        return default_arrangement(score, max_guitars)
    for line_id in missing:  # give leftovers to the guitar closest in register
        avg = _average(score.lines[line_id])
        best = min(cleaned, key=lambda g: abs(avg - sum(_average(score.lines[l]) for l in g["lines"])
                                              / len(g["lines"])))
        best["lines"].append(line_id)
        best["reason"] = best.get("reason", "") + f" (also given {line_id}, which was left out)"
    return cleaned


def _average(line: Line) -> float:
    notes = [p for e in line.events for p in e.pitches]
    return sum(notes) / len(notes) if notes else 60.0


def default_arrangement(score: Score, max_guitars: int) -> list[dict]:
    """No-AI fallback: lines sorted high to low; neighbours merged until they fit."""
    def notes(line_id: str) -> int:
        return sum(1 for e in score.lines[line_id].events if not e.is_rest)

    ordered = sorted(score.lines, key=lambda l: -_average(score.lines[l]))
    biggest = max((notes(l) for l in ordered), default=0)
    # homr sometimes reports a stray "voice" with a handful of notes on one page; giving it
    # its own guitar makes an almost empty part, so fold it into the closest real line.
    stray = {l for l in ordered if notes(l) < max(8, biggest * 0.05)} if biggest else set()
    if len(stray) == len(ordered):
        stray = set()
    groups = [[l] for l in ordered if l not in stray]
    for l in ordered:
        if l in stray:
            target = min(groups, key=lambda g: abs(_average(score.lines[g[0]]) - _average(score.lines[l])))
            target.append(l)
    while len(groups) > max_guitars:
        avgs = [sum(_average(score.lines[l]) for l in g) / len(g) for g in groups]
        i = min(range(len(groups) - 1), key=lambda k: avgs[k] - avgs[k + 1])
        groups[i:i + 2] = [groups[i] + groups[i + 1]]
    return [{"name": f"Guitar {n}", "lines": g, "octave_shift": None,
             "reason": "Lines sorted from highest to lowest"
                       + (" and neighbouring lines combined." if len(g) > 1 else ".")}
            for n, g in enumerate(groups, start=1)]


def resolve_line(score: Score, ref: str) -> tuple[str, float, float, str]:
    """A line reference from a plan -> (line id, start offset, end offset, bars shown to players).

    'S2V1' or 'Alto' is the whole line; 'Alto 44-54' plays bars 44 to 54; 'Tenor 37:2-43' starts
    at bar 37 beat 2; an end like '110:3' stops just before bar 110 beat 3 (beats are quarters).
    A trailing '8va' or '8vb' (see line_octave) is ignored here.
    """
    text = ref.strip()
    if text.split()[-1:] in (["8va"], ["8vb"]):
        text = text.rsplit(None, 1)[0]
    name, bars = text, ""
    head, _, tail = text.rpartition(" ")
    if head and tail[:1].isdigit():
        name, bars = head.strip(), tail
    by_label = {line.label.lower(): line_id for line_id, line in score.lines.items()}
    line_id = name if name in score.lines else by_label.get(name.lower())
    if line_id is None:
        known = ", ".join(f"{k} ({v.label})" for k, v in score.lines.items())
        raise ValueError(f"no line called {name!r} in the score (it has {known})")
    if not bars:
        return line_id, float("-inf"), float("inf"), ""
    starts = {m.number: m for m in score.measures}

    def point(spec: str, end: bool) -> float:
        bar, _, beat = spec.partition(":")
        m = starts.get(int(bar))
        if m is None:
            raise ValueError(f"{ref!r}: the score has no bar {bar}")
        if beat:
            return m.offset + float(beat) - 1
        return m.offset + (m.length if end else 0.0)

    first, _, last = bars.partition("-")
    start, stop = point(first, False), point(last or first, True)
    a, b = first.split(":")[0], (last or first).split(":")[0]
    return line_id, start, stop, a if a == b else f"{a}–{b}"


def line_octave(ref: str) -> int:
    """'Tenor 115-123:2.5 8va' plays that stretch an octave higher than the rest of the part
    (8vb: lower), so a whole phrase moves instead of single notes that are out of range."""
    last = ref.split()[-1:]
    return 1 if last == ["8va"] else -1 if last == ["8vb"] else 0


def build_parts(score: Score, plan: list[dict], tuning_name: str, tuning: list[int],
                max_fret: int = 15) -> list[GuitarPart]:
    """Merge each guitar's lines into one stream of events (simultaneous notes become chords).

    A plan entry may give its own "tuning" (e.g. "drop-d", "bass-drop-d") and "max_fret", and
    its lines may be limited to bars (see resolve_line), so one line can pass from one
    instrument to another, e.g. to the bass guitar while the pedal rests.
    """
    from fingering import ALL_TUNINGS
    parts = []
    for n, g in enumerate(plan, start=1):
        by_onset: dict[float, Event] = {}
        clipped: set[float] = set()  # onsets from a part-line: they end where the next note starts
        line_ids, bars_of = [], {}
        origins: dict[float, list[str]] = {}
        ranged = False
        for ref in g["lines"]:
            line_id, start, stop, bars = resolve_line(score, ref)
            lift = 12 * line_octave(ref)
            if line_id not in line_ids:
                line_ids.append(line_id)
            bars_of.setdefault(line_id, []).append(bars)
            ranged = ranged or bool(bars)
            for e in score.lines[line_id].events:
                if e.is_rest or not (start - 1e-6 <= e.offset < stop - 1e-6):
                    continue
                if stop != float("inf") or start != float("-inf"):
                    clipped.add(e.offset)
                if line_id not in origins.setdefault(e.offset, []):
                    origins[e.offset].append(line_id)
                pitches = [p + lift for p in e.pitches]
                if e.offset in by_onset:
                    merged = by_onset[e.offset]
                    for p, t in zip(pitches, e.tied or [False] * len(pitches)):
                        if p not in merged.pitches:
                            merged.pitches.append(p)
                            merged.tied.append(t)
                    merged.duration = min(merged.duration, e.duration)
                else:
                    by_onset[e.offset] = Event(e.offset, e.duration, e.measure, pitches,
                                               list(e.tied) or [False] * len(pitches))
        onsets = sorted(by_onset)
        merging = len(line_ids) > 1  # one stream of notes: a held note ends where the next starts
        for here, after in zip(onsets, onsets[1:]):
            ev = by_onset[here]
            if (merging or here in clipped) and here + ev.duration > after + 1e-6:
                ev.duration = after - here
        sources = []  # e.g. "Pedal", "Tenor (bars 37–43, 94–110)"
        for line_id, spans in bars_of.items():
            label = score.lines[line_id].label
            sources.append(label if "" in spans else f"{label} (bars {', '.join(spans)})")
        cues = []  # when one instrument passes between voices, say which voice it is playing now
        if ranged and len(line_ids) > 1:
            current = None
            alone: dict[str, float] = {}  # line -> last onset where it played by itself
            bar_len = {m.number: m.length for m in score.measures}
            for k in onsets:
                if current in origins[k]:  # a chord with the line already playing: no switch yet
                    if len(origins[k]) == 1:
                        alone[current] = k
                    continue
                here = origins[k][0]
                # An instrument playing two lines at once (BWV 582, variation 20: tenor and
                # lower voice in turn) isn't changing voice: no cue when it played this line by
                # itself within the last bar and goes back to the other within the next.
                window = bar_len.get(by_onset[k].measure, 4.0) + 1e-6
                recent = here in alone and k - alone[here] <= window
                returning = current is not None and any(
                    k < j <= k + window and current in origins[j] for j in onsets)
                if here != current and not (recent and returning):
                    cues.append((k, by_onset[k].measure, score.lines[here].label.lower()))
                current = here
                if len(origins[k]) == 1:
                    alone[here] = k
        name = g.get("tuning") or tuning_name
        if name not in ALL_TUNINGS:
            raise ValueError(f"unknown tuning {name!r} (choose from {', '.join(ALL_TUNINGS)})")
        parts.append(GuitarPart(
            name=g.get("name") or f"Guitar {n}", line_ids=line_ids,
            events=[by_onset[k] for k in onsets], tuning_name=name,
            tuning=list(ALL_TUNINGS[name] if g.get("tuning") else tuning),
            octave_shift=g.get("octave_shift") or 0, reason=g.get("reason", ""),
            max_fret=int(g.get("max_fret") or max_fret), sources=sources,
            origins=origins, cues=cues))
    return parts


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
