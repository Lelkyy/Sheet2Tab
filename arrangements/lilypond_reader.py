"""Read the voices of a LilyPond file (the subset Mutopia's Bach organ editions use) into note lists.

Each voice variable -> list of notes: (onset_q, dur_q, midi or None for rest, tie_to_next, marks, sub)
`sub` numbers the extra voices inside << \new Voice ... >> (0 = the main line).
Relative mode walks the notes in the order they're written, like LilyPond 2.10.
"""
from __future__ import annotations

import re
from fractions import Fraction as F

PITCHED_REST_RELATIVE = True
STEPS = {"c": 0, "d": 1, "e": 2, "f": 3, "g": 4, "a": 5, "h": 6}
SEMI = [0, 2, 4, 5, 7, 9, 11]
# German note names (deutsch.ly)
NAMES = {}
for letter, step in STEPS.items():
    NAMES[letter] = (step, 0)
    NAMES[letter + "is"] = (step, 1)
    NAMES[letter + "isis"] = (step, 2)
    NAMES[letter + "es"] = (step, -1)
    NAMES[letter + "eses"] = (step, -2)
NAMES.update({"b": (6, -1), "heses": (6, -2), "es": (2, -1), "eses": (2, -2),
              "as": (5, -1), "asas": (5, -2), "ases": (5, -2)})
NAMES.pop("hes", None)

TOKEN = re.compile(r"""
    (?P<ws>\s+) |
    (?P<comment>%\{.*?%\}|%[^\n]*) |
    (?P<string>"(?:[^"\\]|\\.)*") |
    (?P<scheme>\#\#?[tf]\b|\#'?\(|\#'?[^\s(){}]+) |
    (?P<sim><<|>>) |
    (?P<punct>[{}~\[\]()|<>]) |
    (?P<esc>\\[()]) |
    (?P<cmd>\\[A-Za-z]+) |
    (?P<artic>[\^_-](?=[\\.\-^+_>|!"]|\#)) |
    (?P<word>[A-Z][A-Za-z.]+) |
    (?P<note>[a-zR][a-z]*[',]*[!?]?(?:\s*\d+(?![\d/]))?\.*(?:\s*\*\s*\d+(?:/\d+)?)?) |
    (?P<num>\d+/\d+|\d+) |
    (?P<eq>=) |
    (?P<other>.)
""", re.X | re.S)

NOTE = re.compile(r"^([a-zR][a-z]*?)((?:is|es|s)*)?([',]*)([!?]?)(\d+)?(\.*)(\*\d+(?:/\d+)?)?$")


def tokenize(text: str) -> list[tuple[str, str]]:
    out = []
    for m in TOKEN.finditer(text):
        kind = m.lastgroup
        if kind in ("ws", "comment"):
            continue
        if kind == "scheme" and m.group().endswith("("):
            # skip a balanced scheme s-expression
            depth, i = 1, m.end()
            while depth and i < len(text):
                depth += {"(": 1, ")": -1}.get(text[i], 0)
                i += 1
            out.append(("scheme", text[m.start():i]))
            # restart tokenizing after it
            return out + tokenize(text[i:])
        out.append((kind, m.group()))
    return out


def split_note(tok: str):
    """'fis'4.' -> (name, octave marks, duration digits, dots, multiplier)."""
    tok = re.sub(r"\s+", "", tok)
    m = re.match(r"^([a-zR]+)([',]*)([!?]?)(\d+)?(\.*)(\*\d+(?:/\d+)?)?$", tok)
    if not m:
        return None
    return m.groups()


IGNORE_ARG = {"clef": 1, "bar": 1, "key": 2, "time": 1, "musicglyph": 1, "hspace": 1,
              "partial": 1}  # \partial: the upbeat simply starts at time 0 (see build_part's pickup)
IGNORE = {"halsup", "halsdown", "halsneutral", "stemUp", "stemDown", "stemNeutral", "shiftOn",
          "shiftOnn", "shiftOff", "forceshift", "diffdot", "break", "staffup", "staffdown",
          "tieUp", "tieDown", "tieNeutral", "slurUp", "slurDown", "slurNeutral", "dotsUp",
          "dotsDown", "dotsNeutral", "oben", "unten", "noBeam", "minor", "major",
          "shifttiedown", "shifttieup", "shifttieupp", "shifttieuppp", "shifttieupppp", "pageBreak",
          "globalFuga", "global", "up", "down",  # \up / \down: the voice changes staff
          # BWV 582 (Mutopia 741): staff changes, beaming, tuplet and script placement
          "stu", "std", "adjustSlash", "triolen", "duolen", "teeny", "tupletUp", "tupletDown",
          "showTripletNumber", "hideTripletNumber", "noflag", "scriptup", "scriptdown",
          "scriptdownn", "scriptdownnn", "restdownnn", "restright", "stopTrillSpan"}
