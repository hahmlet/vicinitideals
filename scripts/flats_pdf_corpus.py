"""Prove that a change to the PDF reader or to pypdf leaves the stored code text alone.

Run it before the pypdf pin moves (FOLLOWUPS 224). Three commands:

``check`` reads every stored PDF document again from its own book, through the
same steps the fetch takes, and compares it with the store, letter for letter:

    python scripts/flats_pdf_corpus.py check --books DIR [--books DIR] [--fetch DIR]

``read`` writes every book's raw page text to a folder, and ``diff`` compares
two such folders, sorting what moved into kinds and listing every number that
came out different. Read once with the old pypdf and once with the new one:

    python scripts/flats_pdf_corpus.py read --books DIR --out before
    python scripts/flats_pdf_corpus.py read --books DIR --out after
    python scripts/flats_pdf_corpus.py diff before after

``read --reader pypdf`` reads with pypdf's own text extraction instead of ours,
to see what we would get by dropping the hold.

A second pypdf goes in a folder of its own, never in the shared environment:
``uv pip install --target DIR pypdf==X`` and ``PYTHONPATH=DIR``. The version in
use is printed first. A book is looked for by its address, the name the book
cache gives it. ``--shard 0/4`` splits a run. Nothing here writes to the store.
"""

from __future__ import annotations

import argparse
import difflib
import gzip
import importlib.util
import json
import logging
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from io import BytesIO
from pathlib import Path
from typing import Any

import pypdf

from flats.provenance import books
from flats.provenance.fetch import declared, pdf_to_text, slice_between
from flats.provenance.mend import restore_joins
from flats.provenance.pdf_hold import page_text
from flats.provenance.store import ProvenanceError, ProvenanceStore
from flats.rules.loader import load_rules

MODES = ("layout", "plain")
_PDF = b"%PDF-"
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


# -- what kind of difference -------------------------------------------------


def _solid(text: str) -> str:
    return "".join(text.split())


def kind(old: str, new: str) -> str:
    """What one changed passage did, worst first: a digit, then a letter, then a space."""
    a, b = _solid(old), _solid(new)
    if a == b:
        if Counter(_NUMBER.findall(old)) != Counter(_NUMBER.findall(new)):
            return "number re-spaced"
        return "spacing"
    if Counter(a) == Counter(b):
        return "reordered"
    if Counter(filter(str.isdigit, a)) != Counter(filter(str.isdigit, b)):
        return "number changed"
    if not Counter(b) - Counter(a):
        return "text lost"
    if not Counter(a) - Counter(b):
        return "text added"
    return "text changed"


def passages(old: str, new: str) -> list[tuple[str, str, int, str, str]]:
    """Each run of changed lines: (kind, tag, old line number, old, new)."""
    a, b = old.split("\n"), new.split("\n")
    if a == b:
        return []
    out = []
    for tag, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        # Lines that kept their characters one for one are judged one by one, so
        # a moved number is named on its own line, not on forty.
        if j - i == m - k and [_solid(x) for x in a[i:j]] == [_solid(y) for y in b[k:m]]:
            pairs = [(n + 1, x, y) for n, x, y in zip(range(i, j), a[i:j], b[k:m], strict=True)]
        else:
            pairs = [(i + 1, "\n".join(a[i:j]), "\n".join(b[k:m]))]
        out.extend((kind(x, y), tag, n, x, y) for n, x, y in pairs if x != y)
    # A line that moved shows as one passage without it and one with it. On a
    # page that kept every character, nothing was lost or changed.
    if Counter(_solid(old)) == Counter(_solid(new)):
        keep = {"spacing", "number re-spaced"}
        out = [(k if k in keep else "reordered", *rest) for k, *rest in out]
    return out


def numbers_moved(old: str, new: str) -> tuple[list[str], list[str]]:
    """The printed numbers only the old text has, and only the new text has."""
    a, b = Counter(_NUMBER.findall(old)), Counter(_NUMBER.findall(new))
    return sorted((a - b).elements()), sorted((b - a).elements())


# -- the books ---------------------------------------------------------------


def _documents() -> list[tuple[str, str, str, str, int, str]]:
    """Every stored document that was fetched: (path, url, start, end, nth, mode).

    ``mode`` is empty for a document no config declares any more: how it was
    read is not on record, so both modes are tried.
    """
    store = ProvenanceStore()
    on_record: dict[str, Any] = {path: doc for _, path, doc in declared(load_rules())}
    out = []
    for path in store.fetched():
        doc = on_record.get(path)
        if doc is None:
            out.append((path, store.load(path).url, "", "", 1, ""))
        else:
            out.append((path, doc.url, doc.start, doc.end, doc.nth, doc.extraction))
    return out


