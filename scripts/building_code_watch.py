"""Monthly watch of Oregon's building-code documents and the state pages about them.

Free part: fetch every watched page and PDF, plus the state's rulings list and each
held ruling PDF, and compare with the last copy. Paid part (``--read``): if anything
moved, each changed item is read old against new in one cited batch (half price, every
quote a pointer into the text; FOLLOWUPS 210, 217, 230)::

    uv run python scripts/building_code_watch.py            # free check, report only
    uv run python scripts/building_code_watch.py --read     # plus the credit read

Report: data/flats/books/building-codes/watch/runs/<date>/report.md, and reading.md
after --read (gitignored).
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from flats.watch.building_codes import (  # noqa: E402
    WATCHED,
    Report,
    check_documents,
    check_rulings,
    load_inventory,
    read_state_list,
    reading_markdown,
    reading_requests,
    write_run,
)


def _get(url: str) -> bytes:
    import httpx

    r = httpx.get(url, follow_redirects=True, timeout=120,
                  headers={"User-Agent": "Mozilla/5.0 (building-code watch)"})
    r.raise_for_status()
    if not (r.url.host == "oregon.gov" or r.url.host.endswith(".oregon.gov")):
        raise ValueError(f"redirected off oregon.gov to {r.url.host}")
    return r.content


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--read", action="store_true", help="read what changed, in one cited batch")
    p.add_argument("--no-rulings", action="store_true", help="skip the state list and ruling PDFs")
    p.add_argument("--watch-dir", type=Path, default=None,
                   help="keep copies and the run here instead of the real watch folder "
                        "(a dry run must not move the baseline)")
    a = p.parse_args()
    day = date.today().isoformat()
    where = {"watch_dir": a.watch_dir} if a.watch_dir else {}

    report = Report(check_documents(WATCHED, _get, **where))
    if not a.no_rulings:
        try:
            listed = read_state_list()
        except Exception as exc:  # the list needs a browser; never lose the rest of the run
            print(f"state list not read: {exc}", file=sys.stderr)
            listed = None  # unread: compare the held PDFs, claim nothing about rows
        report.changes += check_rulings(listed or None, load_inventory(), _get)
    run = write_run(report, day, **where)
    print(report.markdown(day))
    print(f"report: {run / 'report.md'}")

    if a.read and report.needs_reading:
        import cited_batch

        sent = reading_requests(report)
        answers = cited_batch.run(f"bcode-watch-{day}", [r for r, *_ in sent], run / "batch")
        if answers is None:
            return 3
        (run / "reading.md").write_text(reading_markdown(day, sent, answers, report), encoding="utf-8")
        print(f"reading: {run / 'reading.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
