# Fugue in G minor, BWV 578 ("Little"): 3 guitars and bass guitar

J. S. Bach's organ fugue, arranged so each of the four voices has its own player.

| Player | Plays | Tuning | Frets used |
|---|---|---|---|
| Guitar 1 | Soprano | standard (E A D G B E) | 0–8 |
| Guitar 2 | Alto | drop D (D A D G B E) | 0–8 |
| Guitar 3 | Tenor, except bars 23–24, 32–33 and 55–58 | drop D (D A D G B E) | 0–8 |
| Bass guitar | Pedal; the tenor in bars 23–24, 32–33 and 55–58 | 4-string drop D (D A D G) | 0–8 |

Quarter note = 72 (Tobis' MIDI plays it at 80). Everything sounds an octave below the organ
score's written pitch, as guitars normally do, and the bass sounds like an organ's 16-foot
pedal stop. It lasts just under four minutes.

## Why it's arranged this way

- **One voice per player**, as in the organ score.
- **Drop D for guitars 2 and 3.** The alto's broken chords in bars 56–57 end on E-flat and D,
  and the tenor goes down to D; standard tuning stops at E.
- **The bass guitar plays the tenor where the tenor is the bass.** The pedal rests in bars
  23–25, 33–40 and 56–62, and three times the tenor goes below the guitars there:
  - bars 23–24 (23:1 to 24:3): the end of a falling sequence, down to B-flat;
  - bar 32 beat 4 to bar 33: the cadence into B-flat, where the tenor drops to the low
    B-flat just as the pedal stops;
  - bars 55–58 (from 55:1½): the tenor is the bass of a falling sequence, down to D. The
    pedal's C on the downbeat of bar 55 is shortened to an eighth so the bass can go straight
    on with it.
  Each hand-over is cued in the score (`(tenor)`, `(pedal)`).
- **Octave moves**: only the pedal's two low Cs (bars 49 and 51), below a drop-D bass, are
  played an octave up. A 5-string bass can play them as written: set the bass tuning in
  `plan.json` to `"bass-5"`.

## Subject entries

The subject is four and a half bars long (42 notes, bar 1 to bar 5 beat 3). Entries:

| Bar | Voice | Key | Played by |
|---|---|---|---|
| 1 | Soprano | G minor | Guitar 1 |
| 6 | Alto | D minor | Guitar 2 |
| 12 | Tenor | G minor | Guitar 3 |
| 17 | Pedal | D minor | Bass guitar |
| 25 | Tenor, then soprano (from 26:3) | G minor | Guitar 3, then 1 |
| 33 | Alto, then tenor (from 35) | B-flat major | Guitar 2, then 3 |
| 41 | Pedal | B-flat major | Bass guitar |
| 50 | Soprano | C minor | Guitar 1 |
| 63 | Pedal | G minor | Bass guitar |

Seven are found from the music (the first 20 notes, same rhythm and shape). The two in bars 25
and 33 are begun by one voice and finished by another, as Bach wrote them, so they are given in
`plan.json` under `"also"`; the score labels the start (`subject · G minor`) and the place the
other voice carries on (`subject continues`).

## Files

| File | What it is |
|---|---|
| `bwv578-fugue.musicxml` | The fugue's notes: four parts (Soprano, Alto, Tenor, Pedal), 68 bars |
| `bwv578-fugue.pdf` | The organ score (Tobis Notenarchiv's PDF) |
| `plan.json` | The arrangement: who plays what, tunings, octaves, the edition's text |
| `make_source.py` | How the MusicXML and PDF were made from Tobis' files (using the shared `../organ_source.py`) |

## The PDFs

- **Score** (`fugue-in-g-minor-bwv-578-tab.pdf`, 7 pages). The first page has notes on the
  piece and the arrangement, the instruments and tunings, every subject entry and how to read
  the tab; then 6 pages of music.
- **Parts** (`parts/`). Every bar for one player, long rests as multi-bar rests.

Make the tab (it goes to `output/bwv578-fugue/`):

```bash
python sheet2tab.py arrangements/bwv578-fugue/bwv578-fugue.musicxml --plan arrangements/bwv578-fugue/plan.json
python ui.py bwv578-fugue      # open it in the app
```

## Source and licence

Tobi's Notenarchiv, BWV 578 (MusicXML, PDF and MIDI from the Bach organ fugues page):
https://www.tobis-notenarchiv.de. Licensed Creative Commons Attribution-NonCommercial-ShareAlike
4.0. Quelle: www.tobis-notenarchiv.de

Because of that licence, this folder's MusicXML and the tab made from it may be shared only
non-commercially, under the same licence, with that credit (it is printed at the foot of
every page of the score).

The two classclef.com PDFs in Downloads ("BWV 578 Little Fugue 1/2") are a different
arrangement: a guitar duet in D minor. This one is made from the full organ score instead, in
the original key, with all four voices.

The MusicXML (exported from Capella) numbers voices by staff. In bars 56–58 the inner voices
swap staff-voices and a fourth one appears; `make_source.py` puts the alto and tenor back
together by following each line (`organ_source.inner_voices`), so the alto keeps its falling
arpeggios (E-flat, B-flat, A, G) and the tenor its sequence (G, F, E-flat) underneath.
Every note was checked against Tobis' own MIDI file: 1,668 notes struck in the engraving, 1,677
in the MIDI; the 7 only in the engraving are unisons and the 16 only in the MIDI are upper
mordents played out. To rebuild from the downloads:

```bash
cd arrangements/bwv578-fugue
python make_source.py path/to/BWV_0578.zip path/to/BWV_0578.pdf path/to/BWV_0578.mid
```
