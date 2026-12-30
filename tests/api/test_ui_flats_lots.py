"""The lot pages: what the screen said, lot by lot.

The county run lands in ``flats.lots`` / ``flats.lot_results`` and these two
pages are the first thing that reads it. What is driven here is the shape of
the answer rather than its content: the verdict the screen can stand behind
comes first and the colour it would take once the rules are signed sits
beside it, never in its place; the counts on the list are the same numbers a
person was told about the run; and the older screen's colour is kept next to
ours so the two can be compared.

The rows are seeded by hand. Three lots, two designs, one run -- enough for
every colour to appear once and for "either design" to differ from one design
alone. Every lot row belongs to a county-copy snapshot, and the pages carry
the copy's failure-state warning (HUMAN_TODO 20): red when the copy is stale
or a source moved, a footer naming the copy when nothing is wrong.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.flats_plain import leftover_codes
from app.models.flats import (
    FlatsDesign,
    FlatsFlagInstance,
    FlatsLot,
    FlatsLotResult,
    FlatsProbe,
    FlatsReviewDecision,
    FlatsRun,
    FlatsSnapshot,
)
from app.api.routers.ui_flats import _LOTS_PAGE, _alley_coverage_rows, _lots_ctx, _said_reason
from flats.score import flags as flag_plan
from tests.conftest import seed_org, set_client_auth

pytestmark = pytest.mark.asyncio

DESIGNS = ("pod56x36@2", "pod80x25@2")


def _today() -> date:
    """The banner's clock runs on UTC dates; so do the rows seeded here."""
    return datetime.now(timezone.utc).date()

#: A box in EPSG:2913 feet, as EWKT, so the geometry column is exercised.
def _box(x: float, y: float, w: float, d: float) -> str:
    return (
        f"SRID=2913;MULTIPOLYGON((({x} {y}, {x + w} {y}, {x + w} {y + d}, "
        f"{x} {y + d}, {x} {y})))"
    )


def _checks(colour: str, *, head: str | None = None, seated: int = 8, band: str = "preferred",
            colour_reasons: list[str] | None = None, unknown: list[str] | None = None,
            tight: bool = False, front_deg: float | None = None, side_street: bool = False,
            drawing: dict | None = None, warnings: list[str] | None = None) -> dict:
    out = {
        "verdict": "unknown",
        "if_signed": colour,
        "reasons": ["RULE_UNVERIFIED"],
        "if_signed_reasons": colour_reasons or [],
        "head": head,
        "failing": [head] if head else [],
        "unchecked": ["far", "max_units"],
        "ask": "as_of_right" if colour == "green" else "adjustment",
        "fits": colour != "red",
        "fit": {"slack_ft": 12.5, "best_depth_ft": 48.5, "required_ft": 36.0, "across_ft": 68.0,
                "angle_deg": 88.0, "orientation": "width_facing", "tight": tight,
                "front_deg": front_deg, "side_street": side_street},
        "stalls": {"charged": 4, "seated": seated, "band": band},
        "leaning": {"assumed": [], "unknown": unknown or []},
        "search": {"angles": 181, "step_deg": 1.0},
        "rule_verdict": "unverified",
    }
    if drawing is not None:
        out["drawing"] = drawing
    if warnings is not None:
        out["warnings"] = warnings
    return out


def _ring(x: float, y: float, w: float, d: float) -> list[list[float]]:
    return [[x, y], [x + w, y], [x + w, y + d], [x, y + d], [x, y]]


#: Lot B's plan (FOLLOWUPS 5): a 50 x 100 lot, the pod at the street end,
#: its court running 3 ft past the rear line -- the room is short.
LOT_B_DRAWING = {
    "fits": False,
    "envelope": [_ring(7_640_000, 690_000, 50, 100)],
    "room": _ring(7_640_000, 690_000, 48, 100),
    "building": _ring(7_640_000, 690_000, 36, 56),
    "lane": _ring(7_640_036, 690_000, 12, 56),
    "court": _ring(7_640_000, 690_056, 48, 47),
}


async def _snapshot(
    session: AsyncSession,
    *,
    taken: date | None = None,
    status: str = "current",
    manifest: dict | None = None,
    registered: datetime | None = None,
    new_zones: dict | None = None,
) -> FlatsSnapshot:
    """A county copy for lot rows to belong to; fresh and complete unless told otherwise."""
    snap = FlatsSnapshot(
        snapshot_date=taken or (_today() - timedelta(days=1)),
        host="137",
        status=status,
        rlis_release="2026_08",
        manifest=manifest if manifest is not None else {"datasets": {"rlis_taxlots": {"status": "acquired"}}},
        counts={"lots": 3, **({"new_zones": new_zones} if new_zones else {})},
    )
    if registered is not None:
        snap.registered_at = registered
    session.add(snap)
    await session.flush()
    return snap


async def _checked(session: AsyncSession, *, ran: datetime | None = None, findings: list[dict] | None = None) -> FlatsProbe:
    """A monthly source check that found nothing, unless told otherwise."""
    row = FlatsProbe(
        ran_at=ran or datetime.now(timezone.utc),
        status="warn" if findings else "ok",
        findings=findings or [{"key": "rlis_taxlots", "finding": "ok", "detail": "release 2026_08"}],
        seconds=3.2,
    )
    session.add(row)
    await session.flush()
    return row


async def _seed(
    session: AsyncSession,
    *,
    run_id: int = 1,
    finished: str = "2026-09-18T17:51:00+00:00",
    snapshot: FlatsSnapshot | None = None,
    status: str = "complete",
    checked: bool = True,
) -> FlatsRun:
    """One run, two designs, three lots, six results -- on a fresh, checked county copy."""
    if snapshot is None:
        snapshot = await _snapshot(session)
    if checked:
        await _checked(session)
    run = FlatsRun(
        id=run_id,
        started_at=datetime(2026, 9, 18, 10, 51, tzinfo=timezone.utc),
        finished_at=datetime.fromisoformat(finished),
        status=status,
        code_version="9b045c40deadbeef",
        rules_version="13aec434",
        design_keys=list(DESIGNS),
        counties=["multnomah", "clackamas"],
        params={"counts": {"lots": 3}},
        notes="seeded",
        snapshot_id=snapshot.id,
    )
    session.add(run)
    for key in DESIGNS:
        if await session.get(FlatsDesign, key) is None:
            design_id, version = key.split("@")
            session.add(
                FlatsDesign(
                    key=key, design_id=design_id, version=int(version), label=design_id,
                    typology="pod", width_ft=56, depth_ft=36, units=4, stories=2, height_ft=28,
                )
            )
    await session.flush()

    lots = [
        FlatsLot(
            tlid="1S2E08BA  -09500", county="multnomah", jurisdiction="or/multnomah/portland",
            zone_raw="R5", zone="R5", site_address="2833 SE 71ST AVE", area_sqft=13973,
            geom=_box(7_650_000, 680_000, 89, 157), centroid="SRID=4326;POINT(-122.5903 45.5019)",
            condo_verdict="land",
            facts={"source": "quadfit", "frontage_ft": 89.0, "lot_width_ft": 89.0, "lot_depth_ft": 157.0,
                   "geometry_tier": "A", "observed": {"corner_lot": False, "abuts_alley": False, "public_sewer": True},
                   "slope": {"mean_pct": 3.5, "p85_pct": 5.7, "max_pct": 16.1, "source": "dem_1m"},
                   "quadfit": {"triage": "green", "binding_constraint": None, "policy_exclusion": None,
                               "parking_tier": "preferred", "stalls_provided": 8, "layout_method": "townhome_rear_court"}},
            first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=snapshot.id,
        ),
        FlatsLot(
            tlid="1N1E29DD  -05600", county="multnomah", jurisdiction="or/multnomah/portland",
            zone_raw="R2.5a", zone="R2.5", site_address="4110 NE 12TH AVE", area_sqft=5000,
            geom=_box(7_640_000, 690_000, 50, 100), centroid="SRID=4326;POINT(-122.6535 45.5535)",
            condo_verdict="land",
            facts={"source": "quadfit", "frontage_ft": 50.0, "lot_width_ft": 50.0, "lot_depth_ft": 100.0,
                   "geometry_tier": "A", "observed": {"abuts_alley": True, "alley_at_rear": True}, "alley_width_ft": 20.0,
                   "sidewalk_easement_ft": 7.0,
                   "transit": {"rail_stop_ft": 1240.0, "lrt_station_ft": 1240.0, "transit_stop_ft": 180.0,
                               "frequent_route_ft": 90.0, "parking_reform": True, "version": "6d3a528e4091692b"},
                   "quadfit": {"triage": "red", "binding_constraint": "siteplan_no_layout", "policy_exclusion": None,
                               "parking_tier": None, "stalls_provided": 0, "layout_method": None}},
            first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=snapshot.id,
        ),
        FlatsLot(
            tlid="11E25AB  -00300", county="clackamas", jurisdiction="or/clackamas/milwaukie",
            zone_raw="R-7", zone="R-7", site_address="10722 SE 32ND AVE", area_sqft=7200,
            geom=_box(7_660_000, 640_000, 60, 120), centroid="SRID=4326;POINT(-122.6338 45.4321)",
            condo_verdict="land",
            facts={"source": "quadfit", "frontage_ft": 60.0, "geometry_tier": "B", "observed": {},
                   "quadfit": {"triage": "review", "binding_constraint": "slope", "policy_exclusion": None,
                               "parking_tier": "minimum", "stalls_provided": 4, "layout_method": "townhome_front"}},
            first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=snapshot.id,
        ),
    ]
    session.add_all(lots)
    await session.flush()
    a, b, c = lots

    answers = [
        (a, DESIGNS[0], _checks("green", tight=True, warnings=["solar_shade"])),
        (a, DESIGNS[1], _checks("yellow", head="fit_ft", seated=4, band="minimum", colour_reasons=["RELIEF_UNCONFIRMED"])),
        (b, DESIGNS[0], _checks("yellow", head="fit_ft", seated=4, band="minimum", colour_reasons=["RELIEF_UNCONFIRMED"],
                                front_deg=90.0, side_street=True, drawing=LOT_B_DRAWING)),
        (b, DESIGNS[1], _checks("yellow", head="coverage_pct", seated=4, band="minimum", colour_reasons=["RELIEF_UNCONFIRMED"])),
        (c, DESIGNS[0], _checks("unknown", colour_reasons=["FACT_UNOBSERVED"], unknown=["local_street"])),
        (c, DESIGNS[1], _checks("unknown", colour_reasons=["FACT_UNOBSERVED"], unknown=["local_street"])),
    ]
    for lot, key, checks in answers:
        session.add(
            FlatsLotResult(
                lot_id=lot.id, design_key=key, run_id=run.id, tier="unknown",
                slack_ft=checks["fit"]["slack_ft"], binding=checks["failing"], checks=checks,
            )
        )
    await session.commit()
    return run


