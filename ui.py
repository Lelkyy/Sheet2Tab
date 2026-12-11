"""sheet2tab window (PyQt5): pick a PDF, run the pipeline, and see the sheet music and
the finished tab side by side.

    python ui.py                       open the app
    python ui.py contrapunctus-xiv     open the app on a finished run (a folder in output/)

sheet2tab.py also opens this window at the end of a console run (unless --no-ui).
"""
from __future__ import annotations

import atexit
import os
import re
import shutil
import tempfile
import subprocess
import sys
import time
import traceback
from collections import OrderedDict
from pathlib import Path

import pymupdf
from PyQt5.QtCore import QObject, QRect, QSize, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import (QColor, QDesktopServices, QFont, QFontDatabase, QIcon, QImage, QKeySequence,
                         QPainter, QPalette, QPixmap)
from PyQt5.QtWidgets import (QAbstractItemView, QAction, QApplication, QCheckBox, QComboBox, QFileDialog,
                             QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
                             QMenu, QProgressBar, QPushButton, QScrollArea, QShortcut, QSizePolicy,
                             QSpinBox,
                             QSplitter, QStackedWidget, QStyleFactory, QTabWidget, QTextBrowser,
                             QVBoxLayout, QWidget)

from models import Result

HERE = Path(__file__).resolve().parent
OUTPUT_DIR = HERE / "output"   # only for runs made with the console program

# The window works in a temporary folder that is deleted when it closes: nothing is kept
# unless you press Save.
SESSION_DIR = Path(tempfile.mkdtemp(prefix="sheet2tab-")).resolve()  # /var -> /private/var on macOS


def cleanup_session() -> None:
    shutil.rmtree(SESSION_DIR, ignore_errors=True)


atexit.register(cleanup_session)

# ---------------------------------------------------------------- theme

# "rosewood and brass": a deep plum sidebar, warm paper, a coral-to-rose accent
ACCENT = "#f0573f"           # coral
ACCENT_2 = "#e23d6d"         # rose (gradient end)
ACCENT_HOVER = "#d8452e"
ACCENT_SOFT = "#fff0eb"
SIDEBAR = "#1c1527"
SIDEBAR_END = "#130e1b"
SIDEBAR_FIELD = "#2a2138"
SIDEBAR_BORDER = "#3d3150"
SIDEBAR_TEXT = "#f4eff8"
SIDEBAR_MUTED = "#a598b8"
SIDEBAR_SECTION = "#ff9a7d"
BG = "#f6f2ec"
CARD = "#ffffff"
BORDER = "#ebe3d8"
TEXT = "#241c2c"
MUTED = "#7c7184"
GREEN = "#12a38a"            # teal-green: finished steps
RED = "#e5484d"
AMBER = "#e0951a"
PENDING = "#d6cec4"
PAPER_SHADOW = QColor(60, 30, 20, 30)
GRADIENT = f"qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT_2})"
GRADIENT_HOVER = f"qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT_HOVER}, stop:1 #c9305c)"

# chip colours by what the chip says: (background, text)
CHIP_COLORS = {
    "guitar": ("#ffe7df", "#b2381c"),
    "measure": ("#dcf4ef", "#0d6e60"),
    "bpm": ("#ece6ff", "#5a3fd0"),
    "fix": ("#e0f5e6", "#18794e"),
    "homr": ("#efeaf2", "#5f5569"),
}

STYLE = f"""
QMainWindow, QWidget#content {{ background: {BG}; }}
QWidget {{ color: {TEXT}; font-size: 13px; }}
QLabel#muted {{ color: {MUTED}; }}
QToolTip {{ background: {SIDEBAR}; color: {SIDEBAR_TEXT}; border: 1px solid {SIDEBAR_BORDER}; padding: 4px 6px; }}

/* sidebar */
QWidget#sidebarRoot {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {SIDEBAR}, stop:1 {SIDEBAR_END}); }}
QWidget#sidebar {{ background: transparent; }}
QWidget#sidebar QLabel {{ color: {SIDEBAR_TEXT}; background: transparent; }}
QWidget#sidebar QLabel#brand {{ font-size: 20px; font-weight: 800; }}
QWidget#sidebar QLabel#logo {{ background: {GRADIENT}; color: white; border-radius: 10px;
                               font-size: 19px; font-weight: 700; }}
QWidget#sidebar QLabel#tagline, QWidget#sidebar QLabel#hint {{ color: {SIDEBAR_MUTED}; font-size: 12px; }}
QWidget#sidebar QLabel#section {{ color: {SIDEBAR_SECTION}; font-size: 11px; font-weight: 800;
                                   letter-spacing: 1.5px; padding-top: 12px; }}
QWidget#sidebar QLineEdit, QWidget#sidebar QSpinBox, QWidget#sidebar QComboBox {{
    background: {SIDEBAR_FIELD}; color: {SIDEBAR_TEXT}; border: 1px solid {SIDEBAR_BORDER};
    border-radius: 7px; padding: 5px 8px; selection-background-color: {ACCENT}; }}
QWidget#sidebar QLineEdit:hover, QWidget#sidebar QSpinBox:hover, QWidget#sidebar QComboBox:hover {{
    border-color: #55466b; }}
QWidget#sidebar QLineEdit:focus, QWidget#sidebar QSpinBox:focus, QWidget#sidebar QComboBox:focus {{
    border-color: {ACCENT}; background: #31263f; }}
QWidget#sidebar QLineEdit:disabled, QWidget#sidebar QSpinBox:disabled, QWidget#sidebar QComboBox:disabled {{
    color: #645a73; background: #221a2d; }}
QWidget#sidebar QComboBox::drop-down {{ border: none; width: 20px; }}
QWidget#sidebar QComboBox QAbstractItemView {{ background: {SIDEBAR_FIELD}; color: {SIDEBAR_TEXT};
    selection-background-color: {ACCENT}; border: 1px solid {SIDEBAR_BORDER}; }}
QWidget#sidebar QCheckBox {{ color: {SIDEBAR_TEXT}; spacing: 8px; background: transparent; }}
QWidget#sidebar QCheckBox::indicator {{ width: 15px; height: 15px; border-radius: 4px;
    border: 1px solid #5a4c70; background: {SIDEBAR_FIELD}; }}
QWidget#sidebar QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QWidget#sidebar QPushButton#ghost {{ background: {SIDEBAR_FIELD}; color: {SIDEBAR_TEXT};
    border: 1px solid {SIDEBAR_BORDER}; border-radius: 7px; padding: 5px 10px; }}
QWidget#sidebar QPushButton#ghost:hover {{ border-color: {ACCENT}; color: white; }}
QWidget#sidebar QListWidget {{ background: transparent; border: none; color: {SIDEBAR_TEXT}; outline: 0; }}
QWidget#sidebar QListWidget::item {{ padding: 7px 8px; border-radius: 7px; border-left: 3px solid transparent; }}
QWidget#sidebar QListWidget::item:hover {{ background: {SIDEBAR_FIELD}; }}
QWidget#sidebar QListWidget::item:selected {{ background: #3a2537; color: white; border-left: 3px solid {ACCENT}; }}
QScrollArea#sidebarScroll {{ background: transparent; border: none; }}
QWidget#sidebar QPushButton#advToggle {{ background: transparent; border: none; color: {SIDEBAR_MUTED};
    text-align: left; padding: 6px 0; font-weight: 700; }}
QWidget#sidebar QPushButton#advToggle:hover {{ color: {SIDEBAR_TEXT}; }}
QWidget#sidebar QPushButton#advToggle:checked {{ color: {SIDEBAR_SECTION}; }}

QPushButton#primary {{ background: {GRADIENT}; color: white; border: none; border-radius: 9px;
    padding: 11px 14px; font-weight: 700; font-size: 14px; }}
QPushButton#primary:hover {{ background: {GRADIENT_HOVER}; }}
QPushButton#primary:disabled {{ background: #3b2f45; color: #9a8daa; }}

/* content */
QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; }}
QPushButton {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 7px; padding: 6px 12px; }}
QPushButton:hover {{ background: {ACCENT_SOFT}; border-color: #f6c3b5; color: #b2381c; }}
QPushButton:disabled {{ color: #c4bbb0; }}
QPushButton#nav {{ padding: 2px 8px; font-size: 15px; min-width: 18px; }}
QPushButton#accent {{ background: {GRADIENT}; color: white; border: none; font-weight: 700; }}
QPushButton#accent:hover {{ background: {GRADIENT_HOVER}; color: white; }}
QLabel#chip {{ border-radius: 10px; font-size: 12px; font-weight: 600; }}
QLabel#title {{ font-size: 21px; font-weight: 800; }}
QLabel#cardTitle {{ font-weight: 700; }}
QLabel#cardTitle, QLabel#accentBar {{ background: transparent; }}
QComboBox {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 7px; padding: 4px 8px; }}
QComboBox:hover {{ border-color: #f6c3b5; }}
QComboBox QAbstractItemView {{ background: {CARD}; selection-background-color: {ACCENT_SOFT};
    selection-color: #b2381c; border: 1px solid {BORDER}; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; padding: 6px 14px; color: {MUTED}; border: none;
    border-bottom: 3px solid transparent; font-weight: 600; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {ACCENT}; border-bottom: 3px solid {ACCENT}; }}
QPlainTextEdit#log {{ background: #1a1422; color: #ddd3e6; border: none; border-radius: 9px; padding: 8px;
    selection-background-color: {ACCENT}; }}
QPlainTextEdit#tabtext, QTextBrowser {{ background: {CARD}; border: none; padding: 10px; }}
QSplitter::handle {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #ddd2c4; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #c9b9a6; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #ddd2c4; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
"""


