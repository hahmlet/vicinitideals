"""Load the frozen Running Costs page's inputs into the site's Factory tab (DECISIONS O-pages).

The old page (a claude.ai artifact) was frozen on 2026-11-28 into Factory-Sim's
``docs/planning/logistics/move-2026-11-28/running-costs-page-live.html``. Its script carries
the inputs Factory-Sim built for it (``const DATA = {...};``): the settings for each case, the
machines, the base load, the plan in force and the calculator's own totals. It had no database:
everything changed on it was a what-if, so there is nothing else to carry.

This reads the page (or a JSON file of the same inputs) and publishes it under a key, as the
publish route does: the inputs are checked first, and refused when the site's sums disagree
with the calculator's totals inside them. A publish replaces what the key held.

Usage::

    uv run python scripts/factory_costs_import.py <running-costs-page-live.html>
    uv run python scripts/factory_costs_import.py --json tests/fixtures/factory/running-costs-inputs.json
    uv run python scripts/factory_costs_import.py <page.html> --write-json <inputs.json>   # no database
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Any

from app.factory import costs_store

_DATA = re.compile(r"const DATA = (\{.*?\});\r?\n", re.S)


def read_page(path: Path) -> dict[str, Any]:
    """The inputs a built Running Costs page carries."""
    text = path.read_text(encoding="utf-8")
    m = _DATA.search(text)
    if not m:
        raise ValueError(f"{path} carries no 'const DATA = {{...}};'")
    return json.loads(m.group(1).replace("<\\/", "</"))


async def _main(args: argparse.Namespace) -> int:
    if args.json:
        data = json.loads(Path(args.json).read_text(encoding="utf-8"))
        source = args.source or f"inputs {Path(args.json).name}"
    else:
        data = read_page(Path(args.page))
        source = args.source or "frozen Running Costs page, 2026-11-28"
    errors = costs_store.check_inputs(data)
    if errors:
        print("refused:", *errors, sep="\n  ", file=sys.stderr)
        return 1
    if args.write_json:
        Path(args.write_json).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        print("inputs written:", args.write_json)
        return 0
    if not costs_store.COST_KEY.match(args.key):
        print(f"bad key {args.key!r}", file=sys.stderr)
        return 2
    from app.db import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        row = await costs_store.publish_inputs(session, args.key, data, source)
        await session.commit()
        print(f"published {args.key}: {len(data['plan']['people'])} people, "
              f"{len(data['machines'])} machines, at {row.published_at.isoformat()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("page", nargs="?", help="a built Running Costs page (the frozen copy)")
    p.add_argument("--json", help="a JSON file of the inputs, instead of the page")
    p.add_argument("--key", default=costs_store.DEFAULT_KEY, help="the key to publish under (default: default)")
    p.add_argument("--source", default="", help="what to record as the inputs' source")
    p.add_argument("--write-json", help="write the inputs to this file instead of loading them")
    args = p.parse_args(argv)
    if not args.page and not args.json:
        p.error("give the page or --json")
    return asyncio.run(_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
