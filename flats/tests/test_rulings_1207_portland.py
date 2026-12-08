"""Steph's 2026-12-07 Portland rulings (FOLLOWUPS 245 q19, q18, q3; lane rulings-1207).

* q19 Hollywood Subdistrict A: 33.536.210.B's single-dwelling prohibition does
  not bind the pod (a fourplex under the middle-housing rules); the lot is
  GREEN-able with PDX-HOLLYWOOD-FOURPLEX, and 240.C's 1 to 1 minimum FAR is
  read in CM2 and CM3 on the drawn area ``hollywood_min_far``
  (rulings.yaml 2026-12-07-hollywood-subdistrict-a-fourplex-green-flag).
* q18 Northwest 240.E: a building excused from D until 2029 counts as meeting
  it, so parking drawn behind it passes, with PDX-NW-ACTIVE-USE-2029
  (2026-12-07-northwest-excused-building-counts-flag).
* q3 Table 420-2 C1 corner features: RED where it surely reaches the lot,
  held YELLOW where it may (2026-12-07-pdx-design-corner-red).
"""

from __future__ import annotations

import dataclasses
import math
from datetime import date

import pytest

shapely = pytest.importorskip("shapely")
from shapely.geometry import LineString, Polygon, box  # noqa: E402

from flats import rulings  # noqa: E402
from flats.geom import pdx_overlays as pdx  # noqa: E402
from flats.geom import pdx_plan_rules as pr  # noqa: E402
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg  # noqa: E402
from flats.ingest import quadfit  # noqa: E402
from flats.ingest.quadfit import (  # noqa: E402
    HOLLYWOOD_FOURPLEX,
    HOLLYWOOD_FOURPLEX_REASON,
    NW_ACTIVE_USE_2029,
    hollywood_fourplex_flagged,
    plan_parking_checked,
)
from flats.rules.loader import AREAS_ROOT, load_rules  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.tests.test_pdx_plan_parking import ended  # noqa: E402,F401  (fixture)
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

DOCS = AREAS_ROOT.parents[1] / "provenance" / "docs"
PORTLAND = "or/multnomah/portland"


def _lines(quote: str) -> str:
    doc, where = quote.split("#")
    nums = [int(n) for n in where.replace("L", " ").replace("-", " ").replace(",", " ").split()]
    text = (DOCS / doc).read_text(encoding="utf-8").splitlines()[nums[0] - 1 : nums[-1]]
    return " ".join(" ".join(text).split())


def test_the_register_holds_all_three_as_steph_rulings() -> None:
    by_id = {r.id: r for r in rulings.load()}
    for rid in (
        pr.HOLLYWOOD_FOURPLEX_RULING,
        pr.NW_EXCUSED_RULING,
        pdx.DESIGN_CORNER_RULING,
        "2026-12-07-gresham-bulb-held",
    ):
        assert by_id[rid].source.startswith("Steph 2026-12-07"), rid
    # The walkway extension is the coordinator's, not Steph's or a worker's.
    call = by_id["2026-12-07-washco-other-unmapped-accessways-coordinator-call"]
    assert call.source.startswith("coordinator call 2026-12-07") and "COORDINATOR CALL" in call.ruling


# --- q19 Hollywood Subdistrict A ------------------------------------------------


def test_the_basis_lines_say_what_the_ruling_cites() -> None:
    assert "Single-Dwelling residential development is prohibited" in _lines(
        "or/multnomah/portland/33.536/33.536.210.txt#L5-L6"
    )
    assert "remains a fourplex" in _lines("or/multnomah/portland/33.910/33.910.030.txt#L807-L809")
    assert "middle housing land division" in _lines("or/multnomah/portland/33.910/33.910.030.txt#L781")
    assert "minimum floor area ratio in subdistrict A is 1 to 1" in _lines(
        "or/multnomah/portland/33.536/33.536.240.txt#L5-L7"
    )