def chip_colors(text: str) -> tuple[str, str]:
    t = text.lower()
    for key in ("guitar", "measure", "bpm", "fix", "homr", "musicxml"):
        if key in t:
            return CHIP_COLORS["fix" if key == "musicxml" else key]
    return CHIP_COLORS["homr"]


_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def plain(text: str) -> str:
    return _ANSI.sub("", text)


def mono_font(size: int = 12) -> QFont:
    font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    font.setPointSize(size)
    return font


REPORT_CSS = f"""
h1 {{ font-size: 18px; font-weight: 700; margin: 2px 0 6px 0; }}
h2 {{ font-size: 15px; font-weight: 700; margin: 16px 0 4px 0; }}
h1 {{ color: {TEXT}; }}
h2 {{ color: {ACCENT}; }}
h3 {{ font-size: 13px; font-weight: 700; margin: 10px 0 2px 0; color: #5a3fd0; }}
p {{ margin: 3px 0; }}
ul {{ margin: 2px 0 2px -12px; }}
li {{ margin: 1px 0; }}
pre {{ white-space: pre-wrap; background: {BG}; font-family: Menlo, Consolas, monospace; font-size: 12px; padding: 8px; }}
code {{ font-family: Menlo, Consolas, monospace; }}
"""


def report_html(md: str) -> str:
    """report.md uses only headings, bullet lists, code blocks and **bold**; turn that into HTML."""
    import html

    def inline(text: str) -> str:
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(text))

    out, in_list, in_code = [f"<style>{REPORT_CSS}</style>"], False, False
    for line in md.splitlines():
        if line.startswith("```"):
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append("</pre>" if in_code else "<pre>")
            in_code = not in_code
            continue
        if in_code:
            out.append(html.escape(line))
            continue
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(line[2:])}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        heading = re.match(r"(#{1,3}) (.*)", line)
        if heading:
            n = len(heading.group(1))
            out.append(f"<h{n}>{inline(heading.group(2))}</h{n}>")
        elif line.strip():
            out.append(f"<p>{inline(line)}</p>")
    if in_list:
        out.append("</ul>")
    if in_code:
        out.append("</pre>")
    return "\n".join(out)


def _arrow_icons() -> dict[str, str]:
    """Qt style sheets need a file for the combo box arrow; write two tiny SVGs once."""
    folder = SESSION_DIR / "ui"
    folder.mkdir(exist_ok=True)
    paths = {}
    for name, color in (("light", SIDEBAR_MUTED), ("dark", MUTED)):
        path = folder / f"arrow-{name}.svg"
        path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6" viewBox="0 0 10 6">'
                        f'<path d="M1 1l4 4 4-4" fill="none" stroke="{color}" stroke-width="1.6" '
                        f'stroke-linecap="round" stroke-linejoin="round"/></svg>')
        paths[name] = path.as_posix()
    check = folder / "check.svg"
    check.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
                     '<path d="M2.5 6.2l2.3 2.3 4.7-5" fill="none" stroke="white" stroke-width="1.9" '
                     'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    paths["check"] = check.as_posix()
    return paths


def open_path(path: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def card() -> QFrame:
    frame = QFrame()
    frame.setObjectName("card")
    return frame


def label(text: str, name: str | None = None) -> QLabel:
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    return w


# ---------------------------------------------------------------- PDF viewer


class _Pages(QWidget):
    """Draws the pages of a PDF one under the other, rendering only what is on screen."""
    MARGIN, GAP = 18, 18

    def __init__(self, scroll: QScrollArea):
        super().__init__()
        self.scroll = scroll
        self.doc: pymupdf.Document | None = None
        self.pages: list[int] = []
        self.sizes: list[tuple[float, float]] = []
        self.rects: list[QRect] = []
        self.zoom = 1.0
        self.message = ""
        self.cache: OrderedDict[tuple[int, int], QPixmap] = OrderedDict()

    def set_document(self, path: Path, pages: list[int] | None) -> None:
        if self.doc is not None:
            self.doc.close()
        self.doc = pymupdf.open(str(path))
        n = self.doc.page_count
        wanted = [p - 1 for p in pages if 1 <= p <= n] if pages else []
        self.pages = wanted or list(range(n))
        self.sizes = [(self.doc[i].rect.width, self.doc[i].rect.height) for i in self.pages]
        self.cache.clear()
        self.relayout()

    def clear(self, message: str = "") -> None:
        if self.doc is not None:
            self.doc.close()
        self.message = message
        self.doc, self.pages, self.sizes, self.rects = None, [], [], []
        self.cache.clear()
        self.relayout()

    def relayout(self) -> None:
        view_w = self.scroll.viewport().width()
        fit = max(view_w - 2 * self.MARGIN, 200)
        self.rects, y, widest = [], self.MARGIN, 0
        for w, h in self.sizes:
            pw = int(fit * self.zoom)
            ph = int(pw * h / w)
            x = max(self.MARGIN, (view_w - pw) // 2)
            self.rects.append(QRect(x, y, pw, ph))
            y += ph + self.GAP
            widest = max(widest, x + pw + self.MARGIN)
        height = y - self.GAP + self.MARGIN if self.sizes else self.scroll.viewport().height()
        self.setFixedSize(max(widest, view_w), max(height, 1))
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(event.rect(), QColor(BG))
        if not self.rects and self.message:
            p.setPen(QColor(MUTED))
            area = self.scroll.viewport().rect().adjusted(24, 24, -24, -24)
            p.drawText(area, Qt.AlignCenter | Qt.TextWordWrap, self.message)
        for i, r in enumerate(self.rects):
            if not r.intersects(event.rect()):
                continue
            p.fillRect(r.translated(0, 2).adjusted(-1, 0, 1, 1), PAPER_SHADOW)
            try:
                p.drawPixmap(r, self._pixmap(i, r.width()))
            except (IndexError, RuntimeError, ValueError):  # the PDF changed on disk while open
                p.fillRect(r, QColor("#ffffff"))

    def _pixmap(self, i: int, width: int) -> QPixmap:
        dpr = self.devicePixelRatioF()
        px = max(int(width * dpr), 1)
        key = (i, px)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        page = self.doc[self.pages[i]]
        scale = px / page.rect.width
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        qp = QPixmap.fromImage(img)
        qp.setDevicePixelRatio(dpr)
        self.cache[key] = qp
        while len(self.cache) > 12:
            self.cache.popitem(last=False)
        return qp


class _Scroll(QScrollArea):
    resized = pyqtSignal()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.resized.emit()


class PdfView(QFrame):
    """A card with a title bar, page arrows, zoom and a scrolling stack of PDF pages."""

    def __init__(self, title: str, extra: QWidget | None = None):
        super().__init__()
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(14, 10, 10, 10)
        if title:
            bar.addWidget(label(title, "cardTitle"))
            bar.addSpacing(8)
        if extra is not None:
            bar.addWidget(extra)
        bar.addStretch(1)
        self.zoom_out = self._nav("−", "Zoom out", lambda: self.set_zoom(self.pages.zoom / 1.2))
        self.zoom_fit = self._nav("Fit", "Fit to width", lambda: self.set_zoom(1.0))
        self.zoom_in = self._nav("+", "Zoom in", lambda: self.set_zoom(self.pages.zoom * 1.2))
        for b in (self.zoom_out, self.zoom_fit, self.zoom_in):
            bar.addWidget(b)
        bar.addSpacing(6)
        self.prev = self._nav("‹", "Previous page", lambda: self.go(-1))
        self.page_label = label("", "muted")
        self.page_label.setMinimumWidth(64)
        self.page_label.setAlignment(Qt.AlignCenter)
        self.next = self._nav("›", "Next page", lambda: self.go(1))
        for w in (self.prev, self.page_label, self.next):
            bar.addWidget(w)
        outer.addLayout(bar)

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {BORDER};")
        outer.addWidget(line)

        self.scroll = _Scroll()
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(False)
        self.scroll.setStyleSheet(f"QScrollArea {{ background: {BG}; border-bottom-left-radius: 10px;"
                                  "border-bottom-right-radius: 10px; }")
        self.pages = _Pages(self.scroll)
        self.scroll.setWidget(self.pages)
        self.scroll.resized.connect(self._relayout)
        self.scroll.verticalScrollBar().valueChanged.connect(self._update_label)
        outer.addWidget(self.scroll, 1)
        self._update_label()

    def _nav(self, text: str, tip: str, slot) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("nav")
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def load(self, path: Path, pages: list[int] | None = None) -> None:
        self.pages.set_document(path, pages)
        self.scroll.verticalScrollBar().setValue(0)
        self._update_label()

    def clear(self, message: str = "") -> None:
        self.pages.clear(message)
        self._update_label()

    def set_zoom(self, zoom: float) -> None:
        bar = self.scroll.verticalScrollBar()
        ratio = bar.value() / max(bar.maximum(), 1)
        self.pages.zoom = max(0.4, min(zoom, 4.0))
        self.pages.relayout()
        bar.setValue(int(ratio * bar.maximum()))

    def _relayout(self) -> None:
        self.set_zoom(self.pages.zoom)

    def current(self) -> int:
        rects = self.pages.rects
        if not rects:
            return 0
        probe = self.scroll.verticalScrollBar().value() + self.scroll.viewport().height() // 3
        for i, r in enumerate(rects):
            if r.bottom() + self.pages.GAP >= probe:
                return i
        return len(rects) - 1

    def go(self, step: int) -> None:
        rects = self.pages.rects
        if rects:
            i = max(0, min(len(rects) - 1, self.current() + step))
            self.scroll.verticalScrollBar().setValue(rects[i].top() - self.pages.MARGIN)

    def _update_label(self) -> None:
        n = len(self.pages.rects)
        if not n:
            self.page_label.setText("")
        else:
            i = self.current()
            if self.pages.pages == list(range(self.pages.doc.page_count)):
                self.page_label.setText(f"{i + 1} / {n}")
            else:  # a selection of the PDF's pages: show the real page number too
                self.page_label.setText(f"p. {self.pages.pages[i] + 1}  ({i + 1}/{n})")
        self.prev.setEnabled(n > 0 and self.current() > 0)
        self.next.setEnabled(n > 0 and self.current() < n - 1)


# ---------------------------------------------------------------- running the pipeline


class _Stream:
    """Stands in for sys.stdout while the pipeline runs: sends text to the window
    (and still to the terminal, if there is one)."""

    def __init__(self, emit, echo):
        self.emit, self.echo = emit, echo

    def write(self, text: str) -> int:
        if text:
            self.emit(text)
            if self.echo is not None:
                try:
                    self.echo.write(text)
                except Exception:  # noqa: BLE001
                    pass
        return len(text)

    def flush(self) -> None:
        if self.echo is not None:
            try:
                self.echo.flush()
            except Exception:  # noqa: BLE001
                pass

    def isatty(self) -> bool:
        return False


class Worker(QObject):
    step = pyqtSignal(int, int, str)
    progress = pyqtSignal(int, float, float, str, object)   # step, done, total, label, estimate
    text = pyqtSignal(str)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, args):
        super().__init__()
        self.args = args

    def run(self) -> None:
        import sheet2tab
        old = sys.stdout
        sys.stdout = _Stream(self.text.emit, old)
        try:
            self.done.emit(sheet2tab.run(self.args, on_step=self.step.emit,
                                         on_progress=lambda *a: self.progress.emit(*a)))
        except sheet2tab.PipelineError as exc:
            self.failed.emit(str(exc))
        except SystemExit as exc:
            self.failed.emit(str(exc.code))
        except Exception as exc:  # noqa: BLE001
            self.text.emit("\n" + traceback.format_exc())
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            sys.stdout = old


STEPS = [
    ("Split", "PDF pages → images"),
    ("Read", "homr reads the notes"),
    ("Check & arrange", "Gemini checks the reading, picks guitar parts"),
    ("Frets", "choose a string and fret for every note"),
    ("Draw", "engrave the tab PDF, parts, text tab, report"),
    ("Done", ""),
]
SPINNER = "◐◓◑◒"


class StepRow(QWidget):
    def __init__(self, n: int, name: str, desc: str):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 6, 0, 6)
        self.dot = QLabel()
        self.dot.setFixedSize(26, 26)
        self.dot.setAlignment(Qt.AlignCenter)
        row.addWidget(self.dot)
        row.addSpacing(8)
        text = QVBoxLayout()
        text.setSpacing(1)
        self.name = label(name)
        self.name.setStyleSheet("font-weight: 600;")
        self.detail = label(desc, "muted")
        self.detail.setWordWrap(True)
        text.addWidget(self.name)
        text.addWidget(self.detail)
        row.addLayout(text, 1)
        self.time = label("", "muted")
        row.addWidget(self.time)
        self.n = n
        self.set_state("pending")

    def set_state(self, state: str, spin: str = "") -> None:
        self.state = state
        color, mark, fg = {"pending": (PENDING, str(self.n), "white"),
                           "running": (GRADIENT, spin or SPINNER[0], "white"),
                           "done": (GREEN, "✓", "white"),
                           "failed": (RED, "✕", "white"),
                           "warning": (AMBER, "!", "white"),
                           "skipped": (PENDING, "–", "white")}[state]
        self.dot.setText(mark)
        self.dot.setStyleSheet(f"background: {color}; color: {fg}; border-radius: 13px;"
                               "font-weight: 700; font-size: 12px;")
        self.name.setStyleSheet(f"font-weight: 600; color: {MUTED if state == 'pending' else TEXT};")


