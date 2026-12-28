"""Which tax lots own a share of a private tract (FOLLOWUPS 562).

A private lane is often a tract of the plat that made the lots, held in shares
by them, and the county's roll says so in the lot's description: "D W ESTATES,
LOT 1, INC UND INT TRACT A". Such a lot may drive the lane; a lot beside it
that owns none has no say in it (:mod:`flats.geom.drive_ground`).

This step pulls the TLIDs of the lots so described from the City of Portland's
free tax lot layer (no names, no values) and writes them to
``data/flats/tract_shares/<date>/shares.parquet``. The download is untrusted
data: parsed as JSON and matched, never run. Re-pull yearly with the tax roll.
A lot outside the layer reads as owning none, which only ever turns a drive
away from a lane.

    uv run python -m flats.ingest.tract_shares --out data/flats/tract_shares/2026-12-27
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from pathlib import Path

from flats.ingest.shared_court import LOTS_URL

ROOT = Path(__file__).resolve().parents[2]
SHARES = "shares.parquet"
META = "shares.json"
#: The pull the screen reads (committed: under 0.1 MB).
CURRENT = ROOT / "data" / "flats" / "tract_shares" / "2026-12-27" / SHARES
WHERE = "LEGAL_DESC LIKE '%UND%TR%'"
PAGE = 1000
#: "INC UND INT TRACT A", "INC UND 1/7 INT TRACT A&B", "UND INT IN TRACT C".
_SHARE = re.compile(r"\bUND\b[^,]{0,24}\bINT\b[^,]{0,8}\bTR(?:ACTS?)?\b")


def owns(legal: str | None) -> bool:
    """Whether a tax lot's description gives it a share of a tract."""
    return bool(_SHARE.search(" ".join(str(legal or "").upper().split())))


def _pages(get: Callable[[dict[str, str]], dict[str, object]]) -> Iterator[dict[str, object]]:
    at = 0
    while True:
        body = get({
            "where": WHERE, "outFields": "TLID,LEGAL_DESC", "returnGeometry": "false", "f": "json",
            "orderByFields": "OBJECTID", "resultOffset": str(at), "resultRecordCount": str(PAGE),
        })
        got = body.get("features")
        if not isinstance(got, list):
            raise SystemExit(f"{LOTS_URL}: {str(body)[:200]}")
        yield from (f.get("attributes") or {} for f in got)
        at += len(got)
        if not got or not body.get("exceededTransferLimit"):
            return


def run(out: Path, log: Callable[[str], None] = print) -> Path:
    import httpx
    import pandas as pd

    with httpx.Client(timeout=120) as client:
        def get(params: dict[str, str]) -> dict[str, object]:
            got = client.get(f"{LOTS_URL}/query", params=params)
            got.raise_for_status()
            return got.json()

        rows = list(_pages(get))
    kept = sorted({str(r["TLID"]).rstrip() for r in rows if r.get("TLID") and owns(str(r.get("LEGAL_DESC")))})
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"TLID": kept}).to_parquet(out / SHARES, index=False, compression="zstd")
    meta = {
        "url": LOTS_URL, "where": WHERE, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "read": len(rows), "kept": len(kept),
    }
    (out / META).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    log(json.dumps(meta))
    return out / SHARES


def load(path: Path = CURRENT) -> frozenset[str]:
    import pandas as pd

    return frozenset(pd.read_parquet(path, columns=["TLID"])["TLID"].astype(str)) if path.is_file() else frozenset()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args(argv).out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
