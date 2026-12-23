"""OM PDF pages: draw a page, and find where a quoted number is printed on it.

The review page shows each number the OM reader pulled next to the PDF page it
came from, with a box around it, so Steph can check it at a glance (the FLATS
page-check idea, FOLLOWUPS 258). The FLATS page check
(``flats/provenance/sheet.py``) is the model; this is a small copy for the deal
side, because the deal side may not import FLATS code.

Boxes are fractions of the page's width and height, so the page image can be
drawn at any size and the box laid over it with plain CSS percentages.

The PDF comes from outside, so PDFium never opens it in this process: the
``local_*`` functions run in the child process of ``app.services.pdf_sandbox``
(memory and time capped), and the public ones ask it for plain data.
"""

from __future__ import annotations

import base64
import hashlib
import io
import re
import threading
from array import array
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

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


# --- run in the sandbox's child process (never on an outside PDF here) --------


def local_page_count(pdf_bytes: bytes) -> int:
    pdf = _open(pdf_bytes)
    try:
        return len(pdf)
    finally:
        pdf.close()


def local_pages(pdf_bytes: bytes) -> list[list[str]]:
    """Every page as ``[squashed text, its boxes]``; the boxes are the
    characters' (x0, y0, x1, y1) as packed doubles, base64, so they come back
    to the parent exactly and small."""
    pdf = _open(pdf_bytes)
    try:
        out: list[list[str]] = []
        for i in range(len(pdf)):
            page = pdf[i]
            try:
                pt = _page_text(page)
            finally:
                page.close()
            flat = array("d", (v for b in pt.boxes for v in (b.x0, b.y0, b.x1, b.y1)))
            out.append([pt.text, base64.standard_b64encode(flat.tobytes()).decode()])
        return out
    finally:
        pdf.close()


def local_render_png(pdf_bytes: bytes, n: int, scale: float = SCALE) -> bytes | None:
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


# --- the parent's side: plain data from the sandbox ----------------------------


def _unpack(page: list[str]) -> PageText:
    text, packed = page
    flat = array("d")
    flat.frombytes(base64.standard_b64decode(packed))
    boxes = tuple(Box(flat[i], flat[i + 1], flat[i + 2], flat[i + 3]) for i in range(0, len(flat), 4))
    return PageText(text, boxes)


class PdfPages:
    """Each PDF's pages, read once in the sandbox, then looked up by number.

    Callable as a ``page_reader`` (``(pdf_bytes, n) -> PageText | None``).
    :meth:`load` raises ``PdfUnreadable`` for a PDF that cannot be read
    safely; a lookup on such a PDF answers None (no page to box on), and
    ``failed`` keeps why, so a reading never stops on one bad file. Holds
    at most ``max_docs`` PDFs (the latest used).
    """

    def __init__(self, max_docs: int = 8) -> None:
        self.max_docs = max_docs
        self.failed: dict[str, str] = {}  # sha256 -> why
        self._docs: OrderedDict[str, list[list[str]]] = OrderedDict()
        self._lock = threading.Lock()
        # The same bytes object is asked about many times: hash it once.
        self._seen: dict[int, tuple[bytes, str]] = {}

    def _key(self, pdf_bytes: bytes) -> str:
        seen = self._seen.get(id(pdf_bytes))
        if seen is not None and seen[0] is pdf_bytes:
            return seen[1]
        key = hashlib.sha256(pdf_bytes).hexdigest()
        with self._lock:
            if len(self._seen) >= 2 * self.max_docs:
                self._seen.clear()
            self._seen[id(pdf_bytes)] = (pdf_bytes, key)
        return key

    def load(self, pdf_bytes: bytes) -> int:
        """Read the PDF (once); its page count."""
        from app.services.pdf_sandbox import PdfUnreadable, run  # noqa: PLC0415

        key = self._key(pdf_bytes)
        with self._lock:
            if key in self._docs:
                self._docs.move_to_end(key)
                return len(self._docs[key])
            if key in self.failed:
                raise PdfUnreadable(self.failed[key])
        try:
            pages = run("pages", pdf_bytes)
        except PdfUnreadable as exc:
            with self._lock:
                self.failed[key] = exc.why
            raise
        with self._lock:
            self._docs[key] = pages
            while len(self._docs) > self.max_docs:
                self._docs.popitem(last=False)
        return len(pages)

    def __call__(self, pdf_bytes: bytes, n: int) -> PageText | None:
        from app.services.pdf_sandbox import PdfUnreadable  # noqa: PLC0415

        try:
            self.load(pdf_bytes)
        except PdfUnreadable:
            return None
        with self._lock:
            pages = self._docs.get(self._key(pdf_bytes))
        if pages is None or not 1 <= n <= len(pages):
            return None
        return _unpack(pages[n - 1])


#: The default reader: the last few PDFs read in this process.
_DEFAULT_PAGES = PdfPages(max_docs=2)


def page_count(pdf_bytes: bytes) -> int:
    """How many pages; raises ``PdfUnreadable`` when it cannot be read safely."""
    from app.services.pdf_sandbox import run  # noqa: PLC0415

    return int(run("count", pdf_bytes))


def read_page(pdf_bytes: bytes, n: int) -> PageText | None:
    """Page ``n`` (1-based) as squashed text with boxes; None if no such page
    (or the PDF cannot be read safely)."""
    return _DEFAULT_PAGES(pdf_bytes, n)


def render_png(pdf_bytes: bytes, n: int, scale: float = SCALE) -> bytes | None:
    """Page ``n`` (1-based) as PNG bytes; None if no such page. Raises
    ``PdfUnreadable`` when it cannot be drawn safely."""
    from app.services.pdf_sandbox import run  # noqa: PLC0415

    png = run("render", pdf_bytes, {"n": n, "scale": scale})
    return base64.standard_b64decode(png) if png is not None else None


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
