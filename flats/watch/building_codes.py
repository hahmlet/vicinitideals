"""Watch Oregon's building-code documents and the state pages that announce them (FOLLOWUPS 210).

The building-code books are an agent reference library, not encoded rules
(docs/flats/building_code_books.md). What goes stale is what the state publishes
around them: a new amendment table, a re-issued interpretation, a 2026 residential
book finally on sale, a new row in the interpretations list. This module is the
free half of the monthly watch: fetch every watched page and PDF, compare it with
the last copy, and list what moved. The paid half (a credit worker reading old
against new) runs only on what this finds.

State lives under ``data/flats/books/building-codes/watch/`` (gitignored):
``latest/<slug>.txt`` + ``latest/<slug>.sha256`` per watched item, and
``runs/<date>/`` with the report and an old/new text pair per changed item.
"""

from __future__ import annotations

import csv
import hashlib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

ROOT = Path(__file__).resolve().parents[2]
BOOKS = ROOT / "data" / "flats" / "books" / "building-codes"
WATCH = BOOKS / "watch"
INVENTORY = BOOKS / "inventory.csv"
BCD = "https://www.oregon.gov/bcd/codes-stand"

#: Folder each kind of state ruling is kept in (inventory.csv ``type`` column).
RULING_FOLDERS = {
    "Code interpretation": "state-interps",
    "Alternate method": "state-alternate-methods",
    "Appeal decision": "state-appeals",
    "Technical bulletin": "state-technical-bulletins",
}

#: Pages whose rows are the state's list of rulings; they fill in by script.
LIST_PAGES = (f"{BCD}/Pages/code-interps.aspx", f"{BCD}/Pages/alternate-methods.aspx")


@dataclass(frozen=True)
class Watched:
    slug: str
    url: str
    kind: str  # "page" or "pdf"
    held: str = ""  # path under BOOKS of the copy we work from, if any
    why: str = ""


WATCHED: tuple[Watched, ...] = (
    Watched("bcd-residential", f"{BCD}/Pages/residential-structures.aspx", "page",
            why="ORSC 2026 book publication, amendments"),
    Watched("bcd-electrical", f"{BCD}/Pages/electrical.aspx", "page", why="OESC table changes"),
    Watched("bcd-plumbing", f"{BCD}/Pages/plumbing.aspx", "page", why="OPSC changes"),
    Watched("bcd-adopted-codes", f"{BCD}/Pages/adopted-codes.aspx", "page",
            why="which edition of each book is in force"),
    Watched("bcd-code-adoption", f"{BCD}/Pages/code-adoption.aspx", "page",
            why="code updates in progress"),
    Watched("osfm-fire-code",
            "https://www.oregon.gov/osfm/fire-service-partners/pages/oregon-fire-code.aspx",
            "page", why="Oregon Fire Code edition and amendments"),
    Watched("oesc-table1-E", f"{BCD}/Documents/26oesc-table1-E.pdf", "pdf",
            held="oesc-2026/26oesc-table1-E.pdf", why="the state's changes to the NEC"),
    Watched("opsc-change-summary", f"{BCD}/Documents/26opsc-change-summary.pdf", "pdf",
            held="opsc-2026/26opsc-change-summary.pdf", why="plumbing amendments"),
    Watched("opsc-matrix", f"{BCD}/Documents/26opsc-matrix.pdf", "pdf",
            held="opsc-2026/26opsc-matrix.pdf", why="plumbing adoption matrix"),
    Watched("orsc-matrix", f"{BCD}/Documents/26orsc-matrix.pdf", "pdf",
            why="2026 residential adoption matrix"),
    Watched("orsc-ch01", f"{BCD}/Documents/26orsc-ch01.pdf", "pdf",
            held="orsc-2023/26orsc-ch01.pdf", why="2026 ORSC Chapter 1"),
)


@dataclass
class Change:
    slug: str
    url: str
    status: str  # baseline / unchanged / changed / failed / new_row / gone_row / new_pdf
    why: str = ""
    old_text: str = ""
    new_text: str = ""
    note: str = ""


