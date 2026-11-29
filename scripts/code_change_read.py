"""Read what changed in the code documents the monthly sweep flagged (FOLLOWUPS 217, 230).

The free sweep (``python -m flats.provenance.fetch --all --check --pace 60 ...``)
prints ``CHANGED <path>`` for each stored document its source no longer matches.
This takes that log, re-fetches each one into memory (the store is not touched),
and lines old against new. A value whose cited lines still read the same only
moved, which ``fetch --refresh --repoint`` handles without a read. Every value
whose lines changed goes to the model in one batch, one request per document,
with citations on::

    uv run python scripts/code_change_read.py --log data/flats/credit/check-<date>.log
    uv run python scripts/code_change_read.py --log ... --dry-run   # count and price only

Report: data/flats/credit/reads/<date>-code-changes/report.md (gitignored).
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from flats.provenance.fetch import declared, fetch_text, implausible  # noqa: E402
from flats.provenance.repoint import _citations, line_map, move_quote  # noqa: E402
from flats.provenance.sources import fetch as fetch_source  # noqa: E402
from flats.provenance.store import ProvenanceStore, parse_quote  # noqa: E402
from flats.rules.loader import CONFIG_ROOT, load_rules  # noqa: E402
from flats.watch.cited_read import (  # noqa: E402
    Stranded,
    answer_lines,
    code_change_request,
    estimate_usd,
    findings,
    render_lines,
)

OUT = ROOT / "data" / "flats" / "credit" / "reads"
_CHANGED = re.compile(r"CHANGED (\S+\.txt)")


def changed_paths(log: Path) -> list[str]:
    return sorted(set(_CHANGED.findall(log.read_text(encoding="utf-8", errors="replace"))))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--log", type=Path, help="the sweep's log (CHANGED lines)")
    p.add_argument("--paths", nargs="*", default=[], help="store paths, instead of or as well as --log")
    p.add_argument("--pace", type=float, default=60.0, help="seconds between fetches")
    p.add_argument("--dry-run", action="store_true", help="build and price the batch, send nothing")
    a = p.parse_args()
    paths = sorted(set(a.paths) | set(changed_paths(a.log) if a.log else ()))
    if not paths:
        print("nothing changed")
        return 0

    layers = load_rules(CONFIG_ROOT, strict=False)
    docs = {path: doc for _layer, path, doc in declared(layers)}
    store = ProvenanceStore(None)
    out = OUT / f"{date.today().isoformat()}-code-changes"
    (out / "new").mkdir(parents=True, exist_ok=True)

    sections: list[str] = []
    requests: list[dict] = []
    meta: dict[str, tuple] = {}
    for i, path in enumerate(paths):
        doc = docs.get(path)
        if doc is None or not store.exists(path):
            sections += [f"## {path}", "", "- not declared or not stored: skipped", ""]
            continue
        if i and a.pace:
            time.sleep(a.pace)
        try:
            body = fetch_source(doc.url).content
            new_text = fetch_text(doc.url, path=path, get=lambda _u, b=body: b, start=doc.start,
                                  end=doc.end, nth=doc.nth, extraction=doc.extraction)
        except Exception as exc:  # one bad fetch never stops the read
            sections += [f"## {path}", "", f"- could not fetch: {str(exc)[:200]}", ""]
            continue
        (out / "new" / path.replace("/", "__")).write_text(new_text, encoding="utf-8")
        old_lines, new_lines = store.load(path).text.splitlines(), new_text.splitlines()
        # A thin document (an OAR page) may stay thin; one that shrank to a stub has moved.
        shrank = len(new_lines) < len(old_lines) // 4
        problem = implausible(new_text) if (shrank or not doc.allow_thin) else ""
        if problem:
            sections += [f"## {path}", "", f"- **source broken**: {problem} "
                         f"({len(old_lines)} -> {len(new_lines)} lines). Find the new URL; "
                         "nothing was read.", ""]
            continue
        mapping = line_map(old_lines, new_lines)
        moved = 0
        stranded: list[Stranded] = []
        for key, value, cite, quote in _citations(layers, path):
            try:
                _after, lost = move_quote(quote, mapping)
            except Exception:
                continue
            if not lost:
                moved += 1
                continue
            stranded.append(Stranded(key, value, cite, quote, parse_quote(quote).spans))
        head = [f"## {path}", "", f"- {len(old_lines)} -> {len(new_lines)} lines; "
                f"{moved} value(s) only moved (`--refresh --repoint` follows them), "
                f"{len(stranded)} whose cited lines changed"]
        if not stranded:
            sections += head + [""]
            continue
        cid = f"doc-{len(requests):03d}"
        request, old, new, clipped = code_change_request(cid, path, old_lines, new_lines,
                                                         stranded, mapping)
        requests.append(request)
        meta[cid] = (path, head, stranded, old, new, clipped)

    print(f"{len(requests)} request(s), ceiling ${estimate_usd(requests):.2f}")
    answers = {} if a.dry_run else None
    if requests and not a.dry_run:
        import cited_batch

        answers = cited_batch.run(f"code-changes-{date.today().isoformat()}", requests, out)
        if answers is None:
            return 3
    for cid, (path, head, stranded, old, new, clipped) in meta.items():
        sections += head
        message = (answers or {}).get(cid)
        if message is None:
            sections += ["- not read" + (" (dry run)" if a.dry_run else ""), ""]
            continue
        items, rest = findings(answer_lines(message["content"], [old, new]))
        for f in items:
            item = stranded[f.item - 1] if 0 < f.item <= len(stranded) else None
            where = "/".join(str(k) for k in item.key[:3]) if item else "?"
            note = " (window clipped -- read the whole chapter)" if item and clipped[f.item - 1] else ""
            sections.append(f"- **{f.verdict}** {where} `{item.quote if item else ''}`{note}")
            sections += ["  " + ln for ln in render_lines(f.lines[1:], [f"{path} (old)", path])]
        sections += render_lines(rest, [f"{path} (old)", path]) + [""]

    report = [f"# Code changes read {date.today().isoformat()}", "",
              "Verdicts about the new text carry a citation into it, or are marked "
              "cannot_tell (uncited). `removed` and `cannot_tell` always need a person.", ""]
    name = "report.dry-run.md" if a.dry_run else "report.md"
    (out / name).write_text("\n".join(report + sections) + "\n", encoding="utf-8")
    print(f"report: {out / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
