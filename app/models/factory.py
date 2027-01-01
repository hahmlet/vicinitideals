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
  keyed by item code), ``custom`` (items added by hand) and ``notes`` (feedback
  sent from an item's row, with what the row showed). The document body
  is JSONB in the old page's own field names, so a dated copy reads the same.
* :class:`FactoryCostInputs` -- the running-cost inputs Factory-Sim published
  for the Factory tab (the old Running Costs page's data: settings by case,
  machines, base load, the plan in force and the calculator's own totals). One
  row per key -- the Factory-Sim run config, ``default`` for the one in force --
  replaced on each publish. The tab's what-ifs are never saved.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

#: Postgres schema every factory table lives in.
SCHEMA = "factory"

#: The collections a plan's documents fall in (the old page's database).
COLLECTIONS = ("options", "suppliers", "settings", "items", "custom", "notes")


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
            "collection IN ('options', 'suppliers', 'settings', 'items', 'custom', 'notes')",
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
