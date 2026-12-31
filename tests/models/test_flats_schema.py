"""The `flats` schema — namespace and keying contracts.

These tests guard the decisions that are expensive to reverse: that FLATS is a
separate namespace rather than a prefix, that results are keyed by lot *and*
design *and* run, that a lot row belongs to one dated copy of the county map
and is unique within it, and that a human review decision survives the
pipeline rebuilding the lot it was about.
"""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Base
from app.models.flats import (
    SCHEMA,
    SRID_WGS84,
    SRID_WORKING,
    FlatsDesign,
    FlatsLot,
    FlatsLotResult,
    FlatsReviewDecision,
    FlatsRun,
    FlatsSnapshot,
)


async def make_snapshot(session: AsyncSession, taken: str = "2026-07-28", status: str = "current") -> FlatsSnapshot:
    snapshot = FlatsSnapshot(snapshot_date=dt.date.fromisoformat(taken), host="137", status=status)
    session.add(snapshot)
    await session.flush()
    return snapshot


async def make_run(session: AsyncSession, **kw) -> FlatsRun:
    run = FlatsRun(status="complete", counties=["multnomah"], **kw)
    session.add(run)
    await session.flush()
    return run


async def make_design(session: AsyncSession, key: str = "pod56x36@1", **kw) -> FlatsDesign:
    design_id, _, version = key.partition("@")
    design = FlatsDesign(
        key=key,
        design_id=design_id,
        version=int(version),
        label=kw.pop("label", "Pod 56 x 36"),
        typology="townhome_rear_court",
        width_ft=56,
        depth_ft=36,
        units=4,
        stories=2,
        height_ft=26,
        **kw,
    )
    session.add(design)
    await session.flush()
    return design


async def make_lot(session: AsyncSession, tlid: str = "1S2E05DA 01900", **kw) -> FlatsLot:
    """A lot row in the copy in use (created on first call)."""
    snapshot_id = kw.pop("snapshot_id", None)
    if snapshot_id is None:
        current = (
            await session.execute(select(FlatsSnapshot).where(FlatsSnapshot.status == "current"))
        ).scalar_one_or_none()
        snapshot_id = (current or await make_snapshot(session)).id
    lot = FlatsLot(
        tlid=tlid,
        county=kw.pop("county", "multnomah"),
        jurisdiction=kw.pop("jurisdiction", "or/multnomah/portland"),
        zone=kw.pop("zone", "R5"),
        snapshot_id=snapshot_id,
        **kw,
    )
    session.add(lot)
    await session.flush()
    return lot


# --- the namespace ---------------------------------------------------