def _find(url: str, folders: Iterable[Path]) -> Path | None:
    name = books.cache_path(url).name
    for folder in folders:
        path = folder / name
        if path.is_file():
            with path.open("rb") as handle:
                if handle.read(len(_PDF)) == _PDF:
                    return path
    return None


def _download(url: str, folder: Path) -> str:
    """Fetch one book into ``folder``; the reason if it could not be had."""
    from flats.provenance.sources import fetch as fetch_source

    try:
        data = fetch_source(url).content
    except Exception as exc:  # noqa: BLE001 -- a book that is gone is reported, not fatal
        return f"{type(exc).__name__}: {str(exc)[:120]}"
    if data[: len(_PDF)] != _PDF:
        return "the address no longer serves a PDF"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / books.cache_path(url).name).write_bytes(data)
    return ""


def _is_pdf(url: str) -> bool:
    return "pdf" in url.lower()


# -- commands ----------------------------------------------------------------


def _read_pages(path: Path, mode: str, reader: str) -> list[str]:
    out = []
    for page in pypdf.PdfReader(BytesIO(path.read_bytes())).pages:
        if "/Contents" not in page:
            out.append("")
        elif reader == "pypdf":
            how = {} if mode == "plain" else {"extraction_mode": "layout"}
            out.append(page.extract_text(**how) or "")
        else:
            out.append(page_text(page, extraction=mode))
    return out


def read(args: argparse.Namespace) -> int:
    args.out.mkdir(parents=True, exist_ok=True)
    found = sorted({p.name: p for folder in args.books for p in folder.glob("*.pdf")}.items())
    found = _shard(found, args.shard)
    failed = 0
    for name, path in found:
        target = args.out / f"{path.stem}.json.gz"
        if target.is_file():
            continue
        got: dict[str, Any] = {"book": path.stem, "pypdf": pypdf.__version__}
        for mode in MODES:
            try:
                got[mode] = _read_pages(path, mode, args.reader)
            except Exception as exc:  # noqa: BLE001 -- recorded, and the diff shows it
                failed += 1
                got[mode] = f"{type(exc).__name__}: {exc}"[:200]
                print(f"{name} {mode}: {got[mode]}")
        with gzip.open(target, "wt", encoding="utf-8") as handle:
            json.dump(got, handle)
    print(f"read {len(found)} book(s); {failed} reading(s) failed")
    return 0


