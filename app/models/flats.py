"""FLATS screening schema — ``flats.*``, not ``public.*``.

FLATS and the underwriting platform share a database and an auth system. They do
not share a namespace. Every table here lives in a dedicated Postgres schema so
the product boundary is structural rather than a naming convention, and so a
query against ``public`` can never accidentally reach screening data.

**This is not the decommissioned parcel subsystem.** Migration 0113 dropped
``public.parcels`` (446K rows) along with the county-GIS scrapers and the map,
because that pipeline was lookup-only and tagged jurisdictions wrongly. FLATS is
batch-fed and validated, and it shares none of that schema. Never ``parcels``,
never ``public.lots``.

Three ideas shape the keying, and all three are expensive to retrofit:

**Results are keyed ``(lot, design, run)`` from the start.** A screen that can
only answer for one building has a one-building shelf life. Design-independent
facts — envelope, fit frontier, slope, sewer, acquisition economics — live once
on :class:`FlatsLot`; only what genuinely varies per building lands in
:class:`FlatsLotResult`.

**Runs are immutable and comparable.** Every result names the run that produced
it, and every run records the code and rule versions behind it, so "which lots
changed tier, and which rule change caused it" is a join rather than an
archaeology project.

**Human decisions outlive the run that prompted them.** :class:`FlatsReviewDecision`
is keyed on the durable taxlot id rather than a row id, so a re-run replays past
verdicts instead of resetting the queue. Without that nobody works the queue
twice.

Where the eventual shape of a check or a fact is still open, it is JSONB rather
than a guessed column. The keying is what has to be right now; the payload can
grow without a migration.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

#: Postgres schema every FLATS table lives in.
SCHEMA = "flats"

#: Working CRS: NAD83(HARN) / Oregon North, **feet**. Every length in this schema
#: is feet, and every area square feet, because the zoning code is written in
#: them and converting at the boundary is one fewer place to be wrong.
SRID_WORKING = 2913

#: WGS84, for map display and anything leaving the system.
SRID_WGS84 = 4326

#: Lots-page order of colour/verdict quality: lower is better.
FLATS_COLOUR_ORDER = ("green", "yellow", "unknown", "red")


class FlatsSnapshot(Base):
    """One dated copy of the county map -- what ``flats.ingest.acquire`` took.

    The screen's own copy of the county's tax lots, streets, zoning, overlays
    and sewer lives in this database (HUMAN_TODO 20, Steph, 2026-09-19: option
    A), one row per snapshot and one set of :class:`FlatsLot` rows per
    snapshot. ``manifest`` is the acquire manifest verbatim -- per dataset the
    URL, the fields the service really had, the sha256, the feature count,
    and whether it was acquired, refused or failed -- so a lot can always be
    traced to the copy it was read from and a hole in the copy is on record.

    Exactly one row is ``current`` (the copy the Lots pages show by default).
    A refresh lands as ``candidate`` beside it and stays there until someone
    promotes it; the previous current becomes ``retired`` and is kept for one
    cycle so a promotion can be undone. ``failed`` is an attempt that took
    nothing usable. Nothing updates a snapshot by itself: the only automated
    piece is the monthly :class:`FlatsProbe`, which can only warn.
    """

    __tablename__ = "snapshots"
    __table_args__ = (
        UniqueConstraint("snapshot_date", "host", name="uq_flats_snapshots_date_host"),
        # One copy in use at a time.
        Index(
            "uq_flats_snapshots_current",
            "status",
            unique=True,
            postgresql_where=text("status = 'current'"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    #: The date the copy was taken -- the snapshot directory's name.
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    #: Where the files live (``137`` for the analysis box).
    host: Mapped[str] = mapped_column(String(40), nullable=False)
    #: candidate | current | retired | failed
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="candidate")
    #: The RLIS quarterly release the lot fabric came from (``2026_08``).
    rlis_release: Mapped[str | None] = mapped_column(String(16))
    #: The acquire manifest, verbatim.
    manifest: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    #: Per-dataset feature counts and statuses, lifted out of the manifest.
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    #: The promotion-blocking checks, ``{code: {tripped, detail}}``.
    checks: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    #: The delta summary and the verdict-drift report, once computed.
    report: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    #: When the files were taken (the manifest's latest ``retrieved_at``).
    acquired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Who promoted it and on what grounds ("Steph", "agent, standing word
    #: 2026-09-19") -- Steph's rule is "me when clean; you when warned".
    promoted_by: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class FlatsProbe(Base):
    """One run of the monthly source check (``flats.ingest.probe``).

    The only automated connection to the county's services, and it can only
    warn: it reads each layer's metadata and feature count and compares them
    with the current snapshot's manifest. ``findings`` is the list of
    ``{key, finding, detail}`` the probe returned -- ``ok`` rows included, so a
    row says what was checked, not only what was wrong. The Lots pages read
    the newest row or two; a missing row is itself a warning.
    """

    __tablename__ = "probes"
    __table_args__ = (
        Index("ix_flats_probes_ran_at", "ran_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ran_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: The snapshot whose manifest was compared against.
    snapshot_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="SET NULL")
    )
    #: ok | warn | failed -- failed means the probe itself did not complete.
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default="[]")
    seconds: Mapped[float | None] = mapped_column(Numeric(8, 1))


#: What the delta can say a lot did between two copies of the county map.
LOT_CHANGE_KINDS = ("attr_change", "reshape", "split", "merge", "renumbered", "added", "deleted", "vacated")
LOT_CHANGE_ROLES = ("parent", "child", "survivor")


class FlatsLotChange(Base):
    """One lot's lineage between two snapshots (``flats.ingest.delta``).

    Read from geometry overlap, not from the TLID: a split parent sometimes
    keeps its number and shrinks, sometimes is renumbered; a merge survivor
    may be one of the parents or a new number. So every row names the lot as
    it is keyed in *one* of the two copies and lists the lots on the other
    side it descends from or into:

    * ``attr_change`` -- same ground, attributes differ (``attr_diff`` holds
      ``{field: [before, after]}``); adopted as-is.
    * ``reshape`` -- same TLID, boundary adjusted; re-measured.
    * ``split`` -- ``parent`` (in the old copy; kept or lost its TLID) and each
      ``child`` (in the new copy).
    * ``merge`` -- each ``parent`` (old copy) and the ``survivor`` (new copy).
    * ``renumbered`` -- one lot, new TLID: ``parent`` (old) and ``child`` (new).
    * ``added`` -- in the new copy with no ground in the old one.
    * ``deleted`` -- in the old copy only, its ground now under other lots.
    * ``vacated`` -- in the old copy only, its ground under no lot at all.

    ``rlis_change`` is what Metro's own quarterly change list said about the
    TLID (ADDED / DELETED / CHANGE), the cross-check the report grades.
    Review decisions on a split, merged, renumbered, deleted or vacated lot
    are flagged for re-review at promotion (plan phase 4).
    """

    __tablename__ = "lot_changes"
    __table_args__ = (
        Index("ix_flats_lot_changes_to_county_tlid", "snapshot_to", "county", "tlid"),
        Index("ix_flats_lot_changes_to_kind", "snapshot_to", "kind"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    snapshot_from: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_to: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    county: Mapped[str] = mapped_column(String(40), nullable=False)
    tlid: Mapped[str] = mapped_column(String(40), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    role: Mapped[str | None] = mapped_column(String(16))
    #: The lots on the other side of the change, as TLIDs in the same county.
    related_tlids: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False, server_default="{}")
    area_before: Mapped[float | None] = mapped_column(Numeric(14, 2))
    area_after: Mapped[float | None] = mapped_column(Numeric(14, 2))
    #: Intersection over union of the old and new ground, where both exist.
    iou: Mapped[float | None] = mapped_column(Numeric(6, 4))
    attr_diff: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    rlis_change: Mapped[str | None] = mapped_column(String(8))
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class FlatsRun(Base):
    """One execution of the screening pipeline.

    Records the inputs a result depends on — code version, rule-config version,
    which designs and counties were in scope — so two runs can be diffed and a
    tier change can be attributed to the change that caused it.
    """

    __tablename__ = "runs"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: running | complete | failed | candidate | retired. A snapshot-fed run
    #: loads as ``candidate`` and becomes ``complete`` when its copy is promoted
    #: (``app/services/flats_refresh.py``); pruning a retired copy's lot rows
    #: retires its runs.
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")

    #: The county copy the run read its lots from. Its lot rows are the ones
    #: this run's results point at.
    snapshot_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="SET NULL")
    )

    #: Git SHA of the tree that produced this run.
    code_version: Mapped[str | None] = mapped_column(String(64))
    #: Content hash of flats/config/jurisdictions. A rule edit changes results
    #: even when no code changed, so it needs its own version.
    rules_version: Mapped[str | None] = mapped_column(String(64))
    #: Content hash of the screen's own files (``flats/`` less the tests, the
    #: jurisdictions and the provenance store, plus quadfit), stamped by the
    #: exporter. ``code_version`` says a commit landed; this says whether the
    #: screen changed, which is what the drift report attributes a move to.
    screen_version: Mapped[str | None] = mapped_column(String(64))

    #: Design keys (``id@version``) evaluated. Empty means design-independent
    #: stages only.
    design_keys: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )
    counties: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    #: Slack/tolerance settings and any other knobs, verbatim.
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    notes: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    #: The codes this run's ``flats.lot_flags`` rows were filled for
    #: (``app/services/flats_lot_flags.py``); NULL: not filled, read the JSON.
    lot_flag_codes: Mapped[list[str] | None] = mapped_column(ARRAY(Text))


class FlatsDesign(Base):
    """A snapshot of one catalog entry, as it was when a run used it.

    The YAML catalog in ``flats/config/pods/`` is the source of truth, but a run
    from six months ago has to stay interpretable after the file changes. Rows
    here are written once per ``id@version`` and never updated; a dimensional
    change bumps the version and creates a new row.
    """

    __tablename__ = "designs"
    __table_args__ = (
        UniqueConstraint("design_id", "version", name="uq_flats_designs_id_version"),
        {"schema": SCHEMA},
    )

    #: ``id@version`` — the identity results carry.
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    design_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    typology: Mapped[str] = mapped_column(String(48), nullable=False)

    width_ft: Mapped[float] = mapped_column(Numeric(8, 2), nullable=False)
    depth_ft: Mapped[float] = mapped_column(Numeric(8, 2), nullable=False)
    units: Mapped[int] = mapped_column(Integer, nullable=False)
    stories: Mapped[int] = mapped_column(Integer, nullable=False)
    height_ft: Mapped[float] = mapped_column(Numeric(8, 2), nullable=False)

    #: active | archived. Archived designs stay queryable — old results name them.
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    #: The full YAML as loaded, including parking, delivery and assumptions.
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    results: Mapped[list["FlatsLotResult"]] = relationship(back_populates="design")


class FlatsLot(Base):
    """One taxlot and everything true of it regardless of what gets built.

    Deliberately design-independent. Envelope, fit frontier, slope, sewer,
    frontage class and acquisition economics are computed once and shared across
    every design in the catalog — that asymmetry is what makes a ten-design
    catalog affordable instead of ten times the work.

    Keyed internally by a bigint because a 300k-lot corpus times a ten-design
    catalog is three million result rows, and the foreign key is carried on all
    of them. ``(county, tlid)`` is the natural key and the one humans and
    external systems use -- within one snapshot. Each :class:`FlatsSnapshot`
    owns its own lot rows, so a refresh lands beside the copy in use instead
    of on top of it, a lot the county deleted is simply absent from the next
    snapshot's rows, and a run's results always point at the lot as it was
    when the run read it.
    """

    __tablename__ = "lots"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "county", "tlid", name="uq_flats_lots_snapshot_county_tlid"),
        Index("ix_flats_lots_county_tlid", "county", "tlid"),
        Index("ix_flats_lots_jurisdiction_zone", "jurisdiction", "zone"),
        Index("ix_flats_lots_geom", "geom", postgresql_using="gist"),
        Index("ix_flats_lots_centroid", "centroid", postgresql_using="gist"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    #: The county copy this row was read from.
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    #: Metro RLIS taxlot id. Durable across pipeline re-runs, which is why review
    #: decisions key on it rather than on ``id``.
    tlid: Mapped[str] = mapped_column(String(40), nullable=False)
    county: Mapped[str] = mapped_column(String(40), nullable=False)
    #: Rule-layer id, e.g. ``or/multnomah/portland``. Joins to the encoded rules.
    #: Never NULL: a lot in a city the rules do not hold carries the county
    #: map's city name as ``juris_city:<name>`` (the loader writes it).
    jurisdiction: Mapped[str] = mapped_column(String(80), nullable=False)
    #: Zone code as the GIS layer spelled it, before normalization.
    zone_raw: Mapped[str | None] = mapped_column(String(40))
    #: Normalized zone code, matching a key in the jurisdiction's rule file.
    zone: Mapped[str | None] = mapped_column(String(40))

    site_address: Mapped[str | None] = mapped_column(String(255))
    area_sqft: Mapped[float | None] = mapped_column(Numeric(14, 2))

    geom: Mapped[Any | None] = mapped_column(
        Geometry("MULTIPOLYGON", srid=SRID_WORKING, spatial_index=False)
    )
    #: WGS84 centroid, for map display and address-free identification.
    centroid: Mapped[Any | None] = mapped_column(
        Geometry("POINT", srid=SRID_WGS84, spatial_index=False)
    )

    #: land | excluded | suspect, from the condo / air-parcel detector. Excluded
    #: rows are retained rather than deleted so an over-eager exclusion stays
    #: visible and reversible.
    condo_verdict: Mapped[str | None] = mapped_column(String(16))
    condo_reason: Mapped[str | None] = mapped_column(String(48))

    #: Design-independent computed facts: buildable envelope, the
    #: max-depth-per-width fit frontier, slope, sewer availability, frontage
    #: class, owner propensity, acquisition economics. JSONB because these stages
    #: are still being built and their column set would churn.
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")

    first_seen_run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="SET NULL")
    )
    updated_run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="SET NULL")
    )

    results: Mapped[list["FlatsLotResult"]] = relationship(
        back_populates="lot", cascade="all, delete-orphan"
    )


class FlatsLotMarkKind(str, enum.Enum):
    TREES = "trees"


class FlatsLotMark(Base):
    """A person's current or cleared lot-level mark, independent of screen results."""

    __tablename__ = "lot_marks"
    __table_args__ = (
        CheckConstraint("kind IN ('trees')", name="ck_flats_lot_marks_kind"),
        CheckConstraint("char_length(note) <= 2000", name="ck_flats_lot_marks_note_length"),
        CheckConstraint(
            "clear_note IS NULL OR char_length(clear_note) <= 2000",
            name="ck_flats_lot_marks_clear_note_length",
        ),
        Index(
            "uq_flats_lot_marks_open",
            "lot_id",
            "kind",
            unique=True,
            postgresql_where=text("cleared_at IS NULL"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default=FlatsLotMarkKind.TREES.value)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    cleared_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    clear_note: Mapped[str | None] = mapped_column(Text)


class FlatsLotPrice(Base):
    """One lot's price inputs as plain numbers, so the Lots page can filter and
    sort on price per home without reading the wide lot row or its JSON.

    Filled by ``flats.ingest.lot_prices`` (the loader, and the backfill script
    for a copy loaded earlier). A lot with no row, or a row with no ``amount``,
    reads as "no price". Area, optional net area and rule caps are stored as
    plain numbers; pods and price per home are arithmetic on these columns
    (``app.services.flats_price``), so the pod size and road share stay adjustable.
    """

    __tablename__ = "lot_prices"
    __table_args__ = (
        Index("ix_flats_lot_prices_snapshot", "snapshot_id"),
        {"schema": SCHEMA},
    )

    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    #: The first positive price in ``PRICE_SOURCES`` order, with its name and as-of; for one
    #: home on two lots the county's value of both (``BOTH_LOTS``, FOLLOWUPS 632).
    amount: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    source: Mapped[str | None] = mapped_column(String(80), nullable=True)
    as_of: Mapped[str | None] = mapped_column(String(160), nullable=True)
    #: What the lot sold for in the two years before the county copy, the lowest price
    #: shown (FOLLOWUPS 620); NULL where it did not. Its month, and how many lots of the
    #: same map were sold in the one deal: ``recent_sale`` is then this lot's share.
    recent_sale: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    recent_sale_month: Mapped[str | None] = mapped_column(String(7), nullable=True)
    recent_sale_lots: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: The last sale where it is older than that: a dated note, never the price (636).
    older_sale: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    older_sale_month: Mapped[str | None] = mapped_column(String(7), nullable=True)
    older_sale_lots: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: The county's newest value of the lot, every account on its ground added together
    #: (:class:`FlatsCountyAccount`), its date, and how many accounts hold a value.
    county_now: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    county_now_as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    county_accounts: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: Set where the figures above are only part of the price: "price unknown, likely
    #: higher", out of the filter. A key of ``flats.score.price.UNKNOWN_WORDS``.
    unknown_why: Mapped[str | None] = mapped_column(String(20), nullable=True)
    #: A caution beside a price that stands: a key of ``flats.score.price.NOTE_WORDS``.
    price_note: Mapped[str | None] = mapped_column(String(20), nullable=True)
    #: Copy of ``lots.area_sqft`` so the page never joins the wide lot row.
    area_sqft: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    #: The zone's unit and density limits; NULL where the zone states none.
    cap_du_per_acre: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    cap_unit_lot_sqft: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    cap_max_units: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    cap_du_per_acre_net: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    #: Optional top-level ``facts.net_area_sqft``; filter/sort never parse lot JSON.
    net_area_sqft: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)


class FlatsCountyAccount(Base):
    """Every county account on one lot's ground, added together, and its last sale
    (FOLLOWUPS 636, :mod:`flats.ingest.county_accounts`). Keyed by lot number and not
    by county copy: it is newer than any copy, and each copy's prices are filled from
    it (:mod:`flats.ingest.lot_prices`). Holds no owner's name. Never moves a colour.
    Filled by ``scripts/flats_county_accounts.py``.
    """

    __tablename__ = "county_accounts"
    __table_args__ = ({"schema": SCHEMA},)

    county: Mapped[str] = mapped_column(String(20), primary_key=True)
    tlid: Mapped[str] = mapped_column(String(40), primary_key=True)
    land_value: Mapped[float] = mapped_column(Numeric(16, 2), nullable=False)
    building_value: Mapped[float] = mapped_column(Numeric(16, 2), nullable=False)
    #: Accounts the county values at more than nothing.
    accounts: Mapped[int] = mapped_column(Integer, nullable=False)
    #: A numbered exemption from property tax (read for Multnomah County only).
    exempt: Mapped[bool] = mapped_column(Boolean, nullable=False)
    sale_price: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    sale_month: Mapped[str | None] = mapped_column(String(7), nullable=True)
    #: The sale's recording number, the same on every lot of one deal.
    sale_deal: Mapped[str | None] = mapped_column(String(40), nullable=True)
    as_of: Mapped[date] = mapped_column(Date, nullable=False)


class FlatsLotOccupancy(Base):
    """What stands on one lot today: ``vacant`` / ``teardown`` / ``house`` /
    ``larger`` / ``unclear`` (FOLLOWUPS 125, :mod:`flats.ingest.occupancy`).

    A LABEL, never a colour (ruling 2026-10-14-existing-buildings-stay-green):
    nothing that screens reads it. Filled by ``scripts/flats_lot_occupancy.py
    load`` from the footprint map cut against the copy's lots and the county
    roll's building value; ``disagreement`` names a lot where the two disagree.
    A lot with no row was not measured.
    """

    __tablename__ = "lot_occupancy"
    __table_args__ = (
        Index("ix_flats_lot_occupancy_snapshot_label", "snapshot_id", "label"),
        {"schema": SCHEMA},
    )

    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(20), nullable=False)
    disagreement: Mapped[str | None] = mapped_column(String(40), nullable=True)
    building_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    main_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    footprint_sqft: Mapped[float | None] = mapped_column(Numeric(14, 1), nullable=True)
    largest_sqft: Mapped[float | None] = mapped_column(Numeric(14, 1), nullable=True)
    #: Share of the lot under counted footprints, 0..1.
    coverage: Mapped[float | None] = mapped_column(Numeric(6, 4), nullable=True)
    building_value: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    total_value: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    year_built: Mapped[int | None] = mapped_column(Integer, nullable=True)
    roll_building_sqft: Mapped[float | None] = mapped_column(Numeric(14, 1), nullable=True)
    #: The footprint layer and its fetch date.
    source: Mapped[str | None] = mapped_column(String(160), nullable=True)


