"""How the OM reader's arithmetic ties are doing (FOLLOWUPS 267).

One line per forwarded email read with the checks, newest first, then the
totals: how many came back complete, how many needed the second look and how
many it fixed, and how many were left for Steph (a total that does not add up,
or something the OM does not print). Read-only.

    docker compose exec -T -e PYTHONPATH=/app worker-default python scripts/om_check_ledger.py [days]
"""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime, timedelta


def ledger_lines(rows: list[tuple[datetime, str, dict]]) -> list[str]:
    from app.services.om_checks import summarize

    out: list[str] = []
    n = complete = looked = fixed_any = asks = missing = 0
    for received, subject, stored in rows:
        view = summarize(stored)
        if view is None:
            continue
        n += 1
        fixed = [c["key"] for c in view["checks"] if c.get("fixed")]
        complete += view["complete"]
        looked += view["second_look"]
        fixed_any += bool(fixed)
        asks += bool(view["asks"])
        missing += bool(view["missing"])
        out.append(
            f"{received:%m-%d} {view['tied']}/{view['run']} tie"
            f"{' COMPLETE' if view['complete'] else ''}"
            f"{' second-look' if view['second_look'] else ''}"
            f"{' fixed=' + ','.join(fixed) if fixed else ''}"
            f"{' off=' + ','.join(c['key'] for c in view['asks'] + view['notes']) if view['asks'] or view['notes'] else ''}"
            f"{' missing=' + '/'.join(view['missing']) if view['missing'] else ''}"
            f"  {(subject or '')[:60]}"
        )
    if n:
        out.append("")
        out.append(f"{n} OMs: {complete} complete; {looked} needed a second look, "
                   f"{fixed_any} of them fixed by it; {asks} with a total that does not add up; "
                   f"{missing} missing something the deal needs.")
    else:
        out.append("No OMs read with the checks yet.")
    return out


async def main(days: int) -> int:
    from sqlalchemy import select

    from app.db import AsyncSessionLocal
    from app.models.email_ingest import InboundEmail

    since = datetime.now(UTC) - timedelta(days=days)
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(InboundEmail.received_at, InboundEmail.subject, InboundEmail.om_checks)
            .where(InboundEmail.om_checks.is_not(None), InboundEmail.received_at >= since)
            .order_by(InboundEmail.received_at.desc())
        )
        rows = [(r[0], r[1], r[2]) for r in result.all()]
    print("\n".join(ledger_lines(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 90)))