ARTICS = {"mordent", "prall", "prallprall", "trill", "fermata", "turn", "upprall", "downprall",
          "prallmordent", "staccato", "accent", "tenuto", "arpeggio"}


class Reader:
    def __init__(self, tokens):
        self.t = tokens
        self.i = 0
        self.ref = None          # (step_abs, midi) of the last pitch for \relative
        self.relative = False
        self.dur = F(1, 4)
        self.notes = []          # [onset, dur, midi|None, tie, marks, sub]
        self.sub = 0
        self.next_sub = 1
        self.pitched_rest_is_relative = PITCHED_REST_RELATIVE
        self.prev_ref = None
        self.last_start = F(0)     # where the last note, rest or spacer began
        self.chord_from = None     # index of the first note of the last chord read

    def peek(self, k=0):
        return self.t[self.i + k] if self.i + k < len(self.t) else (None, None)

    def take(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def skip_value(self):
        """Skip a property value: scheme, string, number, or a { } block."""
        kind, val = self.peek()
        if kind in ("scheme", "string", "num", "note"):
            self.take()
        elif val == "{":
            self.skip_block()

    def skip_block(self):
        depth = 0
        while True:
            kind, val = self.take()
            if val == "{":
                depth += 1
            elif val == "}":
                depth -= 1
                if depth == 0:
                    return

    # ---- pitch
    def pitch(self, name: str, marks: str):
        step, alter = NAMES[name]
        octs = marks.count("'") - marks.count(",")
        if self.relative and self.ref is not None:
            ref_step = self.ref
            # choose the octave whose absolute step is within a fourth of ref
            base = ref_step - (ref_step % 7) + step
            cands = [base - 7, base, base + 7]
            absolute = min(cands, key=lambda s: abs(s - ref_step))
            absolute += 7 * octs
        else:
            absolute = step + 7 * (octs + 3)  # c = C3 (LilyPond's c is the C below middle C)
        self.ref = absolute
        octave = absolute // 7
        midi = 12 * (octave + 1) + SEMI[absolute % 7] + alter
        return midi

    def set_ref(self, name: str, marks: str):
        """\relative's starting pitch is absolute."""
        step, _ = NAMES[name]
        octs = marks.count("'") - marks.count(",")
        self.ref = step + 7 * (octs + 3)

    # ---- music
    def music(self, onset: F, scale: F = F(1)) -> F:
        """Read one music expression starting at onset; return its end time."""
        kind, val = self.peek()
        if val is None:
            return onset
        if val == "{":
            self.take()
            t = onset
            while self.peek()[1] != "}":
                t = self.music(t, scale)
            self.take()
            return t
        if val == "<<":
            self.take()
            ends = []
            first = True
            parent = self.sub
            while self.peek()[1] != ">>":
                kind2, val2 = self.peek()
                if kind2 == "cmd" and val2 == "\\\\":
                    self.take()
                    continue
                if not first:
                    self.sub = self.next_sub
                    self.next_sub += 1
                ends.append(self.music(onset, scale))
                first = False
            self.take()
            self.sub = parent
            return max(ends) if ends else onset
        if kind == "cmd":
            name = val[1:]
            self.take()
            if name == "relative":
                k, v = self.take()
                n = split_note(v)
                self.set_ref(n[0], n[1])
                was = self.relative
                self.relative = True
                end = self.music(onset, scale)
                self.relative = was
                return end
            if name in ("new", "context"):
                self.take()  # Voice / Staff
                if self.peek()[1] == "=":
                    self.take(); self.take()
                if self.peek()[1] == "\\with":
                    self.take(); self.skip_block()
                return self.music(onset, scale)
            if name == "times":
                k, frac = self.take()
                a, b = frac.split("/")
                return self.music(onset, scale * F(int(a), int(b)))
            if name in ("override", "set", "revert"):
                # \override Grob #'prop #'sub = value   /  \set ctx.prop = value
                while self.peek()[1] != "=" and name != "revert":
                    self.take()
                if name == "revert":
                    self.take()
                    while self.peek()[0] == "scheme":
                        self.take()
                    return onset
                self.take()  # =
                self.skip_value()
                return onset
            if name == "once":
                return onset
            if name == "markup":
                self.skip_markup()
                return onset
            if name in IGNORE_ARG:
                for _ in range(IGNORE_ARG[name]):
                    self.take()
                return onset
            if name == "startTrillSpan":
                # a trill line drawn over a spacer in a parallel voice: the trill belongs to
                # the note(s) that start with the spacer (BWV 582, bars 269-270)
                for n in self.notes:
                    if n[0] == self.last_start and n[2] is not None:
                        n[4].append("trill")
                return onset
            if name in ("appoggiatura", "acciaccatura", "grace"):
                # a grace note takes no time: read it (it moves \relative's reference) and drop it
                keep = len(self.notes)
                self.music(onset, scale)
                del self.notes[keep:]
                return onset
            if name == "rest":
                # pitched rest: turn the previous note into a rest
                self.notes[-1][2] = None
                if not self.pitched_rest_is_relative:
                    self.ref = self.prev_ref
                return onset
            if name in ARTICS:
                if self.notes:
                    self.notes[-1][4].append(name)
                return onset
            if name in IGNORE or name.startswith("mmrest"):
                return onset
            raise ValueError(f"unknown command {val} at token {self.i}")
        if kind == "artic":
            self.take()
            k, v = self.peek()
            if v == "\\markup":
                self.take()
                text = self.skip_markup()
                if self.notes and "trill" in text:
                    self.notes[-1][4].append("trill?")
                elif self.notes and "prall" in text:
                    self.notes[-1][4].append("prall?")
                return onset
            self.take()
            if k == "cmd" and v[1:] in ARTICS and self.notes:
                self.notes[-1][4].append(v[1:])
            return onset
        if val == "~":
            self.take()
            for n in self.notes[self.chord_from if self.chord_from is not None else -1:]:
                n[3] = True  # a tie after a chord ties every note of it
            return onset
        if val == "<":
            return self.chord(onset, scale)
        if val in ("[", "]", "(", ")", "|", "\\(", "\\)") or kind == "esc":
            self.take()
            return onset
        if kind == "note":
            self.take()
            self.last_start = onset
            self.chord_from = None
            name, marks, cautionary, digits, dots, mult = split_note(val)
            if digits:
                base = F(4, int(digits))  # in quarter notes
                d = base
                add = base
                for _ in dots:
                    add /= 2
                    d += add
                self.dur = d
            dur = self.dur * scale
            if mult:
                a, _, b = mult[1:].partition("/")
                dur = dur * F(int(a), int(b or 1))
            if name in ("r", "s", "R"):
                if name == "r" or name == "R":
                    self.notes.append([onset, dur, None, False, [], self.sub])
                return onset + dur
            self.prev_ref = self.ref
            midi = self.pitch(name, marks)
            self.notes.append([onset, dur, midi, False, [], self.sub])
            return onset + dur
        raise ValueError(f"unexpected token {kind} {val!r} at {self.i}: {self.t[self.i-5:self.i+5]}")

    def chord(self, onset: F, scale: F) -> F:
        """<c g>8: notes sounding together. In \\relative mode each note is relative to the one
        before it, and the next note after the chord is relative to the chord's first note."""
        self.take()  # <
        pitches, first_ref = [], None
        while self.peek()[1] != ">":
            kind, val = self.take()
            if kind == "note":
                name, marks, _cautionary, _digits, _dots, _mult = split_note(val)
                pitches.append(self.pitch(name, marks))
                if first_ref is None:
                    first_ref = self.ref
            elif kind == "cmd" and val[1:] in ARTICS:
                pass
            elif kind not in ("cmd", "artic") and val not in ("~",):
                raise ValueError(f"unexpected {val!r} in a chord at token {self.i}")
        self.take()  # >
        if self.peek()[0] == "num":
            base = F(4, int(self.take()[1]))
            d, add = base, base
            while self.peek()[1] == ".":
                self.take()
                add /= 2
                d += add
            self.dur = d
        dur = self.dur * scale
        self.last_start = onset
        self.chord_from = len(self.notes)
        for midi in pitches:
            self.notes.append([onset, dur, midi, False, [], self.sub])
        if first_ref is not None:
            self.ref = first_ref
        return onset + dur

    def skip_markup(self) -> str:
        """Skip a markup argument; return its text."""
        kind, val = self.peek()
        start = self.i
        if val == "{":
            self.skip_block()
        else:
            while self.peek()[0] == "cmd":
                self.take()
                if self.peek()[0] in ("scheme", "string", "num"):
                    self.take()
                if self.peek()[1] == "{":
                    self.skip_block()
                    break
        return " ".join(v for _, v in self.t[start:self.i])


def read_variable(text: str, name: str):
    m = re.search(rf"^{name}\s*=\s*\{{", text, re.M)
    if not m:
        raise KeyError(name)
    # find the matching closing brace at depth 0
    i = m.end() - 1
    depth = 0
    j = i
    while True:
        c = text[j]
        if c == "%":
            j = text.index("\n", j)
            continue
        if c == "\"":
            j = text.index("\"", j + 1)
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                break
        j += 1
    body = text[i:j + 1]
    r = Reader(tokenize(body))
    end = r.music(F(0))
    return r.notes, end


if __name__ == "__main__":
    import sys
    text = open(sys.argv[1], encoding="utf-8").read()
    for var in sys.argv[2:]:
        notes, end = read_variable(text, var)
        pitched = [n for n in notes if n[2] is not None]
        print(var, "ends at", end, "q =", end / 4, "measures;", len(pitched), "notes",
              "range", min(n[2] for n in pitched), max(n[2] for n in pitched),
              "subs", sorted({n[5] for n in notes}))