@dataclass
class Report:
    changes: list[Change] = field(default_factory=list)

    def by(self, *statuses: str) -> list[Change]:
        return [c for c in self.changes if c.status in statuses]

    @property
    def needs_reading(self) -> list[Change]:
        return self.by("changed", "new_row", "new_pdf")

    def markdown(self, day: str) -> str:
        lines = [f"# Building-code watch, {day}", ""]
        counts = {s: len(self.by(s)) for s in
                  ("changed", "new_row", "gone_row", "new_pdf", "failed", "baseline", "unchanged")}
        lines.append(", ".join(f"{n} {s}" for s, n in counts.items() if n) or "nothing watched")
        for status, title in (("changed", "Changed"), ("new_row", "New rows in the state list"),
                              ("new_pdf", "Re-issued ruling PDFs"),
                              ("gone_row", "Rows gone from the state list"),
                              ("failed", "Could not fetch"), ("baseline", "First copy kept"),
                              ("checked", "State rulings list")):
            rows = self.by(status)
            if rows:
                lines += ["", f"## {title}", ""]
                lines += [f"- `{c.slug}` {c.url}" + (f" -- {c.why}" if c.why else "")
                          + (f" ({c.note})" if c.note else "") for c in rows]
        return "\n".join(lines) + "\n"


def normalise(text: str) -> str:
    """Whitespace-insensitive, so a re-flowed page is not a change."""
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


def digest(text: str) -> str:
    return hashlib.sha256(normalise(text).encode("utf-8")).hexdigest()


def _text_of(kind: str, body: bytes) -> str:
    from flats.provenance.fetch import html_to_text, pdf_to_text

    if kind == "pdf":
        return pdf_to_text(body, extraction="plain")
    return html_to_text(body.decode("utf-8", errors="replace"))


def check_documents(
    watched: Iterable[Watched],
    get: Callable[[str], bytes],
    *,
    watch_dir: Path = WATCH,
    books: Path = BOOKS,
    pace: float = 5.0,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Change]:
    """Fetch each watched item and compare with the last copy (or the held file)."""
    latest = watch_dir / "latest"
    latest.mkdir(parents=True, exist_ok=True)
    out = []
    for i, w in enumerate(watched):
        if i and pace:
            sleep(pace)
        try:
            new_text = _text_of(w.kind, get(w.url))
        except Exception as exc:  # one bad page never stops the watch
            out.append(Change(w.slug, w.url, "failed", w.why, note=str(exc)[:200]))
            continue
        kept = latest / f"{w.slug}.txt"
        old_text = kept.read_text(encoding="utf-8") if kept.exists() else ""
        if not old_text and w.held and (books / w.held).exists():
            old_text = _text_of("pdf", (books / w.held).read_bytes())
        if not old_text:
            status = "baseline"
        elif digest(old_text) == digest(new_text):
            status = "unchanged"
        else:
            status = "changed"
        out.append(Change(w.slug, w.url, status, w.why,
                          old_text if status == "changed" else "",
                          new_text if status == "changed" else ""))
        kept.write_text(new_text, encoding="utf-8")
    return out


def load_inventory(path: Path = INVENTORY) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _file_of(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1].split("?")[0].lower()


def check_rulings(
    listed: Iterable[tuple[str, str, str]] | None,
    inventory: list[dict],
    get: Callable[[str], bytes],
    *,
    books: Path = BOOKS,
    pace: float = 2.0,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Change]:
    """Compare the state list (number, title, pdf url) and each held PDF with the inventory.

    The PDF file name is the key: numbers repeat across code programs. A PDF whose
    bytes differ from the inventory's sha256 was re-issued under the same name (the
    state does this every October with a new "Last updated" date).
    """
    out: list[Change] = []
    held = {r["file"].lower(): r for r in inventory if r.get("file")}
    seen = set()
    for number, title, url in listed or ():
        name = _file_of(url)
        seen.add(name)
        if name not in held:
            out.append(Change(name, url, "new_row", f"{number} {title}"))
    for name, row in held.items() if listed is not None else ():
        if name not in seen and row.get("type") in ("Code interpretation", "Alternate method"):
            # Appeals and bulletins sit in no public view, so absence says nothing there.
            out.append(Change(name, row.get("url", ""), "gone_row", f"{row.get('number')} {row.get('title')}"))
    for i, (name, row) in enumerate(sorted(held.items())):
        url = row.get("url", "")
        if not url or row.get("status") not in ("ok", ""):
            continue
        if i and pace:
            sleep(pace)
        try:
            body = get(url)
        except Exception as exc:
            out.append(Change(name, url, "failed", note=str(exc)[:200]))
            continue
        if hashlib.sha256(body).hexdigest() == row.get("sha256"):
            continue
        local = books / RULING_FOLDERS.get(row.get("type", ""), "") / row["file"]
        old = _text_of("pdf", local.read_bytes()) if local.exists() else ""
        new = _text_of("pdf", body)
        if old and digest(old) == digest(new):
            continue  # re-saved, same words
        out.append(Change(name, url, "new_pdf", f"{row.get('number')} {row.get('title')}",
                          old, new))
    listed_note = "list not read" if listed is None else f"{len(seen)} list rows read"
    out.append(Change("state-rulings", LIST_PAGES[0], "checked", note=f"{listed_note}, "
                      f"{len(held)} held ruling PDFs re-checked"))
    return out


