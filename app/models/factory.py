"""Factory pages schema -- ``factory.*``, not ``public.*`` and not ``flats.*``.

The factory simulation (Factory-Sim, DECISIONS O-pages) publishes what it works
out to the site, and the site keeps the choices Steph makes on top of it. Both
live in their own Postgres schema, clear of the financial model and of FLATS
screening: nothing here has a key into either, and nothing there reads this.

Everything is keyed by the full design key, version included (``pod80x25@3``).
A new version of a plan starts empty: its materials are worked out afresh, so
no choice carries across versions (Steph 2026-11-28).

* :class:`FactoryMaterialList` -- the buying list Factory-Sim published for a
  plan (items, items not needed now, homes per pod, site-container data). One
  row per plan; a publish replaces it.
* :class:`FactoryMaterialDoc` -- Steph's documents for a plan, one row per
  document, in the collections the old page kept: ``options`` (ways to buy an
  item), ``suppliers``, ``settings`` (``main``), ``items`` (per-item edits,
  keyed by item code) and ``custom`` (items added by hand). The document body
  is JSONB in the old page's own field names, so a dated copy reads the same.
* :class:`FactoryCostInputs` -- the running-cost inputs Factory-Sim published
  for the Factory tab (the old Running Costs page's data: settings by case,
  machines, base load, the plan in force and the calculator's own totals). One
  row per key -- the Factory-Sim run config, ``default`` for the one in force --
  replaced on each publish. The tab's what-ifs are never saved.
* :class:`FactoryViewerHome` -- one size of a plan's home for the 3D viewer, as
  Factory-Sim published it. One row per plan and size; a publish replaces its own
  size and drops the sizes its list no longer names.
* :class:`FactoryPlanFeedback` -- a note the editor account sent from the 3D
  viewer: the words, everything set on the page, and which pictures came with it
  (the pictures themselves are files; app/factory/viewer_feedback.py).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

#: Postgres schema every factory table lives in.
SCHEMA = "factory"

#: The collections a plan's documents fall in (the old page's database).
COLLECTIONS = ("options", "suppliers", "settings", "items", "custom")


class FactoryMaterialList(Base):
    """The buying list published for one plan (design key with its version)."""

    __tablename__ = "material_lists"
    __table_args__ = ({"schema": SCHEMA},)

    design_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    items: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    dormant: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    units: Mapped[int] = mapped_column(Integer, nullable=False)
    site: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    #: Where the list came from (a Factory-Sim commit, or the frozen page copy).
    source: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class FactoryMaterialDoc(Base):
    """One of Steph's documents for a plan's materials."""

    __tablename__ = "material_docs"
    __table_args__ = (
        CheckConstraint(
            "collection IN ('options', 'suppliers', 'settings', 'items', 'custom')",
            name="ck_factory_material_docs_collection",
        ),
        {"schema": SCHEMA},
    )

    design_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    collection: Mapped[str] = mapped_column(String(16), primary_key=True)
    doc_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class FactoryCostInputs(Base):
    """The running-cost inputs published for the Factory tab, under one key."""

    __tablename__ = "cost_inputs"
    __table_args__ = ({"schema": SCHEMA},)

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    #: Where the inputs came from (a Factory-Sim commit, or the frozen page copy).
    source: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class FactoryViewerHome(Base):
    """One home size's 3D data, published for one plan (design key with its version)."""

    __tablename__ = "viewer_homes"
    __table_args__ = ({"schema": SCHEMA},)

    design_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    #: The size's name (``today``, ``238.25x356.9375``): the framing size, not for showing.
    size: Mapped[str] = mapped_column(String(24), primary_key=True)
    #: Every size of the publish this row came with, in the order shown.
    sizes: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    #: The checked file as compact JSON text, handed to the page unchanged.
    body: Mapped[str] = mapped_column(Text, nullable=False)
    #: SHA-256 of ``body``: the page's ETag.
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    #: The Factory-Sim commit it was built from.
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class FactoryPlanFeedback(Base):
    """One note sent from the 3D home viewer."""

    __tablename__ = "plan_feedback"
    __table_args__ = (
        # the page gives the same id when it sends the same note again
        UniqueConstraint("account_id", "note_id", name="uq_factory_plan_feedback_note"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    design_key: Mapped[str] = mapped_column(String(80), nullable=False)
    note_id: Mapped[str] = mapped_column(String(32), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    #: In the order taken: file name, type, width, height, bytes, and the settings at that moment.
    pictures: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    #: Who sent it. No key into ``public.users``: the note outlives the account.
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    account: Mapped[str] = mapped_column(String(320), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