def test_flats_tables_are_in_their_own_schema() -> None:
    # A dedicated schema, not a `flats_` prefix: the product boundary is
    # structural, and `public` can never reach screening data by accident.
    flats_tables = {t.name for t in Base.metadata.sorted_tables if t.schema == SCHEMA}

    # Pinned as an exact set on purpose: a table arriving in this schema is a
    # product decision, and the list is short enough that naming each one costs
    # less than the surprise of not. The two review inboxes below joined it in
    # 0126 and 0128 and this assertion did not learn about them for a fortnight,
    # because CI's first gate step was crashing and every test under it was
    # being SKIPPED -- see tests/test_config_env_example.py.
    assert flats_tables == {
        "runs",
        "designs",
        # The county copy (0132): one row per dated snapshot, exactly one
        # `current`; the lots below belong to one of them. `probes` is the
        # monthly source check that can only warn.
        "snapshots",
        "probes",
        # What each lot did between two copies (0133); read at promotion.
        "lot_changes",
        "lots",
        # Price inputs as plain columns (0143) so the Lots page can filter and
        # sort on price per home without reading the wide lot row.
        "lot_prices",
        # What stands on each lot (0150, FOLLOWUPS 125): a label and a
        # filter from the footprint map and the roll, never a colour.
        "lot_occupancy",
        # Every county account on a lot's ground, newest (0177, FOLLOWUPS 636): what the
        # prices are filled from, never a colour.
        "county_accounts",
        # Lots the map calls vacant, checked against newer records and priced
        # off nearby land sales (0172, FOLLOWUPS 550). A label, never a colour.
        "lot_vacant",
        # New homes the city's permits show (0176, FOLLOWUPS 635): built, going
        # up or applied for. A note and a filter, never a colour.
        "lot_new_homes",
        # How many homes are shown to fit on a lot together (0173, FOLLOWUPS
        # 561): divides the price per home, never a colour.
        "lot_homes",
        # Church land (0168, FOLLOWUPS 293): a tag from OpenStreetMap's places
        # of worship that Steph filters on and the on-hold rule reads, never a colour.
        "lot_church",
        # The type of owner a lot has (0178, FOLLOWUPS 620): a church, a nonprofit or a
        # public owner. A type, never a name; a filter, never a colour.
        "lot_owners",
        # The USDA soil survey under each lot (0151, FOLLOWUPS 196): every map
        # unit's share of the lot, with the map units and their components
        # stored once by mukey / cokey. A note, never a colour.
        "lot_soil",
        "soil_map_units",
        "soil_components",
        # Mapped ground hazards under each lot (0152, FOLLOWUPS 198): landslide,
        # liquefaction and flood classes with their share of the lot, and the
        # source each layer was loaded from. A note, never a colour.
        "lot_hazards",
        "hazard_layers",
        # The foundation model's measured record per lot (0153, FOLLOWUPS 209):
        # one JSONB document by county + TLID, priced at read time. A note,
        # never a colour.
        "lot_foundation",
        # Per-lot human marks (0148), separate from the run's own results.
        "lot_marks",
        "lot_results",
        # Per run, whether each result is green as an apartment / as townhomes
        # (0147), so the "Works as" filter does not group the results' JSON.
        "lot_works_as",
        # Per run, the lots that carry a flag the Lots page filters by (0174),
        # so those filters do not read every result's JSON.
        "lot_flags",
        # Per run and lot, the best verdict/colour plus list sort/filter keys
        # (0149), so /flats/lots avoids grouping every result row each time.
        "lot_best",
        "rules",
        "clauses",
        "review_decisions",
        # Inboxes. Rules load from the repository; these hold a reviewer's
        # verdict until a drain writes it into the YAML or the signature log
        # and stamps exported_at.
        "rule_signatures",
        "crossref_rulings",
        "reading_rulings",
        "word_rulings",
        # The page check (0138): a reviewer's answer about one number, asked
        # of the printed page rather than the text copy.
        "page_checks",
        # The whole-document read-through (0144): one row per document a
        # person read end to end, with the comments they left.
        "document_readthroughs",
        # Readers' notes of wrong words in the code library's text (0146),
        # fixed in batches; fixed_at stamps each.
        "text_corrections",
        # The flag plan's approvals (0139): a person setting a flag type's
        # risk and severity, or the colour rule set, until the drain writes
        # it into flags.yaml / colour.yaml.
        "flag_decisions",
        "flag_instances",
        "flag_questions",
        "flag_reports",
        # A one-off property-tax impact snapshot (0136): what each green lot
        # of one jurisdiction pays today, as one new house, and as the pod.
        "tax_snapshots",
        "tax_impact_lots",
    }


def test_nothing_named_parcels_came_back() -> None:
    # Migration 0113 dropped `parcels` deliberately. FLATS replaces it; it does
    # not revive it, and a table by that name would restart an argument that
    # already cost two crumb-sweep passes to settle.
    names = {t.name for t in Base.metadata.sorted_tables}

    assert "parcels" not in names
    assert "lots" not in {t.name for t in Base.metadata.sorted_tables if t.schema is None}


