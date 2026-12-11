"""Step 6 - PLOT: engrave the guitar parts as tablature (PDF) and as plain text.

Layout rules
- Notes are placed by time, so every instrument in a system lines up beat for beat.
- Space after a note grows with its length, as in engraved music. Lines are broken so the
  systems are filled about evenly: no system is stretched far past its natural width.
- In a full score, an instrument's staff is left out of a system where it has nothing to play
  (never on the first system). Each part file shows all of that player's bars, with long rests
  gathered into multi-bar rests.
- Rhythm is shown under each staff: no stem = whole, short stem = half, stem = quarter,
  beams/flags = eighths and shorter, dot = dotted. Tied notes are shown in brackets.
- An "edition" (from an arrangement plan) adds a preface page to the score: notes on the piece
  and the arrangement, the instruments and tunings, and a table of subject entries. The entries
  are also labelled in the music, and so is every place an instrument takes over another voice.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from pathlib import Path

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from fingering import string_names, tuning_label, tuning_title
from models import GuitarPart, Marking, MeasureInfo, Score

# ---------------------------------------------------------------- style


def _load_fonts() -> tuple[str, str, str, str]:
    """A book face for titles and text: Palatino where it's installed, Times otherwise."""
    names = ("Book", "Book-Italic", "Book-Bold", "Book-BoldItalic")
    for path in ("/System/Library/Fonts/Palatino.ttc", "/System/Library/Fonts/Supplemental/Palatino.ttc"):
        if os.path.exists(path):
            try:
                for name, index in zip(names, (0, 1, 2, 3)):
                    pdfmetrics.registerFont(TTFont(name, path, subfontIndex=index))
                return names
            except Exception:
                pass
    windows = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", f)
               for f in ("pala.ttf", "palai.ttf", "palab.ttf", "palabi.ttf")]
    if all(os.path.exists(f) for f in windows):
        try:
            for name, f in zip(names, windows):
                pdfmetrics.registerFont(TTFont(name, f))
            return names
        except Exception:
            pass
    return ("Times-Roman", "Times-Italic", "Times-Bold", "Times-BoldItalic")


SERIF, ITALIC, BOLD, BOLD_ITALIC = _load_fonts()

PAGE_W, PAGE_H = letter
MARGIN_X, MARGIN_BOTTOM = 46, 44
TITLE_TOP = PAGE_H - 44      # first line of the title block
MUSIC_TOP = PAGE_H - 46      # top of the music on pages after the first
HEAD_Y = PAGE_H - 28         # running head baseline
FOOT_Y = 24
INK = HexColor("#1a1a1a")
LINE = HexColor("#5a5a5a")
MUTED = HexColor("#6f6a62")
ACCENT = HexColor("#8a2c1f")  # subject entries, section headings
RULE = HexColor("#b9b2a6")

STRING_GAP = 5.0          # distance between string lines
RHYTHM_H = 13             # room for stems under each staff
GUITAR_GAP = 10           # between staves in a system (labels sit here)
SYSTEM_GAP = 13           # between systems
MEASURE_NO_H = 10         # room above a system for the bar number
FRET_FONT, FRET_SIZE = "Helvetica", 7.0
CLEF_W = 17               # "TAB" clef at the start of each system
NAME_GAP = 10             # between an instrument name and its staff

MARK_H = 12               # extra room above a system that carries dynamics / tempo text
TIME_SIG_W = 13.0
REPEAT_W = 9.0
SLOT_16TH, SLOT_POWER = 9.0, 0.4   # a sixteenth gets 9pt; each doubling of length x 1.32
LABEL_ROOM, LABEL_MIN = 4.0, 2.6   # space beside a fret number: natural / squeezed
MEASURE_PAD_L, MEASURE_PAD_R = 6.0, 3.0
EMPTY_MEASURE_W = 40.0
MIN_MEASURE_W = 44.0     # a bar with one long note still gets some room
FINAL_PAD = 12.0          # before the closing double bar
MULTIREST_W = 64.0
LINE_PENALTY = 0.03       # prefer fewer systems when the spacing is about equal


# ---------------------------------------------------------------- layout model


@dataclass
class MeasureLayout:
    info: MeasureInfo
    onsets: list[float]          # times inside this measure where any instrument plays
    slot_w: list[float]          # natural width after each onset
    slot_min: list[float]        # narrowest each slot may be squeezed to
    time_sig: str | None = None  # shown at the start of this measure when it changes
    repeat_start: bool = False
    repeat_end: bool = False
    rest_bars: int = 0           # 2 or more: a multi-bar rest standing for that many bars
    tail: float = 0.0            # extra room at the end (the final bar)
    width: float = 0.0
    x: float = 0.0               # filled in when placed on a system
    scale: float = 1.0

    def numbers(self) -> range:
        return range(self.info.number, self.info.number + max(1, self.rest_bars))

    def lead(self) -> float:
        return MEASURE_PAD_L + (TIME_SIG_W if self.time_sig else 0) + (REPEAT_W if self.repeat_start else 0)

    def natural(self) -> float:
        if self.rest_bars > 1:
            body = MULTIREST_W
        elif self.onsets:
            body = max(MIN_MEASURE_W, MEASURE_PAD_L + sum(self.slot_w) + MEASURE_PAD_R)
        else:
            body = EMPTY_MEASURE_W
        return (body + self.tail + (TIME_SIG_W if self.time_sig else 0)
                + (REPEAT_W if self.repeat_start else 0) + (REPEAT_W if self.repeat_end else 0))

    def min_scale(self) -> float:
        """How far the bar may be squeezed before fret numbers would collide."""
        if not self.onsets:
            return 0.7
        return max(0.7, max(lo / w for lo, w in zip(self.slot_min, self.slot_w)))

    def onset_x(self, offset: float) -> float:
        x = self.x + self.lead() * self.scale
        for t, w in zip(self.onsets, self.slot_w):
            if abs(t - offset) < 1e-6:
                return x
            x += w * self.scale
        return x

    def time_x(self, offset: float) -> float:
        """x position for any time in the measure (markings), snapped to the nearest note."""
        if not self.onsets:
            return self.x + self.lead() * self.scale
        nearest = min(self.onsets, key=lambda t: abs(t - offset))
        return self.onset_x(nearest)

    def end_x(self) -> float:
        return self.x + self.width * self.scale


@dataclass
class System:
    measures: list[MeasureLayout]
    x0: float
    first: bool
    parts: list[GuitarPart] = field(default_factory=list)  # the staves shown in this system
    y_top: float = 0.0
    extra: float = 0.0          # room for markings above the top staff

    def staff_top(self) -> float:
        return self.y_top - MEASURE_NO_H - self.extra

    def height(self) -> float:
        staves = sum(_staff_h(len(p.tuning)) + RHYTHM_H for p in self.parts)
        return MEASURE_NO_H + self.extra + staves + GUITAR_GAP * (len(self.parts) - 1)

    def bars(self) -> dict[int, MeasureLayout]:
        return {n: m for m in self.measures for n in m.numbers()}


@dataclass
class PageLayout:
    systems: list[System] = field(default_factory=list)


@dataclass
class Label:
    """Text above one staff at one note: a voice cue ("tenor") and/or a subject entry."""
    measure: int
    offset: float
    cue: str = ""
    subject: str = ""