async def _login(client: AsyncClient, session: AsyncSession):
    _org, user = await seed_org(session)
    await session.commit()
    set_client_auth(client, user.id)
    return user


async def test_lot_page_says_condo_reasons_and_decision_checks_in_words(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)
    lot = (
        await session.execute(select(FlatsLot).where(FlatsLot.tlid == "1S2E08BA  -09500"))
    ).scalar_one()
    lot.condo_verdict = "suspect"
    lot.condo_reason = "SUSPECT_CONDO_COMMON_AREA"
    lot.facts = {
        **lot.facts,
        "condo": {"verdict": "suspect", "reason": lot.condo_reason},
    }
    session.add(
        FlatsReviewDecision(
            county=lot.county,
            tlid=lot.tlid,
            check_code="min_lot_width_ft",
            verdict="green",
            reason="The survey confirms the lot clears the width requirement.",
        )
    )
    await session.commit()

    page = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")

    assert page.status_code == 200
    assert "likely condominium common-element land; real land that is encumbered" in page.text
    assert "lot narrower than the minimum" in page.text
    assert "min_lot_width_ft" not in page.text
    assert "SUSPECT_CONDO_COMMON_AREA" not in page.text
    assert "the building and its parking do not fit" in page.text
    assert "fit_ft" not in page.text
    for code, words in (
        ("SUSPECT_CONDO_UNKNOWN_AREA", "condominium interest; parcel area is not known"),
        ("SUSPECT_CONDO_COMMON_AREA", "likely condominium common-element land"),
        ("SUSPECT_STACKED_UNIT", "likely a condominium unit in a larger building"),
        ("CONDO_AIR_PARCEL", "condominium air parcel, not land"),
    ):
        assert words in _said_reason(code)
        assert code not in _said_reason(code)
    assert _said_reason("SUSPECT_NEW_CONDO_CASE") == "suspect new condo case"


async def test_partial_alley_wording_names_the_line_and_covered_share():
    rows = _alley_coverage_rows(
        {
            "alley_coverage": [
                {
                    "line": "rear",
                    "line_number": 1,
                    "line_count": 1,
                    "covered_ft": 46.8,
                    "line_ft": 88.7,
                },
                {
                    "line": "side",
                    "line_number": 2,
                    "line_count": 2,
                    "covered_ft": 24.5,
                    "line_ft": 50,
                },
            ]
        }
    )
    assert rows == [
        ("Rear line alley cover", "46.8 ft of 88.7 ft (53%); only the covered stretch counts as alley."),
        ("Side line 2 alley cover", "24.5 ft of 50.0 ft (49%); only the covered stretch counts as alley."),
    ]
    assert _alley_coverage_rows({"alley_coverage": [{"line": "rear", "covered_ft": 88.7, "line_ft": 88.7}]}) == []


async def _add_lots(session: AsyncSession, run: FlatsRun, count: int) -> None:
    """More lots on the seeded run, one result each, so the list has a second page."""
    for i in range(count):
        lot = FlatsLot(
            tlid=f"2S2E00AA  -{i:05d}", county="multnomah", jurisdiction="or/multnomah/portland",
            zone_raw="R5", zone="R5", site_address=f"{i} SE EXTRA ST", area_sqft=5000,
            geom=_box(7_700_000 + i * 100, 680_000, 50, 100), centroid="SRID=4326;POINT(-122.5 45.5)",
            condo_verdict="land", facts={"source": "quadfit"},
            first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=run.snapshot_id,
        )
        session.add(lot)
        await session.flush()
        checks = _checks("yellow", head="fit_ft")
        session.add(
            FlatsLotResult(
                lot_id=lot.id, design_key=DESIGNS[0], run_id=run.id, tier="unknown",
                slack_ft=checks["fit"]["slack_ft"], binding=checks["failing"], checks=checks,
            )
        )
    await session.commit()


def _tlids(html: str) -> set[str]:
    return set(re.findall(r"/flats/lots/multnomah/([^\"'?]+)", html))


async def test_the_lots_list_page_zero_is_refused(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)

    assert (await client.get("/flats/lots?page=0")).status_code == 422


async def test_a_lots_page_past_the_end_is_empty_not_an_error(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)

    page = await client.get("/flats/lots?page=99")

    assert page.status_code == 200
    assert not _tlids(page.text)


async def test_a_lots_page_at_the_maximum_is_empty_not_an_error(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)

    page = await client.get("/flats/lots?page=100000")

    assert page.status_code == 200
    assert not _tlids(page.text)


async def test_lots_context_carries_requested_page_and_page_size():
    ctx = _lots_ctx([], None, page=23)

    assert ctx["page"] == 23
    assert ctx["per_page"] == _LOTS_PAGE