def test_cm2_and_cm3_read_the_one_to_one_floor_on_the_subdistrict_outline() -> None:
    portland = load_rules()[PORTLAND]
    for zone in sorted(pr.HOLLYWOOD_A_READ):
        floor = portland.zones[zone].values["min_far"]
        (var,) = [v for v in floor.variants if v.when == ("pdx_hollywood_min_far",)]
        assert float(var.value) == 1.0
        assert var.prov.quote == "or/multnomah/portland/33.536/33.536.240.txt#L5-L7"
    area = next(a for a in portland.drawn_areas.values() if a.condition == "pdx_hollywood_min_far")
    assert set(area.zones) == set(pr.HOLLYWOOD_A_READ)
    from flats.geom.drawn import load_area

    drawn = load_area(area.file)
    held = pr.subdistrict(pr.HOLLYWOOD, "SUBDISTRICT A")
    assert drawn.symmetric_difference(held).area < 1.0


def test_a_subdistrict_a_lot_carries_the_fourplex_flag_and_keeps_its_colour(ended, monkeypatch) -> None:  # noqa: F811
    lot, s = ended
    lot = dataclasses.replace(lot, plan_parking=pr.HOLLYWOOD)
    monkeypatch.setattr(pr, "subdistrict", lambda d, n: lot.lot_geom.buffer(50))
    got = hollywood_fourplex_flagged(s, lot)
    for x, was in ((got.screening, s.screening), (got.signed, s.signed)):
        assert x.triage is was.triage is Triage.green
        assert x.reasons == was.reasons
        flag = next(f for f in x.flags if f.code == HOLLYWOOD_FOURPLEX)
        assert flag.by == HOLLYWOOD_FOURPLEX_REASON
        assert "confirm with the city" in flag.source and pr.HOLLYWOOD_FOURPLEX_RULING in flag.source
    assert hollywood_fourplex_flagged(got, lot) == got
    # Outside Subdistrict A, or another district: nothing.
    monkeypatch.setattr(pr, "subdistrict", lambda d, n: box(-9e6, -9e6, -8e6, -8e6))
    assert hollywood_fourplex_flagged(s, lot) is s
    assert hollywood_fourplex_flagged(s, dataclasses.replace(lot, plan_parking=pr.NORTHWEST)) is s


def test_the_fourplex_flag_sits_below_the_yellow_line() -> None:
    from flats.score import flags as flag_plan

    reg = flag_plan.registry()
    line = flag_plan.colour_rules().yellow_at_severity
    for code in (HOLLYWOOD_FOURPLEX, NW_ACTIVE_USE_2029):
        assert reg[code].severity < line, code
    assert reg[pdx.DESIGN_CORNER_FLAG].severity >= line


# --- q18 Northwest 240.E ---------------------------------------------------------

FRONT = (0.0, 0.0, 100.0, 0.0)
BUILDING = box(10, 30, 90, 55)


def test_parking_behind_the_excused_building_passes_and_in_front_or_beside_it_does_not() -> None:
    behind = [("court", box(10, 70, 90, 120)), ("lane", box(40, 120, 52, 200))]
    assert pr.nw_parking_misses(BUILDING, behind, [FRONT]) == []
    front = pr.nw_parking_misses(BUILDING, [("court", box(10, 2, 90, 28))], [FRONT])
    assert front and "33.562.txt#L314-L316" in front[0]
    beside = pr.nw_parking_misses(BUILDING, [("lane", box(92, 5, 100, 120))], [FRONT])
    assert beside and "lane" in beside[0]
    # The drive is access (240.F), not the parking 240.E places.
    assert pr.nw_parking_misses(BUILDING, [("drive", box(10, 2, 90, 28))], [FRONT]) == []


def test_the_excuse_ends_on_new_years_day_2029() -> None:
    assert pr.nw_excused(date(2028, 12, 31))
    assert not pr.nw_excused(date(2029, 1, 1))
    assert pr.NW_EXEMPT_UNTIL == pdx.ACTIVE_USE_FROM  # the run key already splits there
    assert "January 1, 2029" in _lines("or/multnomah/portland/33.562.txt#L301-L302")
    assert "at least 12 feet" in _lines("or/multnomah/portland/33.562.txt#L303-L304")