def _label(fret: int, tied: bool) -> str:
    return f"({fret})" if tied else str(fret)


REST_VALUES = (4.0, 2.0, 1.0, 0.5, 0.25, 0.125)


def _rests(part: GuitarPart, m: MeasureInfo) -> list[tuple[float, float]]:
    """(start, value) of the rests inside bar m for this part; none for a bar it doesn't play in
    (that gets a whole-bar rest). Values line up with the beat like engraved rests do."""
    start, end = m.offset, m.offset + m.length
    events = [e for e in part.events if start - 1e-6 <= e.offset < end - 1e-6]
    if not events:
        return []
    gaps, t = [], start
    for e in events:
        if e.offset > t + 1e-6:
            gaps.append((t, e.offset))
        t = max(t, e.offset + e.duration)
    if t < end - 1e-6:
        gaps.append((t, end))
    rests = []
    for a, b in gaps:
        t = a
        while t < b - 1e-6:
            pos = t - start
            v = next((v for v in REST_VALUES if t + v <= b + 1e-6
                      and abs(pos / v - round(pos / v)) < 1e-6 and v <= m.length), None)
            if v is None:  # odd lengths (tuplets): skip what can't be shown
                break
            rests.append((round(t, 6), v))
            t += v
    return rests


def _build_measures(score: Score, parts: list[GuitarPart], gather_rests: bool) -> list[MeasureLayout]:
    onset_labels: dict[float, float] = {}  # widest fret label at each onset
    for part in parts:
        for ev, voicing in zip(part.events, part.voicings):
            tied = bool(ev.tied) and all(ev.tied)
            w = max((stringWidth(_label(p.fret, tied), FRET_FONT, FRET_SIZE) for p in voicing), default=0)
            onset_labels[ev.offset] = max(onset_labels.get(ev.offset, 0), w)
        for m in score.measures:  # rests need a place too
            for t, _ in _rests(part, m):
                onset_labels[t] = max(onset_labels.get(t, 0), 3.5)

    layouts: list[MeasureLayout] = []
    previous_ts = None
    for m in score.measures:
        end = m.offset + m.length
        onsets = sorted(t for t in onset_labels if m.offset - 1e-6 <= t < end - 1e-6)
        slots, mins = [], []
        for i, t in enumerate(onsets):
            gap = (onsets[i + 1] if i + 1 < len(onsets) else end) - t
            by_length = SLOT_16TH * (max(gap, 0.125) / 0.25) ** SLOT_POWER
            slots.append(max(by_length, onset_labels[t] + LABEL_ROOM))
            mins.append(onset_labels[t] + LABEL_MIN)
        kinds = {mk.kind for mk in score.markings if mk.measure == m.number}
        layout = MeasureLayout(m, onsets, slots, mins,
                               time_sig=m.time_signature if m.time_signature != previous_ts else None,
                               repeat_start="repeat-start" in kinds, repeat_end="repeat-end" in kinds)
        previous_ts = m.time_signature
        prev = layouts[-1] if layouts else None
        if (gather_rests and not onsets and prev is not None and not prev.onsets
                and not (layout.time_sig or layout.repeat_start or prev.repeat_end
                         or "fermata" in kinds)):
            prev.rest_bars = max(prev.rest_bars, 1) + 1
            prev.width = prev.natural()
            continue
        layout.width = layout.natural()
        layouts.append(layout)
    for layout in layouts:  # a lone empty bar stays a plain whole-bar rest
        if layout.rest_bars == 1:
            layout.rest_bars = 0
            layout.width = layout.natural()
    if layouts:  # room for the final chord before the double bar
        layouts[-1].tail = FINAL_PAD
        layouts[-1].width = layouts[-1].natural()
    return layouts


def _staff_h(n_strings: int) -> float:
    return (n_strings - 1) * STRING_GAP


def _break_into_systems(measures: list[MeasureLayout], indent_first: float,
                        indent_next: float) -> list[System]:
    """Split the bars into systems so they're filled evenly (a small dynamic program, like
    the line breaking in a book): stretching is cheap, squeezing costs more, and nothing may be
    squeezed so far that fret numbers touch."""
    right = PAGE_W - MARGIN_X
    n = len(measures)

    def x0_of(i: int) -> float:
        return MARGIN_X + (indent_first if i == 0 else indent_next) + CLEF_W

    best = [0.0] + [math.inf] * n
    back = [0] * (n + 1)
    for j in range(1, n + 1):
        natural, floor = 0.0, 0.0
        for i in range(j - 1, -1, -1):
            natural += measures[i].width
            floor = max(floor, measures[i].min_scale())
            ratio = (right - x0_of(i)) / natural
            if ratio < floor and i < j - 1:
                break
            if ratio >= 1:
                cost = ((ratio - 1) * (0.5 if j == n else 1.0)) ** 2
            else:
                cost = ((1 - ratio) * 3) ** 2 + (100 if ratio < floor else 0)
            cost += LINE_PENALTY
            if best[i] + cost < best[j]:
                best[j], back[j] = best[i] + cost, i
    spans, j = [], n
    while j > 0:
        spans.append((back[j], j))
        j = back[j]
    spans.reverse()

    systems = []
    for i, j in spans:
        x0 = x0_of(i)
        group = measures[i:j]
        natural = sum(m.width for m in group)
        scale = (right - x0) / natural
        if j == n and scale > 1.5:  # a short last line keeps its natural spacing
            scale = 1.0
        x = x0
        for m in group:
            m.scale, m.x = scale, x
            x += m.width * scale
        systems.append(System(group, x0, first=i == 0))
    return systems


def _shown_parts(system: System, parts: list[GuitarPart], hide_empty: bool) -> list[GuitarPart]:
    """Every staff on the first system; after that, only instruments with something to play."""
    if not hide_empty or system.first or len(parts) == 1:
        return list(parts)
    start = system.measures[0].info.offset
    last = system.measures[-1].info
    end = last.offset + last.length
    shown = [p for p in parts
             if any(e.offset < end - 1e-6 and e.offset + e.duration > start + 1e-6 for e in p.events)]
    return shown or list(parts)


def _paginate(systems: list[System], first_top: float) -> list[PageLayout]:
    pages: list[PageLayout] = []
    y = first_top
    page = PageLayout()
    for s in systems:
        h = s.height()
        if page.systems and y - h < MARGIN_BOTTOM:
            pages.append(page)
            page, y = PageLayout(), MUSIC_TOP
        s.y_top = y
        page.systems.append(s)
        y -= h + SYSTEM_GAP
    pages.append(page)

    # Share out what's left on full pages, a little, so they don't all end ragged.
    for pg in pages[:-1]:
        n = len(pg.systems)
        if n < 2:
            continue
        start = pg.systems[0].y_top
        used = sum(s.height() for s in pg.systems) + (n - 1) * SYSTEM_GAP
        gap = SYSTEM_GAP + min(((start - MARGIN_BOTTOM) - used) / (n - 1), 16)
        y = start
        for s in pg.systems:
            s.y_top = y
            y -= s.height() + gap
    return pages


# ---------------------------------------------------------------- drawing: music


def _is_triplet(q: float) -> bool:
    """A triplet value: two thirds of a plain one (e.g. three 32nds in the time of two)."""
    return any(abs(q - base * 2 / 3) < 1e-3 for base in (1, 0.5, 0.25, 0.125))


