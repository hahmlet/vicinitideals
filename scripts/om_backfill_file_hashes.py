"""Give OM jobs from before FOLLOWUPS 275 their file hashes (one-shot).

Duplicate OMs are matched on ``attachments_meta[].sha256``, which older rows do
not have. Their hash sits in Redis beside the staged file for 7 days; this
copies it over. Safe to run again; files already gone from Redis are left as
they are. Dry run unless ``--apply``.

    docker compose exec -T -e PYTHONPATH=/app worker-om python scripts/om_backfill_file_hashes.py [--apply]
"""

from __future__ import annotations

import asyncio
import sys


async def main(apply: bool) -> int:
    import redis
    from sqlalchemy import select

    from app.config import settings
    from app.db import AsyncSessionLocal
    from app.models.email_ingest import InboundEmail

    r = redis.from_url(settings.redis_url, decode_responses=False)
    filled = gone = 0
    async with AsyncSessionLocal() as session:
        for row in (await session.execute(select(InboundEmail))).scalars().all():
            metas, changed = [], False
            for m in row.attachments_meta or []:
                m = dict(m)
                tid = m.get("proforma_task_id")
                if tid and not m.get("sha256"):
                    sha = r.get(f"proforma:{tid}:file_hash")
                    if sha:
                        m["sha256"] = sha.decode()
                        changed = True
                        filled += 1
                    else:
                        gone += 1
                metas.append(m)
            if changed:
                print(f"{row.id} {row.status}: {[m.get('filename') for m in metas]}")
                row.attachments_meta = metas
        if apply:
            await session.commit()
        else:
            await session.rollback()
    print(f"{'Filled' if apply else 'Would fill'} {filled} file(s); {gone} no longer in Redis.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main("--apply" in sys.argv[1:])))