def test_misses_reads_the_excuse_by_the_law_day(monkeypatch) -> None:
    monkeypatch.setattr(pr, "named_streets", lambda d: LineString([(-500, -30), (600, -30)]))
    lot = box(0, 0, 100, 200)  # 20,000 sq ft, over 10,000
    behind = [("court", box(10, 70, 90, 120))]
    before = pr.misses(pr.NORTHWEST, lot, BUILDING, behind, [FRONT], on=date(2028, 6, 1))
    assert not any("separated" in m or "33.562.240.D" in m for m in before)
    after = pr.misses(pr.NORTHWEST, lot, BUILDING, behind, [FRONT], on=date(2029, 1, 1))
    assert any("ended on January 1, 2029" in m for m in after)
    # A site of 10,000 sq ft or less: 240.E does not reach it.
    small = box(0, 0, 50, 200)
    assert pr.nw_parking_fronts(small, [FRONT]) == []


def test_the_northwest_flag_rides_a_plan_drawn_behind_the_building(ended, monkeypatch) -> None:  # noqa: F811
    lot, s = ended
    lot = dataclasses.replace(lot, plan_parking=pr.NORTHWEST)
    monkeypatch.setattr(pr, "barred", lambda *a, **k: [])
    monkeypatch.setattr(pr, "misses", lambda *a, **k: [])
    monkeypatch.setattr(pr, "nw_parking_fronts", lambda lot_geom, lines: list(lines)[:1])
    monkeypatch.setattr(pr, "nw_parking_misses", lambda *a: [])
    monkeypatch.setattr(pr, "nw_excused", lambda on=None: True)
    got = plan_parking_checked(s, lot)
    for x in (got.screening, got.signed):
        assert x.triage is Triage.green
        flag = next(f for f in x.flags if f.code == NW_ACTIVE_USE_2029)
        assert "January 1, 2029" in flag.source and pr.NW_EXCUSED_RULING in flag.source
    # Parking between the building and the main street: no flag (the miss holds it).
    monkeypatch.setattr(pr, "nw_parking_misses", lambda *a: ["the court is not separated"])
    assert not any(f.code == NW_ACTIVE_USE_2029 for f in plan_parking_checked(s, lot).screening.flags)
    # After the sunset: no flag either.
    monkeypatch.setattr(pr, "nw_parking_misses", lambda *a: [])
    monkeypatch.setattr(pr, "nw_excused", lambda on=None: False)
    assert not any(f.code == NW_ACTIVE_USE_2029 for f in plan_parking_checked(s, lot).screening.flags)
    assert quadfit.NW_ACTIVE_USE_2029 == "PDX-NW-ACTIVE-USE-2029"


# --- q3 Table 420-2 C1 corner features ---------------------------------------------

F, SI, R, ST = EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.street_side


def _corner(clear: bool = True, streets: int = 2) -> tuple[Polygon, LotEdges]:
    """100 ft square, streets along its south and (with ``streets`` 2) west lines."""
    pts = [(0, 0), (100, 0), (100, 100), (0, 100)]
    classes = [F, SI, R, ST if streets == 2 else SI]
    edges = []
    for i in range(4):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % 4]
        street = classes[i] in (F, ST)
        edges.append(
            Edge(
                x1, y1, x2, y2, math.hypot(x2 - x1, y2 - y1), bearing_deg(x1, y1, x2, y2), classes[i],
                off_corridor=clear and street, across_clear=clear and street,
            )
        )
    fronts = tuple(e.bearing_deg for e in edges if e.cls in (F, ST))
    return Polygon(pts), LotEdges(
        tier=Tier.corner if streets == 2 else Tier.clean, edges=tuple(edges), front_bearings=fronts,
        frontage_ft=100.0 * streets, convexity=1.0,
    )


TOWN = [(box(-1000, -1000, 1000, 1000), "Hollywood", "Town Center")]
READING = pdx.Reading()


def test_a_corner_lot_inside_a_town_center_in_rx_is_red() -> None:
    lot, edges = _corner()
    kind, why = pdx.corner_feature(READING, "RX", 25.0, lot, edges, TOWN)
    assert kind == "red"
    assert "33.420.txt#L337-L341" in why and pdx.DESIGN_CORNER_RULING in why and "Hollywood" in why


