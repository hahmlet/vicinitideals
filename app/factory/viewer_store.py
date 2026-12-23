"""The 3D home viewer in the database, and its own script and style files.

A plan's homes are rows of ``factory.viewer_homes``, one per size. The newest
publish's list of sizes is the whole set: storing a file drops the plan's sizes
that list does not name.

The viewer's script is built in Factory-Sim and committed here as it stands,
under ``app/static/home-viewer/``. Its file names carry their version;
``home-viewer.json`` beside them says which is which.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.factory.viewer_data import FORMAT, KIND, as_bytes
from app.models.factory import FactoryViewerHome

ASSETS = Path(__file__).resolve().parents[1] / "static" / "home-viewer"
ASSETS_URL = "/static/home-viewer/"
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.(js|css)")


async def publish(session: AsyncSession, design_key: str, body: dict[str, Any]) -> FactoryViewerHome:
    """Store one checked file, and drop the plan's sizes its list no longer names."""
    raw = as_bytes(body)
    sizes = [s["size"] for s in body["sizes"]]
    values = {
        "sizes": sizes,
        "body": raw.decode(),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "source": body["source_commit"],
        "published_at": datetime.now(timezone.utc),
    }
    stmt = insert(FactoryViewerHome).values(design_key=design_key, size=body["size"], **values)
    await session.execute(stmt.on_conflict_do_update(index_elements=["design_key", "size"], set_=values))
    await session.execute(
        delete(FactoryViewerHome).where(
            FactoryViewerHome.design_key == design_key, FactoryViewerHome.size.not_in(sizes)
        )
    )
    return await session.get_one(FactoryViewerHome, (design_key, body["size"]), populate_existing=True)


async def stored_sizes(session: AsyncSession, design_key: str) -> list[str]:
    """The sizes that can be shown, in the newest publish's order; empty when nothing is published."""
    rows = (
        await session.execute(
            select(FactoryViewerHome.size, FactoryViewerHome.sizes)
            .where(FactoryViewerHome.design_key == design_key)
            .order_by(FactoryViewerHome.published_at.desc())
        )
    ).all()
    have = {r.size for r in rows}
    return [s for s in rows[0].sizes if s in have] if rows else []


async def get_home(session: AsyncSession, design_key: str, size: str | None) -> FactoryViewerHome | None:
    """One size's row; with no size, the first one listed that has arrived."""
    if size is None:
        sizes = await stored_sizes(session, design_key)
        if not sizes:
            return None
        size = sizes[0]
    return await session.get(FactoryViewerHome, (design_key, size))


async def newest_plan(session: AsyncSession, plans: Iterable[str]) -> str | None:
    """Of these plans, the one published last: where the Plans page's button leads."""
    return await session.scalar(
        select(FactoryViewerHome.design_key)
        .where(FactoryViewerHome.design_key.in_(list(plans)))
        .order_by(FactoryViewerHome.published_at.desc())
        .limit(1)
    )


def assets() -> dict[str, str] | None:
    """The viewer's script and style addresses, or None when its files are not on the site or
    were made for another data format."""
    try:
        listing = json.loads((ASSETS / "home-viewer.json").read_text(encoding="utf-8"))
        names = {k: listing[k] for k in ("script", "style")}
        if listing["kind"] != KIND or listing["format"] != FORMAT:
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not all(isinstance(n, str) and _NAME.fullmatch(n) and (ASSETS / n).is_file() for n in names.values()):
        return None
    return {k: ASSETS_URL + n for k, n in names.items()}