async def test_geometry_columns_registered_with_the_right_srids(session: AsyncSession) -> None:
    # Working CRS is Oregon North in FEET, because the zoning code is written in
    # feet. Storing it in degrees and converting per query is a bug generator.
    rows = (
        await session.execute(
            text(
                "SELECT f_table_name, f_geometry_column, srid FROM geometry_columns "
                "WHERE f_table_schema = :s ORDER BY 1, 2"
            ),
            {"s": SCHEMA},
        )
    ).all()

    assert rows == [
        ("lot_results", "site_plan", SRID_WORKING),
        ("lots", "centroid", SRID_WGS84),
        ("lots", "geom", SRID_WORKING),
    ]


# --- keying ----------------------------------------------------------


async def test_a_lot_carries_one_result_per_design(session: AsyncSession) -> None:
    # The whole point of the catalog: one lot, several buildings, separate
    # verdicts. This is the row shape a schema migration would otherwise cost.
    run = await make_run(session)
    lot = await make_lot(session)
    await make_design(session, "pod56x36@1")
    await make_design(session, "pod80x25@1", label="Pod 80 x 25")

    session.add_all(
        [
            FlatsLotResult(lot_id=lot.id, design_key="pod56x36@1", run_id=run.id, tier="green"),
            FlatsLotResult(lot_id=lot.id, design_key="pod80x25@1", run_id=run.id, tier="red"),
        ]
    )
    await session.flush()

    tiers = (
        await session.execute(
            select(FlatsLotResult.design_key, FlatsLotResult.tier)
            .where(FlatsLotResult.lot_id == lot.id)
            .order_by(FlatsLotResult.design_key)
        )
    ).all()
    assert tiers == [("pod56x36@1", "green"), ("pod80x25@1", "red")]


async def test_the_same_lot_and_design_can_differ_across_runs(session: AsyncSession) -> None:
    # Run history is the feature: what changed tier, and why. Two runs must be
    # able to disagree about the same lot without one overwriting the other.
    first, second = await make_run(session), await make_run(session)
    lot = await make_lot(session)
    await make_design(session)

    session.add_all(
        [
            FlatsLotResult(lot_id=lot.id, design_key="pod56x36@1", run_id=first.id, tier="review"),
            FlatsLotResult(lot_id=lot.id, design_key="pod56x36@1", run_id=second.id, tier="green"),
        ]
    )
    await session.flush()

    count = len((await session.execute(select(FlatsLotResult))).all())
    assert count == 2


async def test_a_lot_is_unique_per_county_and_taxlot_within_one_copy(session: AsyncSession) -> None:
    await make_lot(session, "1S2E05DA 01900")

    await make_lot(session, "1S2E05DA 01900", county="clackamas")  # same tlid, other county: fine
    # The same lot in a later copy of the county map sits beside the first
    # row, not on top of it: a refresh never overwrites the copy in use.
    later = await make_snapshot(session, "2026-09-18", status="candidate")
    await make_lot(session, "1S2E05DA 01900", snapshot_id=later.id)
    with pytest.raises(IntegrityError):
        await make_lot(session, "1S2E05DA 01900")
        await session.flush()


async def test_one_copy_of_the_county_map_is_in_use_at_a_time(session: AsyncSession) -> None:
    await make_snapshot(session, "2026-07-28", status="current")
    await make_snapshot(session, "2026-09-18", status="candidate")  # waiting beside it: fine

    with pytest.raises(IntegrityError):
        await make_snapshot(session, "2026-09-19", status="current")
        await session.flush()


async def test_a_lot_row_belongs_to_a_copy_and_goes_with_it(session: AsyncSession) -> None:
    retired = await make_snapshot(session, "2026-04-01", status="retired")
    lot = await make_lot(session, "1S2E05DA 01900", snapshot_id=retired.id)
    lot_id = lot.id

    await session.delete(retired)
    await session.flush()
    session.expunge_all()

    assert await session.get(FlatsLot, lot_id) is None
    with pytest.raises(IntegrityError):
        session.add(FlatsLot(tlid="X", county="multnomah", jurisdiction="or/multnomah/portland"))
        await session.flush()


