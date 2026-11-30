"""Delete bot sign-up accounts (2026-11-30 incident).

A bot opened accounts named "Test" in strangers' email addresses (and earlier
a couple whose "name" was a spam link), none of which ever joined an
organization. Sign-up is now invite-only; this removes what it left behind.

A user is purged only when ALL hold:
  * org_id IS NULL (never joined or created an organization)
  * name is exactly "Test", or contains "payment available" (spam-link names)
  * no row in any table holds a foreign key to the user

Dry run by default; --apply deletes. Re-runnable.

    docker compose run --rm api python scripts/purge_spam_signups.py [--apply]
"""
from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import text

from app.db import AsyncSessionLocal

CANDIDATES = text(
    """
    SELECT id, email, created_at FROM users
    WHERE org_id IS NULL
      AND (name = 'Test' OR name ILIKE '%payment available%')
    ORDER BY created_at
    """
)

# Every (table, column) with a foreign key onto users.id.
FK_REFS = text(
    """
    SELECT format('%I.%I', n.nspname, c.relname) AS tbl, a.attname AS col
    FROM pg_constraint k
    JOIN pg_class c ON c.oid = k.conrelid
    JOIN pg_namespace n ON n.oid = c.relnamespace
    JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1]
    WHERE k.contype = 'f' AND k.confrelid = 'public.users'::regclass
    """
)


async def main(apply: bool) -> None:
    async with AsyncSessionLocal() as session:
        users = (await session.execute(CANDIDATES)).all()
        refs = (await session.execute(FK_REFS)).all()
        ids = [u.id for u in users]

        referenced: set = set()
        for tbl, col in refs:
            rows = await session.execute(
                text(f"SELECT DISTINCT {col} FROM {tbl} WHERE {col} = ANY(:ids)"),
                {"ids": ids},
            )
            referenced.update(r[0] for r in rows)

        doomed = [u for u in users if u.id not in referenced]
        print(f"candidates: {len(users)}  kept (have linked rows): {len(referenced)}  to delete: {len(doomed)}")
        for u in users:
            if u.id in referenced:
                print(f"  KEEP {u.created_at:%Y-%m-%d %H:%M} {u.email}")

        if not apply:
            print("dry run -- pass --apply to delete")
            return
        if doomed:
            await session.execute(
                text("DELETE FROM users WHERE id = ANY(:ids)"),
                {"ids": [u.id for u in doomed]},
            )
            await session.commit()
        print(f"deleted {len(doomed)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true")
    asyncio.run(main(ap.parse_args().apply))