def _rhythm_kind(q: float) -> tuple[float, bool]:
    """Quarter length -> (undotted value, dotted?). A triplet note is drawn as the value it
    stands for (a 32nd for a 32nd triplet), with a 3 over its group."""
    for base in (4, 2, 1, 0.5, 0.25, 0.125):
        if abs(q - base * 1.5) < 1e-3:
            return base, True
        if abs(q - base) < 1e-3 or abs(q - base * 2 / 3) < 1e-3:
            return base, False
    nearest = min((4, 2, 1, 0.5, 0.25, 0.125), key=lambda b: abs(b - q))
    return nearest, False


_LEVELS = {0.5: 1, 0.25: 2, 0.125: 3}


def _draw_rhythm(c: canvas.Canvas, part: GuitarPart, system: System, y_bottom: float) -> None:
    bars = system.bars()
    stem_top, stem_full, stem_half = y_bottom - 4.0, y_bottom - RHYTHM_H + 1, y_bottom - 9.0
    c.setStrokeColor(INK)
    c.setFillColor(INK)
    c.setLineWidth(0.55)

    played = {ev.measure for ev in part.events}
    for m in system.measures:  # whole-bar rest: small block centred in an empty bar
        if m.rest_bars < 2 and m.info.number not in played:
            xm = m.x + m.width * m.scale / 2
            c.rect(xm - 2.9, y_bottom - 8.9, 5.8, 2.2, stroke=0, fill=1)
            c.line(xm - 4.5, y_bottom - 6.7, xm + 4.5, y_bottom - 6.7)

    for m in system.measures:  # rests inside bars this instrument plays in
        if m.rest_bars < 2:
            for t, value in _rests(part, m.info):
                _draw_rest(c, m.onset_x(t), value, y_bottom)

    notes = []  # (x, base, dotted, event, measure)
    for ev in part.events:
        m = bars.get(ev.measure)
        if m is None:
            continue
        base, dotted = _rhythm_kind(ev.duration)
        notes.append((m.onset_x(ev.offset), base, dotted, ev, m))

    # Beam groups: consecutive short notes in the same beat with no gap between them.
    i = 0
    while i < len(notes):
        x, base, dotted, ev, m = notes[i]
        if base >= 4:
            i += 1
            continue
        bottom = stem_half if base >= 2 else stem_full
        if base >= 1:
            c.line(x, stem_top, x, bottom)
            if dotted:
                c.circle(x + 2.4, bottom + 2.0, 0.7, stroke=0, fill=1)
            i += 1
            continue

        beat = math.floor((ev.offset - m.info.offset) + 1e-6)
        group = [notes[i]]
        j = i + 1
        while j < len(notes):
            nx, nb, nd, ne, nm = notes[j]
            prev = group[-1][3]
            if (nb < 1 and nm is m and math.floor((ne.offset - m.info.offset) + 1e-6) == beat
                    and abs(prev.offset + prev.duration - ne.offset) < 1e-3):
                group.append(notes[j])
                j += 1
            else:
                break
        for gx, gb, gd, _, _ in group:
            c.line(gx, stem_top, gx, stem_full)
            if gd:
                c.circle(gx + 2.4, stem_full + 2.0, 0.7, stroke=0, fill=1)
        if len(group) == 1:  # lone short note: flags
            c.setLineWidth(0.85)
            for k in range(_LEVELS.get(base, 1)):
                y = stem_full + k * 2.4
                c.line(x, y, x + 3.8, y + 2.7)
            c.setLineWidth(0.55)
        else:
            x_first, x_last = group[0][0], group[-1][0]
            c.rect(x_first, stem_full, x_last - x_first, 1.4, stroke=0, fill=1)
            for k, (gx, gb, _, _, _) in enumerate(group):  # extra beams for 16ths etc.
                levels = _LEVELS.get(gb, 1)
                for lvl in range(1, levels):
                    y = stem_full + lvl * 2.4
                    if k + 1 < len(group) and _LEVELS.get(group[k + 1][1], 1) > lvl:
                        c.rect(gx, y, group[k + 1][0] - gx, 1.2, stroke=0, fill=1)
                    elif k == 0 or _LEVELS.get(group[k - 1][1], 1) <= lvl:
                        stub = 3.2 if k + 1 < len(group) else -3.2
                        c.rect(min(gx, gx + stub), y, abs(stub), 1.2, stroke=0, fill=1)
            k = 0
            while k + 3 <= len(group):  # a 3 under each run of three triplet notes
                if all(_is_triplet(g[3].duration) for g in group[k:k + 3]):
                    c.setFont(ITALIC, 6.5)
                    c.drawCentredString((group[k][0] + group[k + 2][0]) / 2, stem_full - 6.2, "3")
                    k += 3
                else:
                    k += 1
        i = j


SCORE_WIDE = ("dynamic", "text", "tempo")


def _draw_rest(c: canvas.Canvas, x: float, value: float, y_bottom: float) -> None:
    """A small engraved-style rest in the rhythm line under the staff."""
    mid = y_bottom - 7.8
    c.saveState()
    c.setFillColor(INK)
    c.setStrokeColor(INK)
    if value >= 2:  # half (sits on the line) / whole (hangs from it)
        c.setLineWidth(0.55)
        c.line(x - 3.6, mid, x + 3.6, mid)
        c.rect(x - 2.5, mid if value == 2 else mid - 2.0, 5.0, 2.0, stroke=0, fill=1)
    elif value == 1:  # quarter: the zig-zag
        c.setLineWidth(0.9)
        p = c.beginPath()
        p.moveTo(x - 0.7, mid + 4.4)
        p.lineTo(x + 1.4, mid + 1.9)
        p.lineTo(x - 0.9, mid - 0.2)
        p.lineTo(x + 1.4, mid - 2.5)
        c.drawPath(p, stroke=1, fill=0)
        c.setLineWidth(0.75)
        c.arc(x - 1.6, mid - 5.0, x + 1.1, mid - 2.1, 30, 200)
    else:  # eighth, sixteenth, thirty-second: a stem with one dot-and-flag per level
        levels = _LEVELS.get(value, 1)
        top = mid + 3.2
        c.setLineWidth(0.65)
        c.line(x + 1.6, top, x - 0.5, top - 3.8 - 2.3 * levels)
        for k in range(levels):
            y = top - k * 2.3
            c.circle(x - 1.3, y - 0.4, 0.85, stroke=0, fill=1)
            c.setLineWidth(0.55)
            c.line(x - 1.3, y - 0.9, x + 1.6 - k * 0.5, y)
    c.restoreState()


ORNAMENT_KINDS = ("trill", "mordent", "prall")


def _marks_for(part: GuitarPart, marks: list[Marking]) -> list[Marking]:
    """Fermatas and ornaments on notes this guitar plays, plus fermatas meant for everyone.
    When a line passes between instruments (bar ranges in the plan), a mark goes only to the
    one playing that line at the time."""
    def plays(m: Marking) -> bool:
        if m.line_id is None:
            return True
        if m.line_id not in part.line_ids:
            return False
        if not part.origins:
            return True
        return any(abs(t - m.offset) < 1e-3 and m.line_id in ids for t, ids in part.origins.items())
    return [m for m in marks if m.kind in ("fermata",) + ORNAMENT_KINDS and plays(m)]


