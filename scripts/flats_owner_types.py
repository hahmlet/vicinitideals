"""The type of owner each lot has: redraw the list, and load it onto a county copy (FOLLOWUPS 620).

``fetch`` reads two public layers (the region's tax lots, for the assessor's
owner of record, and Multnomah County's, for why a lot is not taxed), answers
each owner's TYPE (``flats/config/owner_types.yaml``) and writes
``flats/config/owner_types.csv``: a lot number and a type, for churches,
nonprofits and public owners. A name is read to be sorted and dropped; none is
written or printed. ``load`` replaces one county copy's ``flats.lot_owners``
with the list. A FILTER on the Lots page, never a colour.

    python scripts/flats_owner_types.py fetch [--dry-run]     # about 5 minutes
    docker compose run --rm api python scripts/flats_owner_types.py load --snapshot <flats.snapshots id> [--dry-run]

Run ``fetch`` at each county refresh and set ``retrieved`` in the config; run
``load`` once for every new county copy. ``fetch`` stops, writing nothing, when it
finds under 90 percent of the lots already listed.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from flats.ingest import county_accounts, owner_types  # noqa: E402

KEEP_SHARE = 0.9


def exemptions() -> dict[str, frozenset[str]]:
    """Multnomah's exemption codes by parcel number, every record of a parcel together."""
    from scripts.flats_county_accounts import download

    url = next(layer.url for layer in county_accounts.LAYERS if layer.name == "multnomah")
    layer = county_accounts.Layer(
        "exemptions", url, ("MAPTAXLOT", "EXEMPTION"), "OBJECTID", where="EXEMPTION IS NOT NULL AND EXEMPTION <> ''"
    )
    out: dict[str, frozenset[str]] = {}
    for row in download(layer):
        tlid = str(row["MAPTAXLOT"] or "").rstrip()
        out[tlid] = out.get(tlid, frozenset()) | owner_types.codes(row["EXEMPTION"])
    return out


def write(found: dict[owner_types.Key, str], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(owner_types.FIELDS)
        writer.writerows((*key, found[key]) for key in sorted(found))


def fetch(*, dry_run: bool = False) -> dict[str, Any]:
    from scripts.flats_owner_records import layer

    rules = owner_types.load_rules()
    found = owner_types.gather(layer(), exemptions(), rules)
    held = len(owner_types.read_list(rules.path)) if rules.path.exists() else 0
    if len(found) < KEEP_SHARE * held:
        raise SystemExit(f"STOPPED, nothing written: {len(found)} lots found, {held} listed now")
    if not dry_run:
        write(found, rules.path)
    by = Counter((county, kind) for (county, _), kind in found.items())
    return {
        "lots": len(found), "listed_before": held, "dry_run": dry_run,
        "by": {f"{county} {kind}": n for (county, kind), n in sorted(by.items())},
    }


async def load(db_url: str, *, snapshot_id: int, path: Path | None = None, dry_run: bool = False) -> dict[str, Any]:
    """Replace ``flats.lot_owners`` for one snapshot with the list."""
    import asyncpg

    rules = owner_types.load_rules()
    records = [(*key, kind) for key, kind in owner_types.read_list(path or rules.path).items()]
    if unknown := {kind for _, _, kind in records} - set(rules.words):
        raise SystemExit(f"the list holds types the config does not name: {sorted(unknown)}")
    report: dict[str, Any] = {"snapshot_id": snapshot_id, "dry_run": dry_run, "listed": len(records)}
    conn = await asyncpg.connect(db_url.replace("postgresql+asyncpg://", "postgresql://", 1))
    try:
        tx = conn.transaction()
        await tx.start()
        try:
            if await conn.fetchrow("SELECT id FROM flats.snapshots WHERE id = $1", snapshot_id) is None:
                raise SystemExit(f"no flats.snapshots row {snapshot_id}")
            await conn.execute("CREATE TEMP TABLE tmp_owners (county text, tlid text, kind text) ON COMMIT DROP")
            await conn.copy_records_to_table("tmp_owners", records=records, columns=["county", "tlid", "kind"])
            removed = await conn.execute("DELETE FROM flats.lot_owners WHERE snapshot_id = $1", snapshot_id)
            report["removed"] = int(removed.split()[-1])
            # The lot table pads some TLIDs; the list strips them. Match both ways.
            status = await conn.execute(
                """
                INSERT INTO flats.lot_owners (lot_id, snapshot_id, kind)
                SELECT l.id, l.snapshot_id, t.kind
                FROM tmp_owners t
                JOIN flats.lots l ON l.snapshot_id = $1 AND l.county = t.county AND rtrim(l.tlid) = t.tlid
                ON CONFLICT (lot_id) DO NOTHING
                """,
                snapshot_id,
            )
            report["written"] = int(status.split()[-1])
            kinds = await conn.fetch(
                "SELECT kind, count(*)::int AS n FROM flats.lot_owners WHERE snapshot_id = $1 GROUP BY kind ORDER BY kind",
                snapshot_id,
            )
            report["by_kind"] = {r["kind"]: r["n"] for r in kinds}
        except BaseException:
            await tx.rollback()
            raise
        if dry_run:
            await tx.rollback()
        else:
            await tx.commit()
            await conn.execute("ANALYZE flats.lot_owners")
    finally:
        await conn.close()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    get = sub.add_parser("fetch", help="redraw flats/config/owner_types.csv from the two layers")
    get.add_argument("--dry-run", action="store_true", help="count, write nothing")
    put = sub.add_parser("load", help="replace one snapshot's flats.lot_owners rows with the list")
    put.add_argument("--snapshot", type=int, required=True, help="flats.snapshots id the lots belong to")
    put.add_argument("--db-url", default=None, help="default: app settings' database_url")
    put.add_argument("--dry-run", action="store_true", help="do the work in a transaction and roll it back")
    args = parser.parse_args(argv)
    if args.command == "fetch":
        report = fetch(dry_run=args.dry_run)
    else:
        db_url = args.db_url
        if db_url is None:
            from app.config import settings

            db_url = settings.database_url
        report = asyncio.run(load(db_url, snapshot_id=args.snapshot, dry_run=args.dry_run))
    print(json.dumps(report, indent=2))
    return 0 if report.get("written", report.get("lots")) else 1


if __name__ == "__main__":
    sys.exit(main())
