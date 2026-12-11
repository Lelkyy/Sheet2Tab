"""Step 1 - SPLIT: turn the selected PDF pages into images for homr and the AI."""
from __future__ import annotations

from pathlib import Path

import pymupdf


def page_count(pdf_path: Path) -> int:
    with pymupdf.open(pdf_path) as doc:
        return doc.page_count


def parse_page_spec(spec: str | None, total: int) -> list[int]:
    """'7-10,12' -> [7, 8, 9, 10, 12] (1-based). None means every page."""
    if not spec:
        return list(range(1, total + 1))
    pages: list[int] = []
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            start, end = (int(x) for x in chunk.split("-", 1))
            pages.extend(range(start, end + 1))
        else:
            pages.append(int(chunk))
    bad = [p for p in pages if not 1 <= p <= total]
    if bad:
        raise ValueError(f"Page(s) {bad} don't exist; the PDF has {total} pages")
    return list(dict.fromkeys(pages))  # keep order, drop duplicates


def render_pages(pdf_path: Path, pages: list[int], out_dir: Path, dpi: int = 200,
                 refresh: bool = False) -> list[Path]:
    """Save each page as a PNG (page-007.png, ...) and return the paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    with pymupdf.open(pdf_path) as doc:
        for number in pages:
            path = out_dir / f"page-{number:03d}.png"
            if refresh or not path.exists():
                doc[number - 1].get_pixmap(dpi=dpi, alpha=False).save(path)
            paths.append(path)
    return paths