def _draw_quarter_note(c: canvas.Canvas, x: float, y: float) -> None:
    c.saveState()
    c.translate(x, y + 1.5)
    c.rotate(-20)
    c.ellipse(-2.2, -1.5, 2.2, 1.5, stroke=0, fill=1)
    c.restoreState()
    c.setLineWidth(0.65)
    c.line(x + 1.95, y + 2.2, x + 1.95, y + 9.6)


def _draw_mordent(c: canvas.Canvas, x: float, y: float, lower: bool) -> None:
    """The short zigzag of a mordent; the lower (plain) mordent has a stroke through it."""
    c.setLineWidth(1.05)
    path = c.beginPath()
    path.moveTo(x - 4.6, y + 0.4)
    for k, dx in enumerate((-2.3, 0.0, 2.3, 4.6)):
        path.lineTo(x + dx, y + (2.9 if k % 2 == 0 else 0.4))
    c.drawPath(path, stroke=1, fill=0)
    if lower:
        c.setLineWidth(0.7)
        c.line(x, y - 1.4, x, y + 4.4)


def _draw_fermata(c: canvas.Canvas, x: float, y: float) -> None:
    c.setLineWidth(0.85)
    c.arc(x - 3.9, y - 3.4, x + 3.9, y + 4.1, 0, 180)
    c.circle(x, y + 0.8, 0.75, stroke=0, fill=1)


def _draw_repeat(c: canvas.Canvas, x: float, y_top: float, y_bottom: float, start: bool) -> None:
    """Thick + thin line with two dots, facing into the repeated section."""
    thick, thin, dots = (x + 1.2, x + 4.2, x + 7.4) if start else (x - 1.2, x - 4.2, x - 7.4)
    c.setLineWidth(2.0)
    c.line(thick, y_top, thick, y_bottom)
    c.setLineWidth(0.65)
    c.line(thin, y_top, thin, y_bottom)
    mid = (y_top + y_bottom) / 2
    for dy in (STRING_GAP, -STRING_GAP):
        c.circle(dots, mid + dy, 0.95, stroke=0, fill=1)


def _draw_staff(c: canvas.Canvas, part: GuitarPart, system: System, y_top: float,
                is_last_system: bool, marks: list[Marking], labels: list[Label]) -> float:
    n = len(part.tuning)
    y_bottom = y_top - _staff_h(n)
    mid = (y_top + y_bottom) / 2
    x_start = system.x0 - CLEF_W
    x_end = system.measures[-1].end_x()
    bars = system.bars()

    c.setStrokeColor(LINE)
    c.setLineWidth(0.4)
    for i in range(n):
        y = y_top - i * STRING_GAP
        c.line(x_start, y, x_end, y)

    # TAB clef, sized to the staff (a four-string bass staff is shorter)
    step = min(7.0, (_staff_h(n) + 3) / 3)
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", step)
    for k, ch in enumerate("TAB"):
        c.drawCentredString(x_start + 6.5, mid + step * (1 - k) - step * 0.36, ch)

    # time signatures
    size = min(12.0, _staff_h(n) / 2 + 1.5)
    c.setFont(BOLD, size)
    for m in system.measures:
        if m.time_sig:
            top, _, bottom = m.time_sig.partition("/")
            x = m.x + (MEASURE_PAD_L * 0.5 + TIME_SIG_W / 2) * m.scale
            c.drawCentredString(x, mid + 0.6, top)
            c.drawCentredString(x, mid - 0.6 - size * 0.7, bottom)

    # bar lines, repeats and the final double bar
    c.setStrokeColor(INK)
    c.setLineWidth(0.65)
    c.line(x_start, y_top, x_start, y_bottom)
    repeat_start = {mk.measure for mk in marks if mk.kind == "repeat-start"}
    repeat_end = {mk.measure for mk in marks if mk.kind == "repeat-end"}
    for m in system.measures:
        xe = m.end_x()
        if m.info.number in repeat_start:
            _draw_repeat(c, m.x, y_top, y_bottom, start=True)
        if m.numbers()[-1] in repeat_end:
            _draw_repeat(c, xe, y_top, y_bottom, start=False)
        elif not (is_last_system and m is system.measures[-1]):
            c.setLineWidth(0.65)
            c.line(xe, y_top, xe, y_bottom)
    if is_last_system and system.measures[-1].numbers()[-1] not in repeat_end:
        c.setLineWidth(2.0)
        c.line(x_end - 1.0, y_top, x_end - 1.0, y_bottom)
        c.setLineWidth(0.65)
        c.line(x_end - 3.9, y_top, x_end - 3.9, y_bottom)

    # multi-bar rests: a thick bar across the staff with the count above
    for m in system.measures:
        if m.rest_bars > 1:
            x1 = m.x + (m.lead() + 4) * m.scale
            x2 = m.end_x() - 7 * m.scale
            c.setFillColor(INK)
            c.rect(x1, mid - 1.7, x2 - x1, 3.4, stroke=0, fill=1)
            c.setLineWidth(0.9)
            c.line(x1, mid - STRING_GAP, x1, mid + STRING_GAP)
            c.line(x2, mid - STRING_GAP, x2, mid + STRING_GAP)
            c.setFont(BOLD, 10)
            c.drawCentredString((x1 + x2) / 2, y_top + 3.2, str(m.rest_bars))

    # fret numbers
    c.setFont(FRET_FONT, FRET_SIZE)
    for ev, voicing in zip(part.events, part.voicings):
        m = bars.get(ev.measure)
        if m is None:
            continue
        x = m.onset_x(ev.offset)
        tied = bool(ev.tied) and all(ev.tied)
        for pos in voicing:
            y = y_top - (n - 1 - pos.string) * STRING_GAP
            text = _label(pos.fret, tied)
            w = stringWidth(text, FRET_FONT, FRET_SIZE)
            c.setFillColor(white)
            c.rect(x - w / 2 - 0.8, y - 2.8, w + 1.6, 5.6, stroke=0, fill=1)
            c.setFillColor(MUTED if tied else INK)
            c.drawCentredString(x, y - 2.5, text)

    # fermatas and trills above this staff
    c.setFillColor(INK)
    c.setStrokeColor(INK)
    drawn = set()
    for mk in _marks_for(part, marks):
        m = bars.get(mk.measure)
        if m is None:
            continue
        x = m.time_x(mk.offset)
        if (mk.kind, round(x)) in drawn:
            continue
        drawn.add((mk.kind, round(x)))
        if mk.kind == "fermata":
            _draw_fermata(c, x, y_top + 4.0)
        elif mk.kind in ("mordent", "prall"):
            _draw_mordent(c, x, y_top + 3.2, lower=mk.kind == "mordent")
        else:
            c.setFont(BOLD_ITALIC, 8.5)
            c.drawCentredString(x, y_top + 3.0, "tr")

    # voice cues and subject entries, just above the staff at the note they belong to
    for lab in labels:
        m = bars.get(lab.measure)
        if m is None:
            continue
        x = m.time_x(lab.offset) - 2.5
        width = ((stringWidth(f"({lab.cue})", ITALIC, 7.4) + 4 if lab.cue else 0)
                 + (stringWidth(lab.subject, ITALIC, 7.4) if lab.subject else 0))
        x = min(x, x_end - width)
        if lab.cue:
            c.setFillColor(INK)
            c.setFont(ITALIC, 7.4)
            text = f"({lab.cue})"
            c.drawString(x, y_top + 3.3, text)
            x += stringWidth(text, ITALIC, 7.4) + 4
        if lab.subject:
            c.setFillColor(ACCENT)
            c.setFont(ITALIC, 7.4)
            c.drawString(x, y_top + 3.3, lab.subject)

    _draw_rhythm(c, part, system, y_bottom)
    return y_bottom


