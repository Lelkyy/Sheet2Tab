# Passacaglia and Fugue in C minor, BWV 582: 3 guitars and bass guitar

J. S. Bach's organ passacaglia and the fugue that follows it, arranged for four players.

| Player | Plays | Tuning | Frets used |
|---|---|---|---|
| Guitar 1 | Soprano | standard (E A D G B E) | 0–9 |
| Guitar 2 | Alto, and the second alto voice of variation 16 | drop D (D A D G B E) | 0–8 |
| Guitar 3 | Tenor and the lower manual voice, except where the bass guitar takes them | drop D (D A D G B E) | 0–8 |
| Bass guitar | Pedal; the lowest manual line where the pedal rests | 5-string (B E A D G) | 0–17 |

Quarter note = 66 (Mutopia's MIDI plays it at 72). Everything sounds an octave below the organ
score's written pitch, as guitars normally do. The whole piece lasts about thirteen minutes:
the passacaglia is bars 1–168 (with a one-beat upbeat, bar 0), the fugue bars 169–292.

## Why it's arranged this way

- **One line per player where the organ has four**: soprano, alto, a third manual voice and
  the pedal. In this source the third voice is called "tenor" in some variations and "bass"
  (here *Manual bass*) in others; guitar 3 plays both, and plays them together where they
  overlap (variations 16 and 20, and the last bars).
- **A five-string bass.** The ground ends on a low C in every one of its 21 statements. On a
  4-string bass that C would move up an octave every time and change the theme, so the bass
  guitar is a five-string (low B); the C is the B string's first fret.
- **The bass guitar plays the lowest manual line where the pedal rests** and that line goes
  below the guitars:
  - variation 11 (bars 88:3–96): the tenor's running sixteenths under the theme in the
    soprano. They climb to the 17th fret;
  - variations 13 and 14 (bars 104:3–119): the tenor, the bass of the texture; in variation
    14 its lowest notes carry the theme;
  - variation 15 (bars 120–128:3): the lower manual voice, with the theme note by note on
    the downbeats;
  - bar 64: the lower manual voice's scale down to low C, between two notes of the pedal;
  - bar 168 from beat 2¼: the lower manual voice's last four notes, which run in thirds with
    the tenor at the very bottom of guitar 3's range (both notes of each third would need
    its lowest string);
  - the fugue, bars 203:2½–212: the tenor's sixteenth-note figuration, after its E-flat major
    entry (the pedal rests in bars 198–219).
  Each hand-over is cued in the score (`(tenor)`, `(manual bass)`, `(pedal)`).
- **Variation 17**: the tenor's triplet run plunges from G4 to C2 in bars 142–144 while the
  pedal has the theme. Guitar 3 plays it an octave higher from bar 142 beat 3½, where the run
  repeats a note (`"Tenor 142:3.5-144:2.8 8va"` in `plan.json`), and the bass guitar plays its
  last two notes, the low C, together with the pedal's C.
- **Octave moves**: eleven single notes or beats of guitar 3 go below the drop-D guitar and are
  played an octave higher (bars 32, 71, 72, 97, 102, 103, 174, 233, 268 and 292); they are
  listed in `report.md`. None is part of a statement of the theme or a subject entry.
- **Left out**: the two appoggiaturas (bar 146, alto; bar 148, lower manual voice), and the
  tenor's low E-flat in the passacaglia's last chord (bar 168, beat 3): with the G above it,
  it would need the same string. The soprano has the E-flat too, so the chord is still
  C minor.

## The theme and the subject

Every statement of the theme and every entry of the fugue subject is played whole by one
instrument, at one octave (checked note by note). The theme (15 notes, from the upbeat):

