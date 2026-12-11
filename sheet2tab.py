"""sheet2tab - turn sheet music PDFs into guitar tab.

  homr    reads the notes from each page          (optical music recognition)
  Gemini  checks homr's reading and arranges the parts for guitars
  Python  picks the frets and draws the tab

Put PDFs in the input/ folder; results go to the output/ folder.

Examples
  python sheet2tab.py                       (asks which PDF in input/ to use)
  python sheet2tab.py bach.pdf --pages 7-10 --measures 1-78 --title "Contrapunctus I"
  python sheet2tab.py bach.pdf --pages 7-10 --max-guitars 2 --no-ai
  python sheet2tab.py arrangements/bwv542-fugue/bwv542-fugue.musicxml \
      --plan arrangements/bwv542-fugue/plan.json      (notes from MusicXML, a hand-made plan)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

import ai_interpreter as ci
import pdf_pages
from fingering import (ALL_TUNINGS, TUNINGS, assign_frets, best_octave_shift, fit_to_range, is_bass,
                       tuning_label, tuning_title)
from omr_reader import HomrCancelled, HomrError, combine_pages, parse_page, run_homr, trim_measures
from models import Result
from plot_tab import render_pdf, render_text

HERE = Path(__file__).resolve().parent
MUSICXML = (".musicxml", ".xml", ".mxl")   # already notes: no OMR needed
INPUT_DIR = HERE / "input"
OUTPUT_DIR = HERE / "output"

# ---------------------------------------------------------------- console output

_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
if _COLOR and os.name == "nt":
    os.system("")  # turns on ANSI colours in the Windows terminal


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


_on_step = None      # set by run() for the window's progress list
_on_progress = None  # set by run() for the window's loading bar
CANCEL = ci.CANCEL   # the window's Stop button sets this; one Event shared with the Gemini code


def homr_ready() -> bool:
    """True once homr has downloaded its models (they live in homr's own install folder)."""
    import importlib.util
    spec = importlib.util.find_spec("homr")
    if spec is None or not spec.submodule_search_locations:
        return False
    root = Path(list(spec.submodule_search_locations)[0])
    return any(root.glob("segmentation/*.onnx")) and any(root.glob("transformer/*.onnx"))


def progress(step_no: int, done: float, total: float, label: str = "", estimate: float | None = None) -> None:
    """Report progress inside a step; `estimate` = expected seconds for the whole step."""
    if _on_progress is not None:
        _on_progress(step_no, float(done), float(max(total, 1)), label, estimate)


def check_cancel() -> None:
    if CANCEL.is_set():
        raise PipelineError("Stopped.")


def step(n: int, total: int, text: str) -> None:
    if _on_step is not None:
        _on_step(n, total, text)
    print(f"\n{_c('1;34', f'[{n}/{total}]')} {_c('1', text)}")


def info(text: str) -> None:
    print(f"      {text}")


def ok(text: str) -> None:
    print(f"      {_c('32', '✓')} {text}")


def warn(text: str) -> None:
    print(f"      {_c('33', '!')} {text}")


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()[:48] or "score"


def find_pdf(name: Path | None) -> Path:
    """A PDF named on the command line (looked up in input/ too), or one picked from input/."""
    INPUT_DIR.mkdir(exist_ok=True)
    if name is not None:
        for candidate in (name, INPUT_DIR / name, INPUT_DIR / name.name):
            if candidate.is_file():
                return candidate
        sys.exit(f"Can't find {name}. Put the PDF in {INPUT_DIR}")
    pdfs = sorted(INPUT_DIR.glob("*.pdf"))
    if not pdfs:
        sys.exit(f"No PDFs found. Put a sheet music PDF in {INPUT_DIR} and run again.")
    if len(pdfs) == 1:
        return pdfs[0]
    print("PDFs in input/:")
    for i, pdf in enumerate(pdfs, start=1):
        print(f"  {i}. {pdf.name}")
    while True:
        choice = input("Which one? Enter a number: ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(pdfs):
            return pdfs[int(choice) - 1]


def parse_range(spec: str) -> tuple[int, int]:
    a, _, b = spec.partition("-")
    return int(a), int(b or a)


# ---------------------------------------------------------------- pipeline


class PipelineError(RuntimeError):
    """A problem the user can fix (wrong pages, no music found...)."""


STEP_NAMES = ["Split", "Read (homr)", "Check & arrange", "Frets", "Draw", "Done"]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pdf", type=Path, nargs="?",
                   help="PDF in the input/ folder (leave out to choose from a list), or a MusicXML file")
    p.add_argument("--pages", help="pages to read, e.g. 7-10 or 3,5 (default: all)")
    p.add_argument("--measures", help="keep only these measures, e.g. 1-78")
    p.add_argument("--title", help="title printed on the tab (default: file name)")
    p.add_argument("--bpm", type=float, help="tempo in quarter notes per minute (overrides the score)")
    p.add_argument("--max-guitars", type=int, default=4)
    p.add_argument("--tuning", choices=sorted(TUNINGS), default="standard")
    p.add_argument("--max-fret", type=int, default=15)
    p.add_argument("--model", default=ci.DEFAULT_MODEL, help=f"Gemini model (default {ci.DEFAULT_MODEL})")
    p.add_argument("--no-ai", dest="no_ai", action="store_true",
                   help="skip the AI step: homr's reading, default arrangement")
    p.add_argument("--out-dir", type=Path, default=OUTPUT_DIR, help="default: the output/ folder")
    p.add_argument("--dpi", type=int, default=200, help="page image resolution for homr")
    p.add_argument("--refresh", action="store_true", help="ignore cached homr and AI results")
    p.add_argument("--refresh-ai", action="store_true", help="ask Gemini again, keep homr's cached reading")
    p.add_argument("--jobs", type=int, default=3,
                   help="pages homr reads at the same time, and Gemini requests in flight (default 3)")
    p.add_argument("--plan", type=Path,
                   help="arrangement plan (JSON): which instrument plays which lines, tunings, "
                        "octaves; see arrangements/bwv542-fugue/plan.json")
    p.add_argument("--no-ui", action="store_true", help="don't open the viewer window")
    return p


def main() -> None:
    args = build_parser().parse_args()
    args.pdf = find_pdf(args.pdf)
    try:
        result = run(args)
    except PipelineError as exc:
        sys.exit(str(exc))
    if args.no_ui:
        info(f"reopen the viewer any time with: python ui.py {result.out_dir.name}")
        return
    try:
        import ui
    except ImportError as exc:
        warn(f"viewer unavailable ({exc}); install it with: pip install PyQt5")
        info("opening the tab PDF instead ...")
        _open_file(result.tab_pdf)
        return
    info("opening the viewer ...")
    ui.show(result)


def run(args: argparse.Namespace, on_step=None, on_progress=None) -> Result:
    """Run the whole pipeline on args.pdf and return where everything was saved.

    on_step(n, total, text) is called as each step starts (the window's step list);
    on_progress(step, done, total, label, estimate) as work inside a step finishes (its
    loading bar). Raises PipelineError for problems the user can fix, including Stop.
    """
    global _on_step, _on_progress
    _on_step, _on_progress = on_step, on_progress
    CANCEL.clear()
    try:
        return _run(args)
    except (HomrCancelled, ci.Cancelled):
        raise PipelineError("Stopped.") from None
    finally:
        _on_step = _on_progress = None


def load_plan(path: Path | None) -> dict:
    """An arrangement plan: {"title", "bpm", "credit", "notes", "parts": [{"name", "lines",
    "tuning", "octave_shift", "max_fret", "reason"}, ...], "edition": {...}} (the edition is
    optional: preface text and titles for the PDF, see plot_tab.render_pdf). Empty dict when
    there's none."""
    if not path:
        return {}
    try:
        plan = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PipelineError(f"Can't read the plan {path}: {exc}") from None
    if not plan.get("parts"):
        raise PipelineError(f"The plan {path} has no \"parts\"")
    for part in plan["parts"]:
        if part.get("tuning") and part["tuning"] not in ALL_TUNINGS:
            raise PipelineError(f"Plan part {part.get('name')}: unknown tuning {part['tuning']!r} "
                                f"(choose from {', '.join(ALL_TUNINGS)})")
    return plan


def describe_ensemble(parts) -> str:
    """'Arranged for 3 guitars and bass guitar', plus the tuning when everyone shares one."""
    guitars = sum(not is_bass(p.tuning_name) for p in parts)
    basses = len(parts) - guitars
    who = [f"{guitars} guitar{'s' if guitars != 1 else ''}"] if guitars else []
    if basses:
        who.append("bass guitar" if basses == 1 else f"{basses} bass guitars")
    text = "Arranged for " + " and ".join(who)
    if len({p.tuning_name for p in parts}) == 1:
        text += f"  ·  {tuning_label(parts[0].tuning)} tuning"
    return text


def _run(args: argparse.Namespace) -> Result:
    plan_spec = load_plan(getattr(args, "plan", None))
    symbolic = args.pdf.suffix.lower() in MUSICXML
    title = args.title or plan_spec.get("title") or args.pdf.stem.replace("_", " ")
    out = args.out_dir / slug(args.title or args.pdf.stem)
    tuning = TUNINGS[args.tuning]
    ci.configure(args.model)
    ai = "Gemini"
    total_steps = 6
    started = time.time()

    print(_c("1", "sheet2tab") + _c("90", f"  ·  {args.pdf.name}"))

    if symbolic:
        readings, page_images, pages, sheet_pdf = _read_musicxml(args)
    else:
        readings, page_images, pages = _read_with_homr(args, out, total_steps)
        sheet_pdf = args.pdf
    if not readings:
        raise PipelineError("No music was found on those pages. "
                            "Try --pages to pick the pages with staves.")

    score = combine_pages(readings, title)
    n_measures = len(score.measures)
    if args.measures:
        try:
            first, last = parse_range(args.measures)
        except ValueError:
            raise PipelineError(f"Measures {args.measures!r}: use a range like 1-78") from None
        trim_measures(score, first, last)
        if not score.measures:
            raise PipelineError(f"Measures {args.measures} aren't in the score "
                                f"(it has {n_measures} measures)")
    page_measures = {r.page: {m.number for m in r.measures} & {m.number for m in score.measures}
                     for r in readings}
    ok(f"{len(score.measures)} measures, {len(score.lines)} lines of music: "
       + ", ".join(score.lines if not symbolic else (l.label for l in score.lines.values())))

    # 4 INTERPRET -------------------------------------------------------------
    if plan_spec:
        step(3, total_steps, "Arranging from the plan" + _c("90", f"  ({args.plan.name})"))
    elif symbolic:
        step(3, total_steps, "Arranging for guitars" + _c("90", "  (notes from MusicXML: nothing to check)"))
    elif args.no_ai:
        step(3, total_steps, "Arranging for guitars" + _c("90", "  (no AI: homr's reading as-is)"))
    else:
        step(3, total_steps, f"Checking the reading and arranging for guitars with {ai}"
             + _c("90", f"  ({ci.current_model()})"))
    review_log: dict[int, list[str]] = {}
    plan = None
    use_ai = not args.no_ai and not plan_spec and not symbolic
    if plan_spec:
        plan = plan_spec["parts"]
        try:  # check every line reference before any work is done
            for g in plan:
                for ref in g["lines"]:
                    ci.resolve_line(score, ref)
        except ValueError as exc:
            raise PipelineError(f"Plan {args.plan.name}: {exc}") from None
    if use_ai:
        try:
            ci.check_available()
        except ci.AIUnavailable as exc:
            warn(f"{ai} unavailable ({exc}); using homr's reading as-is")
            use_ai = False
    if use_ai:
        to_review = {page: m for page, m in page_measures.items() if m}
        cache_of = {page: out / "gemini" / f"page-{page:03d}.json" for page in to_review}
        fresh = args.refresh or getattr(args, "refresh_ai", False)
        ask = [page for page in to_review if fresh or not cache_of[page].exists()]
        total = len(to_review) + 1  # + the arrangement
        progress(3, 0, total, "", len(ask) * ci.MIN_GAP_S + (20 if ask else 0) + 18)
        if ask:
            info(f"asking Gemini about {len(ask)} page{'s' if len(ask) != 1 else ''}, "
                 f"up to {min(args.jobs, len(ask))} at a time (requests start {ci.MIN_GAP_S:g}s apart)")

        def review(page: int) -> dict:
            if page not in ask:
                return json.loads(cache_of[page].read_text())
            answer = ci.review_page(page_images[page], score, to_review[page])
            ci.save_json(cache_of[page], answer)
            return answer

        reviews: dict[int, object] = {}
        pool = ThreadPoolExecutor(max_workers=max(1, args.jobs), thread_name_prefix="gemini")
        if True:  # (shut down below; a stopped run doesn't wait for answers still on their way)
            futures = {pool.submit(review, page): page for page in to_review}
            pending = set(futures)
            try:
                while pending:
                    check_cancel()
                    finished, pending = wait(pending, timeout=0.25, return_when=FIRST_COMPLETED)
                    for f in finished:
                        page = futures[f]
                        exc = f.exception()
                        if isinstance(exc, ci.Cancelled):
                            raise exc
                        reviews[page] = exc if exc else f.result()
                        print(f"      page {page} checked ({len(reviews)}/{len(to_review)})", flush=True)
                        progress(3, len(reviews), total, f"Gemini checked page {page}")
            except BaseException:
                CANCEL.set()
                raise
            finally:
                pool.shutdown(wait=not CANCEL.is_set(), cancel_futures=True)
        # apply in page order, after every answer is in (the reviews read the score)
        for page in to_review:
            outcome = reviews[page]
            print(f"      page {page}:", end="", flush=True)
            if isinstance(outcome, Exception):  # network trouble, bad answer...
                print(_c("33", f" failed ({outcome})"))
                continue
            review_log[page] = ci.apply_review(score, outcome)
            fixes = sum("->" in l for l in review_log[page])
            skipped = sum(l.startswith("skipped") for l in review_log[page])
            print(f" {fixes} correction{'s' if fixes != 1 else ''}"
                  + (_c("33", f", {skipped} skipped") if skipped else ""))
        check_cancel()
        try:
            print("      arranging parts ...", end="", flush=True)
            plan = ci.arrange(score, args.max_guitars, args.tuning, tuning, args.max_fret)
            ci.save_json(out / "gemini" / "arrangement.json", plan)
            print(f" {len(plan)} guitar{'s' if len(plan) != 1 else ''}")
        except ci.Cancelled:
            raise
        except Exception as exc:
            print(_c("33", f" failed ({exc})"))
        progress(3, total, total, "arranged")
    else:
        progress(3, 1, 1, "", 0.3)
    if plan is None:
        plan = ci.default_arrangement(score, args.max_guitars)
        info(f"default arrangement: {len(plan)} guitar(s), highest line first")
    for g in plan:
        ok(f"{g['name']}: {', '.join(g['lines'])}"
           + (f"  ·  {tuning_title(g['tuning'])}" if g.get("tuning") else "")
           + _c("90", f"  {g.get('reason', '')}"))

    if args.bpm or plan_spec.get("bpm"):
        score.tempo_bpm = args.bpm or float(plan_spec["bpm"])
    marks = [m for m in score.markings if m.kind != "trill"]
    tempo = (f"{score.tempo_text} " if score.tempo_text else "") + (
        f"{score.tempo_bpm:g} BPM" if score.tempo_bpm else "no BPM printed (set one with --bpm)")
    ok(f"tempo: {tempo.strip()}  ·  time: {', '.join(dict.fromkeys(m.time_signature for m in score.measures))}"
       f"  ·  {len(marks)} marking{'s' if len(marks) != 1 else ''}"
       + (": " + ", ".join(f"m.{m.measure} {m.text or m.kind}" for m in marks[:6])
          + (" ..." if len(marks) > 6 else "") if marks else ""))

    # 5 FINGER -----------------------------------------------------------------
    check_cancel()
    step(4, total_steps, "Choosing strings and frets")
    try:
        parts = ci.build_parts(score, plan, args.tuning, tuning, args.max_fret)
    except ValueError as exc:
        raise PipelineError(str(exc)) from None
    progress(4, 0, len(parts), "", 0.5 + 0.2 * len(parts))
    auto = [pt for pt, g in zip(parts, plan) if g.get("octave_shift") is None]
    if auto:  # one shift for all of them, so the parts keep their relationship
        shift = best_octave_shift([pt.events for pt in auto], tuning, args.max_fret)
        for pt in auto:
            pt.octave_shift = shift
    for pt in parts:
        for e in pt.events:
            e.pitches = [q + 12 * pt.octave_shift for q in e.pitches]
        fit_to_range(pt, pt.max_fret)
        assign_frets(pt, pt.max_fret)
        frets = [pos.fret for v in pt.voicings for pos in v] or [0]
        ok(f"{pt.name}: {len(pt.events)} notes/chords, frets {min(frets)}-{max(frets)}"
           + (_c("90", f"  ({tuning_title(pt.tuning_name)})") if pt.tuning_name != args.tuning else "")
           + (_c("33", f", {len(pt.warnings)} warning(s)") if pt.warnings else ""))
        progress(4, parts.index(pt) + 1, len(parts), pt.name)
    check_cancel()

    # 6 PLOT -------------------------------------------------------------------
    step(5, total_steps, "Drawing the tab")
    if symbolic:
        source = args.pdf.name
    else:
        source = (f"pages {pages[0]}-{pages[-1]}" if len(pages) > 1 else f"page {pages[0]}") + f" of {args.pdf.name}"
    subtitle = describe_ensemble(parts)
    tab_pdf = out / f"{slug(title)}-tab.pdf"
    if plan_spec.get("credit"):
        credit = plan_spec["credit"]
    elif symbolic:
        credit = f"notes from {args.pdf.name}"
    else:
        credit = f"read by homr, checked and arranged by {ai}" if use_ai else "read by homr"
    n_files = 2 + (len(parts) if len(parts) > 1 else 0)
    progress(5, 0, n_files, "", 0.6 * n_files)
    edition = plan_spec.get("edition")
    n_pages = render_pdf(tab_pdf, score, parts, subtitle, credit, edition=edition)
    progress(5, 1, n_files, "full score")
    part_pdfs = {}
    if len(parts) > 1:
        for k, pt in enumerate(parts, start=2):
            check_cancel()
            path = out / "parts" / f"{slug(title)}-{slug(pt.name)}.pdf"
            render_pdf(path, score, [pt], f"{pt.name} part  ·  {tuning_title(pt.tuning_name)} "
                                          f"({tuning_label(pt.tuning)})", credit, edition=edition)
            part_pdfs[pt.name] = path
            progress(5, k, n_files, pt.name)
    tab_txt = out / f"{slug(title)}-tab.txt"
    tab_txt.write_text(render_text(score, parts), encoding="utf-8")
    report = out / "report.md"
    report.write_text(build_report(score, title, source, parts, plan, review_log, ai if use_ai else None,
                                   symbolic=symbolic, plan_spec=plan_spec), encoding="utf-8")
    ok(f"{tab_pdf}  ({n_pages} page{'s' if n_pages != 1 else ''})")
    ok(f"{tab_txt}")
    ok(f"{report}")
    if part_pdfs:
        ok(f"{len(part_pdfs)} single-instrument parts in {out / 'parts'}")

    step(6, total_steps, "Done" + _c("90", f" in {time.time() - started:.0f}s"))
    corrections = sum(1 for log in review_log.values() for l in log if "->" in l)
    ensemble = describe_ensemble(parts).removeprefix("Arranged for ").split("  ·  ")[0]
    summary = [ensemble.replace(" and ", " + "), f"{len(score.measures)} measures",
               f"{score.tempo_bpm:g} BPM" if score.tempo_bpm else "no BPM",
               "MusicXML" if symbolic else
               f"{corrections} {ai} fix{'es' if corrections != 1 else ''}" if use_ai else "homr only"]
    settings = {"pages": args.pages, "measures": args.measures, "title": args.title, "bpm": args.bpm,
                "max_guitars": args.max_guitars, "tuning": args.tuning, "max_fret": args.max_fret,
                "no_ai": args.no_ai, "model": args.model}
    if symbolic:  # the app's Regenerate repeats the run from these, not from the sheet music PDF
        settings["source"] = str(args.pdf.resolve())
    if plan_spec:
        settings["plan"] = str(Path(args.plan).resolve())
    result = Result(title=title, source_pdf=sheet_pdf.resolve(),
                    source_pages=list(page_images) if not symbolic else pages,
                    tab_pdf=tab_pdf.resolve(), tab_txt=tab_txt.resolve(),
                    part_pdfs={k: v.resolve() for k, v in part_pdfs.items()},
                    report=report.resolve(), out_dir=out.resolve(), summary=summary, settings=settings)
    progress(5, n_files, n_files, "saved")
    result.save(out / "viewer.json")
    return result


def _read_musicxml(args: argparse.Namespace):
    """Steps 1-2 for a MusicXML file: the notes are already there, so homr isn't needed.
    A PDF with the same name next to it is shown as the sheet music."""
    step(1, 6, "Reading the notes from the MusicXML file")
    try:
        reading = parse_page(args.pdf, 1, 1, 0.0, source="score")
    except Exception as exc:  # noqa: BLE001
        raise PipelineError(f"Can't read {args.pdf.name}: {exc}") from None
    progress(1, 1, 1)
    sheet_pdf = args.pdf.with_suffix(".pdf")
    if sheet_pdf.exists():
        pages = list(range(1, pdf_pages.page_count(sheet_pdf) + 1))
        info(f"sheet music to show alongside: {sheet_pdf.name}")
    else:
        sheet_pdf, pages = args.pdf, []
    step(2, 6, "Reading the notes with homr" + _c("90", "  (not needed: the file already has the notes)"))
    progress(2, 1, 1, "", 0.1)
    return [reading], {}, pages, sheet_pdf


def _read_with_homr(args: argparse.Namespace, out: Path, total_steps: int):
    """Steps 1-2: split the PDF into page images and read each with homr (in parallel)."""
    # 1 SPLIT ---------------------------------------------------------------
    step(1, total_steps, "Splitting the PDF into page images")
    count = pdf_pages.page_count(args.pdf)
    try:
        pages = pdf_pages.parse_page_spec(args.pages, count)
    except ValueError as exc:
        raise PipelineError(f"Pages {args.pages!r}: {exc}") from None
    images = pdf_pages.render_pages(args.pdf, pages, out / "pages", args.dpi, args.refresh)
    progress(1, 1, 1)
    ok(f"{len(images)} page(s) of {count}: {pages[0]}-{pages[-1]}" if len(pages) > 1 else f"page {pages[0]}")

    # 2-3 READ + PARSE -------------------------------------------------------
    step(2, total_steps, "Reading the notes with homr")
    readings, page_images, measure_no, offset = [], {}, 1, 0.0
    jobs = max(1, args.jobs)
    todo = [i for i, im in enumerate(images) if args.refresh or not im.with_suffix(".musicxml").exists()]
    if todo:
        info(f"homr reads {len(todo)} page{'s' if len(todo) != 1 else ''}, "
             f"{min(jobs, len(todo))} at a time" + (f" ({len(images) - len(todo)} saved from before)"
                                                     if len(todo) < len(images) else ""))
    # rough seconds per page: first homr run downloads its models, so it takes longer
    ready = homr_ready()
    per_page = 9.0 if ready else 25.0
    step2_estimate = len(todo) * per_page / min(jobs, max(len(todo), 1)) + len(images) * 0.4
    progress(2, 0, len(images) * 2, "", step2_estimate)

    started_at: dict[int, float] = {}
    threads = max(1, (os.cpu_count() or 4) // min(jobs, max(len(todo), 1)))

    def read(i: int) -> Path:
        started_at[i] = time.time()
        return run_homr(images[i], args.refresh, CANCEL, threads)

    results: dict[int, object] = {}
    pool = ThreadPoolExecutor(max_workers=jobs, thread_name_prefix="homr")
    if True:  # (pool is shut down in the finally below, without waiting if stopped)
        futures = {}
        queue = list(range(len(images)))
        if todo and not ready:
            # homr downloads its models on the very first run: let one page do that alone
            first = todo[0]
            futures[pool.submit(read, first)] = first
            queue.remove(first)
            wait(list(futures))
        for i in queue:
            futures[pool.submit(read, i)] = i
        pending = set(futures)
        done_count, parsed, next_i = 0, 0, 0
        try:
            while next_i < len(images):
                check_cancel()
                # collect whatever homr has finished (in any order) ...
                for f in [f for f in pending if f.done()]:
                    pending.discard(f)
                    i = futures[f]
                    exc = f.exception()
                    if isinstance(exc, HomrCancelled):
                        raise exc
                    results[i] = exc if exc else f.result()
                    done_count += 1
                    progress(2, done_count + parsed, len(images) * 2, f"homr read page {pages[i]}")
                # ... and parse pages strictly in order, so measure numbers carry on correctly
                while next_i in results:
                    i, page, image = next_i, pages[next_i], images[next_i]
                    cached = i not in todo
                    secs = time.time() - started_at.get(i, time.time())
                    print(f"      page {page} ({i + 1}/{len(pages)}){' (cached)' if cached else ''} ...",
                          end="", flush=True)
                    outcome = results[i]
                    next_i += 1
                    parsed += 1
                    progress(2, done_count + parsed, len(images) * 2, f"parsed page {page}")
                    if isinstance(outcome, Exception):  # a cover or text page has no music
                        print(_c("33", f" skipped ({outcome})"))
                        continue
                    try:
                        reading = parse_page(outcome, page, measure_no, offset)
                    except Exception as exc:  # noqa: BLE001
                        print(_c("33", f" skipped ({exc})"))
                        continue
                    if not reading.measures:
                        print(_c("33", " no music found, skipped"))
                        continue
                    readings.append(reading)
                    page_images[page] = image
                    measure_no += len(reading.measures)
                    offset = reading.measures[-1].offset + reading.measures[-1].length
                    print(f" {len(reading.measures)} measures, {len(reading.lines)} voices "
                          + _c("90", f"({0 if cached else secs:.0f}s)"))
                if next_i < len(images) and pending:
                    wait(pending, timeout=0.25, return_when=FIRST_COMPLETED)
        except BaseException:
            CANCEL.set()  # stop the other homr processes too
            raise
        finally:
            pool.shutdown(wait=not CANCEL.is_set(), cancel_futures=True)
    return readings, page_images, pages


def _open_file(path: Path) -> None:
    import subprocess
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        elif os.name == "nt":
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError:
        pass


def build_report(score, title, source, parts, plan, review_log, ai_name, symbolic=False,
                 plan_spec=None) -> str:
    plan_spec = plan_spec or {}
    out = [f"# {title}: sheet2tab report", "", f"Source: {source}", ""]
    out += ["## Lines in the score" if symbolic else "## Lines homr found", "", "```",
            ci.describe_lines(score), "```", ""]
    if plan_spec.get("notes"):
        out += ["## Arranger's notes", ""] + [f"- {n}" for n in plan_spec["notes"]] + [""]
    out += [f"## {ai_name or 'AI'} corrections to homr", ""]
    if symbolic:
        out.append("AI wasRe used for this run (homr's reading on top of Gemini).")
    elif not ai_name:
        out.append("AI was not used for this run (homr's reading on top of Gemini).")
    elif not any(review_log.values()):
        out.append(f"{ai_name} made no corrections.")
    for page, log in review_log.items():
        out.append(f"### Page {page}")
        out += [f"- {line}" for line in log] or ["- no changes"]
        out.append("")
    out += ["", "## Tempo and markings", ""]
    out.append(f"- Tempo: {score.tempo_text or '(no tempo word)'}, "
               f"{f'{score.tempo_bpm:g} BPM' if score.tempo_bpm else 'no BPM'}")
    out.append(f"- Time signature(s): {', '.join(dict.fromkeys(m.time_signature for m in score.measures))}")
    out.append(f"- Key signature: {score.key_signature or 'unknown'}")
    for m in score.markings:
        out.append(f"- m.{m.measure}: {m.kind}{' ' + repr(m.text) if m.text else ''}"
                   f"{' (' + m.line_id + ')' if m.line_id else ''}, "
                   + ("from the score" if m.source == "score" else f"found by {m.source}"))
    out += ["", "## Arrangement", ""]
    for g, pt in zip(plan, parts):
        out.append(f"- **{pt.name}** ({tuning_title(pt.tuning_name)}, {tuning_label(pt.tuning)}): "
                   f"{', '.join(pt.sources or pt.line_ids)}, octave shift {pt.octave_shift:+d}. "
                   f"{g.get('reason', '')}")
    out += ["", "## Fingering warnings", ""]
    for pt in parts:
        if pt.warnings:
            out.append(f"### {pt.name}")
            out += [f"- {w}" for w in pt.warnings] + [""]
    if not any(pt.warnings for pt in parts):
        out.append("None.")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    main()