def _short_name(name: str) -> str:
    return name.replace("Bass guitar", "Bass").replace("Guitar", "Gtr.")


def _system_marks(system: System, marks: list[Marking]) -> list[Marking]:
    bars = system.bars()
    return [mk for mk in marks if mk.measure in bars and mk.kind in SCORE_WIDE and mk.text]


def _starts_piece(system: System, score: Score) -> bool:
    return system.first and system.measures[0].info.number == score.measures[0].number


def _draw_score_marks(c, system: System, score: Score, marks: list[Marking], staff_top: float) -> None:
    """Dynamics/text on a row just above the top staff; the opening tempo on a row above that."""
    row_marks = staff_top + 7
    has_marks = bool(_system_marks(system, marks))
    y = row_marks + (MARK_H + 1 if has_marks else 0)
    if _starts_piece(system, score) and (score.tempo_text or score.tempo_bpm):
        x = system.x0 - CLEF_W
        c.setFillColor(INK)
        if score.tempo_text:
            c.setFont(BOLD, 10)
            c.drawString(x, y, score.tempo_text)
            x += stringWidth(score.tempo_text, BOLD, 10) + 8
        if score.tempo_bpm:
            dotted, value = beat_tempo(score)
            _draw_quarter_note(c, x + 2.2, y)
            if dotted:
                c.circle(x + 6.6, y + 1.1, 0.75, stroke=0, fill=1)
            c.setFont(SERIF, 9.5)
            c.drawString(x + (9.5 if dotted else 7), y, f"= {value:g}")
    bars = system.bars()
    y = row_marks
    for mk in _system_marks(system, marks):
        m = bars[mk.measure]
        x = m.time_x(mk.offset)
        c.setFillColor(INK)
        if mk.kind == "dynamic":
            c.setFont(BOLD_ITALIC, 10)
            c.drawCentredString(x, y, mk.text)
        elif mk.kind == "tempo":
            text = mk.text.replace("♩", "").strip()
            if text.startswith("=") or text.replace(".", "").isdigit():
                _draw_quarter_note(c, x - 2, y)
                c.setFont(SERIF, 9)
                c.drawString(x + 3.5, y, "= " + text.lstrip("= "))
            else:
                c.setFont(BOLD, 9)
                c.drawString(x - 2, y, text)
        else:
            c.setFont(ITALIC, 9)
            c.drawString(x - 2, y, mk.text)


def _draw_system(c, system: System, is_last: bool, score: Score, marks: list[Marking],
                 labels: dict[str, list[Label]], show_names: bool) -> None:
    y = system.staff_top()
    first_measure = system.measures[0].info.number
    if not _starts_piece(system, score):
        c.setFont(ITALIC, 8)
        c.setFillColor(MUTED)
        c.drawString(system.x0 - CLEF_W + 2, y + 4.2, str(first_measure))
    _draw_score_marks(c, system, score, marks, y)

    tops = []
    for part in system.parts:
        bottom = _draw_staff(c, part, system, y, is_last, marks, labels.get(part.name, []))
        tops.append((y, bottom))
        if show_names:
            label = part.name if system.first else _short_name(part.name)
            size = 8.6 if system.first else 7.8
            c.setFont(SERIF, size)
            c.setFillColor(INK)
            c.drawRightString(system.x0 - CLEF_W - NAME_GAP, (y + bottom) / 2 - size * 0.33, label)
        y = bottom - RHYTHM_H - GUITAR_GAP

    if len(system.parts) > 1:  # ensemble bracket
        x = system.x0 - CLEF_W - 4.2
        top, bottom = tops[0][0] + 2.5, tops[-1][1] - 2.5
        c.setStrokeColor(INK)
        c.setLineWidth(2.2)
        c.line(x, top, x, bottom)
        c.setLineWidth(0.9)
        c.line(x - 1.1, top + 0.55, x + 4.6, top + 3.0)
        c.line(x - 1.1, bottom - 0.55, x + 4.6, bottom - 3.0)


# ---------------------------------------------------------------- drawing: text


def beat_tempo(score: Score) -> tuple[bool, float]:
    """(dotted, value): in 6/8, 9/8 or 12/8 the beat is a dotted quarter, so the tempo mark
    reads dotted quarter = 2/3 of the quarter-note BPM; otherwise quarter = BPM."""
    sig = score.measures[0].time_signature if score.measures else ""
    top, _, bottom = sig.partition("/")
    if bottom == "8" and top.isdigit() and int(top) % 3 == 0 and int(top) >= 6 and score.tempo_bpm:
        return True, round(score.tempo_bpm / 1.5, 1)
    return False, score.tempo_bpm or 0


def describe_tempo_and_meter(score: Score) -> str:
    bits = []
    if score.tempo_text:
        bits.append(score.tempo_text)
    if score.tempo_bpm:
        dotted, value = beat_tempo(score)
        bits.append(f"dotted quarter = {value:g}" if dotted else f"{score.tempo_bpm:g} BPM")
    if score.measures:
        sigs = list(dict.fromkeys(m.time_signature for m in score.measures))
        bits.append("Time " + ", ".join(sigs))
    if score.key_signature:
        bits.append(f"Key signature: {score.key_signature}")
    return "  ·  ".join(bits)


def _spaced(c, x: float, y: float, text: str, font: str, size: float, space: float,
            centred: bool = False) -> None:
    """Letter-spaced capitals, as used for composer names and section headings."""
    widths = [stringWidth(ch, font, size) for ch in text]
    if centred:
        x -= (sum(widths) + space * (len(text) - 1)) / 2
    c.setFont(font, size)
    for ch, w in zip(text, widths):
        c.drawString(x, y, ch)
        x += w + space


def _paragraph(c, x: float, y: float, text: str, width: float, font: str, size: float,
               leading: float, justify: bool = True) -> float:
    """Draw a paragraph (justified, last line ragged) and return the y below it."""
    lines = simpleSplit(text, font, size, width)
    c.setFont(font, size)
    for k, line in enumerate(lines):
        words = line.split()
        if justify and k < len(lines) - 1 and len(words) > 1:
            used = sum(stringWidth(w, font, size) for w in words)
            gap = (width - used) / (len(words) - 1)
            wx = x
            for w in words:
                c.drawString(wx, y, w)
                wx += stringWidth(w, font, size) + gap
        else:
            c.drawString(x, y, line)
        y -= leading
    return y


def _join_names(names: list[str]) -> str:
    """['Guitar 2', 'Guitar 3'] -> 'Guitars 2 and 3'."""
    if len(names) == 1:
        return names[0]
    if all(n.startswith("Guitar ") for n in names):
        nums = [n.removeprefix("Guitar ") for n in names]
        return "Guitars " + ", ".join(nums[:-1]) + " and " + nums[-1]
    return ", ".join(names[:-1]) + " and " + names[-1]


