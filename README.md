# sheet2tab

Turns sheet music PDFs into guitar tablature, including pieces with several lines of
music at once, which become several guitar parts.

```
score.pdf
   │
   ▼
[1] SPLIT      pdf_pages.py          PDF → one image per page (PyMuPDF)
   │
   ▼
[2] READ       omr_reader.py         page image → MusicXML (homr, a specialist music-reading AI)
   │
   ▼
[3] PARSE      omr_reader.py         MusicXML → lines of notes, one per staff + voice (music21)
   │
   ▼
[4] INTERPRET  ai_interpreter.py     Gemini compares homr's reading with the page image and fixes it,
   │                                 then decides which lines each guitar plays
   ▼
[5] FINGER     fingering.py          picks a string and fret for every note and chord (no AI)
   │
   ▼
[6] PLOT       plot_tab.py           engraved tab PDF + text tab (no AI)
   │
   ▼
    ui.py                            the app (PyQt5): settings, live progress, sheet music and tab
                                     side by side, report, downloads
```

`sheet2tab.py` runs these steps (from the console, or from the app). `models.py` holds the data
types they share.

## Why the work is split this way

- **homr** is trained specifically to read printed music, so it does the first reading.
- **Gemini** (Google's general model) can look at the page *and* homr's output, so it acts as
  the checker, and also makes the musical decisions (which voice goes to which guitar).
- **Plain Python** does the fret choice and drawing, because these follow fixed rules and must
  be exactly repeatable.

## Setup

Needs Python 3.10 or newer. On a Mac, use `python3` (or a virtual environment, as below).

```bash
python3 -m venv .venv
source .venv/bin/activate          # run this again in every new Terminal window
pip install -r requirements.txt
```

- **Gemini API key** (for step 4, free tier available): create one at aistudio.google.com
  (Get API key), then `export GEMINI_API_KEY=your-key`
  (Windows PowerShell: `$env:GEMINI_API_KEY="your-key"`). The free tier allows about 5 requests
  a minute; the program waits and retries automatically if it hits the limit.
- Without any key the program still runs, using homr's reading as-is.
- **homr** downloads its models the first time it runs, and takes about 20-30 seconds per page
  on a normal laptop. Results are cached, so a second run is instant.
- **The app** uses PyQt5 (installed by `requirements.txt`). Without it, the console program
  still works and opens the tab PDF instead.

## Folders

```
sheet2tab/
├── input/          ← PDFs for the console program (the app takes any PDF you drop or browse to)
├── output/         ← console results, one folder per piece (the app saves only where you choose)
├── arrangements/   ← hand-planned arrangements: notes (MusicXML) + plan.json, e.g. bwv542-fugue/, bwv578-fugue/
└── *.py
```

## Usage

### The app

```bash
python ui.py                        # open the app
python ui.py contrapunctus-xiv      # open a run made with the console program (a folder in output/)
```

1. Drag a sheet music PDF onto the window, or press **Browse…**. Its pages appear as
   thumbnails: click the pages with the piece on them (Shift-click for a range, ⌘-click to add
   one). Nothing selected means every page.
2. Press **Convert**. A loading bar shows how far along it is and roughly how long is left,
   with each step and the full log beside it. A step turns amber if something needs a look
   (e.g. Gemini unavailable or rate limited). **Stop** (or Esc) ends the run.
3. The sheet music appears on the left and the tab on the right. Switch between the full score
   and each guitar's part, or open the **Text tab** and **Report** tabs.
4. **Save ▾** keeps what you want: the full score, one guitar's part, the text tab, the report,
   or everything into a new folder. ⌘S saves the PDF on screen.

**Nothing is saved unless you press Save.** The app works in a temporary folder that is deleted
when it closes, it doesn't remember settings between launches, and it asks before closing (or
opening another PDF) if the current tab hasn't been saved. homr's readings are kept only for
the session, so the first conversion of a PDF after each launch reads it again.

Everything else (title, pages, measures, number of guitars, tuning, highest fret, tempo,
Gemini key and model) is under **Advanced settings**. The line above it sums up what Convert
will do. Without a Gemini key the app uses homr's reading as-is.

**Regenerate ▾** on a finished tab repeats the run:

- *Redraw with the current settings* (⌘R): keeps homr's reading and Gemini's checks. Quick,
  for trying other guitar counts, tunings, tempo, highest fret or measures.
- *Ask Gemini to check again*: keeps homr's reading, asks Gemini about every page again.
- *Start over*: homr re-reads every page, then Gemini checks again.

The line under the result says what changed (e.g. "2 guitars → 3 guitars").

### The console

```bash
python sheet2tab.py                 # picks the PDF in input/ (asks if there are several)
python sheet2tab.py score.pdf       # a specific PDF from input/
```

The test score (Bach, *The Art of Fugue*): Contrapunctus I is on PDF pages 7-10, and page 10
also starts Contrapunctus II, so keep measures 1-78:

```bash
python sheet2tab.py art_of_fugue.pdf --pages 7-10 --measures 1-78 --title "Contrapunctus I"
```

