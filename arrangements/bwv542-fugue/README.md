# Fugue in G minor, BWV 542 ("Great"): 3 guitars and bass guitar

J. S. Bach's organ fugue, arranged so each of the four voices has its own player.

| Player | Plays | Tuning | Frets used |
|---|---|---|---|
| Guitar 1 | Soprano (all of it, plus the inner notes of the last chords) | standard (E A D G B E) | 0–8 |
| Guitar 2 | Alto, except bars 44–54 and 63–64 | drop D (D A D G B E) | 0–6 |
| Guitar 3 | Tenor, except bars 37–43 and 94–110 | drop D (D A D G B E) | 0–6 |
| Bass guitar | Pedal; the tenor in bars 37–43 and 94–110; the alto in bars 44–54 and 63–64 | 4-string drop D (D A D G) | 0–17 (only bar 49 goes above 12) |

Quarter note = 72. Everything sounds an octave below the organ score's written pitch, as
guitars normally do, and the bass sounds like an organ's 16-foot pedal stop.

## Why it's arranged this way

- **One voice per player.** Every entry of the subject stays with one instrument, so the
  four lines are as clear as on the organ, and nobody has to play two voices at once.
- **Drop D for guitars 2 and 3.** The alto and tenor go down to the low D (the dominant of
  G minor), which standard tuning can't reach.
- **The bass guitar takes over when the pedal rests.** In bars 37–54 and 94–110 the organ
  pedal is silent and the tenor, then the alto, become the bass line, diving down to D2.
  No guitar can play that low an octave down, so the bass guitar plays those stretches. The
  hand-overs come where the line already passes from the pedal to another voice:
  - bar 36 beat 4½: the bass takes the tenor from the upbeat of its B-flat major entry, so
    the whole entry is played by one player at one octave (the pedal's last note, on the
    downbeat of bar 37, becomes a short double stop with the entry);
  - bar 44 (to the alto), bar 54 beat 4½ (back to guitar 2), bar 94 and bar 110 beat 3;
  - bars 63–64: the alto's low run goes below the guitars while the pedal finishes its
    phrase, so the bass plays the run there as double stops over the pedal's last notes.
- **Octave moves**: only three low Cs in the bass (bars 57, 72, 90), below a drop-D bass, are
  played an octave up. A 5-string bass can play them as written: change the bass tuning in
  `plan.json` to `"bass-5"`. Every other note sounds exactly an octave below the organ score.
- **One chord note left out.** In bar 114 one of guitar 1's chords is too wide for one hand,
  so it leaves out its A; guitar 3 plays an A an octave lower at the same moment, so the
  chord is still complete. All of this is listed in `report.md`.

## Files

| File | What it is |
|---|---|
| `bwv542-fugue.musicxml` | The fugue's notes: four parts (Soprano, Alto, Tenor, Pedal), 115 bars |
| `bwv542-fugue.pdf` | The organ score (pages 6–15 of the Mutopia edition, cropped to the fugue) |
| `plan.json` | The arrangement: who plays what, tunings, octaves, arranger's notes |
| `make_source.py` | How the MusicXML and PDF were made from the Mutopia files (using the shared `../organ_source.py` and `../lilypond_reader.py`) |

## The PDFs

- **Score** (`fugue-in-g-minor-bwv-542-great-tab.pdf`, 11 pages). The first page has notes on
  the piece and the arrangement, the instruments and tunings, every subject entry (bar, voice,
  key, who plays it) and how to read the tab. Then come 10 pages of music, three bars to a
  line, with empty staves left out. Each subject entry is labelled in red (`subject · D minor`)
  and each hand-over to the bass guitar in italics (`(tenor)`, `(alto)`, `(pedal)`).
- **Parts** (`parts/`, 2–3 pages each). Every bar for one player, a tuning line and a short
  note at the top, long rests as multi-bar rests, and the same labels.

The text lives in the `"edition"` section of `plan.json`; the entries are found from the
music itself (`analysis.py`).

Make the tab (it goes to `output/bwv542-fugue/`):

```bash
python sheet2tab.py arrangements/bwv542-fugue/bwv542-fugue.musicxml --plan arrangements/bwv542-fugue/plan.json
python ui.py bwv542-fugue      # open it in the app
```

## Source

Mutopia Project, piece 984, "Fantasia et Fuga in g", BWV 542, typeset by Urs Metzger from the
C. F. Peters edition. Public domain:
https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=984

The notes were read straight from Mutopia's LilyPond file, which keeps the four voices apart,
instead of OCR'ing a PDF. They were checked note for note against Mutopia's own MIDI file:
everything matched apart from unisons, which MIDI merges into one note. Reading the
MusicXML back into sheet2tab gives the same notes again. To rebuild from the Mutopia
downloads (`bwv542.ly` and `bwv542-let.pdf`):

```bash
cd arrangements/bwv542-fugue
python make_source.py path/to/bwv542.ly path/to/bwv542-let.pdf
```

The last bar is written as a whole-bar chord with a fermata (the edition has a dotted
quarter with a fermata).