class FlatsLotVacant(Base):
    """A lot the building map calls ``vacant``, checked again (FOLLOWUPS 550,
    :mod:`flats.ingest.vacant`): is it really, and do nearby land sales back
    the county's value?

    LABELS, never a colour (ruling 2026-12-27-vacant-means-no-economic-value).
    One row per lot whose :class:`FlatsLotOccupancy` label is ``vacant``;
    a vacant lot with no row reads as "vacant, not confirmed". Filled by
    ``scripts/flats_vacant_lots.py load``.
    """

    __tablename__ = "lot_vacant"
    __table_args__ = (
        Index("ix_flats_lot_vacant_snapshot_status", "snapshot_id", "status"),
        {"schema": SCHEMA},
    )

    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    #: ``vacant`` / ``vacant_unconfirmed`` / ``not_vacant``.
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    #: A key of ``flats.ingest.vacant.REASON_WORDS``.
    reason: Mapped[str] = mapped_column(String(40), nullable=False)
    #: A parking lot or yard: priced off nearby sales, not the county's value.
    parking: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    #: Used by the building next door.
    next_door: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    #: The nearby-sales figure for the whole lot; NULL when too few sales are near.
    near_amount: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    near_low: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    near_high: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    near_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: Middle distance to the sales used.
    near_miles: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    #: The newest sale used, ``YYYY-MM``.
    near_as_of: Mapped[str | None] = mapped_column(String(7), nullable=True)
    #: The county's value and the figure agree; NULL when either is missing.
    agrees: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    source: Mapped[str | None] = mapped_column(String(160), nullable=True)
    checked_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class FlatsLotHomes(Base):
    """How many homes have been shown to fit on one lot together, where a second
    building of four was looked for (FOLLOWUPS 561,
    :mod:`flats.ingest.second_building`): 8, or 4 and why.

    It divides the price and never touches a colour. A lot with no row was not
    looked at and stays at four, as does one that is no longer GREEN or whose
    area is no longer ``area_sqft`` (:mod:`app.services.flats_price`). Filled by
    ``scripts/flats_second_buildings.py load``.
    """

    __tablename__ = "lot_homes"
    __table_args__ = (
        Index("ix_flats_lot_homes_snapshot", "snapshot_id", "homes"),
        {"schema": SCHEMA},
    )

    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    homes: Mapped[int] = mapped_column(Integer, nullable=False)
    #: A key of ``second_building.yaml``'s ``keeps_four``; NULL at eight homes.
    why: Mapped[str | None] = mapped_column(String(40), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    how: Mapped[str | None] = mapped_column(String(120), nullable=True)
    #: ``{"first": drawing, "second": drawing}`` at eight homes.
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    #: What was measured over the two together.
    measured: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    #: The lot as it was when looked at.
    zone: Mapped[str | None] = mapped_column(String(60), nullable=True)
    area_sqft: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    code_sha: Mapped[str | None] = mapped_column(String(40), nullable=True)
    checked_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class FlatsLotChurch(Base):
    """Church land (FOLLOWUPS 293, :mod:`flats.ingest.church`): a place of
    worship stands on the lot, read off OpenStreetMap.

    A TAG, never a colour: churches are not institutional land (Steph
    2026-10-06) and stay screened. Steph filters on it (churches divest land),
    and a church lot is never put on hold from the scans
    (:mod:`flats.ingest.sleep`). Filled by ``scripts/flats_lot_church.py
    load``; a snapshot with no rows was not read.
    """

    __tablename__ = "lot_church"
    __table_args__ = (
        Index("ix_flats_lot_church_snapshot", "snapshot_id"),
        {"schema": SCHEMA},
    )

    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    #: ``share`` (worship outlines cover half the lot or more), ``point`` (a
    #: place of worship mapped as a point stands on it) or ``outline`` (a
    #: worship outline's own point stands on it).
    how: Mapped[str] = mapped_column(String(10), nullable=False)
    #: Share of the lot under worship outlines, 0..1 (``share`` only).
    share: Mapped[float | None] = mapped_column(Numeric(6, 4), nullable=True)
    #: The OpenStreetMap element, ``osm:way/123``.
    source: Mapped[str | None] = mapped_column(String(80), nullable=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    religion: Mapped[str | None] = mapped_column(String(60), nullable=True)


class FlatsLotOwner(Base):
    """The type of owner a lot has, where the county's records say: a church, a
    nonprofit, a private school or hospital, a housing authority or another public
    body (FOLLOWUPS 620, :mod:`flats.ingest.owner_types`).

    A type, never a name, and never a colour: Steph leaves these out of the Lots
    page with a filter (2026-12-31). A lot with no row is a private owner's or its
    record does not say, and the filter keeps it. Filled by
    ``scripts/flats_owner_types.py load``; a snapshot with no rows was not read.
    """

    __tablename__ = "lot_owners"
    __table_args__ = (
        Index("ix_flats_lot_owners_snapshot", "snapshot_id"),
        {"schema": SCHEMA},
    )

    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    #: A key of ``words`` in ``flats/config/owner_types.yaml``.
    kind: Mapped[str] = mapped_column(String(20), nullable=False)


class FlatsLotNewHomes(Base):
    """New homes the city's permits show on the lot: built, going up or applied
    for (FOLLOWUPS 635, :mod:`flats.ingest.new_homes`).

    A NOTE and a filter, never a colour (ruling
    2026-10-14-existing-buildings-stay-green). Homes built or going up also mean
    the lot is not ``vacant``, whatever :class:`FlatsLotOccupancy` or
    :class:`FlatsLotVacant` say: the permits are newer than both. Filled by
    ``scripts/flats_new_home_permits.py load``; a lot with no row has no permit
    we found, which outside Portland and Oregon City says nothing.
    """

    __tablename__ = "lot_new_homes"
    __table_args__ = (
        Index("ix_flats_lot_new_homes_snapshot_stage", "snapshot_id", "stage"),
        {"schema": SCHEMA},
    )

    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    #: The furthest along of the lot's permits: ``built`` / ``going_up`` / ``applied``.
    stage: Mapped[str] = mapped_column(String(10), nullable=False)
    #: ``homes`` (a new main building), ``backyard`` or ``other`` (no homes in it).
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    #: Homes at that stage; NULL where the permits do not say.
    homes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: The day of the stage's newest permit: finished, issued or applied for.
    stage_on: Mapped[date] = mapped_column(Date, nullable=False)
    #: One entry per stage and kind; ``flats.ingest.new_homes.note`` words them.
    parts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    source: Mapped[str | None] = mapped_column(String(160), nullable=True)
    #: The day the permit maps were copied.
    as_of: Mapped[date] = mapped_column(Date, nullable=False)


class FlatsSoilMapUnit(Base):
    """One USDA NRCS SSURGO map unit, keyed by its ``mukey`` (FOLLOWUPS 196,
    :mod:`flats.ingest.soil`). A NOTE, never a colour: nothing that screens
    reads it. Values as the survey prints them; the two building ratings are
    the dominant condition of the map unit's components. Filled by
    ``scripts/flats_lot_soil.py load``.
    """

    __tablename__ = "soil_map_units"
    __table_args__ = {"schema": SCHEMA}

    mukey: Mapped[str] = mapped_column(String(30), primary_key=True)
    areasymbol: Mapped[str] = mapped_column(String(20), nullable=False)
    areaname: Mapped[str | None] = mapped_column(String(160))
    #: The survey area's version date, as ``sacatalog.saverest`` prints it.
    saverest: Mapped[str | None] = mapped_column(String(40))
    musym: Mapped[str | None] = mapped_column(String(20))
    nationalmusym: Mapped[str | None] = mapped_column(String(20))
    muname: Mapped[str | None] = mapped_column(String(240))
    mukind: Mapped[str | None] = mapped_column(String(40))
    drclassdcd: Mapped[str | None] = mapped_column(String(60))
    hydgrpdcd: Mapped[str | None] = mapped_column(String(10))
    #: Percent of the map unit rated hydric (``muaggatt.hydclprs``).
    hydclprs: Mapped[float | None] = mapped_column(Numeric(6, 1))
    #: Shallowest annual depth to a wet layer, cm (``muaggatt.wtdepannmin``).
    wtdepannmin: Mapped[float | None] = mapped_column(Numeric(8, 1))
    #: Shallowest depth to bedrock, cm (``muaggatt.brockdepmin``).
    brockdepmin: Mapped[float | None] = mapped_column(Numeric(8, 1))
    #: The survey's own dwellings rating, dominant condition, as printed.
    engdwobdcd: Mapped[str | None] = mapped_column(String(40))
    dwellings_dcd: Mapped[str | None] = mapped_column(String(40))
    small_commercial_dcd: Mapped[str | None] = mapped_column(String(40))
    #: Shallowest wet layer over November-April across its components.
    wet_season_status: Mapped[str | None] = mapped_column(String(20))
    wet_season_cm: Mapped[float | None] = mapped_column(Numeric(8, 1))
    wet_season_months: Mapped[str | None] = mapped_column(String(120))
    wet_season_cokey: Mapped[str | None] = mapped_column(String(30))
    #: The agency, product, survey areas and dates the row came from.
    source: Mapped[str | None] = mapped_column(String(400))


class FlatsSoilComponent(Base):
    """One component of a SSURGO map unit, keyed by its ``cokey``, with every
    property value the lot note reads (FOLLOWUPS 196). A NOTE, never a colour."""

    __tablename__ = "soil_components"
    __table_args__ = (
        Index("ix_flats_soil_components_mukey", "mukey"),
        {"schema": SCHEMA},
    )

    cokey: Mapped[str] = mapped_column(String(30), primary_key=True)
    mukey: Mapped[str] = mapped_column(
        String(30), ForeignKey(f"{SCHEMA}.soil_map_units.mukey", ondelete="CASCADE"), nullable=False
    )
    compname: Mapped[str | None] = mapped_column(String(120))
    comppct_r: Mapped[float | None] = mapped_column(Numeric(6, 1))
    majcompflag: Mapped[str | None] = mapped_column(String(10))
    compkind: Mapped[str | None] = mapped_column(String(60))
    taxclname: Mapped[str | None] = mapped_column(String(240))
    taxorder: Mapped[str | None] = mapped_column(String(60))
    taxsuborder: Mapped[str | None] = mapped_column(String(60))
    taxgrtgroup: Mapped[str | None] = mapped_column(String(60))
    taxsubgrp: Mapped[str | None] = mapped_column(String(120))
    taxpartsize: Mapped[str | None] = mapped_column(String(120))
    drainagecl: Mapped[str | None] = mapped_column(String(60))
    hydricrating: Mapped[str | None] = mapped_column(String(20))
    hydgrp: Mapped[str | None] = mapped_column(String(10))
    #: Shallowest wet layer in any month, cm, and the month.
    water_table_cm: Mapped[float | None] = mapped_column(Numeric(8, 1))
    water_table_month: Mapped[str | None] = mapped_column(String(20))
    #: Highest linear extensibility percent of any layer (``chorizon.lep_r``).
    lep_max: Mapped[float | None] = mapped_column(Numeric(6, 2))
    restriction_cm: Mapped[float | None] = mapped_column(Numeric(8, 1))
    restriction_kind: Mapped[str | None] = mapped_column(String(80))
    dwellings_rating: Mapped[str | None] = mapped_column(String(40))
    dwellings_reasons: Mapped[str | None] = mapped_column(Text)
    small_commercial_rating: Mapped[str | None] = mapped_column(String(40))
    small_commercial_reasons: Mapped[str | None] = mapped_column(Text)
    wet_season_status: Mapped[str | None] = mapped_column(String(20))
    wet_season_cm: Mapped[float | None] = mapped_column(Numeric(8, 1))
    wet_season_months: Mapped[str | None] = mapped_column(String(120))
    #: One entry per month: ``monthseq``, ``month``, ``wet_top_cm``, ``flood``, ``pond``.
    months: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)


class FlatsLotSoil(Base):
    """One SSURGO map unit on one lot, with its square feet (EPSG:2913) and
    share; ``mukey`` NULL is the part no survey covers (FOLLOWUPS 196). A lot's
    rows sum to its area. A NOTE, never a colour: nothing that screens reads it.
    A lot with no rows was not measured."""

    __tablename__ = "lot_soil"
    __table_args__ = (
        Index("ix_flats_lot_soil_lot", "lot_id"),
        Index("ix_flats_lot_soil_snapshot", "snapshot_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    mukey: Mapped[str | None] = mapped_column(
        String(30), ForeignKey(f"{SCHEMA}.soil_map_units.mukey", ondelete="CASCADE"), nullable=True
    )
    area_sqft: Mapped[float] = mapped_column(Numeric(14, 1), nullable=False)
    share: Mapped[float] = mapped_column(Numeric(8, 5), nullable=False)


class FlatsLotFoundation(Base):
    """The foundation model's MEASURED record for the pod drawn on one lot
    (FOLLOWUPS 209, :mod:`flats.foundation`): the ground under each wall line
    and door and the mapped buildings under the pod, as one JSONB document
    (:mod:`flats.foundation.record`). No price is stored: the lot report prices
    the record at read time with ``flats/config/foundation.yaml``.

    Keyed on the durable ``(county, tlid)``, not a lot row, so a county refresh
    does not drop it; ``drawing`` names the drawn building it was measured
    under. A NOTE, never a colour: nothing that screens reads it. Filled by
    ``scripts/flats_foundation.py load``.
    """

    __tablename__ = "lot_foundation"
    __table_args__ = ({"schema": SCHEMA},)

    county: Mapped[str] = mapped_column(String(40), primary_key=True)
    tlid: Mapped[str] = mapped_column(String(40), primary_key=True)
    #: Layout of ``record``; a record in another layout reads "needs re-measuring".
    record_version: Mapped[int] = mapped_column(Integer, nullable=False)
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    #: Hash of the geometric settings measured under (compare ``record.settings_hash``).
    geometry_hash: Mapped[str] = mapped_column(String(16), nullable=False)
    #: What it was measured on: the drawn building, the ground source and its cell size.
    drawing: Mapped[str] = mapped_column(String(240), nullable=False)
    ground_source: Mapped[str] = mapped_column(String(40), nullable=False)
    cell_m: Mapped[float | None] = mapped_column(Numeric(6, 2))
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    record: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class FlatsLotWorksAs(Base):
    """For one lot, one design, one run: whether the pod comes out GREEN as an
    apartment and as townhomes. The Lots page's "Works as" filter reads this
    instead of grouping the run's ``checks`` JSON on every request (FOLLOWUPS 121).

    Filled by ``flats.ingest.lot_works_as`` (the loader, and the backfill script
    for a run loaded earlier). Only results the screen recorded both forms on
    get a row, so a lot with no row matches no choice.
    """

    __tablename__ = "lot_works_as"
    __table_args__ = (
        Index("ix_flats_lot_works_as_run_design", "run_id", "design_key"),
        {"schema": SCHEMA},
    )

    run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="CASCADE"), primary_key=True
    )
    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    design_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    apartment_green: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    townhomes_green: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class FlatsLotFlag(Base):
    """For one run, one lot and design that carries a flag the Lots page filters
    by, with the flag's ``by`` as ``reason`` ('' where it has none). The "State
    waiver", "Windows" and "Only tight fits" filters read this instead of every
    result's ``checks`` JSON (FOLLOWUPS 594).

    Filled by ``app.services.flats_lot_flags`` (the loader, and the backfill
    script for a run loaded earlier). Which codes a run was filled for is
    ``FlatsRun.lot_flag_codes``: no row says nothing without it.
    """

    __tablename__ = "lot_flags"
    __table_args__ = ({"schema": SCHEMA},)

    run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="CASCADE"), primary_key=True
    )
    code: Mapped[str] = mapped_column(String(60), primary_key=True)
    reason: Mapped[str] = mapped_column(String(80), primary_key=True)
    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    design_key: Mapped[str] = mapped_column(String(80), primary_key=True)


