"""Load the frozen Materials & Suppliers page into the site's factory tables (DECISIONS O-pages).

The old page (a claude.ai artifact) was frozen on 2026-11-28 into Factory-Sim's
``docs/planning/logistics/move-2026-11-28/``: the page itself
(``materials-page-live.html``, whose script carries the published list as
``const DATA = {...};``) and its database, one JSON file per document
(``materials/options/<id>.json``, ``materials/suppliers/<id>.json``,
``materials/settings/main.json``; the items and custom collections were empty).

``read_frozen`` turns that folder into one bundle; ``load`` writes a bundle for
one design key. The frozen page is the plan pod80x25@3's (the only active
80 x 25 entry in the catalog). A plan that already has documents is refused
unless ``--replace`` is given, so a re-run cannot quietly overwrite Steph's
later edits.

Usage::

    uv run python scripts/factory_materials_import.py <move-2026-11-28 dir> --design pod80x25@3
    uv run python scripts/factory_materials_import.py --bundle <bundle.json> --design pod80x25@3
    uv run python scripts/factory_materials_import.py <dir> --write-bundle <bundle.json>   # no database
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.factory import store
from app.models.factory import COLLECTIONS, FactoryMaterialDoc

_DATA_START = "const DATA = "
_DATA_END = "\nconst DAYS"


def page_data(html: str) -> dict[str, Any]:
    """The published list the page's script carries (``const DATA = {...};``)."""
    i = html.index(_DATA_START) + len(_DATA_START)
    j = html.index(_DATA_END, i)
    return json.loads(html[i:j].strip().rstrip(";"))


def read_frozen(folder: Path) -> dict[str, Any]:
    """A bundle ``{"list": {...}, "db": {collection: {id: doc}}}`` from the frozen folder."""
    folder = Path(folder)
    data = page_data((folder / "materials-page-live.html").read_text(encoding="utf-8"))
    db: dict[str, dict[str, dict]] = {c: {} for c in COLLECTIONS}
    root = folder / "materials"
    for coll in COLLECTIONS:
        d = root / coll
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.json")):
            doc_id = f.stem
            if coll == "items" and doc_id.startswith("custom_"):
                # the old page stored a custom item's edits under custom_<id>; codes are custom/<id>
                doc_id = "custom/" + doc_id[len("custom_"):]
            db[coll][doc_id] = json.loads(f.read_text(encoding="utf-8"))
    return {"list": {k: data.get(k) for k in ("items", "dormant", "units", "site")}, "db": db}


def summary(bundle: dict[str, Any]) -> dict[str, int]:
    lst = bundle["list"]
    out = {
        "items": len(lst.get("items") or []),
        "dormant": len(lst.get("dormant") or []),
        "units": lst.get("units"),
        "site_lines": len(((lst.get("site") or {}).get("lines")) or {}),
    }
    out.update({"db_" + c: len(bundle["db"].get(c) or {}) for c in COLLECTIONS})
    return out


async def load(
    session: AsyncSession, design_key: str, bundle: dict[str, Any], *, source: str, replace: bool = False
) -> dict[str, int]:
    """Write the bundle's list and documents for one plan. Commits nothing; the caller does."""
    if not store.DESIGN_KEY.match(design_key):
        raise ValueError(f"design key {design_key!r} is not id@version")
    errors = store.check_list(bundle["list"])
    if errors:
        raise ValueError("the list is not publishable: " + "; ".join(errors[:5]))
    have = (
        await session.execute(
            select(func.count()).select_from(FactoryMaterialDoc).where(FactoryMaterialDoc.design_key == design_key)
        )
    ).scalar_one()
    if have and not replace:
        raise RuntimeError(f"{design_key} already has {have} documents; pass replace=True (--replace) to overwrite")
    if have:
        await session.execute(delete(FactoryMaterialDoc).where(FactoryMaterialDoc.design_key == design_key))
    await store.publish_list(session, design_key, bundle["list"], source)
    for coll in COLLECTIONS:
        for doc_id, doc in (bundle["db"].get(coll) or {}).items():
            await store.put_doc(session, design_key, coll, doc_id, doc)
    await session.flush()
    return summary(bundle)


async def _main(args: argparse.Namespace) -> int:
    if args.bundle:
        bundle = json.loads(Path(args.bundle).read_text(encoding="utf-8"))
        source = args.source or f"bundle {Path(args.bundle).name}"
    else:
        bundle = read_frozen(Path(args.folder))
        source = args.source or "frozen Materials & Suppliers page, 2026-11-28"
    if args.write_bundle:
        Path(args.write_bundle).write_text(json.dumps(bundle, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        print("bundle written:", args.write_bundle, summary(bundle))
        if not args.design:
            return 0
    if not args.design:
        print("--design is required to load", file=sys.stderr)
        return 2
    from app.db import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        got = await load(session, args.design, bundle, source=source, replace=args.replace)
        await session.commit()
    print(f"loaded {args.design}:", got)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("folder", nargs="?", help="the frozen move-2026-11-28 folder")
    p.add_argument("--bundle", help="a bundle written by --write-bundle, instead of the folder")
    p.add_argument("--design", help="the plan's design key with its version, e.g. pod80x25@3")
    p.add_argument("--source", default="", help="what to record as the list's source")
    p.add_argument("--replace", action="store_true", help="overwrite the plan's existing documents")
    p.add_argument("--write-bundle", help="write the bundle to this file")
    args = p.parse_args(argv)
    if not args.folder and not args.bundle:
        p.error("give the frozen folder or --bundle")
    return asyncio.run(_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