def test_cx_is_red_only_where_every_street_line_reads_no_setback() -> None:
    lot, edges = _corner(clear=True)
    assert pdx.corner_feature(READING, "CX", 25.0, lot, edges, TOWN)[0] == "red"
    lot, edges = _corner(clear=False)
    kind, why = pdx.corner_feature(READING, "CX", 25.0, lot, edges, TOWN)
    assert kind == "hold" and "33.130.215.B.1" in why


@pytest.mark.parametrize(
    "centers, zone, want",
    [
        # The outline cuts the lot: held.
        ([(box(-1000, -1000, 50, 1000), "Hollywood", "Town Center")], "RX", "hold"),
        # A center type the code may mean: held.
        ([(box(-1000, -1000, 1000, 1000), "Hayden Island", "Neighborhood Status")], "RX", "hold"),
        # EX: the overlay taken, not read.
        (TOWN, "EX", "hold"),
        # A regional center is not a neighborhood or town center.
        ([(box(-1000, -1000, 1000, 1000), "Gateway Regional Center", "Regional Center")], "RX", None),
        # A tenth or less inside is outside.
        ([(box(-1000, -1000, 5, 1000), "Hollywood", "Town Center")], "RX", None),
        # Off the design standards track: no RX/EX/CX.
        (TOWN, "CM2", None),
    ],
)
def test_where_c1_may_reach_the_lot_it_is_held_and_where_it_cannot_nothing(centers, zone, want) -> None:
    lot, edges = _corner()
    got = pdx.corner_feature(READING, zone, 25.0, lot, edges, centers)
    assert (got[0] if got else None) == want


def test_not_a_corner_the_central_city_or_over_75_ft_asks_nothing_of_c1() -> None:
    lot, edges = _corner(streets=1)
    assert pdx.corner_feature(READING, "RX", 25.0, lot, edges, TOWN) is None
    lot, edges = _corner()
    assert pdx.corner_feature(dataclasses.replace(READING, pattern_areas=(pdx.CENTRAL_CITY,)), "RX", 25.0, lot, edges, TOWN) is None
    assert pdx.corner_feature(READING, "RX", 80.0, lot, edges, TOWN) is None
    # No edges at all: the corner is not read, so held.
    assert pdx.corner_feature(READING, "RX", 25.0, lot, None, TOWN)[0] == "hold"


def test_checked_makes_the_red_a_bind_and_the_hold_a_yellow_flag(ended, monkeypatch) -> None:  # noqa: F811
    _, s = ended
    monkeypatch.setattr(pdx, "corner_feature", lambda *a, **k: ("red", "C1 corner, RED"))
    got = pdx.checked(s, READING, on=date(2026, 12, 7))
    for x in (got.screening, got.signed):
        assert x.triage is Triage.red
        assert any(b.check == pdx.DESIGN_CORNER_CHECK for b in x.binds)
        assert pdx.DESIGN_CORNER_REASON in x.reasons
    monkeypatch.setattr(pdx, "corner_feature", lambda *a, **k: ("hold", "C1 may reach"))
    got = pdx.checked(s, READING, on=date(2026, 12, 7))
    for x in (got.screening, got.signed):
        assert x.triage is Triage.yellow
        assert any(f.code == pdx.DESIGN_CORNER_FLAG for f in x.flags)
    assert pdx.checked(got, READING, on=date(2026, 12, 7)) == got


def test_the_centers_layer_is_the_citys_adopted_boundaries() -> None:
    import json

    raw = json.loads((AREAS_ROOT / pdx.CENTERS_FILE).read_text(encoding="utf-8"))
    assert "Adopted Centers" in raw["source"]["layer"] and raw["source"]["count"] == len(raw["features"])
    kinds = {f["properties"]["TYPE"] for f in raw["features"]}
    assert pdx.CENTER_TYPES <= kinds
    assert {f["properties"]["NAME"] for f in raw["features"] if f["properties"]["TYPE"] == "Town Center"} >= {
        "Hollywood",
        "St. Johns",
        "Lents",
    }