def _tuning_summary(parts: list[GuitarPart]) -> str:
    groups: list[tuple[str, list[str], str]] = []
    for p in parts:
        key = (tuning_title(p.tuning_name), tuning_label(p.tuning))
        for g in groups:
            if (g[0], g[2]) == key:
                g[1].append(p.name)
                break
        else:
            groups.append((key[0], [p.name], key[1]))
    return "   ·   ".join(f"{_join_names(names)}: {title} ({notes})" for title, names, notes in groups)


def _composer_line(edition: dict) -> str:
    who = edition.get("composer", "")
    return f"{who} ({edition['dates']})" if who and edition.get("dates") else who


def _draw_title_block(c, score: Score, parts: list[GuitarPart], subtitle: str, edition: dict) -> float:
    """Title, composer and instruments at the top of the first page of music. Returns the y
    where the music can start."""
    single = len(parts) == 1
    top = TITLE_TOP
    c.setFillColor(INK)
    if single:  # the instrument's name in a box, like an orchestral part
        name = parts[0].name
        w = stringWidth(name, BOLD, 10.5) + 14
        c.setStrokeColor(INK)
        c.setLineWidth(0.7)
        c.rect(MARGIN_X, top - 7, w, 17.5, stroke=1, fill=0)
        c.setFont(BOLD, 10.5)
        c.drawString(MARGIN_X + 7, top - 1.6, name)

    title = edition.get("title") or score.title
    size = 21.0
    while stringWidth(title, SERIF, size) > PAGE_W - 2 * MARGIN_X - 180 and size > 14:
        size -= 0.5
    c.setFillColor(INK)
    c.setFont(SERIF, size)
    y = top - 12
    c.drawCentredString(PAGE_W / 2, y, title)
    if edition.get("subtitle"):
        y -= 16
        c.setFont(ITALIC, 11)
        c.drawCentredString(PAGE_W / 2, y, edition["subtitle"])

    if not edition:  # a plain run: what each instrument plays, in a small table
        y -= 15
        c.setFont(ITALIC, 10)
        c.setFillColor(MUTED)
        c.drawCentredString(PAGE_W / 2, y, subtitle)
        c.setFont(SERIF, 8)
        c.drawCentredString(PAGE_W / 2, y - 12, describe_tempo_and_meter(score))
        y -= 20
        if not single:
            labels = {k: v.label for k, v in score.lines.items()}
            shift_words = {0: "as written", 1: "up an octave", -1: "down an octave",
                           2: "up two octaves", -2: "down two octaves"}
            name_w = max(stringWidth(p.name, BOLD, 8.4) for p in parts) + 12
            for part in parts:
                y -= 11
                plays = part.sources or [labels.get(l, l) for l in part.line_ids]
                c.setFillColor(INK)
                c.setFont(BOLD, 8.4)
                c.drawString(MARGIN_X, y, part.name)
                c.setFont(SERIF, 8.4)
                c.setFillColor(LINE)
                c.drawString(MARGIN_X + name_w, y, f"{' + '.join(plays)}  ·  {tuning_title(part.tuning_name)} "
                                                   f"({tuning_label(part.tuning)})  ·  "
                                                   f"{shift_words.get(part.octave_shift, '')}")
        return y - 22

    # an edition: arrangement on the left, composer on the right
    y -= 22
    left = edition.get("arranged", subtitle)
    if single:
        p = parts[0]
        left = f"Tuning: {tuning_title(p.tuning_name)} ({tuning_label(p.tuning)})"
    c.setFillColor(INK)
    c.setFont(ITALIC, 9.6)
    c.drawString(MARGIN_X, y, left)
    c.setFont(SERIF, 9.6)
    c.drawRightString(PAGE_W - MARGIN_X, y, _composer_line(edition))
    c.setFillColor(MUTED)
    if single and parts[0].reason:
        y = _paragraph(c, MARGIN_X, y - 13, parts[0].reason, PAGE_W - 2 * MARGIN_X - 170,
                       ITALIC, 8.4, 10.5, justify=False) + 10.5
    elif not single:
        y -= 12.5
        c.setFont(SERIF, 8.2)
        c.drawString(MARGIN_X, y, _tuning_summary(parts))
    return y - 24


def _draw_running_head(c, text: str, page_no: int) -> None:
    c.setFillColor(MUTED)
    c.setFont(ITALIC, 8.2)
    c.drawString(MARGIN_X, HEAD_Y, text)
    c.setFont(SERIF, 9)
    c.drawRightString(PAGE_W - MARGIN_X, HEAD_Y, str(page_no))


def _draw_foot(c, text: str, page_no: int | None = None) -> None:
    c.setFillColor(MUTED)
    c.setFont(ITALIC, 7.6)
    room = PAGE_W - 2 * MARGIN_X - 40
    while stringWidth(text, ITALIC, 7.6) > room and len(text) > 20:
        text = text[:-2].rstrip() + "…"
    c.drawCentredString(PAGE_W / 2, FOOT_Y, text)
    if page_no:
        c.setFont(SERIF, 9)
        c.drawRightString(PAGE_W - MARGIN_X, FOOT_Y, str(page_no))


def _credit_line(credit: str) -> str:
    credit = credit.strip()
    return (credit[:1].upper() + credit[1:] + "  ·  tablature engraved with sheet2tab") if credit \
        else "Tablature engraved with sheet2tab"


# ---------------------------------------------------------------- the preface page