class FlatsLotBest(Base):
    """One row per run and lot: that lot's best verdict/colour across designs.

    The Lots page reads this to avoid grouping every row of ``lot_results`` on
    each request. Jurisdiction/zone/tlid/address are copied over so list
    filtering and city/tlid sorting can run without joining ``flats.lots``.
    """

    __tablename__ = "lot_best"
    __table_args__ = (
        Index("ix_flats_lot_best_run_verdict_colour", "run_id", "best_verdict", "best_colour"),
        Index("ix_flats_lot_best_run_jurisdiction_zone", "run_id", "jurisdiction", "zone"),
        Index("ix_flats_lot_best_run_jurisdiction_tlid", "run_id", "jurisdiction", "tlid", "lot_id"),
        {"schema": SCHEMA},
    )

    run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="CASCADE"), primary_key=True
    )
    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    jurisdiction: Mapped[str] = mapped_column(String(80), nullable=False)
    zone: Mapped[str | None] = mapped_column(String(40))
    tlid: Mapped[str] = mapped_column(String(40), nullable=False)
    site_address: Mapped[str | None] = mapped_column(String(255))
    best_verdict: Mapped[int] = mapped_column(Integer, nullable=False)
    best_colour: Mapped[int] = mapped_column(Integer, nullable=False)


