"""Take an OM off the inbox, and put it back (FOLLOWUPS 283).

Steph 2026-12-16: "add a "delete" button for OM import so we can delete dupes".
The row is hidden (status ``deleted``), not erased, so Undo works; a deal made
from it is never touched. Every list that looks for earlier OMs goes by status,
so the same file sent again after a delete is read afresh.

Of two identical files only the first was read; the other is a row pointing at
it (``om_duplicates``). Deleting the first therefore hands its reading to the
copy that stays, or deleting "one of the two" would lose both.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

DELETED = "deleted"

#: A reading takes a minute or two; a row still waiting after this is stuck.
_STUCK_AFTER = timedelta(hours=1)
_BUSY = ("pending", "processing")
#: What a reading is made of, swapped between the first row and the copy.
_READING = (
    "status", "attachments_meta", "proforma_task_ids", "reader_notes", "om_checks",
    "merge_info", "opportunity_id", "error_message", "debug_log",
)


def can_delete(row: Any, now: datetime | None = None) -> bool:
    """Not while it is being read: the reader would put the row back."""
    if row.status in (DELETED, "split", "merged"):
        return False
    if row.status not in _BUSY or row.received_at is None:
        return True
    return (now or datetime.now(UTC)) - row.received_at > _STUCK_AFTER


async def _hand_over(session: Any, first: Any) -> Any | None:
    """Give ``first``'s reading to its newest copy; None when it has no copy."""
    from sqlalchemy import select, update

    from app.models.email_ingest import EmailDealSuggestion, InboundEmail

    if first.status in (*_BUSY, "failed", "duplicate"):
        return None  # nothing was read
    copy = (await session.execute(
        select(InboundEmail)
        .where(InboundEmail.duplicate_of_id == first.id, InboundEmail.status == "duplicate")
        .order_by(InboundEmail.received_at.desc(), InboundEmail.id.desc())
        .limit(1).with_for_update()
    )).scalar_one_or_none()
    if copy is None:
        return None
    for name in _READING:
        mine, theirs = getattr(first, name), getattr(copy, name)
        setattr(first, name, theirs)
        setattr(copy, name, mine)
    await session.execute(
        update(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == first.id)
        .values(inbound_email_id=copy.id).execution_options(synchronize_session=False)
    )
    # Other copies, and older OMs folded under it, now belong to the copy.
    await session.execute(
        update(InboundEmail).where(InboundEmail.duplicate_of_id == first.id, InboundEmail.id != copy.id)
        .values(duplicate_of_id=copy.id)
    )
    copy.duplicate_of_id = None
    first.duplicate_of_id = copy.id  # its old links lead to the copy
    return copy


async def delete_row(session: Any, row: Any) -> Any | None:
    """Hide ``row``; the copy that took over its reading, if any. Caller commits."""
    copy = await _hand_over(session, row)
    row.merge_info = {**(row.merge_info or {}), "deleted_from": row.status}
    row.status = DELETED
    return copy


def restore_row(row: Any) -> None:
    """Undo ``delete_row``. Caller commits."""
    if row.status != DELETED:
        return
    info = dict(row.merge_info or {})
    row.status = info.pop("deleted_from", None) or "pending_review"
    row.merge_info = info or None
