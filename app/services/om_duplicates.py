"""The same OM sent twice: find the earlier job instead of reading it again.

Steph 2026-12-15 (FOLLOWUPS 275): a file that was already read is not read
(and paid for) again; the OM inbox row says when it came in and links to the
first one. "The same" means byte for byte, by SHA-256 of the file, kept in
``InboundEmail.attachments_meta[].sha256``. A changed file, even for the same
property, is a new reading: it may carry a new price.

A job is a duplicate only when ONE earlier job already had every one of its
files. An OM sent again with a T12 it did not have before is read again, both
together, because the T12 alone would make a half-empty job.
"""

from __future__ import annotations

import hashlib
from typing import Any, Sequence

#: Same as a fresh upload (``email_ingest._PROFORMA_TTL``).
FILE_TTL = 7 * 86_400


def file_sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def live_files(metas: Sequence[dict] | None) -> list[dict]:
    """The staged files a job reads: not the older versions set aside."""
    return [m for m in metas or [] if m.get("proforma_task_id") and not m.get("superseded")]


def own_files(metas: Sequence[dict] | None) -> list[dict]:
    """``live_files`` without the PDF of an older OM merged in (``om_merge``)."""
    return [m for m in live_files(metas) if not m.get("from_merge")]


def older_files(metas: Sequence[dict] | None) -> list[str]:
    """Names of the files set aside as older versions (not read)."""
    return [str(m.get("filename") or "file") for m in metas or [] if m.get("superseded")]


async def find_earlier(session: Any, row: Any, metas: Sequence[dict]) -> Any | None:
    """The newest earlier job holding every file in ``metas``; None if none.

    ``row`` is the email or upload being worked on; its own children never
    count. Only a job that read, or is about to read, its files counts: one
    that failed, or whose deal was since deleted, must not block a new try.
    """
    from sqlalchemy import and_, exists, or_, select, tuple_

    from app.models.email_ingest import EmailDealSuggestion, InboundEmail

    mine = live_files(metas)
    shas = {m.get("sha256") for m in mine}
    if not shas or None in shas:
        return None
    has_reading = exists().where(EmailDealSuggestion.inbound_email_id == InboundEmail.id)
    stmt = (
        select(InboundEmail)
        .where(
            InboundEmail.org_id == row.org_id,
            InboundEmail.id != row.id,
            or_(InboundEmail.parent_id.is_(None), InboundEmail.parent_id != row.id),
            # Two copies arriving together each see the other: the earlier wins.
            tuple_(InboundEmail.received_at, InboundEmail.id) < tuple_(row.received_at, row.id),
            or_(
                InboundEmail.status == "processing",
                # A waiting job of a batch; a bare "pending" upload never started.
                and_(InboundEmail.status == "pending", InboundEmail.parent_id.is_not(None)),
                and_(InboundEmail.status.in_(["pending_review", "merged"]), has_reading),
                and_(InboundEmail.status == "opportunity_created",
                     InboundEmail.opportunity_id.is_not(None)),
            ),
            *[InboundEmail.attachments_meta.contains([{"sha256": s}]) for s in sorted(shas)],
        )
        .order_by(InboundEmail.received_at.desc(), InboundEmail.id.desc())
    )
    for earlier in (await session.execute(stmt)).scalars().all():
        # A file set aside there as an older version was never read.
        if shas <= {m.get("sha256") for m in live_files(earlier.attachments_meta)}:
            # Folded under a newer OM since: that row is the one to open.
            while earlier.status == "merged" and earlier.duplicate_of_id:
                earlier = await session.get(InboundEmail, earlier.duplicate_of_id)
            if earlier.status == "deleted":
                continue  # the row it was folded under was deleted: read it again
            return earlier
    return None


def refresh_files(r: Any, earlier: Any, metas: Sequence[dict]) -> None:
    """Put the files back under the earlier job, for its review page.

    Staged files are kept 7 days, so an OM first sent a month ago has lost its
    PDF; the copy just sent is the same bytes.
    """
    mine = {m["sha256"]: m["proforma_task_id"] for m in live_files(metas) if m.get("sha256")}
    for m in live_files(earlier.attachments_meta):
        tid = mine.get(m.get("sha256"))
        if tid is None:
            continue
        for part in ("file", "filename", "kind", "file_hash", "org_id"):
            value = r.get(f"proforma:{tid}:{part}")
            if value:
                r.set(f"proforma:{m['proforma_task_id']}:{part}", value, ex=FILE_TTL)