class FlatsLotResult(Base):
    """The screening verdict for one lot, one design, one run.

    Only what genuinely varies per building lives here: the site plan, the
    parking layout, the set-access check, and the tier those produce.

    ``slack_ft`` is the margin on the tightest binding check — how much room the
    lot has left before it fails. It is what makes the answer actionable: a lot
    missing by four inches is a different conversation than one missing by
    twenty feet.
    """

    __tablename__ = "lot_results"
    __table_args__ = (
        Index("ix_flats_lot_results_run_tier", "run_id", "tier"),
        Index("ix_flats_lot_results_design_tier", "design_key", "tier"),
        # The colour lives inside ``checks`` (the verdict is ``tier``, and the
        # colour is kept beside it, never in its place), so counting or
        # filtering lots by it would otherwise read every row's JSON.
        # Covering (lot_id, design_key) lets a run's per-lot best colour come
        # off the index alone -- 579,690 entries, not 665 MB of rows. The
        # colour is the colour rule's (``colour``) where the run wrote one,
        # else the older signed colour (migration 0140, FOLLOWUPS 37).
        Index(
            "ix_flats_lot_results_run_rule_colour",
            "run_id",
            text("(COALESCE(checks ->> 'colour', checks ->> 'if_signed'))"),
            "lot_id",
            "design_key",
        ),
        {"schema": SCHEMA},
    )

    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    design_key: Mapped[str] = mapped_column(
        String(80), ForeignKey(f"{SCHEMA}.designs.key", ondelete="RESTRICT"), primary_key=True
    )
    run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="CASCADE"), primary_key=True
    )

    #: green | review | red. REVIEW is not a failure state — it is the honest
    #: answer whenever the rules behind a lot are not verified.
    tier: Mapped[str] = mapped_column(String(10), nullable=False)
    #: Margin on the tightest binding check, in feet. Negative means it fails.
    slack_ft: Mapped[float | None] = mapped_column(Numeric(10, 3))
    #: Reason codes for what binds, tightest first. Drives the histogram that
    #: says which rule is costing the most lots.
    binding: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    #: Every check: observed value, threshold, the citation behind the threshold,
    #: pass/fail, slack.
    checks: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")

    #: Generated plan — building, driveway, stalls, open space — in working feet.
    site_plan: Mapped[Any | None] = mapped_column(
        Geometry("GEOMETRYCOLLECTION", srid=SRID_WORKING, spatial_index=False)
    )

    lot: Mapped["FlatsLot"] = relationship(back_populates="results")
    design: Mapped["FlatsDesign"] = relationship(back_populates="results")