class _Flow:
    """Blocks of text poured into columns, then onto further pages if they run over.
    k scales the type and spacing, so a long preface can be set a little smaller to fit."""

    def __init__(self, c, top: float, bottom: float, xs: list[float], width: float,
                 new_page, k: float = 1.0) -> None:
        self.c, self.top, self.bottom, self.xs, self.width = c, top, bottom, xs, width
        self.new_page, self.k = new_page, k
        self.col, self.y = 0, top

    @property
    def x(self) -> float:
        return self.xs[self.col]

    def need(self, h: float) -> None:
        if self.y - h >= self.bottom:
            return
        if self.col + 1 < len(self.xs):
            self.col += 1
        else:
            self.new_page()
            self.col = 0
            self.top = MUSIC_TOP - 10
        self.y = self.top

    def next_column(self) -> None:
        if self.col == 0 and self.y < self.top:
            self.col, self.y = 1, self.top

    def heading(self, text: str) -> None:
        k = self.k
        if self.y < self.top:
            self.y -= 7 * k
        self.need((16 + 3 * 11.6) * k)
        self.c.setFillColor(ACCENT)
        _spaced(self.c, self.x, self.y - 8 * k, text.upper(), BOLD, 7.8 * min(1, k + 0.05), 1.1)
        self.c.setStrokeColor(RULE)
        self.c.setLineWidth(0.4)
        self.c.line(self.x, self.y - 12 * k, self.x + self.width, self.y - 12 * k)
        self.y -= 20 * k

    def paragraph(self, text: str, size: float = 8.9, leading: float = 11.7) -> None:
        """Justified text (last line ragged); it may continue in the next column."""
        size, leading = size * self.k, leading * self.k
        lines = simpleSplit(text, SERIF, size, self.width)
        self.c.setFillColor(INK)
        self.c.setFont(SERIF, size)
        for n, line in enumerate(lines):
            self.need(leading)
            words = line.split()
            y = self.y - size
            if n < len(lines) - 1 and len(words) > 1:
                gap = (self.width - sum(stringWidth(w, SERIF, size) for w in words)) / (len(words) - 1)
                x = self.x
                for w in words:
                    self.c.drawString(x, y, w)
                    x += stringWidth(w, SERIF, size) + gap
            else:
                self.c.drawString(self.x, y, line)
            self.y -= leading
        self.y -= 3.5 * self.k

    def instrument(self, part: GuitarPart) -> None:
        k, tab = self.k, 62
        plays = "; ".join(part.sources) if part.sources else ", ".join(part.line_ids)
        lines = simpleSplit(plays, ITALIC, 8.4 * k, self.width - tab)
        self.need((12 + 10.4 * len(lines) + 4) * k)
        c = self.c
        c.setFillColor(INK)
        c.setFont(BOLD, 9 * k)
        c.drawString(self.x, self.y - 9 * k, part.name)
        c.setFont(SERIF, 9 * k)
        c.drawString(self.x + tab, self.y - 9 * k,
                     f"{tuning_title(part.tuning_name)}  ({tuning_label(part.tuning)})")
        c.setFillColor(MUTED)
        c.setFont(ITALIC, 8.4 * k)
        y = self.y - 9 * k
        for line in lines:
            y -= 10.2 * k
            c.drawString(self.x + tab, y, line)
        self.y = y - 5 * k

    def table(self, header: list[str], rows: list[list[str]], stops: list[float]) -> None:
        k = self.k
        row_h = 9.9 * k
        self.need(row_h * 3)
        c = self.c

        def draw_row(cells, font, color):
            c.setFillColor(color)
            c.setFont(font, 8.2 * k)
            for cell, stop in zip(cells, stops):
                c.drawString(self.x + stop, self.y - 8.2 * k, cell)
            self.y -= row_h

        draw_row(header, ITALIC, MUTED)
        c.setStrokeColor(RULE)
        c.setLineWidth(0.4)
        c.line(self.x, self.y - 0.8, self.x + self.width, self.y - 0.8)
        self.y -= 3.5 * k
        for row in rows:
            if self.y - row_h < self.bottom:
                self.need(row_h * 2)
                draw_row(header, ITALIC, MUTED)
            draw_row(row, SERIF, INK)
        self.y -= 6 * k


def _draw_preface(c, score: Score, parts: list[GuitarPart], edition: dict,
                  entries: list[dict], credit: str) -> int:
    """The score's first page: title, notes on the piece and the arrangement, the instruments,
    the subject entries and how to read the tab. The text is set a little smaller (down to 82%)
    if that keeps it on one page. Returns how many pages it took."""
    import io
    for k in (1.0, 0.96, 0.92, 0.88, 0.85, 0.82):
        trial = canvas.Canvas(io.BytesIO(), pagesize=letter)
        if _pour_preface(trial, score, parts, edition, entries, credit, k) == 1:
            break
    return _pour_preface(c, score, parts, edition, entries, credit, k)


def _pour_preface(c, score: Score, parts: list[GuitarPart], edition: dict,
                  entries: list[dict], credit: str, k: float) -> int:
    pages = [1]
    y = PAGE_H - 74
    c.setFillColor(INK)
    if edition.get("composer"):
        _spaced(c, PAGE_W / 2, y, edition["composer"].upper(), SERIF, 10.5, 2.4, centred=True)
        if edition.get("dates"):
            c.setFont(ITALIC, 9.5)
            c.setFillColor(MUTED)
            c.drawCentredString(PAGE_W / 2, y - 13, edition["dates"])
        y -= 44
    c.setFillColor(INK)
    c.setFont(SERIF, 30)
    c.drawCentredString(PAGE_W / 2, y, edition.get("title") or score.title)
    if edition.get("subtitle"):
        y -= 22
        c.setFont(ITALIC, 13.5)
        c.drawCentredString(PAGE_W / 2, y, edition["subtitle"])
    if edition.get("arranged"):
        y -= 19
        c.setFont(ITALIC, 10.5)
        c.setFillColor(MUTED)
        c.drawCentredString(PAGE_W / 2, y, edition["arranged"])
    y -= 18  # an ornamental rule: two hairlines and a small diamond
    c.setStrokeColor(RULE)
    c.setLineWidth(0.5)
    c.line(PAGE_W / 2 - 110, y, PAGE_W / 2 - 8, y)
    c.line(PAGE_W / 2 + 8, y, PAGE_W / 2 + 110, y)
    c.setFillColor(ACCENT)
    p = c.beginPath()
    p.moveTo(PAGE_W / 2, y + 3)
    p.lineTo(PAGE_W / 2 + 3, y)
    p.lineTo(PAGE_W / 2, y - 3)
    p.lineTo(PAGE_W / 2 - 3, y)
    p.close()
    c.drawPath(p, stroke=0, fill=1)

    margin, gutter = 62, 26
    width = (PAGE_W - 2 * margin - gutter) / 2
    short = edition.get("short_title") or edition.get("title") or score.title

    def new_page():
        _draw_foot(c, _credit_line(edition.get("source") or credit))
        c.showPage()
        pages.append(pages[-1] + 1)
        _draw_running_head(c, short, pages[-1])

    def texts(value):
        return [value] if isinstance(value, str) else list(value)

    # left column: the edition's own text; right column: what's generated from the music
    flow = _Flow(c, y - 22, 50, [margin, margin + width + gutter], width, new_page, k)
    for section in edition.get("preface", []):
        flow.heading(section["heading"])
        for text in texts(section["text"]):
            flow.paragraph(text)
    if edition.get("performance"):
        flow.heading("Playing it")
        for text in texts(edition["performance"]):
            flow.paragraph(text)

    flow.next_column()
    flow.heading("Instruments")
    for part in parts:
        flow.instrument(part)
    tables: dict[str, list[dict]] = {}  # one table per theme, in the plan's order
    for e in entries:
        tables.setdefault(e.get("table", "Subject entries"), []).append(e)
    for heading, rows in tables.items():
        flow.heading(heading)
        def voices(e):  # an entry one voice begins and another finishes: "Tenor, then soprano"
            first = score.lines[e["line"]].label
            return f"{first}, then {score.lines[e['then']].label.lower()}" if e.get("then") else first

        def players(e):  # "Guitar 3, then 1" / "Guitar 2, then bass guitar"
            first, then = e.get("part", ""), e.get("then_part")
            if not then:
                return first
            if first.split()[:-1] == then.split()[:-1]:
                then = then.split()[-1]
            return f"{first}, then {then[0].lower() + then[1:]}"
        wide = any(e.get("then") for e in rows)
        flow.table(["Bar", "Voice", "Key", "Played by"],
                   [[str(e["bar"]), voices(e), e["key"], players(e)] for e in rows],
                   [0, 24, 104, 164] if wide else [0, 30, 84, 168])
    flow.heading("Reading the tab")
    flow.paragraph("Each line of a staff is a string, the highest at the top (the bass staff has "
                   "four lines). Numbers are frets; 0 is an open string. Rhythm is written under "
                   "each staff, rests included. A number in brackets is a tied note: hold it, "
                   "don't play it again."
                   + (" In the score a staff is left out of a system while its instrument rests; "
                      "each player's part shows every bar." if len(parts) > 1 else ""),
                   size=8.6, leading=11.3)
    _draw_foot(c, _credit_line(edition.get("source") or credit))
    c.showPage()
    return len(pages)


