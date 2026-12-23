"""Fill OM-made deals' empty lot size, year built, building size and tax
from the county's records (Steph 12-23; ``app/services/om_county_backfill``).

Dry run by default: prints what each deal would get and changes nothing.
``--apply`` writes it. Never runs Calculate; a deal's results change only
when someone next presses it.

    docker compose exec -T worker-default python scripts/om_county_facts_backfill.py
    docker compose exec -T worker-default python scripts/om_county_facts_backfill.py --email <inbound_email_id>
    ... --apply            write the changes
    ... --no-tax-line      fill the facts but leave every deal's empty tax line alone
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from uuid import UUID

# Self-locating: the repo root on the path, so no PYTHONPATH is needed.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    parser.add_argument("--email", type=UUID, default=None, help="only this inbound email's deal")
    parser.add_argument("--no-tax-line", action="store_true", help="leave the deals' tax lines alone")
    args = parser.parse_args(argv)

    from app.db import AsyncSessionLocal
    from app.services import om_county_facts as ocf
    from app.services.om_county_backfill import emails_to_check, plan_email

    changed = 0
    async with AsyncSessionLocal() as session, ocf.Web() as web:
        emails = await emails_to_check(session, args.email)
        print(f"{len(emails)} OM-made deal(s) to check{'' if args.apply else ' (dry run: nothing is written)'}")
        for row in emails:
            plan = await plan_email(session, row, web=web, flats=ocf.flats_reader(session),
                                    tax_line=not args.no_tax_line)
            print(f"\n{plan.name or row.subject} (email {row.id})")
            for line in plan.changes:
                print(f"  + {line}")
            for line in plan.skipped:
                print(f"  - {line}")
            if plan.changes:
                changed += 1
                if args.apply:
                    plan.apply()
                    await session.flush()
        if args.apply:
            await session.commit()
    print(f"\n{changed} deal(s) {'changed' if args.apply else 'would change'}.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
