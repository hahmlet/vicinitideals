"""Monthly watch of Oregon's building-code documents and the state pages about them.

Free part: fetch every watched page and PDF, plus the state's rulings list and each
held ruling PDF, and compare with the last copy. Paid part (``--read``): if anything
moved, one credit worker reads old against new and reports what changed and whether
it matters (FOLLOWUPS 210, 217)::

    uv run python scripts/building_code_watch.py            # free check, report only
    uv run python scripts/building_code_watch.py --read     # plus the credit read

Report: data/flats/books/building-codes/watch/runs/<date>/report.md (gitignored).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flats.watch.building_codes import (  # noqa: E402
    WATCHED,
    Report,
    check_documents,
    check_rulings,
    load_inventory,
    read_state_list,
    reading_brief,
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
    p.add_argument("--read", action="store_true", help="send what changed to one credit worker")
    p.add_argument("--budget", type=float, default=5.0, help="credit worker cap, USD")
    p.add_argument("--no-rulings", action="store_true", help="skip the state list and ruling PDFs")
    a = p.parse_args()
    day = date.today().isoformat()

    report = Report(check_documents(WATCHED, _get))
    if not a.no_rulings:
        try:
            listed = read_state_list()
        except Exception as exc:  # the list needs a browser; never lose the rest of the run
            print(f"state list not read: {exc}", file=sys.stderr)
            listed = None  # unread: compare the held PDFs, claim nothing about rows
        report.changes += check_rulings(listed or None, load_inventory(), _get)
    run = write_run(report, day)
    print(report.markdown(day))
    print(f"report: {run / 'report.md'}")

    if a.read and report.needs_reading:
        brief = run / "brief.md"
        brief.write_text(reading_brief(report, run), encoding="utf-8")
        # Fetched text is untrusted: the reader gets Read/Grep/Glob only, inside the run folder.
        return subprocess.call([sys.executable, str(ROOT / "scripts" / "credit_worker.py"),
                                "--name", f"bcode-watch-{day}", "--tier", "1",
                                "--budget", str(a.budget), "--brief", str(brief), "--cwd", str(run),
                                "--read-only"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