# ---------------------------------------------------------------- putting it together


def _bar_at(score: Score, t: float) -> int:
    return max((m for m in score.measures if m.offset <= t + 1e-6), key=lambda m: m.offset).number


def _labels(score: Score, parts: list[GuitarPart], entries: list[dict]) -> dict[str, list[Label]]:
    """Cues where an instrument takes over another voice, and subject entries, per instrument.
    Also fills in who plays each entry (entry["part"])."""
    out: dict[str, dict[float, Label]] = {p.name: {} for p in parts}
    for p in parts:
        for offset, bar, text in p.cues:
            out[p.name][round(offset, 6)] = Label(bar, offset, cue=text)
    for e in entries:
        for p in parts:
            if e["line"] in p.origins.get(e["offset"], ()):
                lab = out[p.name].setdefault(round(e["offset"], 6), Label(e["bar"], e["offset"]))
                name = e.get("name", "subject")
                lab.subject = f"{name} · {e['key']}" if e["key"] else name
                e["part"] = p.name
            if e.get("then") and e["then"] in p.origins.get(e["then_offset"], ()):
                t = e["then_offset"]  # an entry another voice carries on
                lab = out[p.name].setdefault(round(t, 6), Label(_bar_at(score, t), t))
                lab.subject = f"{e.get('name', 'subject')} continues"
                e["then_part"] = p.name
    return {name: sorted(v.values(), key=lambda l: l.offset) for name, v in out.items()}


def render_pdf(path: Path, score: Score, parts: list[GuitarPart], subtitle: str,
               credit: str = "read by homr", edition: dict | None = None) -> int:
    """Draw the parts as a tab PDF. Returns the number of pages.

    edition (optional, from an arrangement plan): {"title", "subtitle", "composer", "dates",
    "arranged", "short_title", "source", "subject": {"line", "at", "notes"},
    "preface": [{"heading", "text"}], "performance"}. A score with several parts and a
    preface gets a preface page. "subject" may also be a list, for a piece with more than one
    theme to mark (BWV 582: the passacaglia's ground and the fugue's subject); each may have a
    "name" for its labels ("theme") and a "heading" for its table in the preface.
    """
    edition = edition or {}
    single = len(parts) == 1
    entries = []
    specs = edition.get("subject") or []
    for spec in [specs] if isinstance(specs, dict) else specs:
        import analysis
        try:
            found = analysis.subject_entries(score, spec)
        except (ValueError, StopIteration) as exc:
            score.log.append(f"{spec.get('name', 'subject')} entries not marked: {exc}")
            continue
        for e in found:
            e["name"] = spec.get("name", "subject")
            e["table"] = spec.get("heading", "Subject entries")
        entries += found
    labels = _labels(score, parts, entries)

    measures = _build_measures(score, parts, gather_rests=single)
    if single:
        indent_first, indent_next = 14.0, 0.0
    else:
        indent_first = max(stringWidth(p.name, SERIF, 8.6) for p in parts) + NAME_GAP + 6
        indent_next = max(stringWidth(_short_name(p.name), SERIF, 7.8) for p in parts) + NAME_GAP + 6
    systems = _break_into_systems(measures, indent_first, indent_next)
    marks = score.markings
    for s in systems:
        s.parts = _shown_parts(s, parts, hide_empty=not single)
        has_marks = bool(_system_marks(s, marks))
        has_tempo = _starts_piece(s, score) and bool(score.tempo_bpm or score.tempo_text)
        s.extra = (4.0 if has_marks else 0.0) + (MARK_H + (1 if has_marks else -3) if has_tempo else 0.0)

    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setTitle(f"{edition.get('title') or score.title} - "
               + (f"{parts[0].name} part" if single else "guitar tab"))
    c.setAuthor(edition.get("composer") or "sheet2tab")
    c.setCreator("sheet2tab")

    page_no = 0
    if edition.get("preface") and not single:
        page_no = _draw_preface(c, score, parts, edition, entries, credit)

    first_top = _draw_title_block(c, score, parts, subtitle, edition)
    pages = _paginate(systems, first_top)
    short = edition.get("short_title") or edition.get("title") or score.title
    if single:
        short = f"{short}  ·  {parts[0].name}"
    last_system = systems[-1]
    for k, page in enumerate(pages):
        page_no += 1
        if k:
            _draw_running_head(c, short, page_no)
        for s in page.systems:
            _draw_system(c, s, s is last_system, score, marks, labels, show_names=not single)
        if k == 0:
            _draw_foot(c, _credit_line(edition.get("source") or credit), page_no if page_no > 1 else None)
        c.showPage()
    c.save()
    return page_no


# ---------------------------------------------------------------- plain text


def render_text(score: Score, parts: list[GuitarPart], width: int = 100) -> str:
    """Time-aligned ASCII tab, every guitar stacked per system."""
    cells: dict[float, dict[str, list[tuple[int, str]]]] = {}
    for part in parts:
        n = len(part.tuning)
        for ev, voicing in zip(part.events, part.voicings):
            tied = bool(ev.tied) and all(ev.tied)
            cells.setdefault(ev.offset, {})[part.name] = [(n - 1 - p.string, _label(p.fret, tied))
                                                         for p in voicing]

    blocks = []  # one per measure: {part name: [rows]}
    for m in score.measures:
        onsets = sorted(t for t in cells if m.offset - 1e-6 <= t < m.offset + m.length - 1e-6)
        block = {}
        for part in parts:
            n = len(part.tuning)
            rows = ["-"] * n
            for t in onsets:
                w = max(len(lbl) for p in cells[t].values() for _, lbl in p) + 2
                here = dict(cells[t].get(part.name, []))
                for r in range(n):
                    rows[r] += here.get(r, "").ljust(w, "-") if r in here else "-" * w
            block[part.name] = [r + "|" for r in rows]
        blocks.append((m.number, block))

    names = {p.name: list(reversed(string_names(p.tuning))) for p in parts}
    label_w = max(len(p.name) for p in parts) + 2
    out = [score.title, "=" * len(score.title), describe_tempo_and_meter(score)]
    shown = [m for m in score.markings if m.kind not in ORNAMENT_KINDS]
    if shown:
        out.append("Markings: " + ", ".join(f"m.{m.measure} {m.text or m.kind}" for m in shown))
    out.append("")
    for p in parts:
        out.append(f"{p.name}: {', '.join(p.line_ids)}, {tuning_label(p.tuning)} tuning")
    out.append("")
    line: list = []
    used = 0
    for number, block in blocks + [(None, None)]:
        w = len(next(iter(block.values()))[0]) if block else 0
        if block is None or (line and used + w > width):
            out.append(" " * (label_w + 2) + f"m.{line[0][0]}")
            for p in parts:
                for r, sname in enumerate(names[p.name]):
                    prefix = (p.name if r == 0 else "").ljust(label_w)
                    out.append(f"{prefix}{sname:>1}|" + "".join(b[p.name][r] for _, b in line))
                out.append("")
            line, used = [], 0
            if block is None:
                break
        line.append((number, block))
        used += w
    return "\n".join(out)
