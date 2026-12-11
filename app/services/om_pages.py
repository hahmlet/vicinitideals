"""OM PDF pages: draw a page, and find where a quoted number is printed on it.

The review page shows each number the OM reader pulled next to the PDF page it
came from, with a box around it, so Steph can check it at a glance (the FLATS
page-check idea, FOLLOWUPS 258). The FLATS page check
(``flats/provenance/sheet.py``) is the model; this is a small copy for the deal
side, because the deal side may not import FLATS code.

Boxes are fractions of the page's width and height, so the page image can be
drawn at any size and the box laid over it with plain CSS percentages.
"""

from __future__ import annotations

import io
import re
import threading
from dataclasses import dataclass
from typing import Any

#: PDFium is not thread-safe; the web app renders pages from a thread pool.
_PDFIUM = threading.Lock()

#: Render scale: 2 = 144 dpi, sharp enough to read a rent roll on screen.
SCALE = 2.0

#: Longest side of a drawn page in pixels. A broker PDF can declare a page of
#: any size; without a cap a huge one would use up the web process's memory.
MAX_SIDE_PX = 3000

#: Most boxes one value gets when it is printed several times on its page.
_MAX_BOXES = 4


@dataclass(frozen=True, slots=True)
class Box:
    x0: float
    y0: float
    x1: float
    y1: float

    def union(self, other: Box) -> Box:
        return Box(min(self.x0, other.x0), min(self.y0, other.y0),
                   max(self.x1, other.x1), max(self.y1, other.y1))

    def pad(self, by: float = 0.004) -> Box:
        return Box(max(self.x0 - by, 0.0), max(self.y0 - by, 0.0),
                   min(self.x1 + by, 1.0), min(self.y1 + by, 1.0))

    def as_dict(self) -> dict[str, float]:
        return {"x0": round(self.x0, 5), "y0": round(self.y0, 5),
                "x1": round(self.x1, 5), "y1": round(self.y1, 5)}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Box:
        return cls(float(d["x0"]), float(d["y0"]), float(d["x1"]), float(d["y1"]))

    def css(self) -> str:
        return (f"left:{self.x0 * 100:.2f}%;top:{self.y0 * 100:.2f}%;"
                f"width:{(self.x1 - self.x0) * 100:.2f}%;height:{(self.y1 - self.y0) * 100:.2f}%")


_FOLD = str.maketrans({"–": "-", "—": "-", "’": "'", "‘": "'",
                       "“": '"', "”": '"', " ": " "})


def squash(text: str) -> str:
    """Text with what PDF readers disagree about removed: spaces, case, and
    anything outside printable ASCII (after folding dashes and quotes)."""
    return re.sub(r"[^!-~]+", "", (text or "").translate(_FOLD)).lower()


def _rotate(u: float, v: float, rotation: int) -> tuple[float, float]:
    if rotation == 90:
        return 1 - v, u
    if rotation == 180:
        return 1 - u, 1 - v
    if rotation == 270:
        return v, 1 - u
    return u, v


@dataclass(frozen=True, slots=True)
class PageText:
    """One page's printed characters, squashed, each with its box."""

    text: str  # squashed
    boxes: tuple[Box, ...]  # one per character of ``text``


def _page_text(page: Any) -> PageText:
    left, bottom, right, top = page.get_cropbox()
    width, height = (right - left) or 1.0, (top - bottom) or 1.0
    rotation = page.get_rotation() % 360
    textpage = page.get_textpage()
    chars: list[str] = []
    boxes: list[Box] = []
    try:
        for i in range(textpage.count_chars()):
            ch = squash(textpage.get_text_range(i, 1))
            if not ch:
                continue
            l, b, r, t = textpage.get_charbox(i, loose=True)
            (u0, v0), (u1, v1) = (
                _rotate((x - left) / width, (top - y) / height, rotation)
                for x, y in ((l, t), (r, b))
            )
            box = Box(min(u0, u1), min(v0, v1), max(u0, u1), max(v0, v1))
            for c in ch:
                chars.append(c)
                boxes.append(box)
    finally:
        textpage.close()
    return PageText("".join(chars), tuple(boxes))


def _open(pdf_bytes: bytes) -> Any:
    import pypdfium2 as pdfium

    return pdfium.PdfDocument(pdf_bytes)


def page_count(pdf_bytes: bytes) -> int:
    with _PDFIUM:
        pdf = _open(pdf_bytes)
        try:
            return len(pdf)
        finally:
            pdf.close()


def read_page(pdf_bytes: bytes, n: int) -> PageText | None:
    """Page ``n`` (1-based) as squashed text with boxes; None if no such page."""
    with _PDFIUM:
        pdf = _open(pdf_bytes)
        try:
            if not 1 <= n <= len(pdf):
                return None
            page = pdf[n - 1]
            try:
                return _page_text(page)
            finally:
                page.close()
        finally:
            pdf.close()


def render_png(pdf_bytes: bytes, n: int, scale: float = SCALE) -> bytes | None:
    """Page ``n`` (1-based) as PNG bytes; None if no such page."""
    with _PDFIUM:
        pdf = _open(pdf_bytes)
        try:
            if not 1 <= n <= len(pdf):
                return None
            page = pdf[n - 1]
            try:
                width, height = page.get_size()
                longest = max(width, height, 1.0)
                scale = min(scale, MAX_SIDE_PX / longest)
                image = page.render(scale=scale).to_pil()
            finally:
                page.close()
        finally:
            pdf.close()
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _spans(hay: str, needle: str) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    if not needle:
        return out
    start = hay.find(needle)
    while start != -1:
        out.append((start, start + len(needle)))
        start = hay.find(needle, start + 1)
    return out


def _box_of(page: PageText, span: tuple[int, int]) -> Box:
    box = page.boxes[span[0]]
    for b in page.boxes[span[0] + 1:span[1]]:
        box = box.union(b)
    return box.pad()


def value_forms(printed: str) -> list[str]:
    """Squashed spellings of a printed value to look for, most exact first.

    "$2,450,000" also tries "2,450,000"; "6.25% cap" also tries "6.25%".
    """
    forms: list[str] = []
    s = squash(printed)
    if s:
        forms.append(s)
    core = re.search(r"\d[\d,]*(?:\.\d+)?%?", printed or "")
    if core:
        c = squash(core.group(0))
        if c and c not in forms and len(c) >= 2:
            forms.append(c)
    return forms


def locate(page: PageText, printed: str, quote: str = "") -> list[Box]:
    """Where ``printed`` sits on the page, preferring inside ``quote``.

    Returns no boxes when the value is not printed on the page at all: the
    caller then treats the number as unchecked and does not pre-fill it.
    """
    quote_spans = _spans(page.text, squash(quote)) if quote else []
    for form in value_forms(printed):
        hits = _spans(page.text, form)
        if not hits:
            continue
        inside = [h for h in hits if any(q0 <= h[0] and h[1] <= q1 for q0, q1 in quote_spans)]
        # A short value ("24", "1978") is printed all over an OM: only a hit
        # inside the quoted passage says which one Claude read.
        if not inside and len(form) < 5:
            continue
        chosen = inside or hits
        return [_box_of(page, h) for h in chosen[:_MAX_BOXES]]
    return []