def read_state_list(pages: Iterable[str] = LIST_PAGES) -> list[tuple[str, str, str]]:
    """Rows of the state's rulings list, read the way a visitor sees them.

    The pages fill their table by script (SharePoint SOAP calls that refuse a bare
    client), so a headless browser loads them.
    """
    from playwright.sync_api import sync_playwright

    rows: list[tuple[str, str, str]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for url in pages:
            page.goto(url, wait_until="networkidle", timeout=120_000)
            for tr in page.locator("table tbody tr").all():
                cells = [c.strip() for c in tr.locator("td").all_inner_texts()]
                links = [h for h in tr.locator("a").evaluate_all("els => els.map(e => e.href)")
                         if h.lower().endswith(".pdf")]
                if cells and links:
                    rows.append((cells[0], cells[1] if len(cells) > 1 else "", links[0]))
        browser.close()
    return rows


def safe_slug(text: str) -> str:
    return re.sub(r"[^a-z0-9.-]+", "-", text.lower()).strip("-")[:80]


def write_run(report: Report, day: str, watch_dir: Path = WATCH) -> Path:
    run = watch_dir / "runs" / day
    run.mkdir(parents=True, exist_ok=True)
    for c in report.needs_reading:
        stem = safe_slug(c.slug)
        if c.old_text:
            (run / f"{stem}.old.txt").write_text(c.old_text, encoding="utf-8")
        if c.new_text:
            (run / f"{stem}.new.txt").write_text(c.new_text, encoding="utf-8")
    (run / "report.md").write_text(report.markdown(day), encoding="utf-8")
    return run


def reading_requests(report: Report) -> list[tuple[dict, Change, object, object]]:
    """One cited batch request per changed page or re-issued PDF (FOLLOWUPS 230).

    A new row in the state list has no old text to compare, so it is not sent:
    the report already names it, and the next step is always to fetch its PDF.
    """
    from flats.watch.cited_read import watch_request

    out = []
    for i, c in enumerate(c for c in report.needs_reading if c.old_text and c.new_text):
        request, old, new = watch_request(f"bcode-{i:03d}", c.slug, c.url, c.why,
                                          c.old_text, c.new_text)
        out.append((request, c, old, new))
    return out


def reading_markdown(day: str, sent: list[tuple[dict, Change, object, object]],
                     answers: dict[str, dict], report: Report) -> str:
    from flats.watch.cited_read import answer_lines, render_lines

    lines = [f"# Building-code watch reading, {day}", "",
             "Each change line carries its citation into the old or new text, or is "
             "marked uncited.", ""]
    for request, c, old, new in sent:
        lines += [f"## {c.slug} ({c.status})", "", f"{c.url}", ""]
        message = answers.get(request["custom_id"])
        if message is None:
            lines += ["- not read", ""]
            continue
        lines += render_lines(answer_lines(message["content"], [old, new]),
                              [f"{c.slug} (old)", c.slug], need_cite=("CHANGE",)) + [""]
    for c in report.by("new_row"):
        lines += [f"## {c.slug} (new ruling listed)", "", f"- {c.why} -- {c.url}",
                  "- Next: fetch the PDF into its book folder and add it to inventory.csv.", ""]
    return "\n".join(lines) + "\n"