class FlatsRule(Base):
    """A resolved rule value as one run saw it.

    The YAML tree is the source of truth; this is the per-run snapshot, so a
    result stays explainable after the rules change. It carries the resolved
    value *and* the layer and citation it came from, which is what lets lot
    detail show "front setback 10 ft — PCC 33.110 Table 110-4" beside "parking
    1/unit — OAR 660-046-0220 (state, preempts city 2/unit)".
    """

    __tablename__ = "rules"
    __table_args__ = (
        UniqueConstraint(
            "run_id", "jurisdiction", "zone", "field", name="uq_flats_rules_run_zone_field"
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="CASCADE"), nullable=False
    )

    jurisdiction: Mapped[str] = mapped_column(String(80), nullable=False)
    zone: Mapped[str] = mapped_column(String(40), nullable=False)
    field: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    #: draft | encoded | verified | stale. Only `verified` may produce GREEN or RED.
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    #: Layer that supplied the value, e.g. ``or`` for a state preemption.
    layer: Mapped[str | None] = mapped_column(String(80))
    #: True when this value overrode a more specific one under `preempts`.
    preempted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    cite: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    quote: Mapped[str | None] = mapped_column(Text)
    retrieved: Mapped[date | None] = mapped_column(Date)
    reviewer: Mapped[str | None] = mapped_column(String(80))
    reviewed: Mapped[date | None] = mapped_column(Date)


class FlatsClause(Base):
    """One RASE-tagged sentence of code text.

    The coverage ledger catches a zone nobody encoded. It would never catch a
    missed exception clause inside a zone believed finished — that is what this
    is for. A clause with no tag is a sentence nobody has decided about, and it
    blocks its zone from `verified`.

    ``source_hash`` is the drift watch: when a nightly re-fetch of ``url``
    produces different text, everything encoded from it flips to `stale`.
    """

    __tablename__ = "clauses"
    __table_args__ = (
        Index("ix_flats_clauses_jurisdiction_section", "jurisdiction", "section"),
        {"schema": SCHEMA},
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    jurisdiction: Mapped[str] = mapped_column(String(80), nullable=False)
    section: Mapped[str] = mapped_column(String(120), nullable=False)
    url: Mapped[str | None] = mapped_column(Text)
    #: Pointer into flats/provenance/ with a line range.
    quote: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text, nullable=False)

    #: A | S | R | E | N. NULL means untagged, which is itself a gap.
    tag: Mapped[str | None] = mapped_column(String(1))
    #: Rule field this clause produces a value for, when it is a requirement.
    field: Mapped[str | None] = mapped_column(String(64))
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    source_hash: Mapped[str | None] = mapped_column(String(64))
    reviewer: Mapped[str | None] = mapped_column(String(80))
    reviewed: Mapped[date | None] = mapped_column(Date)


class FlatsReviewDecision(Base):
    """A human verdict that outlives the run that prompted it.

    Keyed on ``(county, tlid, design_key, check_code)`` rather than a lot row id,
    because the pipeline rebuilds ``flats.lots`` on every run and a decision keyed
    on a row id would evaporate with it. Decisions are replayed into each
    subsequent run. Without this the review queue resets every run and nobody
    works it twice.

    Superseding rather than updating keeps the history: who decided what, when,
    and why, including the verdicts that were later reversed.
    """

    __tablename__ = "review_decisions"
    __table_args__ = (
        Index(
            "uq_flats_review_active",
            "county",
            "tlid",
            "design_key",
            "check_code",
            unique=True,
            postgresql_where=text("superseded_at IS NULL"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    county: Mapped[str] = mapped_column(String(40), nullable=False)
    tlid: Mapped[str] = mapped_column(String(40), nullable=False)
    #: Empty string when the decision applies to the lot regardless of design.
    #: Not NULL — a nullable column would silently drop rows from the partial
    #: unique index and let duplicate active decisions accumulate.
    design_key: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    #: Which check the human is overriding, or ``lot`` for the whole verdict.
    check_code: Mapped[str] = mapped_column(String(64), nullable=False)

    #: green | red. A human answer to a machine REVIEW.
    verdict: Mapped[str] = mapped_column(String(10), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)

    org_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="SET NULL")
    )
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    #: Set by promotion (0134) when the copy promoted shows this decision's
    #: lot split, merged, renumbered, deleted or vacated, or its zone changed:
    #: the decision stands, but it was made about different ground. Cleared
    #: by a person superseding or re-affirming it.
    needs_rereview_snapshot_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="SET NULL")
    )
    needs_rereview_reason: Mapped[str | None] = mapped_column(Text)