| Bars | Where | Played by |
|---|---|---|
| 0, 8, 16, 24, 32, 40, 48, 56, 64, 72, 80 | Pedal | Bass guitar |
| 88, 96 (variations 11–12) | Soprano | Guitar 1 |
| 104 (variation 13) | Alto | Guitar 2 |
| 112 (variation 14) | Tenor, lowest notes of the arpeggios | Bass guitar |
| 121 (variation 15) | Lower manual voice, on the downbeats | Bass guitar |
| 128, 136, 144, 152, 160 | Pedal | Bass guitar |

Thirteen are found from the music; eight that vary the rhythm (bars 40, 64, 72, 80 and 144 in
the pedal) or break the theme up (variations 13–15) are given in `plan.json` under `"also"`.

The fugue's subject is the theme's first half (from its second note). Its twelve entries,
all found from the music:

| Bar | Voice | Key | Played by |
|---|---|---|---|
| 169 | Alto | C minor | Guitar 2 |
| 174 | Soprano | G minor | Guitar 1 |
| 181 | Pedal | C minor | Bass guitar |
| 186 | Tenor | G minor | Guitar 3 |
| 192 | Alto | C minor | Guitar 2 |
| 198 | Tenor | E-flat major | Guitar 3 |
| 209 | Alto | B-flat major | Guitar 2 |
| 221 | Pedal | G minor | Bass guitar |
| 234 | Tenor | C minor | Guitar 3 |
| 246 | Soprano | G minor | Guitar 1 |
| 256 | Pedal | F minor | Bass guitar |
| 272 | Soprano | C minor | Guitar 1 |

The fugue subject's search is limited to bars 169–292 (`"within"`), because the same notes
open every statement of the theme in the passacaglia.

## Files

| File | What it is |
|---|---|
| `bwv582-passacaglia.musicxml` | The notes: six parts (Soprano, Alto, Second alto, Tenor, Manual bass, Pedal), an upbeat bar 0 and bars 1–292 |
| `bwv582-passacaglia.pdf` | The organ score (Mutopia's letter-size PDF, 20 pages) |
| `plan.json` | Who plays what, the tunings, and the edition's texts |
| `make_source.py` | How the MusicXML and PDF were made from Mutopia's files |

The tab (score, four parts, text tab, report) is in `output/bwv582-passacaglia/`: 23 pages,
with a one-page preface that has both entry tables.

## Source and licence

Mutopia Project piece 741, "Passacaglia", BWV 582, typeset in LilyPond by Urs Metzger from the
C. F. Peters edition (plate 8656). Public domain.
https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=741

(Mutopia's other BWV 582, piece 1775, is Carl Bolstad's arrangement for string quartet.)

Every note was checked against Mutopia's own MIDI file. The pedal matches exactly (856 notes).
All 4,654 notes struck in the manuals are in the MIDI; the MIDI's only extra notes are the two
appoggiaturas, played just before the beat. (Mutopia's MIDI doubles every staff an octave up,
and the octave copies of a few notes are swallowed where they meet another voice, so the
manuals were compared note by note across all four manual tracks.)

To rebuild from the downloads:

```bash
cd arrangements/bwv582-passacaglia
python make_source.py path/to/bwv582.ly path/to/bwv582-let.pdf
cd ../..
python sheet2tab.py arrangements/bwv582-passacaglia/bwv582-passacaglia.musicxml --plan arrangements/bwv582-passacaglia/plan.json --no-ui
```

## What the program needed for this piece

- `lilypond_reader.py` reads chords (`<c g>8`), `\partial`, grace notes (read for their
  pitch, then dropped), trills drawn over a spacer (`\startTrillSpan`) and text under a note.
- `organ_source.write_parts(..., pickup=...)` writes the upbeat as a short bar 0, and the
  reader keeps that bar's number and real length, so the bar numbers match the organ score.
- A plan's edition can mark more than one theme (`"subject": [...]`), each with its own name
  in the score (`theme · C minor`, `subject · G minor`), its own table and an optional bar
  range.
- A line name may not end in a number: `"Alto 2"` would be read as the alto's bar 2, so the
  second alto voice is called `Second alto`.