async def test_a_design_version_is_claimed_once(session: AsyncSession) -> None:
    # Immutability is enforced here, not just by convention: a dimensional
    # change has to bump the version, because results already name the old key.
    await make_design(session, "pod56x36@1")

    with pytest.raises(IntegrityError):
        session.add(
            FlatsDesign(
                key="pod56x36@1-again",
                design_id="pod56x36",
                version=1,
                label="Sneakily different",
                typology="townhome_rear_court",
                width_ft=60,
                depth_ft=36,
                units=4,
                stories=2,
                height_ft=26,
            )
        )
        await session.flush()


# --- durable review decisions ----------------------------------------


async def test_a_decision_outlives_the_lot_row_it_was_about(session: AsyncSession) -> None:
    # The pipeline rebuilds flats.lots on every run. A decision keyed on a lot
    # id would evaporate with it and the review queue would reset every run.
    lot = await make_lot(session, "1S2E05DA 01900")
    session.add(
        FlatsReviewDecision(
            county="multnomah",
            tlid="1S2E05DA 01900",
            check_code="lot",
            verdict="green",
            reason="Alley access confirmed on site visit.",
        )
    )
    await session.flush()

    await session.delete(lot)
    await session.flush()

    survivor = (await session.execute(select(FlatsReviewDecision))).scalar_one()
    assert survivor.verdict == "green"
    assert survivor.tlid == "1S2E05DA 01900"


async def test_only_one_live_decision_per_lot_design_and_check(session: AsyncSession) -> None:
    def decision(**kw):
        return FlatsReviewDecision(
            county="multnomah",
            tlid="1S2E05DA 01900",
            check_code="parking",
            verdict="red",
            reason="No feasible curb cut.",
            **kw,
        )

    session.add(decision())
    await session.flush()

    with pytest.raises(IntegrityError):
        session.add(decision())
        await session.flush()


async def test_a_superseded_decision_makes_room_for_the_next(session: AsyncSession) -> None:
    # Supersede rather than update, so the reversal history survives: who said
    # what, when, and why, including the verdicts later overturned.
    from datetime import UTC, datetime

    session.add(
        FlatsReviewDecision(
            county="multnomah",
            tlid="1S2E05DA 01900",
            check_code="parking",
            verdict="red",
            reason="No feasible curb cut.",
            superseded_at=datetime.now(UTC),
        )
    )
    await session.flush()

    session.add(
        FlatsReviewDecision(
            county="multnomah",
            tlid="1S2E05DA 01900",
            check_code="parking",
            verdict="green",
            reason="Frontage re-measured; 34% rule satisfied.",
        )
    )
    await session.flush()

    live = (
        await session.execute(
            select(FlatsReviewDecision).where(FlatsReviewDecision.superseded_at.is_(None))
        )
    ).scalars().all()
    assert [d.verdict for d in live] == ["green"]
    assert len((await session.execute(select(FlatsReviewDecision))).all()) == 2


async def test_a_decision_survives_its_reviewer_leaving(session: AsyncSession) -> None:
    # SET NULL, not CASCADE: deleting a user must not delete the record of what
    # they decided about a lot.
    from app.models.org import Organization, User

    org = Organization(id=uuid.uuid4(), name="East County Housing", slug="ech")
    user = User(
        id=uuid.uuid4(), name="Reviewer", email="r@example.com", hashed_password="x", org_id=org.id
    )
    session.add_all([org, user])
    await session.flush()

    session.add(
        FlatsReviewDecision(
            county="multnomah",
            tlid="1S2E05DA 01900",
            check_code="lot",
            verdict="green",
            reason="Confirmed.",
            org_id=org.id,
            reviewer_user_id=user.id,
        )
    )
    await session.flush()

    await session.delete(user)
    await session.flush()

    survivor = (await session.execute(select(FlatsReviewDecision))).scalar_one()
    assert survivor.reviewer_user_id is None
    assert survivor.verdict == "green"