async def test_the_second_lots_page_holds_other_rows_than_the_first(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    await _add_lots(session, run, 60)

    first = await client.get("/flats/lots?page=1")
    second = await client.get("/flats/lots?page=2")

    assert first.status_code == second.status_code == 200
    one, two = _tlids(first.text), _tlids(second.text)
    assert one and two and not one & two


async def test_the_pager_keeps_active_lot_filters(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    await _add_lots(session, run, 60)

    page = await client.get(
        "/flats/lots?jurisdiction=or%2Fmultnomah%2Fportland&zone=R5"
        "&design=pod56x36%402&colour=yellow"
    )

    assert page.status_code == 200
    next_link = re.search(r'href="([^"]+)"[^>]*>Next</a>', page.text)
    assert next_link is not None
    href = next_link.group(1).replace("&amp;", "&")
    assert "jurisdiction=or%2Fmultnomah%2Fportland" in href
    assert "zone=R5" in href
    assert "design=pod56x36%402" in href
    assert "colour=yellow" in href
    assert "page=2" in href


async def test_a_partial_alley_is_explained_without_changing_the_lot_result(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)
    lot = (
        await session.execute(select(FlatsLot).where(FlatsLot.tlid == "1N1E29DD  -05600"))
    ).scalar_one()
    facts = dict(lot.facts)
    facts["alley_coverage"] = [
        {"line": "rear", "line_number": 1, "line_count": 1, "covered_ft": 46.8, "line_ft": 88.7, "share": 0.5276}
    ]
    lot.facts = facts
    await session.commit()

    page = await client.get(f"/flats/lots/multnomah/{lot.tlid}")

    assert page.status_code == 200
    facts_html = page.text.split('id="lot-facts"', 1)[1]
    assert "Rear line alley cover" in facts_html
    assert "46.8 ft of 88.7 ft (53%); only the covered stretch counts as alley." in facts_html
    assert "Verdict today" in page.text and "If signed as read" in page.text
    assert "yellow" in page.text


# --- the list ------------------------------------------------------------


async def test_the_list_counts_lots_by_verdict_and_by_signed_colour(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)

    page = await client.get("/flats/lots")

    assert page.status_code == 200
    counts = page.text.split('id="lot-counts"', 1)[1].split('id="lot-table"', 1)[0]
    # The verdict is "unknown" on every lot: no rule is signed. That number is
    # printed first, and it is the whole population.
    assert "Verdict today" in counts
    assert "unknown 3" in counts
    # The colour the lots would take once signed: one of each, and the
    # "either design" rule gives lot A its green even though its second
    # design is yellow.
    assert counts.index("Verdict today") < counts.index("If signed as read")
    for words in ("green 1", "yellow 1", "unknown 1", "red 0"):
        assert words in " ".join(counts.split())
    for tlid in ("1S2E08BA  -09500", "1N1E29DD  -05600", "11E25AB  -00300"):
        assert tlid in page.text


async def test_a_colour_filter_keeps_the_counts_and_narrows_the_rows(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)

    page = await client.get("/flats/lots", params={"colour": "green"})

    assert page.status_code == 200
    table = page.text.split('id="lot-table"', 1)[1]
    assert "2833 SE 71ST AVE" in table
    assert "4110 NE 12TH AVE" not in table
    assert "10722 SE 32ND AVE" not in table
    # The counts above the table do not narrow with the colour: they are how
    # the filter is chosen, so they must still show the other colours.
    counts = " ".join(page.text.split('id="lot-counts"', 1)[1].split('id="lot-table"', 1)[0].split())
    assert "yellow 1" in counts


async def test_one_design_alone_is_not_the_better_of_two(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)

    page = await client.get("/flats/lots", params={"design": DESIGNS[1]})

    assert page.status_code == 200
    counts = " ".join(page.text.split('id="lot-counts"', 1)[1].split('id="lot-table"', 1)[0].split())
    # Under pod80 alone lot A is yellow, so there is no green lot at all.
    assert "green 0" in counts
    assert "yellow 2" in counts
    assert "unknown 1" in counts
    # And the per-design column shows only the design asked for.
    table = page.text.split('id="lot-table"', 1)[1].split("</table>", 1)[0]
    assert DESIGNS[1] in table
    assert DESIGNS[0] not in table


async def test_the_city_and_zone_filters_narrow_and_the_zones_are_offered(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)

    city = await client.get("/flats/lots", params={"jurisdiction": "or/clackamas/milwaukie"})
    zone = await client.get(
        "/flats/lots", params={"jurisdiction": "or/multnomah/portland", "zone": "R2.5"}
    )

    assert city.status_code == 200
    assert "10722 SE 32ND AVE" in city.text
    assert "2833 SE 71ST AVE" not in city.text.split('id="lot-table"', 1)[1]
    assert '<option value="R-7"' in city.text
    assert zone.status_code == 200
    table = zone.text.split('id="lot-table"', 1)[1]
    assert "4110 NE 12TH AVE" in table
    assert "2833 SE 71ST AVE" not in table


async def test_the_search_finds_a_lot_by_address_or_by_number(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)

    by_address = await client.get("/flats/lots", params={"q": "71st"})
    by_number = await client.get("/flats/lots", params={"q": "1N1E29DD"})

    assert "2833 SE 71ST AVE" in by_address.text.split('id="lot-table"', 1)[1]
    assert "4110 NE 12TH AVE" not in by_address.text.split('id="lot-table"', 1)[1]
    assert "4110 NE 12TH AVE" in by_number.text.split('id="lot-table"', 1)[1]


async def test_lots_is_not_swallowed_by_the_layer_route(
    client: AsyncClient, session: AsyncSession
):
    # /flats/{layer_id:path} matches "lots" happily and would 404 it as a
    # jurisdiction. Registration order is the only thing keeping this route.
    await _login(client, session)

    page = await client.get("/flats/lots")

    assert page.status_code == 200
    assert "No rule layer" not in page.text
    assert "No completed run has been loaded" in page.text


async def test_the_newest_run_is_the_default_and_an_older_one_is_reachable(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session, run_id=1, finished="2026-09-18T03:00:00+00:00")
    # A second run over the same lots, in which everything is red.
    copy = (await session.execute(select(FlatsSnapshot))).scalar_one()
    newer = FlatsRun(
        id=2, started_at=datetime(2026, 9, 19, tzinfo=timezone.utc),
        finished_at=datetime(2026, 9, 19, 7, tzinfo=timezone.utc), status="complete",
        code_version="abcdef01", rules_version="x", design_keys=list(DESIGNS), counties=["multnomah"],
        params={}, notes="", snapshot_id=copy.id,
    )
    session.add(newer)
    await session.flush()
    lots = (await session.execute(select(FlatsLot))).scalars().all()
    for lot in lots:
        for key in DESIGNS:
            session.add(FlatsLotResult(lot_id=lot.id, design_key=key, run_id=2, tier="unknown",
                                       binding=["min_lot_area_sqft"], checks=_checks("red", head="min_lot_area_sqft")))
    await session.commit()

    default = await client.get("/flats/lots")
    older = await client.get("/flats/lots", params={"run": 1})

    newest = " ".join(default.text.split('id="lot-counts"', 1)[1].split('id="lot-table"', 1)[0].split())
    assert "red 3" in newest
    assert "Run 2" in default.text
    first = " ".join(older.text.split('id="lot-counts"', 1)[1].split('id="lot-table"', 1)[0].split())
    assert "green 1" in first
    assert "Run 1" in older.text


# --- the county copy and its warning ----------------------------------------


def _banner(text: str, which: str) -> str:
    marker = f'id="county-copy-{which}"' if which != "footer" else 'id="county-copy"'
    if marker not in text:
        return ""
    return " ".join(text.split(marker, 1)[1].split("</div>", 1)[0].split())


async def test_a_fresh_checked_copy_shows_only_the_footer(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)
    taken = (_today() - timedelta(days=1)).isoformat()

    for url in ("/flats/lots", "/flats/lots/multnomah/1S2E08BA%20%20-09500"):
        page = await client.get(url)

        assert page.status_code == 200
        assert _banner(page.text, "red") == ""
        assert _banner(page.text, "amber") == ""
        footer = _banner(page.text, "footer")
        assert f"County map copy: RLIS 2026_08 + ArcGIS layers, taken {taken}" in footer
        assert f"sources checked {_today().isoformat()}" in footer


async def test_a_stale_copy_is_a_red_bar_on_both_pages(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    old = await _snapshot(session, taken=_today() - timedelta(days=200))
    await _seed(session, snapshot=old)

    for url in ("/flats/lots", "/flats/lots/multnomah/1S2E08BA%20%20-09500"):
        page = await client.get(url)

        assert page.status_code == 200
        red = _banner(page.text, "red")
        assert "200 days old" in red and "A refresh is due" in red
        assert 'data-code="stale"' in red
        # The lots are still shown: the warning is about the copy, not a gate on it.
        assert "2833 SE 71ST AVE" in page.text


async def test_what_the_source_check_found_is_one_plain_line_with_the_list_on_the_copy_page(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session, checked=False)
    await _checked(
        session,
        findings=[
            {"key": "zoning_wilsonville", "finding": "count_drift", "detail": "426 features when the copy was taken, 496 now"},
            {"key": "zoning_portland", "finding": "unreachable", "detail": "ConnectError"},
            {"key": "zoning_canby", "finding": "registry_changed", "detail": "the registry entry was edited"},
            {"key": "overlay_fema_flood", "finding": "count_drift", "detail": "9,920 features when the copy was taken, 10,853 now"},
        ],
    )
    await session.commit()

    for url in ("/flats/lots", "/flats/lots/multnomah/1S2E08BA%20%20-09500"):
        page = await client.get(url)

        assert _banner(page.text, "red") == ""
        amber = _banner(page.text, "amber")
        assert amber.count("<p ") == 1 and "Wilsonville&#39;s zoning map has been updated since our copy" in amber
        assert 'href="/flats/refresh#source-check"' in amber
        for key in ("zoning_wilsonville", "zoning_canby", "overlay_fema_flood"):
            assert key not in page.text

    listed = (await client.get("/flats/refresh")).text.split('id="source-check-table"', 1)[1].split("</table>", 1)[0]
    assert listed.count("<tr data-finding") == 2
    assert "426 shapes in our copy, 496 now" in listed
    assert "Portland&#39;s zoning map" in listed and "Did not answer this check" in listed
    assert "Canby" not in listed and "FEMA" not in listed


async def test_a_zone_code_nobody_ruled_on_is_named_in_amber_on_both_pages(
    client: AsyncClient, session: AsyncSession
):
    """Steph 2026-09-22: a code nobody has ruled on no longer holds the refresh
    back, so the banner is what keeps it from going unseen. It names the code,
    the city and the lots waiting, and the county is shown as usual."""
    await _login(client, session)
    snap = await _snapshot(session, new_zones={"or/multnomah/gresham": {"CX": 312}})
    await _seed(session, snapshot=snap)

    for url in ("/flats/lots", "/flats/lots/multnomah/1S2E08BA%20%20-09500"):
        page = await client.get(url)

        assert page.status_code == 200
        amber = _banner(page.text, "amber")
        assert 'data-code="unruled_zones"' in amber
        assert "CX in Gresham (312 lots)" in amber and "never green, never red" in amber
        assert _banner(page.text, "red") == ""
    assert "2833 SE 71ST AVE" in (await client.get("/flats/lots")).text, "the rest of the county is shown"


async def test_no_copy_recorded_is_said_in_red(client: AsyncClient, session: AsyncSession):
    await _login(client, session)

    page = await client.get("/flats/lots")

    assert page.status_code == 200
    assert "No county map copy has been recorded" in _banner(page.text, "red")
    assert "County map copy: none recorded." in _banner(page.text, "footer")


async def test_a_candidate_run_is_hidden_by_default_and_reachable_by_run(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session, run_id=1)
    # A refreshed copy, registered three weeks ago and still waiting: its own
    # lot rows under the same numbers, one address corrected, screened by a
    # candidate run.
    fresh = await _snapshot(
        session,
        taken=_today(),
        status="candidate",
        registered=datetime.now(timezone.utc) - timedelta(days=21),
    )
    candidate = FlatsRun(
        id=3, started_at=datetime(2026, 9, 20, tzinfo=timezone.utc),
        finished_at=datetime(2026, 9, 20, 7, tzinfo=timezone.utc), status="candidate",
        code_version="abcdef01", rules_version="x", design_keys=list(DESIGNS), counties=["multnomah"],
        params={"counts": {"lots": 1}}, notes="", snapshot_id=fresh.id,
    )
    session.add(candidate)
    await session.flush()
    moved = FlatsLot(
        tlid="1S2E08BA  -09500", county="multnomah", jurisdiction="or/multnomah/portland",
        zone_raw="R5", zone="R5", site_address="2833 SE 71ST AVE (RENUMBERED)", area_sqft=13973,
        geom=_box(7_650_000, 680_000, 89, 157), centroid="SRID=4326;POINT(-122.5903 45.5019)",
        condo_verdict="land", facts={"source": "snapshot"}, first_seen_run_id=1, updated_run_id=3,
        snapshot_id=fresh.id,
    )
    session.add(moved)
    await session.flush()
    session.add(FlatsLotResult(lot_id=moved.id, design_key=DESIGNS[0], run_id=3, tier="unknown",
                               binding=[], checks=_checks("red", head="min_lot_area_sqft")))
    await session.commit()

    default = await client.get("/flats/lots")
    asked = await client.get("/flats/lots", params={"run": 3})
    lot_default = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
    lot_asked = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500", params={"run": 3})

    # The default is the newest complete run, not the newest run.
    assert "Run 1" in default.text and "(RENUMBERED)" not in default.text
    assert 'href="/flats/lots?run=3">3 (2026-09-20 07:00 UTC) candidate</a>' in " ".join(default.text.split())
    # Asked for, the candidate is shown and says what it is.
    assert "Run 3" in asked.text and "waiting for review" in asked.text
    assert "(RENUMBERED)" in asked.text
    # The lot page reads the row of the copy the chosen run screened.
    assert "(RENUMBERED)" not in lot_default.text
    assert "(RENUMBERED)" in lot_asked.text
    # And the banner says a refreshed copy has been waiting.
    amber = _banner(default.text, "amber")
    assert "waiting for review for 21 days" in amber


# --- one lot ---------------------------------------------------------------


async def test_the_lot_page_puts_the_verdict_first_and_the_colour_beside_it(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)

    page = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")

    assert page.status_code == 200
    assert "2833 SE 71ST AVE" in page.text
    head = page.text.split('id="lot-verdict"', 1)[1].split("</div>", 1)[0]
    # The verdict, in words a person can act on, before the colour.
    assert "Verdict today" in head
    assert "unknown" in head
    assert "not signed" in head
    body = page.text.split('id="lot-verdict"', 1)[1]
    assert body.index("Verdict today") < body.index("If signed as read")
    # Both designs, each with its own verdict / colour pair, and the stalls
    # reported beside the colour rather than folded into it.
    assert 'id="design-pod56x36-2"' in page.text
    assert 'id="design-pod80x25-2"' in page.text
    pod80 = page.text.split('id="design-pod80x25-2"', 1)[1].split('class="card"', 1)[0]
    assert "yellow" in pod80
    assert "4 cars charged, 4 seated" in pod80
    assert "the building and its parking do not fit" in pod80
    assert "the exception it would ask for has not been read" in pod80
    pod56 = page.text.split('id="design-pod56x36-2"', 1)[1].split('id="design-pod80x25-2"', 1)[0]
    assert "green" in pod56
    assert "4 cars charged, 8 seated" in pod56
    assert "a rule this rests on has not been signed" in pod56


async def test_a_screen_warning_shows_beside_a_green_on_the_lot_page(
    client: AsyncClient, session: AsyncSession
):
    # Steph 2026-10-01, Cornelius's sun-shading rule: "Green with a
    # warning". Lot A's pod56x36 is green if signed and carries the warning;
    # the page says it in words, and its pod80x25 carries none.
    await _login(client, session)
    await _seed(session)

    page = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
    assert 'id="warnings-pod56x36-2"' in page.text
    assert 'id="warnings-pod80x25-2"' not in page.text
    said = page.text.split('id="warnings-pod56x36-2"', 1)[1].split("</tr>", 1)[0]
    assert "CMC 18.160" in said
    assert "shadow on the lot to the north" in said
    assert "solar_shade" not in said


async def test_a_tight_fit_is_flagged_on_the_list_and_explained_on_the_lot_page(
    client: AsyncClient, session: AsyncSession
):
    # Steph 2026-09-25: a fit within 6 inches either way is green, with a
    # flag the acquisition review sees. Lot A's pod56x36 is one; its pod80x25
    # and every other answer are not.
    await _login(client, session)
    await _seed(session)

    listed = await client.get("/flats/lots?colour=green")
    row = listed.text.split("1S2E08BA  -09500", 1)[1].split("</tr>", 1)[0]
    assert row.count("tight fit") >= 1
    assert "tight fit" not in (await client.get("/flats/lots?colour=unknown")).text.split('id="lot-table"', 1)[1]

    page = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
    assert 'id="tight-pod56x36-2"' in page.text
    assert 'id="tight-pod80x25-2"' not in page.text
    tight = page.text.split('id="tight-pod56x36-2"', 1)[1].split("</tr>", 1)[0]
    assert "6 inches or less" in tight and "survey" in tight

    # "Only tight fits" narrows the list, the counts with it, and survives
    # the colour buttons; one design alone is asked of that design.
    only = await client.get("/flats/lots?tight=1")
    table = only.text.split('id="lot-table"', 1)[1]
    assert "1S2E08BA  -09500" in table
    assert "1N1E29DD  -05600" not in table and "11E25AB  -00300" not in table
    assert "green 1" in " ".join(only.text.split('id="lot-counts"', 1)[1].split('id="lot-table"', 1)[0].split())
    assert re.search(r"tight=1(&amp;|&)colour=green", only.text)
    other = await client.get("/flats/lots?tight=1&design=pod80x25@2")
    assert "1S2E08BA  -09500" not in other.text.split('id="lot-table"', 1)[1]


async def test_a_lot_short_of_window_says_which_wall_and_what_fixes_it_and_is_found_by_it(
    client: AsyncClient, session: AsyncSession
):
    # FOLLOWUPS 187: a note on the lot, and a filter by what would fix it. No colour moves.
    await _login(client, session)
    await _seed(session)
    words = ("too little window for the code on the last home's end (right, seen from the front): 0 sq ft of the 74 "
             "asked, 74 short. Two upstairs and three downstairs windows in the far end wall fix it "
             "(flats/provenance/docs/or/multnomah/portland/33.110/33.110.235.txt#L14)")
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == "1S2E08BA  -09500"))).scalar_one()
    for r in (await session.execute(select(FlatsLotResult).where(FlatsLotResult.lot_id == lot.id))).scalars():
        flag = {"code": "WINDOWS-SHORT", "key": lot.tlid, "by": "WINDOWS_FAR_END", "source": words, "severity": 1}
        r.checks = {**r.checks, "flags": [flag], "binds": [], "colour": "green"}
    await session.commit()

    page = (await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")).text
    said = page.split('data-flag="WINDOWS-SHORT"', 1)[1].split("</li>", 1)[0]
    assert "Too little window for the code on the last home&#39;s end" in said
    assert "Two upstairs and three downstairs windows in the far end wall fix it" in said and "too small to change the colour" in said

    for choice, found in (("short", True), ("far-end", True), ("side-door", False), ("neither", False), ("foundation", False), ("estimate", False)):
        got = (await client.get(f"/flats/lots?windows={choice}")).text
        assert ("1S2E08BA  -09500" in got.split('id="lot-table"', 1)[-1]) is found, choice
        assert "1N1E29DD  -05600" not in got.split('id="lot-table"', 1)[-1]
        assert re.search(rf"windows={choice}(&amp;|&)colour=green", got)

    # Enough or not, within the glass estimate: its own filter, and not counted as short.
    held = {"code": "WINDOWS-NEAR", "key": lot.tlid, "by": "WINDOWS_ESTIMATE", "severity": 1,
            "source": "enough window by a small margin. This rests on the factory's glass estimate: the front, 243.6 sq ft "
                      "of the 239.9 asked (flats/provenance/docs/or/multnomah/portland/33.110/33.110.235.txt#L14)"}
    rows = (await session.execute(select(FlatsLotResult).where(FlatsLotResult.lot_id == lot.id))).scalars().all()
    for r in rows:
        r.checks = {**r.checks, "flags": [held]}
    await session.commit()
    page = (await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")).text
    assert "rests on the factory&#39;s glass estimate: the front, 243.6 sq ft" in page
    for choice, found in (("estimate", True), ("short", False)):
        got = (await client.get(f"/flats/lots?windows={choice}")).text
        assert ("1S2E08BA  -09500" in got.split('id="lot-table"', 1)[-1]) is found, choice

    # Held for it (a lot that works through the side-door building alone): the page says
    # so, and the same filter finds it.
    for r in (await session.execute(select(FlatsLotResult).where(FlatsLotResult.lot_id == lot.id))).scalars():
        flag = {**r.checks["flags"][0], "code": "WINDOWS-HELD", "by": "WINDOWS_HOME1_END", "source": words, "severity": 4}
        r.checks = {**r.checks, "flags": [flag], "colour": "yellow"}
    await session.commit()
    page = (await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")).text
    said = page.split('data-flag="WINDOWS-HELD"', 1)[1].split("</li>", 1)[0]
    assert "Too little window for the code on" in said and "holds it at yellow" in said
    for choice, found in (("short", True), ("home-1-end", True), ("far-end", False), ("front", False), ("several", False)):
        got = (await client.get(f"/flats/lots?windows={choice}")).text
        assert ("1S2E08BA  -09500" in got.split('id="lot-table"', 1)[-1]) is found, choice
    assert "1N1E29DD  -05600" in (await client.get("/flats/lots?windows=nonsense")).text


async def test_a_red_lot_the_city_must_waive_on_request_stays_red_says_so_and_is_found_by_it(
    client: AsyncClient, session: AsyncSession
):
    # FOLLOWUPS 557, Steph 2026-12-27: "Red with a flag".
    await _login(client, session)
    await _seed(session)
    words = ("The only thing that makes this lot red is a design rule: the code asks for a roof slope of at least 4 in 12 "
             "(ours is flat). Oregon law (SB 1537) says the city must waive it on request.")
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == "1S2E08BA  -09500"))).scalar_one()
    rows = (await session.execute(select(FlatsLotResult).where(FlatsLotResult.lot_id == lot.id))).scalars().all()
    bind = {"check": "roof_pitch", "observed": 0.0, "threshold": 4.0, "shortfall": 4.0}

    async def flagged(code: str, by: str) -> str:
        for r in rows:
            flag = {"code": code, "key": lot.tlid, "by": by, "source": words, "severity": 1}
            r.checks = {**r.checks, "flags": [flag], "binds": [bind], "colour": "red"}
        await session.commit()
        return (await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")).text

    async def found(choice: str) -> bool:
        got = (await client.get(f"/flats/lots?waiver={choice}")).text
        table = got.split('id="lot-table"', 1)[-1]
        assert re.search(rf"waiver={choice}(&amp;|&)colour=red", got) and "1N1E29DD  -05600" not in table
        return "1S2E08BA  -09500" in table

    page = await flagged("STATE-WAIVER", "STATE_WAIVER_ROOF")
    said = page.split('data-flag="STATE-WAIVER"', 1)[1].split("</li>", 1)[0]
    assert "says the city must waive it on request" in said and "too small to change the colour" in said
    assert [c for c in ("yes", "roof", "porch", "offset", "several", "unclear") if await found(c)] == ["yes", "roof"]
    await flagged("STATE-WAIVER-UNCLEAR", "STATE_WAIVER_UNCLEAR")
    assert [c for c in ("yes", "roof", "unclear") if await found(c)] == ["unclear"]
    assert "1N1E29DD  -05600" in (await client.get("/flats/lots?waiver=nonsense")).text


async def test_a_tight_fit_seating_none_exactly_says_the_cars_sit_in_the_margin(
    client: AsyncClient, session: AsyncSession
):
    # FOLLOWUPS 222 green check: a tight fit whose plan WITH its parking court
    # misses by 6 inches or less is charged for every car (the colour is set
    # at the four-stall floor, Steph 2026-09-18), but the exact count stops
    # short and reads 0. The pages say the cars sit in the survey margin,
    # not "0 seated"; an exact count at or above the charge reads as before.
    await _login(client, session)
    await _seed(session)
    row = (
        await session.execute(
            select(FlatsLotResult)
            .join(FlatsLot, FlatsLot.id == FlatsLotResult.lot_id)
            .where(FlatsLot.tlid == "1S2E08BA  -09500", FlatsLotResult.design_key == DESIGNS[0])
        )
    ).scalar_one()
    row.checks = {**row.checks, "stalls": {"charged": 4, "seated": 0, "band": None}}
    await session.commit()

    page = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
    pod56 = page.text.split('id="design-pod56x36-2"', 1)[1].split('id="design-pod80x25-2"', 1)[0]
    assert 'id="stalls-tight-pod56x36-2"' in pod56
    assert "all 4 seated only within the 6-inch survey margin" in pod56
    assert "0 seated" not in pod56
    pod80 = page.text.split('id="design-pod80x25-2"', 1)[1].split('class="card"', 1)[0]
    assert "4 cars charged, 4 seated" in pod80 and "stalls-tight" not in pod80

    listed = await client.get("/flats/lots?colour=green")
    lot = listed.text.split("1S2E08BA  -09500", 1)[1].split("</tr>", 1)[0]
    assert "4 cars, tight" in lot and "0 cars" not in lot


async def test_the_county_map_colour_sits_beside_ours_not_in_its_place(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)

    page = await client.get("/flats/lots/multnomah/1N1E29DD%20%20-05600")

    assert page.status_code == 200
    head = page.text.split('id="lot-verdict"', 1)[1].split('class="card"', 1)[0]
    assert "County map says" in head
    assert "siteplan no layout" in head
    # Ours is yellow; the county map's red is shown as the county map's,
    # after ours, and does not change ours.
    assert head.index("If signed as read") < head.index("County map says")
    ours = head.split("If signed as read", 1)[1].split("County map says", 1)[0]
    assert "yellow" in ours
    assert "red" not in ours


async def test_the_lot_page_lists_the_facts_the_screen_read(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)

    page = await client.get("/flats/lots/multnomah/1N1E29DD%20%20-05600")

    facts = page.text.split('id="lot-facts"', 1)[1]
    assert "Frontage" in facts and "50 ft" in facts
    assert "Alley at the rear" in facts
    assert "Alley width" in facts and "20 ft" in facts
    # The outline is drawn from the geometry, and sized.
    assert "<polygon" in page.text
    assert "50 ft east–west" in page.text
    assert "100 ft north–south" in page.text
    # Distance to transit is shown, with the state parking reform's reach
    # in words (Steph 2026-09-30: "show it, don't screen it").
    assert "Near transit: no parking can be required" in facts and "yes" in facts
    assert "Nearest MAX / streetcar / WES station" in facts and "1,240 ft" in facts
    assert "Nearest frequent bus or rail line" in facts and "90 ft" in facts
    # The worst-case sidewalk easement the street setbacks were taken from
    # (Gresham note 1, FOLLOWUPS 41), where one was assumed.
    assert "Sidewalk easement assumed" in facts and "7 ft" in facts
    # And the fact the seeded lot lacks is left out, not printed as None.
    assert "None" not in facts
    other = await client.get("/flats/lots/clackamas/11E25AB%20%20-00300")
    assert "Near transit" not in other.text.split('id="lot-facts"', 1)[1]
    assert "Sidewalk easement" not in other.text.split('id="lot-facts"', 1)[1]


async def test_a_lot_the_map_holds_but_nobody_measured_says_why_and_shows_the_roll(
    client: AsyncClient, session: AsyncSession
):
    """A snapshot-fed run carries every lot; one quadfit skipped is ``unknown``
    with the county copy's reason, its roll values shown, and no check or fit
    claimed that was never run."""
    await _login(client, session)
    run = await _seed(session)
    lot = FlatsLot(
        tlid="1S2E08BA  -09600", county="multnomah", jurisdiction="or/multnomah/portland",
        zone_raw="R5", zone="R5", site_address="2841 SE 71ST AVE", area_sqft=800,
        geom=_box(7_650_100, 680_000, 20, 40), centroid="SRID=4326;POINT(-122.5901 45.5019)",
        condo_verdict="suspect",
        facts={
            "source": "snapshot",
            "unmeasured": {"reason": "NOT_MEASURED", "quadfit_step": "sliver_area"},
            "juris_city": "PO", "split_zone": False, "zone_frac": 1.0, "inside_ugb": True,
            "stack_count": 1, "part_count": 1, "observed": {},
            "assessor": {"land_value": 250000.0, "building_value": 180000.0, "total_value": 430000.0,
                         "assessed_value": 310500.0, "year_built": 1948, "building_sqft": 1250.0,
                         "sale_date": "20210615", "sale_price": 415000.0, "prop_code": "101",
                         "state_class": "101", "land_use": "SFR"},
            "condo": {"verdict": "suspect", "reason": "stacked"},
            "snapshot_zone": {"raw": "R5", "zone": "R5", "gate": None},
        },
        first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=run.snapshot_id,
    )
    session.add(lot)
    await session.flush()
    for key in DESIGNS:
        session.add(
            FlatsLotResult(
                lot_id=lot.id, design_key=key, run_id=run.id, tier="unknown", slack_ft=None, binding=[],
                checks={"verdict": "unknown", "if_signed": "unknown",
                        "reasons": ["NOT_MEASURED", "quadfit:sliver_area"],
                        "if_signed_reasons": ["NOT_MEASURED", "quadfit:sliver_area"],
                        "head": None, "failing": [], "unchecked": [], "ask": None, "rule_verdict": None,
                        "screened": False, "fits": False,
                        "fit": {"slack_ft": None, "best_depth_ft": None, "required_ft": None, "across_ft": None,
                                "angle_deg": None, "orientation": None},
                        "stalls": {"charged": None, "seated": None, "band": None},
                        "leaning": {"assumed": [], "unknown": []}, "search": {"angles": None, "step_deg": None}},
            )
        )
    await session.commit()

    page = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09600")

    assert page.status_code == 200
    body = page.text.split('id="lot-verdict"', 1)[1]
    # (the apostrophe in "map's" is HTML-escaped; assert past it)
    assert "measurement never reached this lot" in body
    assert "measurement skipped it: under 1,000 sq ft" in body
    assert 'id="not-screened-pod56x36-2"' in body and "Not screened" in body
    assert "none failing" not in body and "does not fit" not in body and "cars charged" not in body
    facts = page.text.split('id="lot-facts"', 1)[1]
    assert "Not measured" in facts
    assert "Assessed value" in facts and "$310,500" in facts
    assert "$250,000 / $180,000 / $430,000" in facts
    assert "Year built" in facts and "1948" in facts
    assert "1,250 sf" in facts
    assert "$415,000 on 2021-06-15" in facts
    assert "suspect (stacked)" in facts
    assert "SFR" in facts
    assert "None" not in facts
    assert "Facts read from our copy of the county map" in page.text
    # The list page carries it too, as unknown, without a fit it never had.
    listing = await client.get("/flats/lots?q=2841")
    assert "2841 SE 71ST AVE" in listing.text


async def test_a_lot_in_a_city_no_layer_holds_names_the_city_and_says_why(
    client: AsyncClient, session: AsyncSession
):
    """Barlow is on the Clackamas roll and in no layer the rules hold. The
    loader keeps the map's city name as ``juris_city:barlow`` (the column is
    never blank); the page reads it as the city, marked as unencoded, and
    the reason the lot has no verdict is the county copy's."""
    await _login(client, session)
    run = await _seed(session)
    lot = FlatsLot(
        tlid="24E01  03900", county="clackamas", jurisdiction="juris_city:barlow",
        zone_raw=None, zone=None, site_address="14450 BAUMBACK RD", area_sqft=138687.7,
        geom=_box(7_660_000, 600_000, 300, 462), centroid="SRID=4326;POINT(-122.6919 45.2705)",
        condo_verdict="land",
        facts={
            "source": "snapshot",
            "unmeasured": {"reason": "JURISDICTION_NOT_ENCODED", "quadfit_step": None},
            "juris_city": "BARLOW", "split_zone": False, "zone_frac": None, "inside_ugb": False,
            "stack_count": 1, "part_count": 1, "observed": {},
            "condo": {"verdict": "land", "reason": None},
            "snapshot_zone": {"raw": None, "zone": None, "gate": "JURISDICTION_NOT_ENCODED"},
        },
        first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=run.snapshot_id,
    )
    session.add(lot)
    await session.flush()
    for key in DESIGNS:
        session.add(
            FlatsLotResult(
                lot_id=lot.id, design_key=key, run_id=run.id, tier="unknown", slack_ft=None, binding=[],
                checks={"verdict": "unknown", "if_signed": "unknown",
                        "reasons": ["JURISDICTION_NOT_ENCODED"], "if_signed_reasons": ["JURISDICTION_NOT_ENCODED"],
                        "head": None, "failing": [], "unchecked": [], "ask": None, "rule_verdict": None,
                        "screened": False, "fits": False,
                        "fit": {"slack_ft": None, "best_depth_ft": None, "required_ft": None, "across_ft": None,
                                "angle_deg": None, "orientation": None},
                        "stalls": {"charged": None, "seated": None, "band": None},
                        "leaning": {"assumed": [], "unknown": []}, "search": {"angles": None, "step_deg": None}},
            )
        )
    await session.commit()

    page = await client.get("/flats/lots/clackamas/24E01%20%2003900")

    assert page.status_code == 200
    assert "Barlow (no rules encoded)" in page.text
    assert "juris_city:barlow" not in page.text.split("<body", 1)[1].replace("/flats/juris_city:barlow", ""), "the prefix is the loader's, not the reader's"
    body = page.text.split('id="lot-verdict"', 1)[1]
    assert "Not screened" in body
    assert "None" not in page.text.split('id="lot-facts"', 1)[1]
    # The city link a lot header always carries reaches a page, not an error.
    city = await client.get("/flats/juris_city:barlow")
    assert city.status_code < 500
    listing = await client.get("/flats/lots?q=BAUMBACK")
    assert "14450 BAUMBACK RD" in listing.text and "Barlow (no rules encoded)" in listing.text


async def test_a_pocket_lot_says_whose_zoning_it_is_under(client: AsyncClient, session: AsyncSession):
    """Happy Valley's map prints the county's RRFF5 on 95 lots inside the city
    line; they are screened under the county's rules, and the page says so
    beside the zone -- the city link stays the city."""
    await _login(client, session)
    run = await _seed(session)
    lot = FlatsLot(
        tlid="23E07  00100", county="clackamas", jurisdiction="or/clackamas/happy-valley",
        zone_raw="RRFF5", zone="RRFF5", site_address="15000 SE RURAL RD", area_sqft=217800.0,
        geom=_box(7_700_000, 640_000, 400, 540), centroid="SRID=4326;POINT(-122.49 45.43)",
        condo_verdict="land",
        facts={
            "source": "snapshot",
            "unmeasured": {"reason": "USE_PROHIBITED", "quadfit_step": None},
            "observed": {}, "condo": {"verdict": "land", "reason": None},
            "snapshot_zone": {"raw": "RRFF5", "zone": "RRFF5", "gate": None, "of": "or/clackamas/_unincorporated"},
        },
        first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=run.snapshot_id,
    )
    session.add(lot)
    await session.commit()

    page = await client.get("/flats/lots/clackamas/23E07%20%2000100")

    assert page.status_code == 200
    zoned_by = page.text.split('id="lot-zoned-by"', 1)[1].split("</span>", 1)[0]
    assert "under Clackamas" in zoned_by and "zoning" in zoned_by
    assert 'href="/flats/or/clackamas/happy-valley"' in page.text

    # A lot loaded before the zone was a record still carries it as a bare
    # string: it names no other layer, and the page still renders.
    lot.facts = {**lot.facts, "snapshot_zone": "RRFF5"}
    await session.commit()
    page = await client.get("/flats/lots/clackamas/23E07%20%2000100")
    assert page.status_code == 200
    assert 'id="lot-zoned-by"' not in page.text
    listing = await client.get("/flats/lots")
    assert listing.status_code == 200


async def test_a_lot_whose_density_counts_on_net_land_names_what_was_assumed_absent(
    client: AsyncClient, session: AsyncSession
):
    """King City's Kingston Terrace floor is per net acre (KCMC 16.114.050 B).
    The page names what may come off and what the screen assumed is not there
    (FOLLOWUPS 30, Steph's option A); a Portland R5 lot, whose density is
    not on net land, shows no such panel."""
    await _login(client, session)
    run = await _seed(session)
    lot = FlatsLot(
        tlid="2S106BC  00800", county="washington", jurisdiction="or/washington/king-city",
        zone_raw="KTTC", zone="KTTC", site_address="16000 SW ROY ROGERS RD", area_sqft=12000.0,
        geom=_box(7_630_000, 640_000, 100, 120), centroid="SRID=4326;POINT(-122.83 45.39)",
        condo_verdict="land",
        facts={"source": "snapshot", "observed": {}, "condo": {"verdict": "land", "reason": None}},
        first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=run.snapshot_id,
    )
    session.add(lot)
    await session.commit()

    page = await client.get("/flats/lots/washington/2S106BC%20%2000800")

    assert page.status_code == 200
    net = page.text.split('id="net-land-1"', 1)[1].split("</table>", 1)[0]
    assert "min. density" in net
    assert "May come off" in net and "FEMA 100-year floodplain" in net
    assert "wetlands (Metro&#39;s regional map)" in net
    assert "Assumed not on this lot" in net and "storm facilities" in net
    assert "Taken off where mapped" not in net
    assert 'id="net-land-2"' not in page.text

    portland = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
    assert portland.status_code == 200
    assert 'id="net-land-' not in portland.text


async def test_a_lot_nobody_loaded_says_so(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)

    page = await client.get("/flats/lots/multnomah/NOPE")

    assert page.status_code == 404
    assert "No lot called" in page.text


async def test_the_lot_pages_require_a_session(client: AsyncClient):
    for url in ("/flats/lots", "/flats/lots/multnomah/1S2E08BA%20%20-09500"):
        response = await client.get(url, follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"].startswith("/login")


async def test_no_lot_page_prints_a_python_object(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)

    for url in ("/flats/lots", "/flats/lots/multnomah/1S2E08BA%20%20-09500"):
        page = await client.get(url)

        assert page.status_code == 200
        assert "built-in method" not in page.text
        assert "object at 0x" not in page.text


class _TextNodes(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.text: list[str] = []

    def handle_data(self, data: str) -> None:
        self.text.append(data)


async def test_secondary_flats_pages_print_no_python_objects(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)

    urls = (
        "/flats/gaps",
        "/flats/why/or/multnomah/gresham?zone=LDR-5&field=setback_front_ft",
        "/flats/plans",
        "/flats/plans/pod56x36@2",
        "/flats/refresh",
        "/flats/feedback",
        "/flats/flags",
        "/flats/flags/questions",
        "/flats/flags/queue",
        "/flats/flags/report",
        "/flats",
        "/flats/or/multnomah/gresham",
    )
    for url in urls:
        page = await client.get(url)
        assert page.status_code == 200, url
        assert "{'" not in page.text, url
        assert "[<" not in page.text, url
        assert "Decimal(" not in page.text, url
        text_nodes = _TextNodes()
        text_nodes.feed(page.text)
        none_nodes = [node.strip() for node in text_nodes.text if node.strip() == "None"]
        assert not none_nodes, f"{url}: {none_nodes}"


async def test_lot_design_filter_shows_the_catalog_label(
    client: AsyncClient, session: AsyncSession
):
    from app.api.routers.ui_flats import _catalog

    await _login(client, session)
    await _seed(session)

    page = await client.get("/flats/lots")
    label = _catalog().get("pod56x36@2").label
    option = re.search(r'<option value="pod56x36@2"[^>]*>(.*?)</option>', page.text)

    assert option is not None
    assert unescape(option.group(1)) == label


async def test_the_lot_page_shows_a_persons_decision_and_the_look_again_mark(
    client: AsyncClient, session: AsyncSession
):
    """A standing decision is printed under the verdict; one that promotion
    marked "look again" (the ground under it split, merged, or was rezoned)
    says so beside it; a superseded one is history and is not shown."""
    from app.models.flats import FlatsReviewDecision

    await _login(client, session)
    run = await _seed(session)
    snapshot_id = run.snapshot_id
    session.add_all(
        [
            FlatsReviewDecision(
                county="multnomah", tlid="1S2E08BA  -09500", design_key="", check_code="lot",
                verdict="green", reason="walked it; the alley is paved",
            ),
            FlatsReviewDecision(
                county="multnomah", tlid="1S2E08BA  -09500", design_key="pod80x25@2", check_code="fit_ft",
                verdict="red", reason="the neighbour's garage sits on the line",
                needs_rereview_snapshot_id=snapshot_id, needs_rereview_reason="split parent; zone R5 -> R2.5",
            ),
            FlatsReviewDecision(
                county="multnomah", tlid="1S2E08BA  -09500", design_key="", check_code="lot",
                verdict="red", reason="old and withdrawn", superseded_at=datetime.now(timezone.utc),
            ),
        ]
    )
    await session.commit()

    page = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")

    assert page.status_code == 200
    block = page.text.split('id="lot-decisions"', 1)[1].split('id="lot-facts"', 1)[0]
    assert "Decided by a person" in block
    assert "walked it; the alley is paved" in block
    assert "either design" in block
    assert "old and withdrawn" not in block
    # The marked decision says why it is in doubt, and the unmarked one does not.
    marked = block.split("the neighbour", 1)[1]
    assert "Look again:" in marked
    assert f"the county copy {snapshot_id} shows this ground split parent; zone R5 -&gt; R2.5" in marked
    assert block.count("Look again:") == 1
    # A lot with no decision shows no block at all.
    other = await client.get("/flats/lots/clackamas/11E25AB%20%20-00300")
    assert 'id="lot-decisions"' not in other.text


async def test_a_corner_lot_page_names_its_front_street_and_the_side_street_driveway(
    client: AsyncClient, session: AsyncSession
):
    # FOLLOWUPS 4(e), Steph 2026-09-26: "we need to abide if Portland has
    # guidance on which is front and which is side." Lot B (a corner) is
    # laid out fronting one street and parks off the other; lot A names
    # neither.
    await _login(client, session)
    await _seed(session)
    page = await client.get("/flats/lots/multnomah/1N1E29DD%20%20-05600")
    assert page.status_code == 200
    card = page.text.split('id="design-pod56x36-2"', 1)[1].split('id="design-pod80x25-2"', 1)[0]
    assert "laid out fronting the street at 90°" in card
    assert "the driveway comes in from the side street" in card
    other = page.text.split('id="design-pod80x25-2"', 1)[1]
    assert "corner-front" not in other and "side-street" not in other
    a = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
    assert 'class="corner-front"' not in a.text and 'class="side-street"' not in a.text


async def test_the_lot_page_draws_where_the_building_and_parking_stand(
    client: AsyncClient, session: AsyncSession
):
    # FOLLOWUPS 5: each design's card draws the fit on the lot -- building,
    # driveway, parking court, the ground the rules leave -- and says when
    # the room found is short. A design with no drawing shows none.
    await _login(client, session)
    await _seed(session)
    page = await client.get("/flats/lots/multnomah/1N1E29DD%20%20-05600")
    assert page.status_code == 200
    card = page.text.split('id="design-pod56x36-2"', 1)[1].split('id="design-pod80x25-2"', 1)[0]
    assert 'id="plan-pod56x36-2"' in card
    for layer in ("plan-lot", "plan-envelope", "plan-court", "plan-lane", "plan-room", "plan-building"):
        assert f'class="{layer}"' in card, layer
    assert 'class="plan-short"' in card and 'class="plan-fits"' not in card
    assert "give or take half a foot" not in card
    # The court runs 3 ft past the lot line and stays inside the drawing.
    svg = card.split('class="fit-plan"', 1)[1].split("</svg>", 1)[0]
    height = int(svg.split('height="', 1)[1].split('"', 1)[0])
    court = svg.split('class="plan-court" points="', 1)[1].split('"', 1)[0]
    assert all(0 <= float(pt.split(",")[1]) <= height for pt in court.split())
    other = page.text.split('id="design-pod80x25-2"', 1)[1]
    assert "fit-plan" not in other


async def test_a_tight_fit_is_drawn_fitting_and_says_so(
    client: AsyncClient, session: AsyncSession
):
    # FOLLOWUPS 45 / 49(d): a fit the screen passed on its half-foot
    # tolerance is drawn fitting, and the page says it is tight.
    await _login(client, session)
    await _seed(session)
    rows = (await session.execute(select(FlatsLotResult))).scalars().all()
    for row in rows:
        if (row.checks or {}).get("drawing"):
            row.checks = {**row.checks, "drawing": {**row.checks["drawing"], "fits": True, "tight": True}}
    await session.commit()

    page = await client.get("/flats/lots/multnomah/1N1E29DD%20%20-05600")
    assert page.status_code == 200
    card = page.text.split('id="design-pod56x36-2"', 1)[1].split('id="design-pod80x25-2"', 1)[0]
    assert 'class="plan-fits"' in card and 'class="plan-short"' not in card
    assert "give or take half a foot" in card


async def test_the_lot_page_says_how_far_the_fire_hose_walks(
    client: AsyncClient, session: AsyncSession
):
    # FOLLOWUPS 28, Steph 2026-10-01: a lot whose farthest wall is more than
    # 150 ft from the street by the hose's route is RED, and the lot page
    # says how far it is and that the fire code is what failed. A design the
    # bridge never measured shows no row.
    await _login(client, session)
    await _seed(session)
    rows = (await session.execute(select(FlatsLotResult))).scalars().all()
    for row in rows:
        if row.design_key == DESIGNS[0]:
            row.checks = {**row.checks, "fire_route_ft": 94.0}
        elif row.binding and "coverage_pct" in row.binding:
            row.checks = {**row.checks, "fire_route_ft": 162.4}
            row.binding = [*row.binding, "fire_access_ft"]
    await session.commit()

    page = await client.get("/flats/lots/multnomah/1N1E29DD%20%20-05600")
    assert page.status_code == 200
    near = page.text.split('id="fire-pod56x36-2"', 1)[1].split("</tr>", 1)[0]
    assert "94 ft from the street to the farthest wall" in near
    assert "fire code" not in near
    far = page.text.split('id="fire-pod80x25-2"', 1)[1].split("</tr>", 1)[0]
    assert "162 ft" in far and "farther than the fire code allows (150 ft)" in far

    unmeasured = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
    assert 'id="fire-pod80x25-2"' not in unmeasured.text


async def test_the_lot_page_says_how_steep_the_ground_is(
    client: AsyncClient, session: AsyncSession
):
    # FOLLOWUPS 38, Steph 2026-10-04: up to 5% under the building and its
    # parking is fine, 5 to 15% a closer look, over 15% too steep; ground
    # over 15% is kept out of the plan, and a plan that does not fit on the
    # rest is out on slope. A design the bridge never graded shows no row.
    await _login(client, session)
    await _seed(session)
    rows = (await session.execute(select(FlatsLotResult))).scalars().all()
    for row in rows:
        if row.design_key == DESIGNS[0]:
            row.checks = {**row.checks, "slope": {
                "grade_pct": 8.24, "grade_source": "dem_1m",
                "steep_sqft": 1450.0, "steep_source": "dem_1m", "steep_blocks": False,
            }}
        elif row.binding and "coverage_pct" in row.binding:
            row.checks = {**row.checks, "slope": {
                "steep_sqft": 5200.0, "steep_source": "dem_10m", "steep_blocks": True,
            }}
            row.binding = [*row.binding, "steep_ground"]
    await session.commit()

    page = await client.get("/flats/lots/multnomah/1N1E29DD%20%20-05600")
    assert page.status_code == 200
    gentle = page.text.split('id="slope-pod56x36-2"', 1)[1].split("</tr>", 1)[0]
    assert "falls 8.2%" in gentle and "closer look" in gentle and "1 m lidar map" in gentle
    assert "1,450 sq ft of the lot is steeper than 15%" in gentle
    assert "do not fit on the rest" not in gentle
    # quadfit's stored slope (seeded: 3.5 / 5.7 / 16.1, dem_1m) was read off the
    # lot's true place and never says so: neither the page nor the API gives it
    # beside the line the colour rests on (FOLLOWUPS 501, 510).
    assert "85th" not in page.text and "4% / 6% / 16%" not in page.text
    told = (await client.get("/api/flats/lot/multnomah/1N1E29DD%20%20-05600")).json()
    assert told["key_facts"] and not [f for f in told["key_facts"] if "slope" in f["label"].lower()]
    steep = page.text.split('id="slope-pod80x25-2"', 1)[1].split("</tr>", 1)[0]
    assert "5,200 sq ft" in steep and "coarse 10 m elevation map" in steep
    assert "the building and its parking do not fit on the rest" in steep
    # And a miss on either slope check reads as the hillside's, in feet for
    # the fit it cost and in percent for the pad.
    from app.api.routers.ui_flats import _CHECK_WORDS, _units

    assert _CHECK_WORDS["steep_ground"].startswith("too steep")
    assert _CHECK_WORDS["site_grade_pct"].startswith("too steep")
    assert (_units("steep_ground"), _units("site_grade_pct")) == (" ft", "%")

    unmeasured = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
    assert 'id="slope-pod80x25-2"' not in unmeasured.text

    # FOLLOWUPS 49(h), Steph 2026-10-07: steep ground on the coarse map
    # alone is not kept out -- the lot is screened as though it were
    # buildable, and the page says the lidar or a survey settles it.
    for row in rows:
        if row.checks.get("slope", {}).get("steep_source") == "dem_10m":
            row.checks = {**row.checks, "slope": {
                **row.checks["slope"], "steep_blocks": False, "steep_unconfirmed": True,
            }}
            row.binding = [b for b in row.binding if b != "steep_ground"]
    await session.commit()
    page = await client.get("/flats/lots/multnomah/1N1E29DD%20%20-05600")
    coarse = page.text.split('id="slope-pod80x25-2"', 1)[1].split("</tr>", 1)[0]
    assert "5,200 sq ft" in coarse and "on the coarse map only" in coarse
    assert "closer look" in coarse and "lidar or a survey" in coarse
    assert "kept out of where" not in coarse and "do not fit on the rest" not in coarse
    from app.api.routers.ui_flats import _REASON_WORDS

    assert _REASON_WORDS["CLOSER_LOOK_STEEP_COARSE"].startswith("closer look")


# --- the colour rule (FOLLOWUPS 37) ------------------------------------------

#: Lot A misses the fit by 22.5 ft with a path the code offers; lot B is open
#: on two questions, one big enough to hold it at yellow and one the lot
#: clears at its worst reading. Lot C's rows predate the rule.
FIT_BIND = {"check": "fit_ft", "observed": 33.5, "threshold": 56.0, "shortfall": 22.5,
            "source": "PCC 33.110.220", "relief": "adjustment", "relief_tier": "administrative"}
CORNER_FLAG = {"code": "FACT-CORNER-LOT", "key": "or/multnomah/portland|corner_lot", "by": "FACT_UNOBSERVED"}
THROUGH_FLAG = {"code": "FACT-THROUGH-LOT", "key": "or/multnomah/portland|through_lot", "by": "FACT_UNOBSERVED",
                "severity": 0}


async def _rule(session: AsyncSession, run: FlatsRun) -> None:
    """Write the colour rule's answer on lots A and B, as the bridge would."""
    rows = (await session.execute(
        select(FlatsLotResult, FlatsLot.tlid).join(FlatsLot, FlatsLot.id == FlatsLotResult.lot_id)
        .where(FlatsLotResult.run_id == run.id)
    )).all()
    for row, tlid in rows:
        if tlid.startswith("1S2E08BA"):
            row.checks = {**row.checks, "colour": "red", "flags": [], "binds": [FIT_BIND]}
        elif tlid.startswith("1N1E29DD"):
            row.checks = {**row.checks, "colour": "yellow", "flags": [CORNER_FLAG, THROUGH_FLAG], "binds": []}
    await session.commit()


async def test_a_ruled_run_is_counted_by_the_colour_rule(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _rule(session, await _seed(session))

    page = await client.get("/flats/lots")

    assert page.status_code == 200
    counts = " ".join(page.text.split('id="lot-counts"', 1)[1].split('id="lot-table"', 1)[0].split())
    # A was green as signed and is red under the rule (it misses the fit);
    # B is yellow; C wrote no rule colour and keeps its older one.
    for words in ("green 0", "yellow 1", "unknown 1", "red 1"):
        assert words in counts
    assert 'id="colour-rule-note"' in page.text
    red = await client.get("/flats/lots", params={"colour": "red"})
    assert "2833 SE 71ST AVE" in red.text.split('id="lot-table"', 1)[1]


async def test_the_list_says_why_a_design_is_red_or_yellow_not_its_tightest_check(
    client: AsyncClient, session: AsyncSession
):
    # FOLLOWUPS 49(g), run 65: the list named the tightest failing check
    # beside the colour, so 807 Portland lots red on slope read "coverage".
    await _login(client, session)
    run = await _seed(session)
    unruled = (await client.get("/flats/lots")).text.split('id="lot-table"', 1)[1]
    assert "· building coverage" in unruled, "before the colour rule the tightest check is all a row has"

    await _rule(session, run)
    row = (await session.execute(
        select(FlatsLotResult).join(FlatsLot, FlatsLot.id == FlatsLotResult.lot_id)
        .where(FlatsLotResult.run_id == run.id, FlatsLot.tlid.startswith("1S2E08BA"),
               FlatsLotResult.design_key == DESIGNS[0])
    )).scalar_one()
    coverage = {"check": "coverage_pct", "observed": 50.4, "threshold": 50.0, "shortfall": 0.4}
    steep = {"check": "steep_ground", "observed": 30.0, "threshold": 60.0, "shortfall": 30.0}
    row.checks = {**row.checks, "head": "coverage_pct", "binds": [coverage, steep]}
    await session.commit()

    table = (await client.get("/flats/lots")).text.split('id="lot-table"', 1)[1]
    a = table.split("1S2E08BA  -09500", 1)[1].split("</tr>", 1)[0]
    assert "misses steep ground, building coverage" in a, "worst miss first, by share of its limit"
    assert "· building coverage" not in a
    b = table.split("1N1E29DD  -05600", 1)[1].split("</tr>", 1)[0]
    assert "open: corner lot" in b
    assert "through lot" not in b, "a question the lot clears at its worst reading holds nothing"
    assert "· the fit" not in b and "· building coverage" not in b


async def test_a_shopping_centre_reads_as_one_and_no_code_name_reaches_the_page(
    client: AsyncClient, session: AsyncSession
):
    # FOLLOWUPS 565: a mall opened "the county's tax roll marks it as public land ... or a parcel
    # worth $0", and the flags beside it quoted names out of our own files.
    await _login(client, session)
    run = await _seed(session)
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == "1S2E08BA  -09500"))).scalar_one()
    mall = {"check": "roll_red", "source": "a mall or shopping center, per the OpenStreetMap (way 93292071: Eastport Plaza, 44.4 acres of shops)"}
    flags = [{"code": code, "key": lot.tlid, "by": "TEST"} for code in flag_plan.registry().types]
    for r in (await session.execute(select(FlatsLotResult).where(
            FlatsLotResult.lot_id == lot.id, FlatsLotResult.run_id == run.id))).scalars():
        r.binding = ["roll_red"]
        r.checks = {**r.checks, "colour": "red", "head": "roll_red", "reasons": ["COUNTY_ROLL_RED"], "binds": [mall], "flags": flags}
    await session.commit()

    page = (await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")).text
    bind = " ".join(page.split('data-check="roll_red"', 1)[1].split("</li>", 1)[0].split())
    assert bind.startswith('>the lot is a mall or shopping center <span class="muted">· per OpenStreetMap (Eastport Plaza, 44.4 acres of shops)')
    assert "public land, a school" not in page and "worth $0" not in page
    assert "the lot is a mall or shopping center — red and left out of the scan" in page
    card = page.split('data-check="roll_red"', 1)[1].split("</table>", 1)[0]
    seen = unescape(re.sub(r"<[^>]+>", " ", card))
    assert "Side door entrance is approved" in seen and leftover_codes(seen) == []

    row = (await client.get("/flats/lots")).text.split("1S2E08BA  -09500", 1)[1].split("</tr>", 1)[0]
    assert "ruled out: a mall or shopping center" in row


async def test_the_lot_page_says_what_a_red_lot_misses_and_the_path_it_does_not_take(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _rule(session, await _seed(session))

    page = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")

    assert page.status_code == 200
    head = page.text.split('id="lot-verdict"', 1)[1].split('id="design-', 1)[0]
    assert "red" in head and "misses a standard" in head
    binds = page.text.split('id="binds-pod56x36-2"', 1)[1].split("</ul>", 1)[0]
    assert "the building and its parking do not fit" in binds
    assert "short by 22.5 ft" in binds
    assert "33.5 where 56.0 is the line" in binds
    assert "PCC 33.110.220" in binds
    assert "adjustment" in binds and "not counted on" in binds
    # The older colour's reasons are not shown on a ruled row: pod80 was
    # yellow as signed for want of a confirmed exception, and is red now.
    pod80 = page.text.split('id="design-pod80x25-2"', 1)[1]
    assert "the exception it would ask for has not been read" not in pod80


async def test_the_lot_page_lists_the_open_questions_and_which_hold_it_at_yellow(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _rule(session, await _seed(session))

    page = await client.get("/flats/lots/multnomah/1N1E29DD%20%20-05600")

    assert page.status_code == 200
    flags = page.text.split('id="flags-pod56x36-2"', 1)[1].split("</ul>", 1)[0]
    corner = flags.split('data-flag="FACT-CORNER-LOT"', 1)[1].split("</li>", 1)[0]
    through = flags.split('data-flag="FACT-THROUGH-LOT"', 1)[1].split("</li>", 1)[0]
    assert "Whether the lot is a corner lot" in corner
    assert "holds it at yellow" in corner
    # Severity 0: the screen tried both answers and the lot cleared both.
    assert "clears whatever the answer" in through
    assert "severity 0" in through
    # Most severe first.
    assert flags.index("FACT-CORNER-LOT") < flags.index("FACT-THROUGH-LOT")
    assert "or/multnomah" not in corner  # the page is this lot's: its place and the fact are said once
    # Yellow and nothing changed in the rule since: no recolour warning.
    assert 'id="colour-today-' not in page.text


async def test_the_lot_page_says_when_todays_colour_rule_would_recolour_it(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    run = await _seed(session)
    await _rule(session, run)
    # A row written red with nothing missed and nothing open: under the rule
    # in force it is green, and the page says so before the next run does.
    row = (await session.execute(
        select(FlatsLotResult).join(FlatsLot, FlatsLot.id == FlatsLotResult.lot_id)
        .where(FlatsLotResult.run_id == run.id, FlatsLot.tlid.startswith("1S2E08BA"),
               FlatsLotResult.design_key == DESIGNS[1])
    )).scalar_one()
    row.checks = {**row.checks, "binds": []}
    await session.commit()

    page = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")

    note = page.text.split('id="colour-today-pod80x25-2"', 1)[1].split("</div>", 1)[0]
    assert "<strong>green</strong>" in note
    assert 'id="colour-today-pod56x36-2"' not in page.text


async def test_the_lot_page_shows_the_questions_it_has_carried_over_time(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    run = await _seed(session)
    now = datetime.now(timezone.utc)
    tlid = "1N1E29DD  -05600"
    session.add_all([
        FlatsFlagInstance(county="multnomah", tlid=tlid, design_key=DESIGNS[0], code=CORNER_FLAG["code"],
                          key=CORNER_FLAG["key"], raised_by="FACT_UNOBSERVED", colour="yellow",
                          opened_run_id=run.id, last_seen_run_id=run.id),
        FlatsFlagInstance(county="multnomah", tlid=tlid, design_key=DESIGNS[0], code="FACT-ALLEY-AT-REAR",
                          key="or/multnomah/portland|alley_at_rear", raised_by="FACT_UNOBSERVED", colour="green",
                          status="cleared", opened_run_id=run.id, last_seen_run_id=run.id,
                          cleared_run_id=run.id, cleared_at=now,
                          resolution_note=f"run {run.id} no longer raises it; the lot is green"),
    ])
    await session.commit()

    page = await client.get("/flats/lots/multnomah/1N1E29DD%20%20-05600")

    assert page.status_code == 200
    history = page.text.split('id="flag-history"', 1)[1].split("</table>", 1)[0]
    corner = history.split('data-flag="FACT-CORNER-LOT"', 1)[1].split("</tr>", 1)[0]
    assert 'data-status="open"' in history and "Whether the lot is a corner lot" in corner
    assert f"opened in run {run.id}, still raised in run {run.id}" in corner
    alley = history.split('data-flag="FACT-ALLEY-AT-REAR"', 1)[1].split("</tr>", 1)[0]
    assert f"cleared in run {run.id}: run {run.id} no longer raises it; the lot is green" in alley
    # A lot with no history shows no section.
    other = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
    assert 'id="flag-history"' not in other.text


# --- law adopted with a later effective date ---------------------------------


async def _amended_lot(session: AsyncSession, run: FlatsRun) -> None:
    # Gladstone R7.2 carries the corpus's adopted-with-a-later-date change
    # (Ordinance 1545, adopted 2026-07-14, effective 2026-08-13). These tests
    # used Portland CI1 and RICAP 11 until the 11/1/26 Title 33 reprint codified
    # that change and the `amended:` entry left portland.yaml (pdx-drift,
    # FOLLOWUPS 165; moved here 2026-11-10 in the rel7 assembly). The page
    # behaviour under test is the same.
    session.add(
        FlatsLot(
            tlid="22E19BB  00100", county="clackamas", jurisdiction="or/clackamas/gladstone",
            zone_raw="R-7.2", zone="R7.2", site_address="100 TEST ST", area_sqft=8000,
            geom=_box(7_652_000, 672_000, 80, 100), centroid="SRID=4326;POINT(-122.5900 45.3800)",
            condo_verdict="land", facts={"source": "quadfit"},
            first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=run.snapshot_id,
        )
    )
    await session.commit()


async def test_an_amended_zone_says_the_change_is_coming_before_it_takes_effect(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    # Until the effective date the zone screens under the code as printed, and
    # the lot page says what is coming and when -- on that zone's lots only.
    await _login(client, session)
    run = await _seed(session)
    await _amended_lot(session, run)
    monkeypatch.setenv("FLATS_LAW_ON", "2026-08-01")

    page = await client.get("/flats/lots/clackamas/22E19BB%20%2000100")
    assert page.status_code == 200
    said = page.text.split('id="law-change-ord1545"', 1)[1].split("</div>", 1)[0]
    assert 'data-status="pending"' in said
    assert "Ordinance 1545" in said and "7,200" in said
    assert "Adopted 14 Jul 2026" in said and "takes effect 13 Aug 2026" in said
    assert "www.ci.gladstone.or.us/media/30151" in said

    other = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
    assert "law-change-" not in other.text


async def test_an_amended_zone_says_when_the_run_shown_predates_the_change(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    # After the date, a run from before it screened under the old text; the
    # page says so rather than letting that colour read as the new law's.
    await _login(client, session)
    run = await _seed(session)
    run.params = {**(run.params or {}), "law_on": "2026-08-01"}
    await session.commit()
    await _amended_lot(session, run)
    monkeypatch.setenv("FLATS_LAW_ON", "2026-08-20")

    page = await client.get("/flats/lots/clackamas/22E19BB%20%2000100")
    said = page.text.split('id="law-change-ord1545"', 1)[1].split("</div>", 1)[0]
    assert 'data-status="arrived"' in said
    assert "In force since 13 Aug 2026" in said
    assert "started before then" in said
