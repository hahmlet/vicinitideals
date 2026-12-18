"""Fill occupancy and other income on OMs read before they were worked out.

One-shot (FOLLOWUPS 268, Steph 12-16): every OM still awaiting review gets the
fields ``app/services/om_derived.py`` works out, where they are blank. Dry run
by default; ``--apply`` writes.

    docker compose exec -T -e PYTHONPATH=/app worker-default python scripts/om_fill_derived.py [--apply]
"""

from __future__ import annotations

import asyncio
import sys


async def main(apply: bool) -> int:
    from sqlalchemy import select

    from app.db import AsyncSessionLocal
    from app.models.email_ingest import EmailDealSuggestion, InboundEmail
    from app.services.om_derived import add_derived, derive

    async with AsyncSessionLocal() as session:
        jobs = (await session.execute(
            select(InboundEmail).where(InboundEmail.status == "pending_review").order_by(InboundEmail.received_at)
        )).scalars().all()
        total = 0
        for job in jobs:
            rows = (await session.execute(select(EmailDealSuggestion).where(
                EmailDealSuggestion.inbound_email_id == job.id, EmailDealSuggestion.source_type == "om_reader",
            ))).scalars().all()
            new = derive(rows)
            for n in new:
                print(f"{job.id} {(job.subject or '')[:40]!r}: {n['field_path']} = {n['suggested_value']}"
                      f"  ({n['printed_value'][2:]})")
            if new and apply:
                await add_derived(session, job.id)
            total += len(new)
        if apply:
            await session.commit()
    print(f"{total} field(s) {'filled' if apply else 'would be filled (dry run; --apply writes)'}.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main("--apply" in sys.argv[1:])))
