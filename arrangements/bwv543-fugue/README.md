# Fugue in A minor, BWV 543: 3 guitars and bass guitar

J. S. Bach's organ fugue, arranged so each of the four voices has its own player.

| Player | Plays | Tuning | Frets used |
|---|---|---|---|
| Guitar 1 | Soprano | standard (E A D G B E) | 0–8 |
| Guitar 2 | Alto, plus the inner notes of the last chord | standard (E A D G B E) | 0–5 |
| Guitar 3 | Tenor, except bars 51–78, 115–118 and 127–128 | drop D (D A D G B E) | 0–6 (the last chord reaches 10) |
| Bass guitar | Pedal; the tenor in bars 51–78, 115–118 and 127–128 | 4-string drop D (D A D G) | 0–10 (above 8 only in bars 67–68) |

6/8, dotted quarter = 56 (quarter = 84). Everything sounds an octave below the organ score's
written pitch, as guitars normally do, and the bass sounds like an organ's 16-foot pedal stop.

## Why it's arranged this way

- **One voice per player.** Every labelled entry of the subject is played whole by one
  instrument at one octave.
- **Standard tuning for guitars 1 and 2, drop D for guitar 3.** The tenor goes down to D and
  E-flat; the soprano and alto fit standard tuning as they are.
- **The bass guitar takes over when the tenor is the bass.** The pedal is silent for 43 bars in
  the middle (52–94). There the tenor carries the bass line and sinks to G, below any guitar,
  so the bass guitar plays it from bar 51 to bar 78; the tenor then rests until its entry in
  bar 96. The bass also plays the tenor's broken chords in bars 115–118 over its own sparse
  pedal notes (those pedal notes are shortened to fit under the chords; let them ring), and the
  tenor's run down to G-sharp in bars 127–128.
- **Octave moves**, all listed in `report.md`: four low tenor notes in bars 119–122 on
  guitar 3 and one low C in the bass (bar 118) are played an octave up. A 5-string bass
  (`"bass-5"` in `plan.json`) can play the C as written. In the final chord the doubled low
  notes are played an octave up too.
- **Ornaments.** The engraving's mordents (zigzag with a stroke: the note, the note below, the
  note) and upper mordents (plain zigzag: the note above) are drawn over the tab.
- **The close** is written out as in the score: runs in demisemiquavers in bars 146–150 and
  triplet figures, marked with a 3, in bar 150.

## Subject entries

The subject is 18 sixteenths in 6/8. The edition labels eight entries: soprano (bar 1, A minor),
alto (6, E minor), tenor (15, A minor), pedal (26, E minor, off the beat), soprano (44),
alto (78, D minor), tenor (96) and tenor (131). The pedal simplifies the subject's rhythm, so
entries are matched with `"loose": true` (the first five notes exactly, then the outline).

Three varied entries are left unlabelled: the tenor's E minor entry in bar 51, which starts
with a new head (its tail matches from bar 52); the pedal's varied entry in bar 95; and the
alto and tenor's E minor entry in running sixteenths in bars 113–115.

## Files

| File | What it is |
|---|---|
| `bwv543-fugue.musicxml` | The fugue's notes: four parts (Soprano, Alto, Tenor, Pedal), 151 bars |
| `bwv543-fugue.pdf` | The organ score (pages 6–14 of Tobis Notenarchiv's PDF, the first page cropped below the prelude) |
| `plan.json` | The arrangement: who plays what, tunings, octaves, the edition's text |
| `make_source.py` | How the MusicXML and PDF were made from Tobis' files (using the shared `../organ_source.py`) |

## The PDFs

- **Score** (`fugue-in-a-minor-bwv-543-tab.pdf`, 12 pages). The first page has notes on the
  piece and the arrangement, the instruments and tunings, every subject entry and how to read
  the tab. Subject entries are labelled in red and the bass guitar's hand-overs in italics.
- **Parts** (`parts/`). Every bar for one player, long rests as multi-bar rests.

Make the tab (it goes to `output/bwv543-fugue/`):

```bash
python sheet2tab.py arrangements/bwv543-fugue/bwv543-fugue.musicxml --plan arrangements/bwv543-fugue/plan.json
python ui.py bwv543-fugue      # open it in the app
```

## Source and licence

Tobi's Notenarchiv, BWV 543 (MusicXML, PDF and MIDI from the Bach organ works page):
https://www.tobis-notenarchiv.de. Licensed Creative Commons Attribution-NonCommercial-ShareAlike
4.0. Quelle: www.tobis-notenarchiv.de

Because of that licence, this folder's MusicXML and the tab made from it may be shared only
non-commercially, under the same licence, with that credit (it is printed at the foot of
every page of the score).

Why not the other files: the scan in Downloads (Novello's *Grand Studies for the Organ*,
No. 10) is images only, so its notes would have to be read by OCR; the Guitar Pro file was made
from a MIDI file and splits the voices by register rather than by line. Tobis' engraving has the
notes as data.

Tobis' MusicXML (exported from Capella) numbers voices by staff, so one staff-voice can be the
alto in one passage and the tenor in the next. `make_source.py` puts the alto and tenor back
together (`organ_source.inner_voices`) and checks every note against Tobis' own MIDI file:
3,031 notes struck in the engraving, 3,046 in the MIDI; the 9 only in the engraving are
unisons (MIDI strikes them once) and the 24 only in the MIDI are mordents played out. To
rebuild from the downloads:

```bash
cd arrangements/bwv543-fugue
python make_source.py path/to/BWV_0543.zip path/to/BWV_0543.pdf path/to/BWV_0543.mid
```