class ProgressPage(QWidget):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(14)
        self.title = label("Converting…", "title")
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.subtitle = label("", "muted")
        lay.addWidget(self.title)
        lay.addWidget(self.subtitle)

        # loading bar card: big percentage, what is happening, time left, Stop
        bar_card = card()
        bc = QVBoxLayout(bar_card)
        bc.setContentsMargins(20, 14, 20, 16)
        bc.setSpacing(10)
        top = QHBoxLayout()
        self.percent = label("0%")
        self.percent.setStyleSheet(f"font-size: 30px; font-weight: 800; color: {ACCENT};")
        self.percent.setMinimumWidth(92)
        top.addWidget(self.percent)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.status = label("Starting…")
        self.status.setStyleSheet("font-weight: 600;")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.eta = label("", "muted")
        words.addWidget(self.status)
        words.addWidget(self.eta)
        top.addLayout(words, 1)
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setToolTip("Stop after the current homr page / Gemini answer (Esc)")
        top.addWidget(self.stop_btn, 0, Qt.AlignVCenter)
        bc.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(12)
        self._bar_style(GRADIENT)
        bc.addWidget(self.bar)
        lay.addWidget(bar_card)

        body = QHBoxLayout()
        body.setSpacing(16)
        steps_card = card()
        steps_card.setFixedWidth(340)
        sl = QVBoxLayout(steps_card)
        sl.setContentsMargins(18, 14, 18, 14)
        self.rows = [StepRow(i, name, desc) for i, (name, desc) in enumerate(STEPS, start=1)]
        for r in self.rows:
            sl.addWidget(r)
        sl.addStretch(1)
        self.error = label("")
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color: {RED}; font-weight: 600;")
        self.error.hide()
        sl.addWidget(self.error)
        body.addWidget(steps_card)

        log_card = card()
        ll = QVBoxLayout(log_card)
        ll.setContentsMargins(12, 10, 12, 12)
        ll.addWidget(label("Log", "cardTitle"))
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setFont(mono_font(11))
        self.log.setLineWrapMode(QPlainTextEdit.NoWrap)
        ll.addWidget(self.log, 1)
        body.addWidget(log_card, 1)
        lay.addLayout(body, 1)

        self.current = 0
        self.started = 0.0
        self.step_started = 0.0
        self.tick = 0
        self.shown = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    percent_changed = pyqtSignal(int)

    def _bar_style(self, chunk: str) -> None:
        self.bar.setStyleSheet(f"QProgressBar {{ background: #efe7dd; border: none; border-radius: 6px; }}"
                               f"QProgressBar::chunk {{ background: {chunk}; border-radius: 6px; }}")

    # expected seconds per step, refined by the pipeline's own estimates as it goes
    DEFAULT_EST = {1: 0.5, 2: 6.0, 3: 1.0, 4: 1.0, 5: 2.0, 6: 0.0}

    def on_progress(self, step: int, done: float, total: float, label_text: str, estimate) -> None:
        if estimate is not None:
            self.est[step] = max(float(estimate), 0.2)
        self.units[step] = (done, total)
        self.unit_time[step] = time.time()
        if label_text and step == self.current:
            self.status.setText(f"{STEPS[step - 1][0]}  ·  {label_text}")

    def _fraction(self) -> float:
        """Overall progress 0-1: finished steps by their expected time, plus the running step.
        Inside a step the bar creeps towards the next checkpoint while waiting (homr page,
        Gemini answer), so it never sits still, but never passes a checkpoint it hasn't reached."""
        now, n = time.time(), self.current
        total = sum(self.est.values()) or 1.0
        before = sum(self.est[k] for k in self.est if k < n)
        done, units = self.units.get(n, (0.0, 1.0))
        frac = done / units
        if done < units:
            # time-based creep: how far through its expected time the step is, held back
            # at 92% until the step really finishes (work runs in parallel, so checkpoints
            # arrive in bursts rather than evenly)
            by_time = (now - (self.step_started or now)) / max(self.est.get(n, 1.0), 0.2)
            frac = max(frac, min(by_time, 0.92))
        return min(1.0, (before + self.est.get(n, 0.0) * min(frac, 1.0)) / total)

    @staticmethod
    def _clock(seconds: float) -> str:
        seconds = int(round(seconds))
        return f"{seconds // 60}:{seconds % 60:02d}"

    def start(self, title: str, subtitle: str, use_ai: bool) -> None:
        self.est = dict(self.DEFAULT_EST)
        if use_ai:
            self.est[3] = 25.0
        self.units: dict[int, tuple[float, float]] = {}
        self.unit_time: dict[int, float] = {}
        self.shown = 0.0
        self.bar.setValue(0)
        self._bar_style(GRADIENT)
        self.percent.setText("0%")
        self.percent.setStyleSheet(f"font-size: 30px; font-weight: 800; color: {ACCENT};")
        self.status.setText("Starting…")
        self.eta.setText("")
        self.stop_btn.setEnabled(True)
        self.stop_btn.setText("Stop")
        self.stop_btn.show()
        self.title.setText(f"Converting {title}")
        self.subtitle.setText(subtitle)
        self.log.clear()
        self.error.hide()
        for r, (_, desc) in zip(self.rows, STEPS):
            r.set_state("pending")
            r.detail.setText(desc)
            r.time.setText("")
        if not use_ai:
            self.rows[2].detail.setText("no AI: homr's reading is used as-is")
        self.current = 0
        self.warned: set[int] = set()
        self.started = time.time()
        self.timer.start(150)

    def _close_step(self, n: int, now: float) -> None:
        row = self.rows[n - 1]
        row.set_state("warning" if n in self.warned else "done")
        row.time.setText(f"{now - self.step_started:.0f}s")

    def on_step(self, n: int, total: int, text: str) -> None:
        now = time.time()
        if 1 <= self.current <= len(self.rows):
            self._close_step(self.current, now)
        if 1 <= self.current <= len(self.rows):
            d, u = self.units.get(self.current, (1.0, 1.0))
            self.units[self.current] = (u, u)  # a finished step counts in full
        self.current = n
        self.step_started = now
        if 1 <= n <= len(self.rows):
            self.rows[n - 1].set_state("running")
            self.status.setText(STEPS[n - 1][0] + ("  ·  " + STEPS[n - 1][1] if STEPS[n - 1][1] else ""))

    _LOG_RULES = [
        (re.compile(r"\[\d+/\d+\][^\n]*"), "#ff9a7d", True),            # step headings
        (re.compile(r"✓"), "#3fd0b1", True),                             # results
        (re.compile(r"(?m)^\s*![^\n]*"), "#f5b443", False),               # warnings
        (re.compile(r"(failed|skipped) \([^\n]*|[^\n]*retrying in[^\n]*"), "#f5b443", False),
        (re.compile(r"\(cached\)|\(\d+s\)"), "#8f82a0", False),            # quiet details
        (re.compile(r"Traceback[\s\S]*"), "#ff7a7a", False),
    ]

    def _append_coloured(self, text: str) -> None:
        from PyQt5.QtGui import QTextCharFormat
        spans = []
        for rx, color, bold in self._LOG_RULES:
            for m in rx.finditer(text):
                if not any(m.start() < e and s < m.end() for s, e, *_ in spans):
                    spans.append((m.start(), m.end(), color, bold))
        spans.sort()
        cursor = self.log.textCursor()
        cursor.movePosition(cursor.End)
        plain_fmt = QTextCharFormat()
        plain_fmt.setForeground(QColor("#ddd3e6"))
        pos = 0
        for start, end, color, bold in spans:
            if start > pos:
                cursor.insertText(text[pos:start], plain_fmt)
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            if bold:
                fmt.setFontWeight(QFont.Bold)
            cursor.insertText(text[start:end], fmt)
            pos = end
        if pos < len(text):
            cursor.insertText(text[pos:], plain_fmt)
        self.log.setTextCursor(cursor)

    def on_text(self, text: str) -> None:
        text = plain(text)
        self._append_coloured(text)
        self.log.ensureCursorVisible()
        # the step's detail line follows the log: live progress, then the latest "✓" result;
        # "!" lines and failures turn the step amber instead of green
        if 1 <= self.current < len(self.rows):
            for line in text.splitlines():
                line = line.strip()
                row = self.rows[self.current - 1]
                if not line or line.startswith("Google says"):
                    continue
                if "retrying in" in line:
                    row.detail.setText(f"Gemini {line}")
                    continue
                if " failed (" in line or line.startswith("failed ("):
                    self.warned.add(self.current)
                    row.detail.setText(line[:140])
                    continue
                if line.startswith(("page ", "reviewing page", "arranging parts")):
                    row.detail.setText(line.rstrip(". "))
                    continue
                if line.startswith("!"):
                    self.warned.add(self.current)
                elif self.current in self.warned:
                    continue  # keep the warning visible, not the next "✓" line
                line = line.replace("set one with --bpm", "set Tempo on the left")
                if line.startswith(("✓", "!")) and len(line) > 2:
                    detail = line[1:].strip()
                    if self.current == 5:  # file paths: show the tab PDF's name and size
                        if "-tab.pdf" not in detail:
                            continue
                        name, _, rest = detail.partition("  (")
                        detail = f"{Path(name).name}  ({rest}" if rest else Path(name).name
                    self.rows[self.current - 1].detail.setText(detail[:140])

    def finish(self, ok: bool, message: str = "") -> None:
        self.timer.stop()
        total = time.time() - self.started
        self.stop_btn.hide()
        if ok:
            self.bar.setValue(1000)
            self.percent.setText("100%")
            self.percent_changed.emit(100)
            self.status.setText("Done")
            self.eta.setText(f"took {self._clock(total)}")
        else:
            stopped = message.strip().rstrip(".").lower() == "stopped"
            self._bar_style(AMBER if stopped else RED)
            self.percent.setStyleSheet(f"font-size: 30px; font-weight: 800; color: {AMBER if stopped else RED};")
            self.status.setText("Stopped" if stopped else "Something went wrong")
            self.eta.setText(f"after {self._clock(total)}")
        if ok:
            for n, r in enumerate(self.rows, start=1):
                if r.state not in ("done", "warning"):
                    r.set_state("warning" if n in self.warned else "done")
            self.rows[-1].detail.setText(f"finished in {total:.0f}s"
                                         + ("  ·  check the amber steps" if self.warned else ""))
        else:
            if 1 <= self.current <= len(self.rows):
                self.rows[self.current - 1].set_state("warning" if stopped else "failed")
            self.error.setStyleSheet(f"color: {AMBER if stopped else RED}; font-weight: 600;")
            self.error.setText("Stopped. Pages homr already finished are saved, so the next run "
                               "picks up from there." if stopped else message)
            self.error.show()
            self.title.setText("Conversion stopped")

    def _tick(self) -> None:
        self.tick += 1
        frac = self._fraction()
        self.shown = max(self.shown, frac)            # never go backwards
        self.bar.setValue(int(self.shown * 1000))
        pct = int(self.shown * 100)
        if self.percent.text() != f"{pct}%":
            self.percent.setText(f"{pct}%")
            self.percent_changed.emit(pct)
        elapsed = time.time() - self.started
        if self.shown > 0.12 and elapsed > 5:
            left = elapsed * (1 - self.shown) / self.shown
            left_text = ("less than 10 s left" if left < 10 else f"about {int(left // 5 * 5)} s left"
                         if left < 60 else f"about {left / 60:.0f} min left")
            self.eta.setText(f"{self._clock(elapsed)} so far  ·  {left_text}")
        else:
            self.eta.setText(f"{self._clock(elapsed)} so far  ·  estimating…")
        if 1 <= self.current <= len(self.rows):
            row = self.rows[self.current - 1]
            if row.state == "running":
                row.set_state("running", SPINNER[self.tick % len(SPINNER)])
                row.time.setText(f"{time.time() - self.step_started:.0f}s")


