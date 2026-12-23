"""Feedback sent from the 3D home viewer: the notes in the database, their pictures on disk.

A note is a row of ``factory.plan_feedback``. Its pictures are files in ``plan_feedback/`` under
``settings.document_storage_path``, beside the document room but not in its tables. A picture is
never kept as it came: it is opened, checked against its stated size, painted onto a fresh image
and saved again as JPEG, so nothing but the picture itself survives. The file's name is made here;
nothing in a note is ever used as a path.
"""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.factory import viewer_note
from app.models.factory import FactoryPlanFeedback
from app.storage import documents

FOLDER = "plan_feedback"
_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG"}


class BadPicture(ValueError):
    pass


def resave(raw: bytes, kind: str, width: int, height: int) -> bytes:
    """The picture in ``raw`` as a clean JPEG no larger than a picture may be."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(raw), formats=[_FORMATS[kind]]) as img:
            # the header's size, before a single pixel is unpacked
            if img.size != (width, height) or max(img.size) > viewer_note.MAX_SIDE:
                raise BadPicture("is not the size it says")
            clean = Image.new("RGB", img.size, "white")
            clean.paste(img.convert("RGB"))
    except BadPicture:
        raise
    except Exception as e:  # noqa: BLE001 -- a damaged file can fail in Pillow in any way
        raise BadPicture("cannot be opened as a picture") from e
    for quality in (90, 75, 50, 25, 10):
        out = io.BytesIO()
        clean.save(out, "JPEG", quality=quality)
        if out.tell() <= viewer_note.MAX_PICTURE_BYTES:
            return out.getvalue()
    raise BadPicture("is too large")


def _write_pictures(pictures: list[dict[str, Any]], kept: list[dict[str, Any]]) -> None:
    """Re-save every picture, then write the files, adding each to ``kept`` before it is written."""
    clean = []
    for i, p in enumerate(pictures):
        try:
            clean.append(resave(viewer_note.picture_bytes(p), p["type"], p["width"], p["height"]))
        except BadPicture as e:
            raise BadPicture(f"Picture {i + 1} {e}.") from e
    for p, raw in zip(pictures, clean, strict=True):
        file = f"{uuid.uuid4().hex}.jpg"
        kept.append({
            "file": file, "type": "image/jpeg", "width": p["width"], "height": p["height"],
            "bytes": len(raw), "settings": p["settings"],
        })
        documents.save_document(f"{FOLDER}/{file}", raw)


def _remove(kept: list[dict[str, Any]]) -> None:
    for p in kept:
        documents.delete_document(f"{FOLDER}/{p['file']}")


async def _have(session: AsyncSession, account_id: uuid.UUID, note_id: str) -> bool:
    return bool(await session.scalar(
        select(FactoryPlanFeedback.id).where(
            FactoryPlanFeedback.account_id == account_id, FactoryPlanFeedback.note_id == note_id
        )
    ))


async def keep(
    session: AsyncSession, design_key: str, note: dict[str, Any], account_id: uuid.UUID, account: str
) -> None:
    """Store one checked note and commit. A note this account already sent is left as it is. When
    the row cannot be stored, its pictures are removed again."""
    if await _have(session, account_id, note["id"]):
        return
    kept: list[dict[str, Any]] = []
    try:
        await run_in_threadpool(_write_pictures, note["pictures"], kept)
        session.add(FactoryPlanFeedback(
            id=uuid.uuid4(), design_key=design_key, note_id=note["id"], text=note["text"],
            settings=note["settings"], pictures=kept, account_id=account_id, account=account,
            received_at=datetime.now(timezone.utc),
        ))
        await session.commit()
    except IntegrityError:  # the same note, sent twice at once: the other one was kept
        await session.rollback()
        await run_in_threadpool(_remove, kept)
        if not await _have(session, account_id, note["id"]):
            raise
    except BaseException:
        await session.rollback()
        await run_in_threadpool(_remove, kept)
        raise


async def notes(
    session: AsyncSession, *, design_key: str | None, unread: bool, limit: int
) -> tuple[list[FactoryPlanFeedback], bool]:
    """Notes, oldest first, and whether there are more than ``limit``."""
    q = select(FactoryPlanFeedback).order_by(FactoryPlanFeedback.received_at, FactoryPlanFeedback.id)
    if design_key is not None:
        q = q.where(FactoryPlanFeedback.design_key == design_key)
    if unread:
        q = q.where(FactoryPlanFeedback.read_at.is_(None))
    rows = list((await session.execute(q.limit(limit + 1))).scalars())
    return rows[:limit], len(rows) > limit


def as_sent(row: FactoryPlanFeedback) -> dict[str, Any]:
    """The note as Factory-Sim's inbox keeps one: the body sent, each picture's data replaced by a
    file name given by its order, and the time it was received."""
    return {
        "format": viewer_note.FORMAT,
        "kind": viewer_note.KIND,
        "id": row.note_id,
        "text": row.text,
        "settings": row.settings,
        "pictures": [{**p, "file": f"picture-{i}.jpg"} for i, p in enumerate(row.pictures, 1)],
        "received": row.received_at.isoformat(timespec="seconds"),
    }


def picture(row: FactoryPlanFeedback, number: int) -> bytes | None:
    """Picture ``number`` (from 1) of a note, or None when it is not there or is not a JPEG."""
    if not 1 <= number <= len(row.pictures):
        return None
    try:
        raw = documents.open_document(f"{FOLDER}/{row.pictures[number - 1]['file']}")
    except OSError:
        return None
    return raw if raw.startswith(b"\xff\xd8\xff") else None
