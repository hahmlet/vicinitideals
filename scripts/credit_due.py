"""Say at session start when the monthly API-credit jobs are due (FOLLOWUPS 217, 231).

The credit refreshes on the 7th, so the jobs run from the 8th. From then until the
month's marker exists, every session opens with one line saying so::

    python scripts/credit_due.py            # print the notice if due (SessionStart hook)
    python scripts/credit_due.py --done     # mark this month's jobs finished

The marker lives in gitignored data/flats/credit/monthly/<YYYY-MM>.done.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

RUN_DAY = 8  # the day after the credit refreshes (Steph 2026-12-01)
MARKERS = Path(__file__).resolve().parents[1] / "data" / "flats" / "credit" / "monthly"


def cycle(today: date) -> str:
    """The month whose jobs are owed: before the 8th, last month's run still covers it."""
    if today.day >= RUN_DAY:
        return f"{today:%Y-%m}"
    year, month = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    return f"{year:04d}-{month:02d}"


def notice(today: date, markers: Path = MARKERS) -> str:
    key = cycle(today)
    if (markers / f"{key}.done").exists() or key < "2026-12":
        return ""
    return (f"Monthly API-credit jobs for {key} are due (credit refreshed on the 7th): "
            "follow the standing orders in docs/followups/217-api-credit-tiers.md, then run "
            "`python scripts/credit_due.py --done`.")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--done", action="store_true", help="mark this month's jobs finished")
    a = p.parse_args()
    if a.done:
        MARKERS.mkdir(parents=True, exist_ok=True)
        path = MARKERS / f"{cycle(date.today())}.done"
        path.write_text(f"{date.today().isoformat()}\n", encoding="utf-8")
        print(f"marked {path.name}")
        return 0
    text = notice(date.today())
    if text:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
