"""A plan's materials in the database: the published list and Steph's documents.

Documents come back in id order, which is the order the old page's database
gave them; the calculation's tie rules (first option wins) depend on it.
Per-item edits (collection ``items``) are keyed by the item code itself, custom
items' codes (``custom/<id>``) included.
"""

from __future__ import annotations

import re
import secrets
import string
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.factory.materials import Book
from app.models.factory import COLLECTIONS, FactoryMaterialDoc, FactoryMaterialList

#: A design key as the plan catalog writes it: ``id@version``.
DESIGN_KEY = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}@[0-9]{1,6}$")

_ID_CHARS = string.ascii_lowercase + string.digits


def new_doc_id() -> str:
    """A fresh document id in the old page's shape (20 lower-case letters and digits)."""
    return "".join(secrets.choice(_ID_CHARS) for _ in range(20))


def now_iso() -> str:
    """The page's ``new Date().toISOString()``: UTC, milliseconds, ``Z``."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


async def get_list(session: AsyncSession, design_key: str) -> FactoryMaterialList | None:
    return await session.get(FactoryMaterialList, design_key)


async def get_docs(session: AsyncSession, design_key: str) -> dict[str, dict[str, dict]]:
    """Every document for a plan: ``{collection: {doc_id: data}}``, ids in order."""
    rows = (
        await session.execute(
            select(FactoryMaterialDoc)
            .where(FactoryMaterialDoc.design_key == design_key)
            .order_by(FactoryMaterialDoc.collection, FactoryMaterialDoc.doc_id)
        )
    ).scalars()
    out: dict[str, dict[str, dict]] = {c: {} for c in COLLECTIONS}
    for r in rows:
        out.setdefault(r.collection, {})[r.doc_id] = dict(r.data)
    return out


def list_payload(lst: FactoryMaterialList) -> dict[str, Any]:
    return {"items": lst.items, "dormant": lst.dormant, "units": lst.units, "site": lst.site}


def book_from(lst: FactoryMaterialList, docs: dict[str, dict[str, dict]]) -> Book:
    def with_ids(coll: str) -> list[dict]:
        return [{**d, "id": i} for i, d in sorted((docs.get(coll) or {}).items())]

    settings = (docs.get("settings") or {}).get("main") or {}
    return Book(
        list_payload(lst),
        options=with_ids("options"),
        suppliers=with_ids("suppliers"),
        custom=with_ids("custom"),
        over=dict(docs.get("items") or {}),
        notes=with_ids("notes"),
        settings=settings,
    )


async def load_book(session: AsyncSession, design_key: str) -> Book | None:
    """The plan's materials, or None when nothing has been published for it."""
    lst = await get_list(session, design_key)
    if lst is None:
        return None
    return book_from(lst, await get_docs(session, design_key))


async def put_doc(
    session: AsyncSession, design_key: str, collection: str, doc_id: str, data: dict
) -> None:
    """Write one document whole (the page's ``doc(id).set(body)``)."""
    if collection not in COLLECTIONS:
        raise ValueError(f"unknown collection {collection!r}")
    stmt = insert(FactoryMaterialDoc).values(
        design_key=design_key, collection=collection, doc_id=doc_id, data=data
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["design_key", "collection", "doc_id"],
        set_={"data": stmt.excluded.data, "updated_at": datetime.now(timezone.utc)},
    )
    await session.execute(stmt)


async def add_doc(session: AsyncSession, design_key: str, collection: str, doc_id: str, data: dict) -> None:
    """Write a document unless one with this id is already there, which is left as it is."""
    await session.execute(
        insert(FactoryMaterialDoc)
        .values(design_key=design_key, collection=collection, doc_id=doc_id, data=data)
        .on_conflict_do_nothing(index_elements=["design_key", "collection", "doc_id"])
    )


async def delete_docs(session: AsyncSession, design_key: str, collection: str, ids: list[str]) -> None:
    if not ids:
        return
    await session.execute(
        delete(FactoryMaterialDoc).where(
            FactoryMaterialDoc.design_key == design_key,
            FactoryMaterialDoc.collection == collection,
            FactoryMaterialDoc.doc_id.in_(ids),
        )
    )


def check_list(payload: dict[str, Any]) -> list[str]:
    """What is wrong with a list about to be published (empty when it is fine)."""
    errors: list[str] = []
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        errors.append("items must be a non-empty list")
        items = []
    dormant = payload.get("dormant") or []
    if not isinstance(dormant, list):
        errors.append("dormant must be a list")
        dormant = []
    units = payload.get("units")
    if not isinstance(units, int) or isinstance(units, bool) or units < 1:
        errors.append("units must be a whole number of 1 or more")
    site = payload.get("site")
    if site is not None and not isinstance(site, dict):
        errors.append("site must be an object or null")
    codes: set[str] = set()
    numbers: set[Any] = set()
    for where, rows in (("items", items), ("dormant", dormant)):
        for i, it in enumerate(rows):
            if not isinstance(it, dict) or not isinstance(it.get("code"), str) or not it.get("code"):
                errors.append(f"{where}[{i}] needs a code")
                continue
            if it["code"].startswith("custom/"):
                errors.append(f"{where}[{i}] code {it['code']!r}: custom/ is kept for added items")
            if it["code"] in codes:
                errors.append(f"{where}[{i}] code {it['code']!r} appears twice")
            codes.add(it["code"])
            n = it.get("n")
            if not isinstance(n, int) or isinstance(n, bool):
                errors.append(f"{where}[{i}] ({it['code']}) needs a whole item number n")
            elif n in numbers:
                errors.append(f"{where}[{i}] ({it['code']}) number {n} appears twice")
            numbers.add(n)
    return errors


async def publish_list(
    session: AsyncSession, design_key: str, payload: dict[str, Any], source: str
) -> FactoryMaterialList:
    """Replace the plan's published list. Steph's documents are left as they are."""
    row = await session.get(FactoryMaterialList, design_key)
    if row is None:
        row = FactoryMaterialList(design_key=design_key)
        session.add(row)
    row.items = payload["items"]
    row.dormant = payload.get("dormant") or []
    row.units = payload["units"]
    row.site = payload.get("site")
    row.source = (source or "")[:240]
    row.published_at = datetime.now(timezone.utc)
    await session.flush()
    return row