# ---------------------------------------------------------------- result page


MENU_STYLE = (f"QMenu {{ background: {CARD}; border: 1px solid {BORDER}; padding: 6px; }}"
              f"QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}"
              f"QMenu::item:selected {{ background: {ACCENT_SOFT}; color: #b2381c; }}"
              f"QMenu::item:disabled {{ color: {MUTED}; }}"
              f"QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}")


class ResultPage(QWidget):
    new_requested = pyqtSignal()
    saved = pyqtSignal(str)   # where something was saved
    regenerate_requested = pyqtSignal(str)   # "redraw" | "gemini" | "scratch"

    def __init__(self):
        super().__init__()
        self.result: Result | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(12)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.title = label("", "title")
        self.source = label("", "muted")
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        head.addWidget(self.title, 1)
        sub = QHBoxLayout()
        sub.setSpacing(6)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        sub.addLayout(self.chips)
        sub.addSpacing(8)
        self.source.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        sub.addWidget(self.source, 1)
        self.save_btn = QPushButton("Save  ▾")
        self.save_btn.setObjectName("accent")
        self.save_menu = QMenu(self.save_btn)
        self.save_btn.setMenu(self.save_menu)
        self.save_btn.setStyleSheet("QPushButton::menu-indicator { width: 0; }")
        new = QPushButton("New conversion")
        new.clicked.connect(self.new_requested.emit)
        regen = QPushButton("Regenerate  ▾")
        menu = QMenu(regen)
        menu.setToolTipsVisible(True)
        menu.setStyleSheet(MENU_STYLE)
        self.save_menu.setStyleSheet(MENU_STYLE)
        for mode, text, tip in (
                ("redraw", "Redraw with the current settings     ⌘R",
                 "Keeps homr's reading and Gemini's checks. Quick: use it after changing guitars, "
                 "tuning, tempo, highest fret or measures."),
                ("gemini", "Ask Gemini to check again",
                 "Keeps homr's reading; Gemini looks at every page again and re-arranges the parts."),
                ("scratch", "Start over (homr re-reads every page)",
                 "Throws away saved readings: homr reads every page again, then Gemini checks it.")):
            if mode == "scratch":
                menu.addSeparator()
            act = QAction(text, menu)
            act.setToolTip(tip)
            act.triggered.connect(lambda _=False, m=mode: self.regenerate_requested.emit(m))
            menu.addAction(act)
        regen.setMenu(menu)
        regen.setStyleSheet("QPushButton::menu-indicator { width: 0; }")
        for b in (new, regen, self.save_btn):
            b.setCursor(Qt.PointingHandCursor)
            head.addWidget(b)
        lay.addLayout(head)
        lay.addLayout(sub)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(12)
        self.sheet = PdfView("Sheet music")
        split.addWidget(self.sheet)

        self.part_box = QComboBox()
        self.part_box.currentIndexChanged.connect(self._pick_part)
        self.tabs = QTabWidget()
        self.tab_view = PdfView("", self.part_box)
        self.text_view = QPlainTextEdit()
        self.text_view.setObjectName("tabtext")
        self.text_view.setReadOnly(True)
        self.text_view.setFont(mono_font(12))
        self.text_view.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.report_view = QTextBrowser()
        self.report_view.setOpenExternalLinks(True)
        text_card, report_card = card(), card()
        for c, w in ((text_card, self.text_view), (report_card, self.report_view)):
            cl = QVBoxLayout(c)
            cl.setContentsMargins(6, 6, 6, 6)
            cl.addWidget(w)
        self.tabs.addTab(self.tab_view, "Tab")
        self.tabs.addTab(text_card, "Text tab")
        self.tabs.addTab(report_card, "Report")
        split.addWidget(self.tabs)
        split.setSizes([1, 1])
        lay.addWidget(split, 1)

        self.status = label("", "muted")
        lay.addWidget(self.status)
        self.views: dict[str, Path] = {}

    def show_result(self, result: Result) -> None:
        self.result = result
        self.title.setText(result.title)
        pages = result.source_pages
        where = (f"pages {pages[0]}–{pages[-1]}" if len(pages) > 1 else f"page {pages[0]}") if pages else ""
        self.source.setText(f"{result.source_pdf.name}  ·  {where}" if where else result.source_pdf.name)
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w:
                w.deleteLater()
        for text in result.summary:
            chip = label(text, "chip")
            bg, fg = chip_colors(text)
            chip.setStyleSheet(f"background: {bg}; color: {fg};")
            chip.setContentsMargins(10, 3, 10, 3)
            chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            self.chips.addWidget(chip)

        if result.source_pdf.suffix.lower() != ".pdf":
            self.sheet.clear(f"No sheet music PDF for this run:\nthe notes came from {result.source_pdf.name}")
        elif result.source_pdf.exists():
            self.sheet.load(result.source_pdf, pages)
        else:
            self.sheet.clear(f"The original PDF isn't here any more:\n{result.source_pdf}")
        self.views = {"Full score": result.tab_pdf, **result.part_pdfs}
        self.part_box.blockSignals(True)
        self.part_box.clear()
        self.part_box.addItems(list(self.views))
        self.part_box.setVisible(len(self.views) > 1)
        self.part_box.blockSignals(False)
        self._pick_part()
        self.text_view.setPlainText(result.tab_txt.read_text(encoding="utf-8")
                                    if result.tab_txt.exists() else "(text tab missing)")
        self.report_view.setHtml(report_html(result.report.read_text(encoding="utf-8"))
                                 if result.report.exists() else "<p>(report missing)</p>")
        self.tabs.setCurrentIndex(0)
        self._build_save_menu()
        temporary = SESSION_DIR in result.out_dir.parents
        self.status.setText(
            f"<span style='color:{AMBER}; font-weight:600;'>Not saved.</span>  "
            "Nothing is kept on your computer until you use Save." if temporary
            else f"Files are in {result.out_dir}")

    def _pick_part(self) -> None:
        path = self.views.get(self.part_box.currentText())
        if path and path.exists():
            self.tab_view.load(path)

    def _build_save_menu(self) -> None:
        m = self.save_menu
        m.clear()
        r = self.result
        head = m.addAction("Tab PDF")
        head.setEnabled(False)
        m.addAction("Full score (every guitar)…", lambda: self.save_file(r.tab_pdf, "Full score"))
        for name, path in r.part_pdfs.items():
            m.addAction(f"{name} part…", lambda p=path, n=name: self.save_file(p, f"{n} part"))
        m.addSeparator()
        m.addAction("Text tab (.txt)…", lambda: self.save_file(r.tab_txt, "Text tab"))
        m.addAction("Report (.md)…", lambda: self.save_file(r.report, "Report"))
        m.addSeparator()
        m.addAction("Everything, to a folder…", self.save_all)

    @staticmethod
    def _downloads() -> Path:
        d = Path.home() / "Downloads"
        return d if d.exists() else Path.home()

    def save_file(self, src: Path, what: str) -> None:
        suffix = src.suffix.lower()
        kinds = {".pdf": "PDF (*.pdf)", ".txt": "Text (*.txt)", ".md": "Markdown (*.md)"}
        dest, _ = QFileDialog.getSaveFileName(self, f"Save {what.lower()}", str(self._downloads() / src.name),
                                              kinds.get(suffix, "All files (*)"))
        if dest:
            shutil.copyfile(src, dest)
            self.status.setText(f"<span style='color:{GREEN}; font-weight:600;'>Saved</span> "
                                f"{what.lower()} to {dest}")
            self.saved.emit(dest)

    def save_pdf(self) -> None:
        """⌘S: the PDF on screen (full score or the part picked above it)."""
        if self.result:
            name = self.part_box.currentText() or "Full score"
            self.save_file(self.views[name], name if name == "Full score" else f"{name} part")

    def save_all(self) -> bool:
        """Copy the tab, parts, text tab and report into a new folder the user picks."""
        if not self.result:
            return False
        parent = QFileDialog.getExistingDirectory(self, "Choose where to save the tab", str(self._downloads()))
        if not parent:
            return False
        r = self.result
        base = Path(parent) / f"{r.title} - tab"
        dest, n = base, 2
        while dest.exists():
            dest, n = base.with_name(f"{base.name} {n}"), n + 1
        (dest / "parts").mkdir(parents=True) if r.part_pdfs else dest.mkdir(parents=True)
        shutil.copyfile(r.tab_pdf, dest / r.tab_pdf.name)
        for path in r.part_pdfs.values():
            shutil.copyfile(path, dest / "parts" / path.name)
        shutil.copyfile(r.tab_txt, dest / r.tab_txt.name)
        shutil.copyfile(r.report, dest / r.report.name)
        self.status.setText(f"<span style='color:{GREEN}; font-weight:600;'>Saved</span> everything to {dest}")
        self.saved.emit(str(dest))
        return True


