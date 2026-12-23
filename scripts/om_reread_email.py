"""Re-read one forwarded email's OM with the current reader (FOLLOWUPS 258).

Use after a reader fix, so Steph need not forward the email again. Replaces
that email's ``om_reader`` suggestions and reader notes and appends the run to
its debug log; the email must still be awaiting review and its PDF still staged
in Redis (7 days). One Claude call, about $0.15 for a 10-page OM.

    docker compose exec -T -e PYTHONPATH=/app worker-default python scripts/om_reread_email.py <inbound_email_id>
"""

from __future__ import annotations

import asyncio
import sys
from uuid import UUID


async def main(email_id: str) -> int:
    import redis
    from sqlalchemy import delete

    from app.config import settings
    from app.db import AsyncSessionLocal
    from app.models.email_ingest import (
        EmailDealSuggestion,
        InboundEmail,
        InboundEmailStatus,
        SuggestionSourceType,
    )
    from app.tasks.email_ingest import (
        _clean_address,
        _county_facts,
        _persist_om_fields,
        _persist_om_lines,
        _persist_om_models,
        _read_om_for_email,
    )

    if not settings.anthropic_api_key:
        print("ANTHROPIC_API_KEY is not set; nothing to do.")
        return 2
    r = redis.from_url(settings.redis_url, decode_responses=False)
    async with AsyncSessionLocal() as session:
        row = await session.get(InboundEmail, UUID(email_id))
        if row is None:
            print(f"No inbound email {email_id}.")
            return 2
        if row.status != InboundEmailStatus.pending_review.value:
            print(f"Email is {row.status}, not awaiting review; left alone.")
            return 2
        log: list[str] = ["--- re-read by scripts/om_reread_email.py ---"]
        reading = await _read_om_for_email(row, row.body_text, list(row.attachments_meta or []), r, log)
        if reading is None:
            print("\n".join(log))
            await session.commit()  # keep the failure note on the row
            return 1
        await _clean_address(reading, log)  # as the live pipeline does
        await _county_facts(session, row, reading, log)  # lot size, tax... from county records
        await session.execute(delete(EmailDealSuggestion).where(
            EmailDealSuggestion.inbound_email_id == row.id,
            EmailDealSuggestion.source_type == SuggestionSourceType.om_reader.value,
        ))
        n = _persist_om_fields(session, row, reading) + _persist_om_lines(session, row, reading)
        n += _persist_om_models(session, row, reading)  # every other set the OM prints
        await session.flush()
        from app.services.om_derived import add_derived

        n += await add_derived(session, row.id)
        log.append(f"Suggestions replaced: {n}")
        row.debug_log = ((row.debug_log or "") + "\n" + "\n".join(log)).strip()
        await session.commit()
    print("\n".join(log))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(asyncio.run(main(sys.argv[1])))
