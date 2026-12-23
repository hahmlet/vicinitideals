"""InboundEmail and EmailDealSuggestion ORM models for email-to-deal pipeline."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class InboundEmailStatus(str, enum.Enum):
    pending = "pending"
    processing = "processing"
    pending_review = "pending_review"   # files staged, awaiting user config table submit
    opportunity_created = "opportunity_created"
    failed = "failed"
    spam = "spam"
    split = "split"  # carried several properties; each is a child job (FOLLOWUPS 272)
    duplicate = "duplicate"  # the same files were already sent; not read (FOLLOWUPS 275)
    merged = "merged"  # folded under a newer OM of the same property (duplicate_of_id)
    deleted = "deleted"  # taken off the inbox by hand; Undo puts it back (FOLLOWUPS 283)


class SuggestionSourceType(str, enum.Enum):
    email_body = "email_body"
    proforma_xlsx = "proforma_xlsx"
    llm_extraction = "llm_extraction"
    om_reader = "om_reader"  # Claude reading the OM PDF, with page citations


class InboundEmail(Base):
    """An email received at deals@viciniti.deals awaiting deal creation."""

    __tablename__ = "inbound_emails"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    sender_email: Mapped[str] = mapped_column(Text(), nullable=False)
    sender_name: Mapped[str | None] = mapped_column(Text(), nullable=True)
    subject: Mapped[str | None] = mapped_column(Text(), nullable=True)
    body_text: Mapped[str | None] = mapped_column(Text(), nullable=True)
    raw_mime_b64: Mapped[str | None] = mapped_column(Text(), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default=InboundEmailStatus.pending.value
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="SET NULL"),
        nullable=True,
    )
    proforma_task_ids: Mapped[list] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False, default=list
    )
    error_message: Mapped[str | None] = mapped_column(Text(), nullable=True)
    debug_log: Mapped[str | None] = mapped_column(Text(), nullable=True)
    attachments_meta: Mapped[list] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False, default=list
    )
    # Address the email was forwarded to, and the deal type it names
    # (ProjectType value; NULL = pick on the review page). FOLLOWUPS 258.
    to_address: Mapped[str | None] = mapped_column(Text(), nullable=True)
    preset: Mapped[str | None] = mapped_column(String(30), nullable=True)
    reader_notes: Mapped[list] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False, default=list
    )
    # The reading's arithmetic ties (om_checks.CheckReport.as_dict); NULL =
    # read before the checks existed. FOLLOWUPS 267.
    om_checks: Mapped[dict | None] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    # Every set of numbers the OM prints (FOLLOWUPS 268 slice 3): each set's
    # name, kind, totals and checks, the recommended one and the one picked
    # (``OmReading.models_dict``). NULL = one set, or read before this. The
    # current set's fields and lines are the unprefixed suggestions and
    # ``om_checks``; set n >= 2 stores its own as ``m<n>.``-prefixed ones.
    om_models: Mapped[dict | None] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    # Batches (FOLLOWUPS 272): an email or upload carrying several properties
    # becomes status ``split`` and one child job per property points back
    # here. ``source`` is email | upload; ``notified_at`` stamps the one reply
    # sent for a split email once every child is done.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inbound_emails.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="email", server_default="email"
    )
    notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # The forwarded email's Message-ID, so the reply threads under it.
    message_id: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # The earlier job that already had these files (FOLLOWUPS 275). Status
    # ``duplicate`` = not read; kept when Steph asks to read it anyway.
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inbound_emails.id", ondelete="SET NULL"),
        nullable=True,
    )
    # What was merged into this row or into a deal, and how to undo it
    # (``app/services/om_merge.py``, FOLLOWUPS 275).
    merge_info: Mapped[dict | None] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )

    # Relationships
    organization: Mapped["Organization"] = relationship(  # type: ignore[name-defined]
        "Organization"
    )
    opportunity: Mapped["Opportunity | None"] = relationship(  # type: ignore[name-defined]
        "Opportunity", foreign_keys=[opportunity_id]
    )
    suggestions: Mapped[list["EmailDealSuggestion"]] = relationship(
        "EmailDealSuggestion",
        back_populates="inbound_email",
        cascade="all, delete-orphan",
    )


class EmailDealSuggestion(Base):
    """A field-level suggestion extracted from an inbound email or its attachments."""

    __tablename__ = "email_deal_suggestions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    inbound_email_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inbound_emails.id", ondelete="CASCADE"),
        nullable=False,
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=True,
    )
    field_path: Mapped[str] = mapped_column(Text(), nullable=False)
    suggested_value: Mapped[str | None] = mapped_column(Text(), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float(), nullable=True)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    accepted: Mapped[bool | None] = mapped_column(Boolean(), nullable=True)
    # Where the value sits in the OM (om_reader suggestions). source_state:
    # boxed (found on the cited page) | email (quoted from the email text) |
    # quoted (cited, not found on the page) | unsourced. Only boxed/email
    # values are pre-filled into the deal.
    printed_value: Mapped[str | None] = mapped_column(Text(), nullable=True)
    source_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source_task_id: Mapped[str | None] = mapped_column(Text(), nullable=True)
    source_page: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    source_quote: Mapped[str | None] = mapped_column(Text(), nullable=True)
    source_boxes: Mapped[list | None] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )

    # Relationships
    inbound_email: Mapped["InboundEmail"] = relationship(
        "InboundEmail", back_populates="suggestions"
    )