def pages_to_spec(pages: list[int]) -> str:
    """[7, 8, 9, 10, 12] -> '7-10,12'"""
    runs, pages = [], sorted(set(pages))
    for p in pages:
        if runs and p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    return ",".join(f"{a}-{b}" if b > a else str(a) for a, b in runs)


class PreviewPage(QWidget):
    """Empty: a big drop zone. With a PDF: its pages as thumbnails; selecting pages fills in
    the Pages field."""
    THUMB_W = 132
    selection_changed = pyqtSignal(list)   # 1-based page numbers, [] = all
    browse_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.doc: pymupdf.Document | None = None
        self.next_thumb = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(12)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.title = label("", "title")
        self.info = label("", "muted")
        for w in (self.title, self.info):
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            titles.addWidget(w)
        head.addLayout(titles, 1)
        self.clear_btn = QPushButton("Use all pages")
        self.clear_btn.setCursor(Qt.PointingHandCursor)
        self.clear_btn.clicked.connect(lambda: self.grid.clearSelection())
        head.addWidget(self.clear_btn, 0, Qt.AlignBottom)
        lay.addLayout(head)

        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(6, 6, 6, 6)
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(self.THUMB_W, int(self.THUMB_W * 1.42)))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.setUniformItemSizes(True)
        self.grid.setSpacing(8)
        self.grid.setFrameShape(QFrame.NoFrame)
        self.grid.setStyleSheet(
            f"QListWidget {{ background: {CARD}; outline: 0; }}"
            f"QListWidget::item {{ border: 2px solid transparent; border-radius: 8px; padding: 6px;"
            f" color: {MUTED}; }}"
            f"QListWidget::item:hover {{ background: {BG}; }}"
            f"QListWidget::item:selected {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; color: {ACCENT}; font-weight: 600; }}")
        self.grid.itemSelectionChanged.connect(self._emit_selection)
        bl.addWidget(self.grid)
        self.message = label("", "muted")  # kept for errors inside the drop zone
        self.message.setAlignment(Qt.AlignCenter)
        self.message.setWordWrap(True)
        lay.addWidget(box, 1)
        self.box = box

        # empty state: drop zone
        self.drop = QFrame()
        self.drop.setObjectName("dropZone")
        dl = QVBoxLayout(self.drop)
        dl.setContentsMargins(40, 40, 40, 40)
        dl.setSpacing(10)
        dl.addStretch(1)
        icon = label("♫")
        icon.setFixedSize(72, 72)
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet(f"background: {GRADIENT}; color: white; border-radius: 20px; font-size: 34px;")
        dl.addWidget(icon, 0, Qt.AlignHCenter)
        dl.addSpacing(6)
        big = label("Drop sheet music here")
        big.setStyleSheet("font-size: 20px; font-weight: 800;")
        dl.addWidget(big, 0, Qt.AlignHCenter)
        dl.addWidget(label("A PDF of printed sheet music. Every line of music becomes a guitar part.",
                           "muted"), 0, Qt.AlignHCenter)
        dl.addSpacing(8)
        pick = QPushButton("Browse for a PDF…")
        pick.setObjectName("accent")
        pick.setCursor(Qt.PointingHandCursor)
        pick.setMinimumWidth(200)
        pick.clicked.connect(self.browse_requested.emit)
        dl.addWidget(pick, 0, Qt.AlignHCenter)
        dl.addWidget(self.message)
        dl.addStretch(1)
        lay.addWidget(self.drop, 1)
        self.set_drag_over(False)

        self.hint = label("Click a page to convert only that page  ·  Shift-click for a range  ·  "
                          f"{'⌘' if sys.platform == 'darwin' else 'Ctrl'}-click to add or remove one  ·  "
                          "nothing selected = every page", "muted")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._render_some)

    def load(self, pdf: Path | None) -> None:
        self.timer.stop()
        if self.doc is not None:
            self.doc.close()
            self.doc = None
        self.grid.blockSignals(True)
        self.grid.clear()
        self.grid.blockSignals(False)
        if pdf is None:
            self._empty("Convert sheet music to guitar tab", "")
            return
        try:
            self.doc = pymupdf.open(str(pdf))
        except Exception as exc:  # noqa: BLE001
            self._empty(pdf.name, f"This file can't be opened as a PDF.\n{exc}")
            return
        n = self.doc.page_count
        self.title.setText(pdf.stem.replace("_", " "))
        self.info.setText(f"{pdf.name}  ·  {n} page{'s' if n != 1 else ''}")
        self.drop.hide()
        self.box.show()
        self.hint.show()
        self.clear_btn.show()
        blank = QPixmap(self.grid.iconSize())
        blank.fill(QColor(BG))
        for i in range(n):
            item = QListWidgetItem(QIcon(blank), f"Page {i + 1}")
            item.setData(Qt.UserRole, i + 1)
            item.setTextAlignment(Qt.AlignHCenter)
            self.grid.addItem(item)
        self.next_thumb = 0
        self.timer.start(0)
        self._update_info()

    def set_drag_over(self, over: bool) -> None:
        self.drop.setStyleSheet(
            f"QFrame#dropZone {{ background: {ACCENT_SOFT if over else CARD}; border-radius: 16px;"
            f" border: 2px dashed {ACCENT if over else '#d9cbbb'}; }}")

    def _empty(self, title: str, message: str) -> None:
        self.title.setText(title)
        self.info.setText("")
        self.box.hide()
        self.hint.hide()
        self.clear_btn.hide()
        self.drop.show()
        self.message.setText(message)
        self.message.setVisible(bool(message))

    def _render_some(self) -> None:
        """Draw a few thumbnails per tick, so a long PDF doesn't freeze the window."""
        if self.doc is None or self.next_thumb >= self.grid.count():
            self.timer.stop()
            return
        dpr = self.devicePixelRatioF()
        box = self.grid.iconSize()
        for i in range(self.next_thumb, min(self.next_thumb + 4, self.grid.count())):
            page = self.doc[i]
            scale = min(box.width() / page.rect.width, box.height() / page.rect.height) * dpr
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
            thumb = QPixmap.fromImage(img)
            thumb.setDevicePixelRatio(dpr)
            icon = QIcon(thumb)
            icon.addPixmap(thumb, QIcon.Selected)  # no blue tint over the page
            self.grid.item(i).setIcon(icon)
        self.next_thumb += 4

    def selected(self) -> list[int]:
        return sorted(item.data(Qt.UserRole) for item in self.grid.selectedItems())

    def set_selection(self, pages: list[int]) -> None:
        wanted = set(pages)
        self.grid.blockSignals(True)
        for i in range(self.grid.count()):
            item = self.grid.item(i)
            item.setSelected(item.data(Qt.UserRole) in wanted)
        self.grid.blockSignals(False)
        if pages:
            self.grid.scrollToItem(self.grid.item(min(pages) - 1))
        self._update_info()

    def _emit_selection(self) -> None:
        self._update_info()
        self.selection_changed.emit(self.selected())

    def _update_info(self) -> None:
        if self.doc is None:
            return
        n, chosen = self.doc.page_count, self.selected()
        name = Path(self.doc.name).name
        if chosen:
            self.info.setText(f"{name}  ·  converting pages {pages_to_spec(chosen)} ({len(chosen)} of {n})")
        else:
            self.info.setText(f"{name}  ·  converting all {n} page{'s' if n != 1 else ''}")
        self.clear_btn.setEnabled(bool(chosen))