def diff(args: argparse.Namespace) -> int:
    used: dict[str, set[str]] = defaultdict(set)
    if not args.all_modes:
        for _, url, _, _, _, mode in _documents():
            used[books.cache_path(url).stem].update((mode,) if mode else MODES)
    readings = same = 0
    kinds: Counter[str] = Counter()
    touched: dict[str, set[tuple[str, str]]] = defaultdict(set)
    listed = []
    for target in sorted(args.after.glob("*.json.gz")):
        twin = args.before / target.name
        if not twin.is_file():
            print(f"{target.name}: not in {args.before}")
            continue
        old, new = (json.loads(gzip.open(p, "rt", encoding="utf-8").read()) for p in (twin, target))
        book = new["book"].removesuffix(".pdf")
        for mode in sorted(used.get(book, ())) if used else MODES:
            readings += 1
            if old[mode] == new[mode]:
                same += 1
                continue
            if isinstance(old[mode], str) or isinstance(new[mode], str):
                kinds["could not be read"] += 1
                touched["could not be read"].add((book, mode))
                continue
            for number, (a, b) in enumerate(zip(old[mode], new[mode], strict=True), 1):
                for what, _, line, before, after in passages(a, b):
                    kinds[what] += 1
                    touched[what].add((book, mode))
                    if what.startswith("number"):
                        gone, came = numbers_moved(before, after)
                        listed.append(
                            dict(book=book, mode=mode, page=number, line=line, kind=what,
                                 gone=gone, came=came, before=before, after=after)
                        )
    print(f"{readings} reading(s) of a book in a mode: {same} identical, {readings - same} differ")
    for what, count in kinds.most_common():
        print(f"  {what}: {count} passage(s) in {len(touched[what])} reading(s)")
    if args.numbers:
        args.numbers.write_text(json.dumps(listed, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{len(listed)} passage(s) with a moved number written to {args.numbers}")
    return 0 if same == readings else 1


def _again(path: Path, start: str, end: str, nth: int, mode: str, doc: str, kept: dict) -> str:
    """The document as a fetch would store it now (``fetch.fetch_text``, book in hand)."""
    if (path, mode) not in kept:
        kept.clear()  # one book at a time: the largest is 682 pages
        kept[(path, mode)] = pdf_to_text(path.read_bytes(), extraction=mode)
    return restore_joins(doc, slice_between(kept[(path, mode)], start, end, nth=nth))


def check(args: argparse.Namespace) -> int:
    store = ProvenanceStore()
    documents = [d for d in _documents() if args.only in d[0]]
    folders = [*args.books, *([args.fetch] if args.fetch else [])]
    by_url: dict[str, list] = defaultdict(list)
    for document in documents:
        by_url[document[1]].append(document)
    same = 0
    differ: list[str] = []
    missing: list[str] = []
    for url, wanted in _shard(sorted(by_url.items()), args.shard):
        book = _find(url, folders)
        why = "no copy of the book"
        if book is None and args.fetch and _is_pdf(url):
            why = _download(url, args.fetch)
            book = _find(url, folders)
        if book is None:
            if _is_pdf(url):
                missing.extend(f"{d[0]}: {why} ({url})" for d in wanted)
            continue
        kept: dict = {}
        print_ = books.fingerprint(book.read_bytes())
        for path, _, start, end, nth, declared_mode in sorted(wanted, key=lambda d: d[5]):
            stored = store.load(path).text
            best: list | None = None
            for mode in (declared_mode,) if declared_mode else MODES:
                try:
                    found = passages(stored, _again(book, start, end, nth, mode, path, kept))
                except ProvenanceError as exc:
                    found = [("not cut", "", 0, str(exc), "")]
                if best is None or len(found) < len(best):
                    best = found
            if not best:
                same += 1
                continue
            want = books.expected(store, path)
            source = "no page map" if not want else "same book" if want == print_ else "ANOTHER BOOK"
            counts = ", ".join(f"{n} {k}" for k, n in Counter(p[0] for p in best).most_common())
            differ.append(f"{path} [{source}{'' if declared_mode else ', not declared'}]: {counts}")
            if args.show:
                for what, _, line, before, after in best[: args.show]:
                    differ.append(f"    L{line} {what}\n      - {before[:300]!r}\n      + {after[:300]!r}")
    print(f"{same} stored document(s) read back unchanged")
    print(f"{sum(not d.startswith(' ') for d in differ)} differ")
    print("\n".join(f"  {d}" for d in differ))
    print(f"{len(missing)} not compared")
    print("\n".join(f"  {m}" for m in missing))
    return 1 if differ else 0


def _shard(items: Sequence, spec: str) -> Sequence:
    index, count = map(int, spec.split("/"))
    return items[index::count]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    a = commands.add_parser("check", help="every stored PDF document against its book")
    a.add_argument("--fetch", type=Path, help="download a missing book into this folder")
    a.add_argument("--only", default="", help="only documents whose path holds this")
    a.add_argument("--show", type=int, default=0, help="print this many passages per document")
    a.set_defaults(run=check)
    b = commands.add_parser("read", help="write every book's raw page text to a folder")
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--reader", choices=("ours", "pypdf"), default="ours")
    b.set_defaults(run=read)
    for command in (a, b):
        command.add_argument("--books", type=Path, action="append", help="a folder of books")
        command.add_argument("--shard", default="0/1")
    c = commands.add_parser("diff", help="compare two folders written by read")
    c.add_argument("before", type=Path)
    c.add_argument("after", type=Path)
    c.add_argument("--numbers", type=Path, help="write every passage with a moved number here")
    c.add_argument("--all-modes", action="store_true", help="not only the modes the store uses")
    c.set_defaults(run=diff)
    args = parser.parse_args(argv)
    if args.command != "diff":
        args.books = args.books or [books.CACHE]
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        logging.getLogger("flats").setLevel(logging.ERROR)
        print(f"pypdf {pypdf.__version__} from {Path(pypdf.__file__).parent}")
        if importlib.util.find_spec("fontTools"):
            # pypdf reads more of an embedded font when fontTools is there, so
            # the text can differ. The store was read without it.
            print("WARNING: fontTools is installed here; the stored corpus was read without it")
    sys.stdout.reconfigure(errors="backslashreplace")
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
