# Fugue in B minor, BWV 544: 3 guitars and bass guitar

J. S. Bach's organ fugue, arranged so each of the four voices has its own player.

| Player | Plays | Tuning | Frets used |
|---|---|---|---|
| Guitar 1 | Soprano | standard (E A D G B E) | 0–8 |
| Guitar 2 | Alto | standard (E A D G B E) | 0–5 |
| Guitar 3 | Tenor, except bars 30–60 and 73–75 | drop D (D A D G B E) | 0–6 |
| Bass guitar | Pedal; the tenor in bars 30–60 and 73–75 | 4-string drop D (D A D G) | 0–14 (only bar 52 goes above 12) |

Quarter note = 66. Everything sounds an octave below the organ score's written pitch, as
guitars normally do, and the bass sounds like an organ's 16-foot pedal stop.

## Why it's arranged this way

- **One voice per player.** Every entry of the subject stays with one instrument, and nobody
  has to play two voices at once.
- **Standard tuning for guitars 1 and 2.** The soprano and alto fit it as they are; the alto's
  lowest note is the open low E.
- **Drop D for guitar 3.** The tenor goes down to D. In four places (bars 10, 24, 69 and 79)
  it touches C-sharp, a semitone lower still, and there just that note moves up an octave;
  these are listed in `report.md`.
- **The bass guitar takes over when the pedal rests.** In the long manuals-only middle section
  (bars 29–60), and again in bars 73–75, the tenor is the bass line and goes down to D1, far
  below any guitar. The bass guitar plays it there and guitar 3 rests. The hand-overs:
  - bar 30 beat 1½: the pedal stopped in bar 28, but the tenor is in the middle of an entry
    of the subject (bars 28–30), so guitar 3 finishes it and the bass takes over just after;
  - bar 60 beat 4: back to guitar 3 one beat early, so the tenor's tied B isn't split between
    two players, and the bass is free for the pedal's entry in bar 61;
  - bar 73 beat 2 to bar 75 beat 3¼: the tenor's arpeggio down to E1 and A1, between two pedal
    notes.
- **Drop D for the bass.** Every pedal note and the tenor's low D in bar 47 can then be played
  as written, so the bass has no octave moves at all.
- **One note shortened.** In the last bar the tenor holds a D for a beat while another inner
  voice moves in sixteenths. A tab line can't hold one note under others, so that D is
  written as a sixteenth; let it ring.

## Files

| File | What it is |
|---|---|
| `bwv544-fugue.musicxml` | The fugue's notes: four parts (Soprano, Alto, Tenor, Pedal), 88 bars |
| `bwv544-fugue.pdf` | The organ score (pages 10–16 of the Mutopia edition: the fugue) |
| `plan.json` | The arrangement: who plays what, tunings, octaves, the edition's text |
| `make_source.py` | How the MusicXML and PDF were made from the Mutopia files (using the shared `../organ_source.py` and `../lilypond_reader.py`) |

## The PDFs

- **Score** (`fugue-in-b-minor-bwv-544-tab.pdf`, 10 pages). The first page has notes on the
  piece and the arrangement, the instruments and tunings, every subject entry (bar, voice,
  key, who plays it) and how to read the tab. Then come 9 pages of music, three bars to a
  line, with empty staves left out. Subject entries are labelled in red and the bass guitar's
  hand-overs in italics (`(tenor)`, `(pedal)`).
- **Parts** (`parts/`, 2 pages each). Every bar for one player, long rests as multi-bar rests.

Make the tab (it goes to `output/bwv544-fugue/`):

```bash
python sheet2tab.py arrangements/bwv544-fugue/bwv544-fugue.musicxml --plan arrangements/bwv544-fugue/plan.json
python ui.py bwv544-fugue      # open it in the app
```

## Subject entries

The subject (the alto's first 15 eighth notes) is a plain scale up and down, so short pieces
of it turn up everywhere. An entry is counted where the first 13 notes appear with the same
rhythm and shape; that finds 20, including three pedal entries back to back near the end
(bars 79, 81, 83). A few shorter imitations, such as the two voices that start it together in bar 13, are
left unmarked.

## Source and licence

Mutopia Project, piece 1624, "Praeludium et Fuga b minor", BWV 544, typeset by Urs Metzger
from Edition Peters 8657. Licensed Creative Commons Attribution-ShareAlike 3.0:
https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=1624

Because of the ShareAlike licence, this folder's MusicXML and the tab made from it are
shared under the same licence (CC BY-SA 3.0), crediting the Mutopia edition.

The notes were read straight from Mutopia's LilyPond file, which keeps the four voices apart.
They were checked note for note against Mutopia's own MIDI file of the fugue: everything
matches apart from unisons (two voices on the same note), which MIDI merges into one. Reading the
MusicXML back into sheet2tab gives every note, chord and length again (2,529 events, no
differences). To rebuild from the Mutopia downloads (`bwv544.ly` and `bwv544-let.pdf`):

```bash
cd arrangements/bwv544-fugue
python make_source.py path/to/bwv544.ly path/to/bwv544-let.pdf
```