# ---------------------------------------------------------------- main window


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("sheet2tab")
        self.resize(1380, 860)
        self.setMinimumSize(1180, 680)
        self.setAcceptDrops(True)
        self.pdf: Path | None = None
        self.unsaved = False          # a finished result that only exists in the temp folder
        self.thread: QThread | None = None
        self.worker: Worker | None = None
        self.last_result: Result | None = None

        root = QWidget()
        rl = QHBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        rl.addWidget(self._sidebar())
        self.stack = QStackedWidget()
        self.stack.setObjectName("content")
        self.preview = PreviewPage()
        self.preview.selection_changed.connect(self._pages_picked)
        self.preview.browse_requested.connect(self.browse)
        self.progress = ProgressPage()
        self.result_page = ResultPage()
        self.result_page.new_requested.connect(self.new_conversion)
        self.result_page.saved.connect(self._mark_saved)
        self.result_page.regenerate_requested.connect(self.regenerate)
        self.progress.stop_btn.clicked.connect(self.stop_run)
        self.progress.percent_changed.connect(
            lambda pct: self.thread is not None and self.run_btn.setText(f"Converting…  {pct}%"))
        self.regen_before: list[str] | None = None
        for page in (self.preview, self.progress, self.result_page):
            self.stack.addWidget(page)
        rl.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self._set_pdf(None, ask=False)
        self._update_summary()
        QShortcut(QKeySequence.Save, self,
                  activated=lambda: self.stack.currentWidget() is self.result_page and self.result_page.save_pdf())
        QShortcut(QKeySequence.Open, self, activated=self.browse)
        QShortcut(QKeySequence("Ctrl+R"), self,
                  activated=lambda: self.last_result is not None and self.thread is None
                  and self.regenerate("redraw"))
        QShortcut(QKeySequence(Qt.Key_Escape), self,
                  activated=lambda: self.thread is not None and self.stop_run())
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.start_run)

    # -- sidebar
    def _sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName("sidebarRoot")
        side.setAttribute(Qt.WA_StyledBackground, True)  # paints the gradient behind everything
        side.setFixedWidth(320)
        outer = QVBoxLayout(side)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setObjectName("sidebarScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }"
            "QScrollBar::handle:vertical { background: #463a58; border-radius: 3px; min-height: 30px; }"
            "QScrollBar::add-line, QScrollBar::sub-line { height: 0; }"
            "QScrollBar::add-page, QScrollBar::sub-page { background: none; }")
        inner = QWidget()
        inner.setObjectName("sidebar")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(20, 22, 20, 16)
        lay.setSpacing(8)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = label("♫", "logo")
        logo.setFixedSize(38, 38)
        logo.setAlignment(Qt.AlignCenter)
        brand.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label("sheet2tab", "brand"))
        names.addWidget(label("Sheet music PDF → guitar tab", "tagline"))
        brand.addLayout(names, 1)
        lay.addLayout(brand)

        self.run_btn = QPushButton("Convert to tab")
        self.run_btn.setObjectName("primary")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(self.start_run)

        # ---- the file: one card that is either "upload" or "this PDF"
        lay.addSpacing(10)
        self.file_card = QFrame()
        self.file_card.setObjectName("fileCard")
        fc = QVBoxLayout(self.file_card)
        fc.setContentsMargins(14, 12, 12, 12)
        fc.setSpacing(4)
        row = QHBoxLayout()
        self.file_name = label("No PDF yet")
        self.file_name.setStyleSheet("font-weight: 700; font-size: 14px;")
        self.file_name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(self.file_name, 1)
        self.remove_btn = QPushButton("✕")
        self.remove_btn.setObjectName("ghost")
        self.remove_btn.setToolTip("Remove this PDF")
        self.remove_btn.setFixedWidth(30)
        self.remove_btn.clicked.connect(lambda: self._set_pdf(None))
        row.addWidget(self.remove_btn)
        fc.addLayout(row)
        self.file_info = label("Drag a PDF onto the window", "hint")
        self.file_info.setWordWrap(True)
        fc.addWidget(self.file_info)
        fc.addSpacing(4)
        self.browse_btn = QPushButton("Browse…")
        self.browse_btn.setObjectName("ghost")
        self.browse_btn.setCursor(Qt.PointingHandCursor)
        self.browse_btn.clicked.connect(self.browse)
        fc.addWidget(self.browse_btn)
        lay.addWidget(self.file_card)

        self.summary = label("", "hint")
        self.summary.setWordWrap(True)
        lay.addSpacing(4)
        lay.addWidget(self.summary)

        # ---- advanced: everything else, folded away
        lay.addSpacing(6)
        self.adv_btn = QPushButton("Advanced settings  ▸")
        self.adv_btn.setObjectName("advToggle")
        self.adv_btn.setCheckable(True)
        self.adv_btn.setCursor(Qt.PointingHandCursor)
        self.adv_btn.toggled.connect(self._toggle_advanced)
        lay.addWidget(self.adv_btn)
        self.advanced = QWidget()
        self.advanced.setObjectName("sidebar")
        adv = QVBoxLayout(self.advanced)
        adv.setContentsMargins(0, 0, 0, 0)
        adv.setSpacing(8)

        adv.addWidget(label("SCORE", "section"))
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("from the file name")
        self.pages_edit = QLineEdit()
        self.pages_edit.setPlaceholderText("all, or click pages")
        self.measures_edit = QLineEdit()
        self.measures_edit.setPlaceholderText("all, or e.g. 1-78")
        self.pages_edit.textEdited.connect(self._pages_typed)
        form.addRow("Title", self.title_edit)
        form.addRow("Pages", self.pages_edit)
        form.addRow("Measures", self.measures_edit)
        adv.addLayout(form)

        adv.addWidget(label("GUITARS", "section"))
        from fingering import TUNINGS
        form2 = QFormLayout()
        form2.setHorizontalSpacing(10)
        form2.setVerticalSpacing(8)
        self.guitars = QSpinBox()
        self.guitars.setRange(1, 8)
        self.guitars.setValue(4)
        self.tuning = QComboBox()
        self.tuning.addItems(sorted(TUNINGS))
        self.tuning.setCurrentText("standard")
        self.max_fret = QSpinBox()
        self.max_fret.setRange(5, 24)
        self.max_fret.setValue(15)
        self.bpm = QSpinBox()
        self.bpm.setRange(0, 400)
        self.bpm.setSpecialValueText("from score")
        self.bpm.setSuffix(" BPM")
        form2.addRow("Max guitars", self.guitars)
        form2.addRow("Tuning", self.tuning)
        form2.addRow("Highest fret", self.max_fret)
        form2.addRow("Tempo", self.bpm)
        adv.addLayout(form2)

        adv.addWidget(label("AI CHECK", "section"))
        import ai_interpreter as ci
        self.use_ai = QCheckBox("Check and arrange with Gemini")
        self.use_ai.setChecked(True)
        self.use_ai.toggled.connect(self._ai_toggled)
        adv.addWidget(self.use_ai)
        form3 = QFormLayout()
        form3.setHorizontalSpacing(10)
        form3.setVerticalSpacing(8)
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        env_key = any(os.environ.get(k) for k in ci.API_KEYS)
        self.api_key.setPlaceholderText("set in Terminal ✓" if env_key else "paste your Gemini key")
        self.model = QLineEdit(ci.DEFAULT_MODEL)
        form3.addRow("API key", self.api_key)
        form3.addRow("Model", self.model)
        adv.addLayout(form3)
        self.ai_hint = label("", "hint")
        self.ai_hint.setWordWrap(True)
        adv.addWidget(self.ai_hint)
        self.api_key.textChanged.connect(self._ai_toggled)
        self.refresh = QCheckBox("Re-read everything from scratch")
        adv.addWidget(self.refresh)
        self.advanced.hide()
        lay.addWidget(self.advanced)
        lay.addStretch(1)

        for w in (self.guitars, self.max_fret, self.bpm):
            w.valueChanged.connect(self._update_summary)
        for w in (self.title_edit, self.measures_edit, self.api_key):
            w.textChanged.connect(self._update_summary)
        self.tuning.currentTextChanged.connect(self._update_summary)
        self.use_ai.toggled.connect(self._update_summary)

        self.form_widgets = [self.browse_btn, self.remove_btn, self.title_edit, self.pages_edit,
                             self.measures_edit, self.guitars, self.tuning, self.max_fret, self.bpm,
                             self.use_ai, self.api_key, self.model, self.refresh]
        scroll.setWidget(inner)
        inner.setAutoFillBackground(False)            # let the sidebar gradient show through
        scroll.viewport().setAutoFillBackground(False)
        outer.addWidget(scroll, 1)
        # the main action stays in view however short the window is
        foot = QWidget()
        foot.setObjectName("sidebar")
        fl = QVBoxLayout(foot)
        fl.setContentsMargins(20, 10, 20, 16)
        fl.addWidget(self.run_btn)
        outer.addWidget(foot)
        self._ai_toggled()
        return side

    def _toggle_advanced(self, on: bool) -> None:
        self.advanced.setVisible(on)
        self.adv_btn.setText("Advanced settings  " + ("▾" if on else "▸"))

    def _update_summary(self, *_) -> None:
        """One line under the file that says what Convert will do with the hidden settings."""
        import ai_interpreter as ci
        n = self.guitars.value()
        bits = [f"up to {n} guitar{'s' if n != 1 else ''}", f"{self.tuning.currentText()} tuning"]
        if self.bpm.value():
            bits.append(f"{self.bpm.value()} BPM")
        if self.measures_edit.text().strip():
            bits.append(f"measures {self.measures_edit.text().strip()}")
        has_key = bool(self.api_key.text().strip()) or any(os.environ.get(k) for k in ci.API_KEYS)
        if not self.use_ai.isChecked():
            bits.append("homr only")
        else:
            bits.append("checked by Gemini" if has_key else "Gemini on, but no API key yet (homr only)")
        self.summary.setText(" · ".join(bits))

    def _ai_toggled(self, *_) -> None:
        import ai_interpreter as ci
        on = self.use_ai.isChecked()
        self.api_key.setEnabled(on)
        self.model.setEnabled(on)
        has_key = bool(self.api_key.text().strip()) or any(os.environ.get(k) for k in ci.API_KEYS)
        if not on:
            self.ai_hint.setText("homr's reading is used as-is; lines are arranged high to low.")
        elif not has_key:
            self.ai_hint.setText("No key yet: the run will fall back to homr only. "
                                 "Free keys: aistudio.google.com.")
        else:
            self.ai_hint.setText("Free tier: about 5 requests a minute, so expect ~15 s per page.")

    # -- the PDF
    def refresh_inputs(self, select: Path | None = None) -> None:
        """(kept for callers that re-select a run's PDF)"""
        self._set_pdf(select or self.pdf, ask=False)

    def _current_pdf(self) -> Path | None:
        return self.pdf

    def _set_pdf(self, path: Path | None, ask: bool = True) -> None:
        if self.thread is not None:
            return
        if ask and path != self.pdf and not self.confirm_discard("open another PDF"):
            return
        if path is not None:
            try:
                with pymupdf.open(str(path)) as doc:
                    n = doc.page_count
                if n == 0:
                    raise ValueError("it has no pages")
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "sheet2tab", f"Can't open {Path(path).name} as a PDF.\n\n{exc}")
                return
        if path != self.pdf and path is not None:
            self.title_edit.clear()
            self.unsaved = False
        self.pdf = Path(path) if path else None
        self._pdf_changed()

    def show_preview(self) -> None:
        self.stack.setCurrentWidget(self.preview)
        self.setWindowTitle("sheet2tab")

    def new_conversion(self) -> None:
        if self.confirm_discard("start a new conversion"):
            self.unsaved = False
            self.show_preview()

    def _mark_saved(self, where: str) -> None:
        self.unsaved = False

    def confirm_discard(self, doing: str) -> bool:
        """If the last result was never saved, offer to save it first. False = cancel."""
        if not self.unsaved or self.last_result is None:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("sheet2tab")
        box.setText(f"Save the tab for “{self.last_result.title}” before you {doing}?")
        box.setInformativeText("It isn't saved anywhere yet, so it will be lost.")
        save = box.addButton("Save…", QMessageBox.AcceptRole)
        box.addButton("Don't save", QMessageBox.DestructiveRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(save)
        box.exec_()
        if box.clickedButton() is cancel:
            return False
        if box.clickedButton() is save:
            return self.result_page.save_all()
        self.unsaved = False
        return True

    def _pages_picked(self, pages: list[int]) -> None:
        self.pages_edit.setText(pages_to_spec(pages))
        self._update_run_label()
        self._update_file_card()

    def _pages_typed(self, text: str) -> None:
        import pdf_pages
        if self.preview.doc is None:
            return
        try:
            pages = pdf_pages.parse_page_spec(text.strip() or None, self.preview.doc.page_count)
        except ValueError:
            return  # half-typed, e.g. "7-"
        self.preview.set_selection(pages if text.strip() else [])
        self._update_run_label()
        self._update_file_card()

    def _update_run_label(self) -> None:
        if self.thread is not None:
            return
        n = len(self.preview.selected())
        total = self.preview.doc.page_count if self.preview.doc is not None else 0
        if n and n != total:
            self.run_btn.setText(f"Convert {n} page{'s' if n != 1 else ''} to tab")
        elif total:
            self.run_btn.setText(f"Convert all {total} page{'s' if total != 1 else ''} to tab")
        else:
            self.run_btn.setText("Convert to tab")

    def _update_file_card(self) -> None:
        if self.pdf is None:
            self.file_name.setText("No PDF yet")
            self.file_name.setToolTip("")
            self.file_info.setText("Drag a PDF onto the window, or browse for one.")
            self.browse_btn.setText("Browse…")
            self.remove_btn.hide()
            self.file_card.setStyleSheet(f"QFrame#fileCard {{ background: transparent; border-radius: 12px;"
                                         f" border: 2px dashed {SIDEBAR_BORDER}; }}")
            return
        n = self.preview.doc.page_count if self.preview.doc is not None else 0
        chosen = self.preview.selected()
        self.file_name.setText(self.pdf.name)
        self.file_name.setToolTip(str(self.pdf))
        self.file_info.setText(f"{n} page{'s' if n != 1 else ''}  ·  "
                               + (f"converting pages {pages_to_spec(chosen)}" if chosen else "converting all"))
        self.browse_btn.setText("Choose another PDF…")
        self.remove_btn.show()
        self.file_card.setStyleSheet(f"QFrame#fileCard {{ background: {SIDEBAR_FIELD}; border-radius: 12px;"
                                     f" border: 1px solid {SIDEBAR_BORDER}; }}")

    def _pdf_changed(self, *_) -> None:
        pdf = self.pdf
        self.pages_edit.clear()
        self.preview.load(pdf)
        if self.thread is None:
            self.show_preview()
        self._update_run_label()
        self._update_file_card()
        self.run_btn.setEnabled(pdf is not None and self.thread is None)

    def browse(self) -> None:
        if self.thread is not None:
            return
        start = self.pdf.parent if self.pdf else ResultPage._downloads()
        path, _ = QFileDialog.getOpenFileName(self, "Choose sheet music", str(start), "PDF (*.pdf)")
        if path:
            self._set_pdf(Path(path))

    @staticmethod
    def _dropped_pdf(event) -> Path | None:
        for u in event.mimeData().urls():
            if u.isLocalFile() and u.toLocalFile().lower().endswith(".pdf"):
                return Path(u.toLocalFile())
        return None

    def dragEnterEvent(self, event) -> None:
        if self.thread is None and self._dropped_pdf(event):
            event.acceptProposedAction()
            self.preview.set_drag_over(True)

    def dragLeaveEvent(self, event) -> None:
        self.preview.set_drag_over(False)

    def dropEvent(self, event) -> None:
        self.preview.set_drag_over(False)
        pdf = self._dropped_pdf(event)
        if pdf:
            event.acceptProposedAction()
            self._set_pdf(pdf)

    def show_result(self, result: Result) -> None:
        self.last_result = result
        if self.thread is None and result.source_pdf.exists() and result.source_pdf.suffix.lower() == ".pdf":
            self._fill_from(result)
        self.result_page.show_result(result)
        if self.regen_before is not None:
            before, self.regen_before = self.regen_before, None
            changed = before != result.summary
            self.result_page.status.setText(
                f"<span style='color:{GREEN}; font-weight:600;'>Regenerated.</span>  "
                + (f"Before: {' · '.join(before)}  →  now: {' · '.join(result.summary)}" if changed
                   else "Same summary as before; see the Report tab for details."))
        self.stack.setCurrentWidget(self.result_page)
        self.setWindowTitle(f"sheet2tab · {result.title}")

    def _fill_from(self, result: Result) -> None:
        """Put a finished run's settings back in the sidebar, so Regenerate repeats it."""
        st = result.settings or {}
        if self.pdf != result.source_pdf:
            self._set_pdf(result.source_pdf, ask=False)
        self.title_edit.setText(st.get("title") or result.title)
        self.measures_edit.setText(st.get("measures") or "")
        pages = st.get("pages") or ""
        if not st and result.source_pages:  # a run saved before settings were stored
            pages = pages_to_spec(result.source_pages)
        self.pages_edit.setText(pages)
        self._pages_typed(pages)
        if st:
            self.bpm.setValue(int(st.get("bpm") or 0))
            self.guitars.setValue(int(st.get("max_guitars") or 4))
            self.tuning.setCurrentText(st.get("tuning") or "standard")
            self.max_fret.setValue(int(st.get("max_fret") or 15))
            self.use_ai.setChecked(not st.get("no_ai"))
            if st.get("model"):
                self.model.setText(st["model"])
        self._update_run_label()

    def regenerate(self, mode: str) -> None:
        if self.last_result is None or self.thread is not None:
            return
        if not self.last_result.source_pdf.exists():
            QMessageBox.information(self, "sheet2tab", "The original PDF for this run isn't in input/ any "
                                    f"more:\n{self.last_result.source_pdf}\n\nPut it back to regenerate.")
            return
        if self.pdf != self.last_result.source_pdf:
            self._fill_from(self.last_result)
        if mode == "gemini":
            self.use_ai.setChecked(True)
        self.regen_before = list(self.last_result.summary)
        self.start_run(refresh=(mode == "scratch"), refresh_ai=(mode == "gemini"))

    def stop_run(self) -> None:
        import sheet2tab
        sheet2tab.CANCEL.set()
        self.progress.stop_btn.setEnabled(False)
        self.progress.stop_btn.setText("Stopping…")
        self.progress.status.setText("Stopping after the current page…")

    # -- running
    def start_run(self, refresh: bool = False, refresh_ai: bool = False) -> None:
        if self.thread is not None:
            return
        pdf = self._current_pdf()
        if not pdf or not pdf.exists():
            QMessageBox.information(self, "sheet2tab", "Choose a sheet music PDF first.")
            return
        import sheet2tab
        args = sheet2tab.build_parser().parse_args([str(pdf)])
        args.pdf = pdf
        args.title = self.title_edit.text().strip() or None
        args.pages = self.pages_edit.text().strip() or None
        args.measures = self.measures_edit.text().strip() or None
        args.bpm = float(self.bpm.value()) or None
        args.max_guitars = self.guitars.value()
        args.tuning = self.tuning.currentText()
        args.max_fret = self.max_fret.value()
        args.no_ai = not self.use_ai.isChecked()
        args.model = self.model.text().strip() or None
        args.refresh = self.refresh.isChecked() or refresh
        args.refresh_ai = refresh_ai
        args.no_ui = True
        args.out_dir = SESSION_DIR / "runs"      # temporary: only Save writes anywhere else
        # a run made from MusicXML + an arrangement plan repeats from those, not from its PDF
        st = (self.last_result.settings or {}) if self.last_result else {}
        symbolic = bool(st.get("source")) and self.last_result.source_pdf == pdf
        if symbolic and Path(st["source"]).exists():
            args.pdf = Path(st["source"])
            if st.get("plan") and Path(st["plan"]).exists():
                args.plan = Path(st["plan"])
        key = self.api_key.text().strip()
        if key and not args.no_ai:
            os.environ["GEMINI_API_KEY"] = key

        title = args.title or pdf.stem.replace("_", " ")
        if args.pdf.suffix.lower() in sheet2tab.MUSICXML:
            bits = [args.pdf.name, f"plan: {args.plan.name}" if args.plan else "default arrangement"]
            title = args.title or self.last_result.title
        else:
            bits = [pdf.name, f"pages {args.pages}" if args.pages else "all pages",
                    "homr + Gemini" if not args.no_ai else "homr only (no AI)"]
        self.progress.start(title, "  ·  ".join(bits), not args.no_ai and args.pdf.suffix.lower() == ".pdf")
        self.stack.setCurrentWidget(self.progress)
        self._set_running(True)

        self.thread = QThread(self)
        self.worker = Worker(args)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.step.connect(self.progress.on_step)
        self.worker.progress.connect(self.progress.on_progress)
        self.preview.timer.stop()  # PyMuPDF isn't thread-safe: no thumbnails while the pipeline runs
        self.worker.text.connect(self.progress.on_text)
        self.worker.done.connect(self._run_done)
        self.worker.failed.connect(self._run_failed)
        self.thread.start()

    def _cleanup_thread(self) -> None:
        if self.thread is not None:
            self.thread.quit()
            self.thread.wait()
        self.thread, self.worker = None, None
        self._set_running(False)

    def _run_done(self, result: Result) -> None:
        self.progress.finish(True)
        self._cleanup_thread()
        self.preview.timer.start(0)
        self.unsaved = True
        QTimer.singleShot(700, lambda: self.show_result(result))

    def _run_failed(self, message: str) -> None:
        self.progress.finish(False, message)
        self.regen_before = None
        self._cleanup_thread()
        self.preview.timer.start(0)  # finish any thumbnails that were waiting

    def _set_running(self, running: bool) -> None:
        for w in self.form_widgets:
            w.setEnabled(not running)
        if not running:
            self._ai_toggled()
        self.run_btn.setEnabled(not running and self._current_pdf() is not None)
        self.run_btn.setText("Converting…")
        if not running:
            self._update_run_label()

    def closeEvent(self, event) -> None:
        if self.thread is not None:
            answer = QMessageBox.question(self, "sheet2tab", "A conversion is still running. Quit anyway?")
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            import sheet2tab
            sheet2tab.CANCEL.set()  # kills running homr processes
            event.accept()
            cleanup_session()
            os._exit(0)
        if not self.confirm_discard("quit"):
            event.ignore()
            return
        event.accept()


# ---------------------------------------------------------------- start-up


def _app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        if hasattr(Qt, "AA_EnableHighDpiScaling"):
            QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
            QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
        app = QApplication(sys.argv[:1])
        app.setApplicationName("sheet2tab")
        app.setStyle(QStyleFactory.create("Fusion"))
        pal = QPalette()
        for role, color in ((QPalette.Window, BG), (QPalette.Base, CARD), (QPalette.Text, TEXT),
                            (QPalette.WindowText, TEXT), (QPalette.Button, CARD),
                            (QPalette.ButtonText, TEXT), (QPalette.Highlight, ACCENT),
                            (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, "#ffffff"),
                            (QPalette.ToolTipText, TEXT)):
            pal.setColor(role, QColor(color))
        app.setPalette(pal)
        arrows = _arrow_icons()
        app.setStyleSheet(STYLE + f"""
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url({arrows['dark']}); width: 10px; height: 6px; }}
QWidget#sidebar QComboBox::down-arrow {{ image: url({arrows['light']}); }}
QWidget#sidebar QCheckBox::indicator:checked {{ image: url({arrows['check']}); }}
QWidget#sidebar QScrollBar::handle:vertical {{ background: #463a58; }}
QWidget#sidebar QSpinBox::up-button, QWidget#sidebar QSpinBox::down-button {{ border: none; width: 16px; }}
""" + _spin_down(arrows))
    return app


def _bring_to_front(win: QMainWindow) -> None:
    """Windows started from Terminal on a Mac open behind it; pull this one forward."""
    win.raise_()
    win.activateWindow()
    if sys.platform == "darwin":
        try:
            subprocess.Popen(["osascript", "-e", 'tell application "System Events" to set frontmost '
                              f'of the first process whose unix id is {os.getpid()} to true'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


def _spin_down(arrows: dict[str, str]) -> str:
    """The spin box down arrow is the combo arrow; the up arrow is the same image flipped."""
    up = Path(arrows["light"]).with_name("arrow-up.svg")
    up.write_text(Path(arrows["light"]).read_text().replace('d="M1 1l4 4 4-4"', 'd="M1 5l4-4 4 4"'))
    return (f"QWidget#sidebar QSpinBox::up-arrow {{ image: url({up.as_posix()}); width: 8px; height: 5px; }}\n"
            f"QWidget#sidebar QSpinBox::down-arrow {{ image: url({arrows['light']}); width: 8px; height: 5px; }}\n")


def launch(result: Result | None = None) -> None:
    app = _app()
    win = MainWindow()
    if result is not None:
        win.show_result(result)
    win.show()
    _bring_to_front(win)
    app.exec_()


def show(result: Result) -> None:
    """Called by sheet2tab.py at the end of a console run."""
    launch(result)


def _find_run(name: str) -> Result:
    folder = Path(name)
    for candidate in (folder, OUTPUT_DIR / folder.name):
        if (candidate / "viewer.json").exists():
            return Result.load(candidate / "viewer.json")
    sys.exit(f"No finished run called {name!r} (looked in {OUTPUT_DIR})")


if __name__ == "__main__":
    if len(sys.argv) > 2:
        sys.exit("usage: python ui.py [output folder of a run]")
    launch(_find_run(sys.argv[1]) if len(sys.argv) == 2 else None)