| Option | What it does |
|---|---|
| `--pages 7-10` | Which PDF pages to read (default: all). Cover and text pages are skipped automatically. |
| `--measures 1-78` | Keep only these measures |
| `--title "..."` | Title printed on the tab |
| `--bpm 72` | Tempo in quarter notes per minute (use when the score prints none, or to override) |
| `--max-guitars 2` | Cap the number of guitars (default 4); the AI combines lines to fit |
| `--tuning drop-d` | `standard`, `drop-d`, `dadgad`, `open-g` |
| `--max-fret 12` | Highest fret allowed |
| `--model` | Gemini model (default `gemini-3.8-flash`) |
| `--no-ai` | homr only, for comparing with and without the AI check |
| `--refresh` | Ignore cached homr and AI results |
| `--refresh-ai` | Ask Gemini again, keep homr's cached reading |
| `--jobs 3` | Pages homr reads at once, and Gemini requests in flight (default 3) |
| `--plan plan.json` | Use a hand-made arrangement plan (see below) instead of the automatic one |
| `--no-ui` | Don't open the app at the end |

Reopen a finished run in the app: `python ui.py contrapunctus-i`

### MusicXML input and arrangement plans

If you already have the notes as MusicXML (from MuseScore, a notation program, or a
converted source), give that file instead of a PDF. homr and the AI check are skipped,
because there's nothing to misread. A PDF with the same name next to it is shown as the
sheet music in the app.

A plan (`--plan`) decides the arrangement by hand: which instrument plays which lines, its
tuning, octave and highest fret. A line can also be split by bars, so a voice can pass from
one instrument to another:

```json
{"title": "...", "bpm": 72,
 "parts": [
   {"name": "Guitar 3", "lines": ["Tenor 1-37:2", "Tenor 44-93"], "tuning": "drop-d", "octave_shift": -1},
   {"name": "Bass guitar", "lines": ["Pedal", "Tenor 37:2-43"], "tuning": "bass-drop-d",
    "octave_shift": -1, "max_fret": 17}
 ]}
```

- Lines are named after the MusicXML parts ("Soprano", "Pedal") or by id (`S1V2`). A name
  can't end in a number (`"Alto 2"` reads as the alto's bar 2): call it `"Second alto"`.
- `"Tenor 44-93"` is bars 44 to 93. `"Tenor 37:2-43"` starts at bar 37 beat 2. An end like
  `110:3` stops just before bar 110 beat 3. Add `8va` or `8vb` (`"Alto 63:4-64 8va"`) to play
  that stretch an octave higher or lower than the rest of the part.
- When a part plays several lines, each note is cut off where the part's next note starts, so
  a held pedal note under a hand-over becomes shorter (the coverage is in the report). The
  score cues each hand-over (`(tenor)`); a part that plays two lines in turn, a beat each,
  isn't cued at every beat.
- Tunings: `standard`, `drop-d`, `dadgad`, `open-g`, and for bass guitar `bass` (E A D G),
  `bass-drop-d` (D A D G) and `bass-5` (B E A D G).
- `"notes": [...]` go into the report under "Arranger's notes".
- `"edition": {...}` makes the PDF look like a printed edition: `title`, `subtitle`,
  `composer`, `dates`, `arranged`, `short_title` (running head) and `source` (credit line);
  `preface` (sections of `{"heading", "text"}`) and `performance` give the score a first page
  of notes, alongside generated tables of the instruments and the subject entries;
  `"subject": {"line": "Soprano", "at": "1:2.5", "notes": 14, "key": "G minor"}` finds every
  entry of a fugue subject (same rhythm, same melodic steps within a semitone, so answers and
  major/minor versions count) and labels it in the music with its key, worked out from how far
  the entry is moved from the subject (`analysis.py`). `"loose": true` also accepts entries
  whose rhythm is simplified after the first five notes, as pedal parts often are. `"also"`
  adds entries by hand, including ones that one voice begins and another finishes:
  `{"line": "Tenor", "at": "25:1", "key": "G minor", "then": "Soprano", "from": "26:3"}`.
  `"subject"` can also be a list, to mark more than one theme: each gets a `"name"` for its
  labels (`theme · C minor`), a `"heading"` for its table, and optionally `"within": "169-292"`
  to search only those bars (BWV 582, where the fugue's subject also opens every statement of
  the passacaglia's theme).
- A score that starts on an upbeat has a short bar 0, so bar numbers match the printed music
  (`"at": "0:1"` is the upbeat).

Examples, each for 3 guitars and bass guitar, with a README explaining the choices:

| Folder | Piece | Notes from |
|---|---|---|
| `arrangements/bwv542-fugue/` | Fugue in G minor, BWV 542 ("Great") | Mutopia, public domain |
| `arrangements/bwv543-fugue/` | Fugue in A minor, BWV 543 | Tobis Notenarchiv, CC BY-NC-SA 4.0 |
| `arrangements/bwv544-fugue/` | Fugue in B minor, BWV 544 | Mutopia, CC BY-SA 3.0 |
| `arrangements/bwv578-fugue/` | Fugue in G minor, BWV 578 ("Little") | Tobis Notenarchiv, CC BY-NC-SA 4.0 |
| `arrangements/bwv582-passacaglia/` | Passacaglia and Fugue in C minor, BWV 582 (5-string bass) | Mutopia, public domain |

```bash
python sheet2tab.py arrangements/bwv578-fugue/bwv578-fugue.musicxml --plan arrangements/bwv578-fugue/plan.json
```

The notes come from engravings that keep the voices apart, never from OCR:
`arrangements/lilypond_reader.py` reads Mutopia's LilyPond files, and
`arrangements/organ_source.py` reads MusicXML exports such as Tobis' (where voices are
numbered by staff, it puts the alto and tenor back together by following each line), checks
every note against the edition's MIDI file, writes the MusicXML (one part per voice) and cuts
the fugue's pages out of the edition's PDF. The Tobis arrangements may only be shared
non-commercially, under the same licence.