class FlatsRuleSignature(Base):
    """A reviewer's verdict on one encoded standard, captured in the browser.

    Verification is a signature over a value, and the signature lives in the
    repository (``flats/config/verifications.jsonl``) hashed over the number and
    its citation, so editing either silently withdraws it. That property is the
    reason the log cannot be replaced by a table: a database row survives an
    edit to the YAML it was about, and a stale row certifying a number nobody
    read is the worst failure this system has.

    So this table is an inbox, not a source of truth. A reviewer comparing a
    value to its quoted line records the verdict here; a later drain writes the
    verified ones into the log for commit and stamps ``exported_at``. Rules load
    from the repository either way — an undrained signature has simply not taken
    effect yet, which is visible rather than silent.
    """

    __tablename__ = "rule_signatures"
    __table_args__ = (
        Index(
            "ix_flats_rule_signatures_pending",
            "decided_at",
            postgresql_where=text("exported_at IS NULL"),
        ),
        Index(
            "ix_flats_rule_signatures_unbundled",
            "decided_at",
            postgresql_where=text("bundled_at IS NULL"),
        ),
        Index("ix_flats_rule_signatures_fingerprint", "fingerprint"),
        Index("ix_flats_rule_signatures_value", "layer", "zone", "field", "when_key"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    #: Layer id, e.g. ``or/clackamas/wilsonville``.
    layer: Mapped[str] = mapped_column(String(120), nullable=False)
    #: Zone code, or ``(layer defaults)`` for a layer-wide value.
    zone: Mapped[str] = mapped_column(String(40), nullable=False)
    field: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Sorted condition and band tokens joined by ``+``, empty for the base
    #: value. The same address the signing log uses, so a drain is a copy.
    when_key: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")

    #: The number as it stood when the reviewer looked at it.
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    cite: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    quote: Mapped[str] = mapped_column(Text, nullable=False, server_default="")

    #: verified | rejected | unclear. The third is not indecision — it is
    #: the reviewer saying the page does not answer the question, which is a
    #: finding about the encoding and not about the number.
    verdict: Mapped[str] = mapped_column(String(10), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")

    reviewer: Mapped[str] = mapped_column(String(80), nullable=False)
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: When a drain wrote this into the repository log. NULL is the queue.
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    #: The code text that was on screen, verbatim, and the citation it was
    #: shown under. Kept so a note can be read months later by someone who
    #: was not there — and so a bundle handed to an encoder carries its own
    #: evidence rather than a reference to a page that has since changed.
    shown: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    shown_ref: Mapped[str] = mapped_column(Text, nullable=False, server_default="")

    #: Hash over the address, the value, its citation and its quote — the
    #: same one the verification log signs with. It is what makes iteration
    #: legible: change the encoding in response to a note and the
    #: fingerprint stops matching, so the item resurfaces as changed rather
    #: than sitting in a list nobody can tell is stale.
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, server_default="")

    #: When a reviewer handed this on to whoever will fix it. Separate from
    #: ``exported_at``: that is the drain writing a confirmation into the
    #: repository, this is a problem leaving the reviewer's desk. A row can
    #: be one, the other, both or neither.
    bundled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FlatsPageCheck(Base):
    """A reviewer's answer to one question about a number, asked of the page.

    Signing (``rule_signatures``) compares a number to our *text copy* of the
    code. This compares it to the printed page: the card shows the page as the
    city publishes it with a box drawn where we read the number, and asks
    whether it says what we encoded. The commonest real error -- the right
    number taken from the wrong row or column -- is invisible in the text copy
    and plain on the printed table.

    One number is several questions. ``question`` is ``value`` for "does the
    boxed cell say this?" and ``note:<mark>`` for each footnote printed on the
    number, its row or its column ("does note 5 change it?").

    An inbox, append-only, latest answer per (address, question) counts. Bound
    to the number by ``fingerprint`` -- the signing fingerprint over value,
    citation and quote -- so an answer about a number that has since been
    corrected stops standing and the question comes back.
    """

    __tablename__ = "page_checks"
    __table_args__ = (
        Index("ix_flats_page_checks_value", "layer", "zone", "field", "when_key"),
        Index("ix_flats_page_checks_fingerprint", "fingerprint"),
        Index(
            "ix_flats_page_checks_unbundled",
            "decided_at",
            postgresql_where=text("bundled_at IS NULL"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    layer: Mapped[str] = mapped_column(String(120), nullable=False)
    zone: Mapped[str] = mapped_column(String(40), nullable=False)
    field: Mapped[str] = mapped_column(String(64), nullable=False)
    when_key: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")
    #: The number as it stood when the page was looked at.
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    #: ``value`` or ``note:<mark>``.
    question: Mapped[str] = mapped_column(String(40), nullable=False)
    #: value: matches | differs | wrong_box | unclear.
    #: note: no_change | have_it | missing | unclear.
    answer: Mapped[str] = mapped_column(String(16), nullable=False)
    #: What the page says instead, where the reviewer typed it.
    says: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")

    #: What the card showed: the citation, the PDF page, how the box was
    #: placed (``flats.provenance.sheet.PLACED``) and the book's hash -- so an
    #: answer can be re-read against the exact sheet it was given about.
    quote: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    page: Mapped[int | None] = mapped_column(Integer)
    placed: Mapped[str] = mapped_column(String(16), nullable=False, server_default="")
    book_sha256: Mapped[str] = mapped_column(String(64), nullable=False, server_default="")

    reviewer: Mapped[str] = mapped_column(String(80), nullable=False)
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: When a problem this answer raised was handed on to be fixed.
    bundled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FlatsDocumentReadthrough(Base):
    """One completed, append-only human read-through of a printed document."""

    __tablename__ = "document_readthroughs"
    __table_args__ = (
        Index("ix_flats_document_readthroughs_document_submitted", "document", "submitted_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    document: Mapped[str] = mapped_column(String(500), nullable=False)
    book_sha256: Mapped[str] = mapped_column(String(64), nullable=False, server_default="")
    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    comments: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default="[]")
    comment_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    reviewer: Mapped[str] = mapped_column(String(80), nullable=False)
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FlatsTextCorrection(Base):
    """A reader's note that the readable text has a word wrong, and what it should say.

    The code library (``/flats/code``) shows the text the screen reads. The
    extraction splits words ('T able'), runs them together ('thelot') and
    drops letters; a reader who notices says so in place -- the words as
    shown and the words as printed -- instead of a checker flagging every
    suspect for review (Steph 2026-10-24). A soft note: it changes nothing.
    Corrections are fixed in batches, as mends the cleaning makes, and
    ``fixed_at`` is stamped when one lands.

    ``sha256`` is the text the note was made on, so a note about an edition
    since replaced can be told apart. Append-only.
    """

    __tablename__ = "text_corrections"
    __table_args__ = (
        Index("ix_flats_text_corrections_document", "document", "created_at"),
        Index(
            "ix_flats_text_corrections_open",
            "created_at",
            postgresql_where=text("fixed_at IS NULL"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    document: Mapped[str] = mapped_column(String(500), nullable=False)
    #: The line the words are on, where the reader's selection named one.
    line: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, server_default="")
    #: The words as the page shows them, and as the code prints them.
    shown: Mapped[str] = mapped_column(Text, nullable=False)
    printed: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    reviewer: Mapped[str] = mapped_column(String(80), nullable=False)
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    fixed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FlatsCrossrefRuling(Base):
    """A reviewer's decision about a chapter the store cannot open.

    Fetch triage asks one question — can this chapter change a number we screen
    on? — and the answer is a tagged outcome plus the reasoning behind it. The
    outcome is what a ledger can count; the note is what the next reader needs,
    and neither is worth much alone.

    An inbox, not a source of truth, for the same reason
    :class:`FlatsRuleSignature` is one. Rules load from the jurisdiction YAML in
    the repository, and the container rebuilds that YAML from git on every
    deploy — so a decision recorded only here has not taken effect yet, and a
    decision spliced only into a running container's YAML is gone at the next
    release. The drain closes the gap in the safe direction: rows land here
    immediately, and ``scripts/flats_drain_crossref_rulings.py`` writes them
    into the rule files for commit and stamps ``exported_at``.

    Append-only. A reviewer who changes their mind writes a second row rather
    than editing the first, and the latest ``decided_at`` for a
    ``(layer, ref)`` is the one that counts — the record of who believed what,
    and when, survives being wrong.
    """

    __tablename__ = "crossref_rulings"
    __table_args__ = (
        Index(
            "ix_flats_crossref_rulings_pending",
            "decided_at",
            postgresql_where=text("exported_at IS NULL"),
        ),
        Index("ix_flats_crossref_rulings_ref", "layer", "ref", "decided_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    #: Layer id, e.g. ``or/multnomah/gresham``.
    layer: Mapped[str] = mapped_column(String(120), nullable=False)
    #: The section number as the ledger prints it, e.g. ``7.0221``.
    ref: Mapped[str] = mapped_column(String(40), nullable=False)

    #: One of ``flats.rules.model.CROSSREF_OUTCOMES``. Stored as text rather
    #: than a database enum: the vocabulary was derived from rulings already
    #: written and grew by one the first day it was used, so it will grow
    #: again, and a migration per word is a reason not to add the word.
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    #: Why. Required — a row closed with a word nobody can check is worse than
    #: an open row, because the open row still shows the sentence.
    note: Mapped[str] = mapped_column(Text, nullable=False)

    #: What the queue showed when the decision was made, so a ruling can be
    #: re-read against what it was actually about. The card is rebuilt from
    #: documents that may since have been re-fetched.
    lots: Mapped[int | None] = mapped_column(Integer)
    fields_touched: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=""
    )

    decided_by: Mapped[str] = mapped_column(String(200), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: When the drain wrote this into the repository. NULL means pending, and
    #: pending is visible in the queue rather than silent.
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FlatsReadingRuling(Base):
    """A reviewer's decision about one section of code nobody had read.

    The reading queues regroup :mod:`flats.encode.uncited` -- every measured
    statement in a document we hold that no encoded value quotes -- into
    section cards, and a card asks one of four questions. This is where the
    answer lands.

    Same inbox bargain as ``FlatsCrossrefRuling`` (0128) and for the same
    reason: rules load from the repository, the container rebuilds those files
    from git on every deploy, and a decision spliced into a running container's
    YAML is gone at the next release. ``scripts/flats_drain_reading_rulings.py``
    writes these into the rule files for commit and stamps ``exported_at``.

    Append-only. A reviewer who changes their mind writes a second row, and the
    latest ``decided_at`` for a section is the one that counts.
    """

    __tablename__ = "reading_rulings"
    __table_args__ = (
        Index(
            "ix_flats_reading_rulings_pending",
            "decided_at",
            postgresql_where=text("exported_at IS NULL"),
        ),
        Index("ix_flats_reading_rulings_card", "layer", "path", "section", "decided_at"),
        Index("ix_flats_reading_rulings_fingerprint", "fingerprint"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    #: Layer id, e.g. ``or/multnomah/gresham``.
    layer: Mapped[str] = mapped_column(String(120), nullable=False)
    #: Store path of the document, e.g. ``or/multnomah/gresham/4.1100.txt``.
    path: Mapped[str] = mapped_column(String(300), nullable=False)
    #: The section heading the lines sit under, as the document prints it.
    #: Empty where the document prints no headings -- a real state, not a gap.
    section: Mapped[str] = mapped_column(String(60), nullable=False, server_default="")

    #: Which of the four queues asked. Stored because the same section can be
    #: re-routed when the encoding changes, and a ruling read back without
    #: knowing which question it answered is a word without a sentence.
    queue: Mapped[str] = mapped_column(String(16), nullable=False)
    #: One of ``flats.rules.model.READING_ALL``. Text rather than an enum, for
    #: the reason the crossref vocabulary is: it grew the first day it was used
    #: and a migration per word is a reason not to add the word.
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)

    #: The section as it read when the decision was made. When a document is
    #: re-fetched and the section moves, this stops matching and the card
    #: reopens -- flagged, with the old text and the new shown together --
    #: rather than staying silently closed against words nobody has seen. The
    #: same bargain ``rule_signatures`` strikes over a number and its citation.
    fingerprint: Mapped[str] = mapped_column(String(32), nullable=False)

    #: What the card showed, so a ruling can be re-read against its subject.
    lots: Mapped[int | None] = mapped_column(Integer)
    lines: Mapped[int | None] = mapped_column(Integer)
    fields_touched: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=""
    )

    decided_by: Mapped[str] = mapped_column(String(200), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: When the drain wrote this into the repository. NULL means pending, and
    #: pending is visible in the queue rather than silent.
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FlatsWordRuling(Base):
    """A reviewer's decision about what one word means in one jurisdiction.

    The ledger under the other two. ``crossref_rulings`` records a chapter we
    cannot open and ``reading_rulings`` a chapter we opened and decided about;
    this records what the *words* those chapters are written in mean here. A
    number read correctly out of a sentence is still wrong if the sentence
    measures it in a word this city defines its own way, which is why this
    queue is worked before signing rather than after it.

    Keyed by ``(layer, term)`` where the term is ours -- the key
    :data:`flats.encode.words.GOVERNS` uses -- not the city's spelling. One
    code files the entry "Lot, Width" and another writes "lot width"; they are
    answering the same question, and keying on their spelling would make the
    ledger uncountable.

    Same inbox bargain as 0128 and 0129, for the same reason: rules load from
    the repository, the container rebuilds those files from git on every
    deploy, and a decision spliced into a running container's YAML is gone at
    the next release. ``scripts/flats_drain_word_rulings.py`` writes these into
    the rule files for commit and stamps ``exported_at``.

    Append-only. A reviewer who changes their mind writes a second row, and the
    latest ``decided_at`` for a word is the one that counts.
    """

    __tablename__ = "word_rulings"
    __table_args__ = (
        Index(
            "ix_flats_word_rulings_pending",
            "decided_at",
            postgresql_where=text("exported_at IS NULL"),
        ),
        Index("ix_flats_word_rulings_card", "layer", "term", "decided_at"),
        Index("ix_flats_word_rulings_fingerprint", "fingerprint"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    #: Layer id, e.g. ``or/multnomah/gresham``.
    layer: Mapped[str] = mapped_column(String(120), nullable=False)
    #: The word, in our vocabulary — a key of ``flats.encode.words.GOVERNS``.
    term: Mapped[str] = mapped_column(String(60), nullable=False)

    #: What was known about the word when the question was put: ``defined``,
    #: ``silent`` or ``unread``. Stored because those are three different
    #: questions sharing no answer, and a ruling read back without knowing
    #: which was asked is a word without a sentence.
    standing: Mapped[str] = mapped_column(String(16), nullable=False)
    #: One of ``flats.rules.model.WORD_ALL``. Text rather than an enum, for the
    #: reason the other two vocabularies are: they grow on first real use and a
    #: migration per word is a reason not to add the word.
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)

    #: The definitions this card showed, as they read. A glossary is
    #: re-extracted whenever a document is re-fetched — and this corpus has
    #: already had entries appear, split and triple on a re-read — so a ruling
    #: whose fingerprint no longer matches reopens rather than staying closed
    #: against wording nobody has seen.
    fingerprint: Mapped[str] = mapped_column(String(32), nullable=False)

    #: What the card showed, so a ruling can be re-read against its subject.
    lots: Mapped[int | None] = mapped_column(Integer)
    #: Encoded values resting on this word here — the cost of being wrong, in
    #: numbers that would have to be read again.
    values_touched: Mapped[int | None] = mapped_column(Integer)
    fields_touched: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=""
    )

    decided_by: Mapped[str] = mapped_column(String(200), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: When the drain wrote this into the repository. NULL means pending, and
    #: pending is visible in the queue rather than silent.
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FlatsTaxSnapshot(Base):
    """One property-tax impact snapshot: what a set of green lots pays today,
    and would pay as a new house or as the pod split four ways.

    A one-off, not a pipeline stage -- nothing recomputes it when lots are
    re-screened; a new snapshot is a new row. ``params`` holds every input the
    figures depend on (the CPR, the pod's value band, the new house's value and
    how it was derived, the rate file and its sources, the run and the
    code-area file read), so a figure can be traced without re-running it.
    The arithmetic is ``flats/tax/``.
    """

    __tablename__ = "tax_snapshots"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: Rule-layer id of the lots priced, e.g. ``or/multnomah/gresham``.
    jurisdiction: Mapped[str] = mapped_column(String(80), nullable=False)
    #: The certified tax year of the rates, e.g. ``2025-26``.
    tax_year: Mapped[str] = mapped_column(String(16), nullable=False)
    #: The screening run the green lots were read from.
    run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="SET NULL")
    )
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")

    lots: Mapped[list["FlatsTaxImpactLot"]] = relationship(
        back_populates="snapshot", cascade="all, delete-orphan"
    )


class FlatsTaxImpactLot(Base):
    """One green lot's tax figures in one snapshot.

    Scenario A is the lot today, B one new single-family house (no partition),
    C the pod partitioned into four fee-simple lots, at the low and the high
    end of the per-unit value band and at the middle (``c_mid_``, migration
    0137: what the assessor values the jurisdiction's new small-lot houses
    at) -- C's figures are the four lots summed.
    For each: ``*_total``, the year-one headline bill -- permanent rates (with
    the urban renewal divided from them) plus bonds, after Measure 5, local
    options EXCLUDED -- and ``*_local_option`` beside it (the full bill is the
    two added); the
    city's own share (its permanent + bond tax) and its local option; the
    assessed value; and a ten-year cumulative headline, illustrative (RMV and
    rates flat, AV growing 3% a year to RMV). Money is NUMERIC(14, 2).
    """

    __tablename__ = "tax_impact_lots"
    __table_args__ = (
        Index("ix_flats_tax_impact_lots_lot", "lot_id"),
        {"schema": SCHEMA},
    )

    tax_snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.tax_snapshots.id", ondelete="CASCADE"), primary_key=True
    )
    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), primary_key=True
    )
    tlid: Mapped[str] = mapped_column(String(40), nullable=False)
    #: both | quadfit_only | flats_only -- which screen called the lot green.
    green_source: Mapped[str] = mapped_column(String(16), nullable=False)
    #: The county's tax code area (RLIS TAXCODE); NULL when the roll had none.
    taxcode: Mapped[str | None] = mapped_column(String(8))

    a_av: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    a_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    a_local_option: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    a_city: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    a_city_local_option: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    a_ten_year: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    b_av: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    b_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    b_local_option: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    b_city: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    b_city_local_option: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    b_ten_year: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    c_low_av: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_low_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_low_local_option: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_low_city: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_low_city_local_option: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_low_ten_year: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    c_mid_av: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_mid_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_mid_local_option: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_mid_city: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_mid_city_local_option: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_mid_ten_year: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    c_high_av: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_high_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_high_local_option: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_high_city: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_high_city_local_option: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    c_high_ten_year: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    #: Approximation flags and anything the figures should be read with.
    notes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")

    snapshot: Mapped["FlatsTaxSnapshot"] = relationship(back_populates="lots")


class FlatsFlagDecision(Base):
    """A person setting the human-owned numbers on a flag type, or on the
    rule set that turns flags into a colour -- and approving them.

    Steph's flag plan: risk, severity, resolution, priority and the rule set
    are a person's to set; an agent only proposes them (``status: pending``
    in ``flats/config/flags.yaml`` and ``colour.yaml``). The approval page
    (``/flats/flags``) writes a row here; the screen reads the files, so the
    decision is not in force until ``scripts/flats_drain_flag_decisions.py``
    writes it into them for commit and stamps ``exported_at``. The drain is
    the only writer of ``status: approved``.

    ``subject`` is a flag type's code, or :data:`RULES_SUBJECT` for the rule
    set. ``values`` holds only the fields decided -- the keys of
    :data:`flats.score.flags.TYPE_DECIDED` or ``RULES_DECIDED``.

    Append-only, the inbox bargain of the other ruling tables: a person who
    changes their mind writes a second row and the latest ``decided_at`` per
    subject counts.
    """

    __tablename__ = "flag_decisions"
    __table_args__ = (
        Index(
            "ix_flats_flag_decisions_pending",
            "decided_at",
            postgresql_where=text("exported_at IS NULL"),
        ),
        Index("ix_flats_flag_decisions_subject", "subject", "decided_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    subject: Mapped[str] = mapped_column(String(80), nullable=False)
    values: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    #: The approver's name as it goes into the file (``approved_by``).
    decided_by: Mapped[str] = mapped_column(String(200), nullable=False)
    decided_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: When the drain wrote this into the files. NULL means decided but not
    #: yet in force, and the page says so.
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


#: :attr:`FlatsFlagDecision.subject` for the rule set (``colour.yaml``).
RULES_SUBJECT = "RULES"


class FlatsFlagInstance(Base):
    """One open question on one lot x design, from the run that raised it to
    the run that stopped raising it.

    Steph's flag plan: *"Cleared flags are kept, not deleted; their history
    shows which checks rarely block."* The run's own rows
    (``lot_results.checks -> 'flags'``) are the screen's answer and are
    pruned with the run; this is the history that outlives them, keyed on the
    durable taxlot id like every other human-facing record here.

    Written only by :func:`app.services.flats_flags.sync_instances`, against
    the run in use: a flag the run raises and no open row holds opens one; an
    open row the run no longer raises is cleared, naming the run. A flag that
    comes back after clearing opens a new row, so a row's two dates always
    bracket one stretch of being open. Nothing here makes a flag -- the
    screen does -- and nothing here clears one by hand: a flag clears when
    the screen, on a confirmed value, stops raising it.
    """

    __tablename__ = "flag_instances"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'cleared')", name="ck_flats_flag_instances_status"),
        CheckConstraint(
            "(status = 'cleared') = (cleared_run_id IS NOT NULL AND cleared_at IS NOT NULL)",
            name="ck_flats_flag_instances_cleared",
        ),
        CheckConstraint(
            "(bounds_low IS NULL) = (bounds_high IS NULL) AND (bounds_low IS NULL OR bounds_low <= bounds_high)",
            name="ck_flats_flag_instances_bounds",
        ),
        CheckConstraint("severity IS NULL OR severity BETWEEN 0 AND 10", name="ck_flats_flag_instances_severity"),
        # One open row per question on a lot and design: the sync's anchor.
        Index(
            "uq_flats_flag_instances_open",
            "county",
            "tlid",
            "design_key",
            "code",
            "key",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        # The counts the work queue and the approval page read: open per kind and key.
        Index(
            "ix_flats_flag_instances_open_code_key",
            "code",
            "key",
            postgresql_where=text("status = 'open'"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    county: Mapped[str] = mapped_column(String(40), nullable=False)
    tlid: Mapped[str] = mapped_column(String(40), nullable=False)
    design_key: Mapped[str] = mapped_column(String(80), nullable=False)
    #: The flag type's code (``flats/config/flags.yaml``).
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    #: The resolution key, its parts joined by ``|``; a per-lot type's key
    #: carries the taxlot id.
    key: Mapped[str] = mapped_column(Text, nullable=False)
    #: The screen reason that raised it -- a sentence, not a short code
    #: (SIDE-YARD-PARKING-SILENT's runs to 121 characters), so unbounded:
    #: a String(80) here failed every nightly sync from run 124 (0158).
    raised_by: Mapped[str] = mapped_column(Text, nullable=False)
    #: Low and high, for a parametric type, as last seen.
    bounds_low: Mapped[float | None] = mapped_column(Numeric(14, 3))
    bounds_high: Mapped[float | None] = mapped_column(Numeric(14, 3))
    #: The rule, citation or measurement it came from, as last seen.
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    #: This lot's own severity where it differs from the type's (0: cleared
    #: at every answer), as last seen.
    severity: Mapped[int | None] = mapped_column(Integer)
    #: The lot's colour under that run, as last seen.
    colour: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="open")
    opened_run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="SET NULL")
    )
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen_run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="SET NULL")
    )
    cleared_run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="SET NULL")
    )
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Why it cleared: the run that stopped raising it, and what the lot
    #: became.
    resolution_note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class FlatsFlagQuestion(Base):
    """The review queue: a question an agent could not answer alone, put to a
    person on one flag's resolution key.

    Steph's flag plan: *"When no one is present to answer, the agent writes
    the flag with needs review and its question attached. The flag counts at
    its proposed risk and appears in a queue for the next review session."*
    Keyed on the flag's ``(code, key)`` -- the thing one answer resolves --
    rather than on an instance, so one answer reaches every lot sharing the
    key and survives the instance clearing and reopening between runs. A
    per-lot type's key names the lot, so its question is the lot's.

    Asked through :func:`app.services.flats_flags.ask` only (the one write
    path: the type must be registered and the key must fill its parts); a
    person answers on ``/flats/flags/questions``. The answer is a note, not a
    value in force: the confirmed value goes into the standards data and the
    next screen closes the flag, as every flag closes.
    """

    __tablename__ = "flag_questions"
    __table_args__ = (
        CheckConstraint(
            "(answer IS NULL) = (answered_at IS NULL) AND (answer IS NULL) = (answered_by IS NULL)",
            name="ck_flats_flag_questions_answered",
        ),
        Index("ix_flats_flag_questions_code_key", "code", "key"),
        Index(
            "ix_flats_flag_questions_waiting",
            "asked_at",
            postgresql_where=text("answered_at IS NULL"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    key: Mapped[str] = mapped_column(Text, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    #: Who asked: an agent session, a script, a person.
    asked_by: Mapped[str] = mapped_column(String(200), nullable=False)
    asked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    answer: Mapped[str | None] = mapped_column(Text)
    answered_by: Mapped[str | None] = mapped_column(String(200))
    answered_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FlatsFlagReport(Base):
    """One nightly flag check (FOLLOWUPS 37 item 5): the colour every ruled
    row of the run in use takes under today's rule set against the colour
    the run wrote, the flags the write gate would refuse, and the design
    sensitivity report -- what a pod a foot or more wider or narrower does
    to the colours. Written by :func:`app.services.flats_flags.nightly_check`
    only; the pages read the newest row."""

    __tablename__ = "flag_reports"
    __table_args__ = (
        Index("ix_flats_flag_reports_made_at", "made_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    made_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.runs.id", ondelete="SET NULL")
    )
    #: False when any lot's stored colour differs from today's, or a flag
    #: or open instance is incomplete.
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    report: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")


class FlatsLotHazard(Base):
    """One mapped ground-hazard class (or unmapped, outside or superseded part)
    of one layer on one lot: landslide, liquefaction or flood (FOLLOWUPS 198,
    :mod:`flats.ingest.hazards`). A NOTE, never a colour: nothing that screens
    reads it. ``layer`` is a ``hazard_notes`` key of ``flats/config/pipeline.yaml``;
    ``class_code`` and ``class_label`` are as the source prints them; an area
    layer's rows sum to the lot (EPSG:2913 square feet), a line or point layer
    has one row counting its features in ``detail``. A layer with no rows on a
    lot was not loaded there. Filled by ``scripts/flats_lot_hazards.py load``.
    """

    __tablename__ = "lot_hazards"
    __table_args__ = (
        Index("ix_flats_lot_hazards_lot", "lot_id"),
        Index("ix_flats_lot_hazards_snapshot_layer", "snapshot_id", "layer"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.lots.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    hazard: Mapped[str] = mapped_column(String(20), nullable=False)
    layer: Mapped[str] = mapped_column(String(40), nullable=False)
    #: ``class`` / ``not_mapped`` / ``outside`` / ``superseded``.
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    class_code: Mapped[str | None] = mapped_column(String(120))
    class_label: Mapped[str | None] = mapped_column(String(240))
    area_sqft: Mapped[float] = mapped_column(Numeric(14, 1), nullable=False)
    share: Mapped[float] = mapped_column(Numeric(8, 5), nullable=False)
    #: The printed attributes behind the row (features listed, BFE and datum,
    #: counts and scarp length for a line or point layer).
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class FlatsHazardLayer(Base):
    """Where one hazard layer of one snapshot's lots came from (FOLLOWUPS 198):
    the publication, the file and layer read, the fetch date of a held layer.
    Written by ``scripts/flats_lot_hazards.py load`` beside the lot rows."""

    __tablename__ = "hazard_layers"
    __table_args__ = {"schema": SCHEMA}

    snapshot_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), primary_key=True
    )
    layer: Mapped[str] = mapped_column(String(40), primary_key=True)
    source: Mapped[str] = mapped_column(String(600), nullable=False)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