## Speed

- homr reads several pages at once (one process per page, `--jobs`, each given its share of
  the CPU cores), and each page's notes are processed as soon as it and the pages before it
  are ready. On an Apple Silicon laptop, 6 uncached pages went from 32 s to about 24 s; homr
  uses the CPU and Neural Engine heavily, so more processes don't help beyond that.
- Gemini requests still *start* 13 s apart (free tier: about 5 a minute), but no longer wait
  for the previous answer, so slow answers overlap instead of adding up.
- Fret choice and drawing take well under a second, so they stay single-threaded.

## Output (in `output/<title>/`)

| File | Contents |
|---|---|
| `<title>-tab.pdf` | Full score: every guitar, aligned beat for beat (with a preface page when the plan has an edition) |
| `parts/<title>-guitar-N.pdf` | One PDF per instrument, for each player, with long rests as multi-bar rests |
| `<title>-tab.txt` | Plain-text tab |
| `report.md` | What homr found, every correction the AI made (before → after, with its reason), the arrangement, and fingering warnings |
| `pages/` | Page images and homr's MusicXML (cache) |
| `gemini/` | Gemini's raw answers (cache) |

`report.md` is the best source for the analysis section of the video. It shows exactly where
the specialist reader went wrong and what the general model changed.

## Markings carried over from the score

| Marking | Read by | Shown in the tab |
|---|---|---|
| Tempo (word and ♩ = BPM) | Gemini (`--bpm` to set it yourself) | Above the first line |
| Time signature | homr | Large numbers after "TAB", and wherever it changes |
| Key signature | homr | Header (tab shows frets, so no key signature on the staff) |
| Dynamics (p, mf, f, cresc. …) | homr + Gemini | Bold italic, above the line |
| Expression / tempo changes (rit., a tempo, dolce …) | Gemini | Italic, above the line |
| Fermatas, trills, mordents | homr + Gemini (or the MusicXML) | Above the guitar that plays the note |
| Repeat barlines | homr + Gemini | Thick-thin barline with dots |

Gemini also removes markings homr invented (it compares them with the page image), and it
never guesses a BPM that isn't printed. Every marking and where it came from is listed in
`report.md`.

Note: homr assumes 4/4 on pages that don't print a time signature; sheet2tab carries the
previous page's signature forward when the bar length matches (e.g. 2/2 stays 2/2).

## Reading the tab

- Numbers are frets; the top line is the highest string (high E on a guitar, G on a bass).
- Under each staff: no stem = whole note, short stem = half, stem = quarter, beams or
  flags = eighths and shorter, dot = dotted, a small 3 under a beam = triplet. In 6/8, 9/8
  and 12/8 the tempo is given per dotted quarter. Rests are drawn where an instrument is silent
  inside a bar; a small block in an empty bar is a whole-bar rest.
- Grey numbers in brackets, e.g. `(3)`, are tied notes: keep holding, don't pick again.
- In the full score a staff is left out of a system where that instrument has nothing to play
  (never on the first system), so the score stays short; each part shows every bar, with a
  thick bar and a number for several bars' rest.
- Italic labels above a staff: `(tenor)` means this instrument takes over that voice here;
  `subject · D minor` marks a fugue subject entry (when the plan names the subject).
- Bars are spaced by note length and broken into lines so that every line is filled about
  evenly, like a typeset book; titles and text use Palatino where it's installed (macOS,
  Windows), Times otherwise.

## Known limitations

- homr misreads some notes, rhythms and voices; dense pages with fingering numbers (like the
  Bach edition) are hard for it. The AI review catches some of this, but not all.
- Slurs and guitar techniques (bends, slides) are not shown. Ornaments are shown as signs
  (trill, mordent, upper mordent), not written out.
- The fret choice models the fretting hand: it covers four frets, moving it costs more the
  further it goes and the faster the notes are (less while an open string is sounding, which
  gives time to shift), and lower positions are preferred. A guitarist might still choose
  differently.
- Notes outside an instrument's range are moved by an octave: the whole beat when that keeps
  the line smoother, otherwise only the notes that don't fit (listed in the report).

## AI use disclosure

- Claude (claude.ai) helped design the architecture and write the code.
  *[Add what you changed, tested or wrote yourself.]*
- The program uses two AI models while it runs: homr (optical music recognition) and the
  Gemini API (`gemini-3.8-flash`) for checking and arranging.
