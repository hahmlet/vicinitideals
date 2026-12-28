"""A drive lane through the street setback Portland bars access through
(33.130.215.B.1.b(1); FOLLOWUPS 222, the 2026-11-27 green check's CM2/CE
corner can't-tell).

"Vehicle access is not allowed through the setback unless the local service
street facing the residential zone is the only frontage for the site"
(``portland/33.130/33.130.215.txt#L23``). The contracts:

* a GREEN CM2 corner lot whose drawn lane crosses a street line not read clear
  across the street is YELLOW with ACCESS-STREET-SETBACK, never RED;
* the same lane across a line read clear is untouched;
* an interior lot (one frontage) is untouched -- the only-frontage exception;
* CR and CM1 (where the setback does not apply) and other cities are untouched;
* a RED lot stays RED; nothing moves toward GREEN.
"""

from __future__ import annotations

import dataclasses

import pytest

pytest.importorskip("shapely")

from flats.geom import access_setback  # noqa: E402
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.tests.test_plan_on_lot import _box, _green, _with  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

PDX = "or/multnomah/portland"


def _edge(x1, y1, x2, y2, cls, *, clear=False):
    length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    return Edge(x1, y1, x2, y2, length, bearing_deg(x1, y1, x2, y2), cls, across_clear=clear)


def _lot(*, corner: bool, south_clear: bool = False, east_clear: bool = False) -> LotEdges:
    """A 100 x 100 lot on a street along its south line; on a street along
    its east line too when ``corner``."""
    east = EdgeClass.front if corner else EdgeClass.side
    edges = (
        _edge(0, 0, 100, 0, EdgeClass.front, clear=south_clear),
        _edge(100, 0, 100, 100, east, clear=east_clear and corner),
        _edge(100, 100, 0, 100, EdgeClass.rear),
        _edge(0, 100, 0, 0, EdgeClass.side),
    )
    bearings = (90.0, 0.0) if corner else (90.0,)
    return LotEdges(Tier.corner if corner else Tier.clean, edges, bearings, 100.0, 1.0)


#: A 12 ft lane off the south street, 10 ft in from the west line.
LANE = _box(10, 0, 22, 60)


def _on(s, edges: LotEdges, *, zone: str = "CM2", layer: str = PDX, lane=LANE):
    lot = dataclasses.replace(s.lot, zone=zone, layer_id=layer)
    return dataclasses.replace(_with(s, lane=lane), lot=lot, street_edges=edges)


def flags(s):
    return [f for f in s.signed.flags if f.code == access_setback.FLAG]


def test_the_yaml_holds_the_printed_figure_and_zones() -> None:
    place = access_setback.load()[PDX]
    assert place.depth_ft == 5
    assert place.zones == frozenset({"CM2", "CM3", "CE", "CX"})


def test_cm2_corner_lane_across_an_unread_line_is_yellow(corpus, policies) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    got = access_setback.checked(_on(s, _lot(corner=True)))

    (flag,) = flags(got)
    assert "33.130.215.txt" in flag.source
    assert got.signed.colour is flag_plan.Colour.yellow
    assert got.screening.triage is Triage.yellow
    assert access_setback.REASON in got.signed.reasons
    # Once only.
    assert len(flags(access_setback.checked(got))) == 1


@pytest.mark.parametrize("zone", ["CM3", "CE", "CX", "CM2d"])
def test_every_listed_zone_is_held(corpus, policies, zone) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    assert flags(access_setback.checked(_on(s, _lot(corner=True), zone=zone)))


def test_a_lane_across_a_line_read_clear_is_untouched(corpus, policies) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    # The east line still faces a residential zone, but the lane is 78 ft off it.
    s = _on(s, _lot(corner=True, south_clear=True))
    assert access_setback.checked(s) is s


def test_a_lane_running_inside_the_other_street_setback_is_held(corpus, policies) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    # Enters off the clear south street, but runs 3 ft off the east line.
    s = _on(s, _lot(corner=True, south_clear=True), lane=_box(85, 0, 97, 60))
    assert flags(access_setback.checked(s))


def test_an_interior_lot_is_untouched(corpus, policies) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    s = _on(s, _lot(corner=False))
    assert access_setback.checked(s) is s


@pytest.mark.parametrize(("zone", "layer"), [("CR", PDX), ("CM1", PDX), ("RM2", PDX), ("CM2", "or/clackamas/gladstone")])
def test_unlisted_zones_and_places_are_untouched(corpus, policies, zone, layer) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    s = _on(s, _lot(corner=True), zone=zone, layer=layer)
    assert access_setback.checked(s) is s


def test_the_reason_has_words_and_the_flag_is_declared() -> None:
    import yaml

    from app.api.routers.ui_flats import _REASON_WORDS

    assert access_setback.REASON in _REASON_WORDS
    declared = yaml.safe_load(
        (access_setback.CONFIG.parent / "flags.yaml").read_text(encoding="utf-8")
    )
    text = str(declared)
    assert access_setback.FLAG in text and access_setback.REASON in text


def test_a_red_lot_stays_red_with_the_flag(corpus, policies) -> None:  # noqa: F811
    _, s = _green(corpus, policies)

    def red(x):
        return dataclasses.replace(x, triage=Triage.red)

    s = dataclasses.replace(s, screening=red(s.screening), signed=red(s.signed))
    got = access_setback.checked(_on(s, _lot(corner=True)))
    assert got.signed.triage is Triage.red
    assert len(flags(got)) == 1


# --- the screen's hold, lifted on the drawn lane (holds-pdx 2026-12-05) -----
#
# The screen holds a lot with two streets not all read clear across, because
# it cannot say which street line the drive crosses
# (MEASURE-DRIVE-SETBACK-STREET). The drawn lane is the drive the plan uses:
# measured clear of every barred street line, the hold is lifted; within the
# setback of one, it stays (and the drawn check flags it).


def _held(corpus, policies, edges: LotEdges, *, lane=LANE, zone: str = "CM2"):  # noqa: F811
    from flats.ingest.quadfit import _if_signed, screen
    from flats.tests.test_driveway_share_and_walk import DESIGN, fit, rules

    from flats.score.paper import court_across

    _, s = _green(corpus, policies)
    zone_rules = rules(driveway_street_setback_barred=True)
    facts = dataclasses.replace(
        s.facts, corner=True, street_lines_ft=(100.0, 100.0), streets_across_clear=False
    )
    shape = fit(court_across(DESIGN, zone_rules, corner=True).lane_ft)
    policy, relief = policies
    result = screen(zone_rules, facts, DESIGN, shape, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        zone_rules, facts, DESIGN, shape, result, policy=policy, relief=relief, config=s.config
    )
    s = dataclasses.replace(
        s, rules=zone_rules, facts=facts, design=DESIGN, fit=shape, screening=result, signed=shadow
    )
    return _on(s, edges, zone=zone, lane=lane)


def _drive_flags(s):
    return [f for f in s.signed.flags if f.code == "MEASURE-DRIVE-SETBACK-STREET"]


def test_a_drawn_lane_clear_of_every_barred_line_lifts_the_hold(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import drive_setback_checked
    from flats.score.screen import DRIVE_SETBACK_CHECK

    policy, relief = policies
    # Off the south street, read clear across; 78 ft off the east line.
    s = _held(corpus, policies, _lot(corner=True, south_clear=True))
    assert _drive_flags(s) and DRIVE_SETBACK_CHECK in s.screening.unchecked
    got = drive_setback_checked(s, policy=policy, relief=relief)
    assert got.facts.drive_setback_lane_clear is True
    assert DRIVE_SETBACK_CHECK not in got.screening.unchecked
    assert not _drive_flags(got)
    # And the drawn check agrees: nothing to flag.
    assert not flags(access_setback.checked(got))


def test_a_drawn_lane_in_a_barred_setback_keeps_the_hold(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import drive_setback_checked

    policy, relief = policies
    # Off the south street, not read clear across.
    s = _held(corpus, policies, _lot(corner=True))
    assert drive_setback_checked(s, policy=policy, relief=relief) is s
    # Off the clear street, but running 3 ft off the east line.
    s = _held(corpus, policies, _lot(corner=True, south_clear=True), lane=_box(85, 0, 97, 60))
    assert drive_setback_checked(s, policy=policy, relief=relief) is s


def test_no_lane_or_an_unlisted_zone_keeps_the_hold(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import drive_setback_checked

    policy, relief = policies
    s = _held(corpus, policies, _lot(corner=True, south_clear=True))
    no_lane = dataclasses.replace(s, drawing={**s.drawing, "lane": None})
    assert drive_setback_checked(no_lane, policy=policy, relief=relief) is no_lane
    cm1 = _held(corpus, policies, _lot(corner=True, south_clear=True), zone="CM1")
    assert drive_setback_checked(cm1, policy=policy, relief=relief) is cm1


def test_a_court_on_a_barred_street_line_keeps_the_hold(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import drive_setback_checked

    policy, relief = policies
    # The lane is clear, but the court runs to within 2 ft of the east line,
    # which is not read clear across: the hold stays.
    s = _held(corpus, policies, _lot(corner=True, south_clear=True))
    near = dataclasses.replace(s, drawing={**s.drawing, "court": _box(10, 60, 98, 90)})
    assert drive_setback_checked(near, policy=policy, relief=relief) is near
    # A court well inside the lot does not.
    far = dataclasses.replace(s, drawing={**s.drawing, "court": _box(10, 60, 60, 90)})
    assert drive_setback_checked(far, policy=policy, relief=relief).facts.drive_setback_lane_clear


def test_a_lane_drawn_short_of_its_unread_street_keeps_the_hold(corpus, policies) -> None:  # noqa: F811
    """rel17 second pack 2026-12-05: the drawn lane stops at the setback line,
    so a lane 5 ft off an unread street measured "clear" of the 5 ft setback
    the drive has to cross to reach it. The street the lane is fed from must
    be read clear across (or be an alley) before the hold lifts."""
    from flats.ingest.quadfit import drive_setback_checked

    policy, relief = policies
    short = _box(10, 5, 22, 60)
    s = _held(corpus, policies, _lot(corner=True), lane=short)
    assert drive_setback_checked(s, policy=policy, relief=relief) is s
    # Fed from the street read clear across, the same lane lifts it.
    s = _held(corpus, policies, _lot(corner=True, south_clear=True), lane=short)
    assert drive_setback_checked(s, policy=policy, relief=relief).facts.drive_setback_lane_clear


# No lane drawn (pdx-measure-leftovers 2026-12-09): a court beside the
# building is its own drive in from the street. The drive run from the
# street to the court is measured against the barred lines, with the court.


def _beside(corpus, policies, edges: LotEdges, court):  # noqa: F811
    """``_held`` on a 100 x 100 lot polygon, with the building on the south
    street and a court beside it, no lane."""
    import shapely

    s = _held(corpus, policies, edges)
    lot = dataclasses.replace(s.lot, lot_geom=shapely.box(0, 0, 100, 100))
    drawing = {**s.drawing, "building": _box(40, 10, 65, 90), "lane": None, "court": court}
    return dataclasses.replace(s, lot=lot, drawing=drawing)


def test_a_beside_court_off_a_street_read_clear_lifts_the_hold(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import drive_setback_checked

    policy, relief = policies
    # Court 20 ft wide beside the building, from the south street's 10 ft
    # setback back; the drive runs out to the south line, read clear across,
    # and stays 60 ft off the unread east line.
    s = _beside(corpus, policies, _lot(corner=True, south_clear=True), _box(15, 10, 35, 70))
    got = drive_setback_checked(s, policy=policy, relief=relief)
    assert got.facts.drive_setback_lane_clear is True
    assert not _drive_flags(got)


def test_a_beside_court_off_an_unread_street_keeps_the_hold(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import drive_setback_checked

    policy, relief = policies
    # The drive meets the south line, not read clear across.
    s = _beside(corpus, policies, _lot(corner=True), _box(15, 10, 35, 70))
    assert drive_setback_checked(s, policy=policy, relief=relief) is s
    # Off the clear street, but the court runs within 3 ft of the east line.
    s = _beside(corpus, policies, _lot(corner=True, south_clear=True), _box(70, 10, 97, 70))
    assert drive_setback_checked(s, policy=policy, relief=relief) is s


def test_no_lane_and_no_court_keeps_the_hold(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import drive_setback_checked

    policy, relief = policies
    s = _beside(corpus, policies, _lot(corner=True, south_clear=True), None)
    assert drive_setback_checked(s, policy=policy, relief=relief) is s
    # No lot shape to draw the drive on: nothing measured, held.
    s = _beside(corpus, policies, _lot(corner=True, south_clear=True), _box(15, 10, 35, 70))
    s = dataclasses.replace(s, lot=dataclasses.replace(s.lot, lot_geom=None))
    assert drive_setback_checked(s, policy=policy, relief=relief) is s


# --- the street's class and the transit-street exception (pdx-corner-reads) --
#
# 33.130.215.B.1.b reaches a line "across a local service street" and "The
# setbacks do not apply ... on or within 100 feet of a transit street" (L19-L20).
# 33.910.030: a Local Service Street is a Local Service Traffic Street in the
# TSP (#L995-L996); a Street is a right-of-way (#L1010). The TSP traffic rank
# (street_class_portland: LS 0, higher above) and the transit map read both.

PLACE = access_setback.place_for(PDX, "CM2")


def _p(ring):
    from shapely.geometry import Polygon

    return Polygon(ring)


LANE_P = _p(LANE)


def _ranked(*, south_rank=None, east_rank=None) -> LotEdges:
    lot = _lot(corner=True)
    south, east, *rest = lot.edges
    return dataclasses.replace(
        lot,
        edges=(
            dataclasses.replace(south, street_rank=south_rank),
            dataclasses.replace(east, street_rank=east_rank),
            *rest,
        ),
    )


def _transit_east(monkeypatch, code: str = "TA") -> None:
    """The east street (x = 100) is on the transit map as ``code``."""
    from shapely.geometry import LineString

    from flats.geom import pdx_transit as pt
    from flats.tests.test_pdx_transit import _map

    tm = _map((LineString([(120, -400), (120, 500)]), "NE TEST AVE", code))
    monkeypatch.setattr(pt, "front_max_map", lambda j: (tm, pt.NO_DISTRICTS) if j == "portland" else None)


def test_the_yaml_holds_the_two_readings() -> None:
    assert PLACE is not None
    assert PLACE.local_rank == 0
    assert PLACE.transit_ft == 100
    assert PLACE.transit_map == "portland"
    from pathlib import Path

    docs = Path(access_setback.__file__).resolve().parents[1] / "provenance" / "docs"
    defs = (docs / "or/multnomah/portland/33.910/33.910.030.txt").read_text(encoding="utf-8").splitlines()
    assert "A street that is a Local Service Traffic Street" in defs[985]
    assert defs[997].strip().startswith("•    Street. A right-of-way")
    setbacks = (docs / "or/multnomah/portland/33.130/33.130.215.txt").read_text(encoding="utf-8").splitlines()
    assert "or on or within 100 feet of a transit street" in setbacks[19]


def test_a_street_ranked_above_local_service_carries_no_bar() -> None:
    lot = _ranked(south_rank=1)
    south = lot.edges[0]
    assert access_setback.unbarred(south, PLACE)
    assert not access_setback.barred_lines(lot, LANE_P, 5.0, PLACE)
    # Local Service, or unranked, keeps it; and without the place, as before.
    assert access_setback.barred_lines(_ranked(south_rank=0), LANE_P, 5.0, PLACE)
    assert access_setback.barred_lines(_ranked(), LANE_P, 5.0, PLACE)
    assert access_setback.barred_lines(lot, LANE_P, 5.0)


def test_every_street_ranked_or_clear_lifts_the_screens_hold() -> None:
    from flats.ingest.quadfit import streets_across_clear

    assert streets_across_clear(_ranked(south_rank=1, east_rank=2), PDX, "CM2")
    assert not streets_across_clear(_ranked(south_rank=1, east_rank=0), PDX, "CM2")
    assert not streets_across_clear(_ranked(south_rank=1), PDX, "CM2")
    # Another place reads no rank.
    assert not streets_across_clear(_ranked(south_rank=1, east_rank=2), "or/multnomah/gresham", "CM2")


def test_a_crossing_within_100_ft_of_the_lots_transit_street_is_free(monkeypatch) -> None:
    _transit_east(monkeypatch)
    lot = _lot(corner=True)
    # The lane crosses the south line 78 to 90 ft from the east line.
    assert not access_setback.barred_lines(lot, LANE_P, 5.0, PLACE)
    # The east line itself is on the transit street: within 0 ft.
    assert not access_setback.barred_lines(lot, _p(_box(80, 0, 97, 60)), 5.0, PLACE)
    # The entry: the lane stops 5 ft short of the south line.
    short = _box(10, 5, 22, 60)
    assert access_setback.entry_clear(lot, _p(short), lot.edges[0], PLACE)


def test_a_crossing_past_100_ft_of_the_transit_street_stays_barred(monkeypatch) -> None:
    _transit_east(monkeypatch)
    wide = LotEdges(
        Tier.corner,
        (
            _edge(0, 0, 200, 0, EdgeClass.front),
            _edge(200, 0, 200, 100, EdgeClass.front),
            _edge(200, 100, 0, 100, EdgeClass.rear),
            _edge(0, 100, 0, 0, EdgeClass.side),
        ),
        (90.0, 0.0),
        300.0,
        1.0,
    )
    # The transit street now runs along x = 200; the lane is 178-190 ft off it.
    from shapely.geometry import LineString

    from flats.geom import pdx_transit as pt
    from flats.tests.test_pdx_transit import _map

    tm = _map((LineString([(220, -400), (220, 500)]), "NE TEST AVE", "TA"))
    monkeypatch.setattr(pt, "front_max_map", lambda j: (tm, pt.NO_DISTRICTS))
    assert access_setback.barred_lines(wide, LANE_P, 5.0, PLACE)
    assert not access_setback.entry_clear(wide, _p(_box(10, 5, 22, 60)), wide.edges[0], PLACE)
    # A lane straddling the 100 ft line is barred too: every point must be in.
    assert access_setback.barred_lines(wide, _p(_box(95, 0, 107, 60)), 5.0, PLACE)
    assert not access_setback.barred_lines(wide, _p(_box(105, 0, 117, 60)), 5.0, PLACE)


def test_a_regional_transitway_alone_frees_nothing(monkeypatch) -> None:
    # 33.910.030 #L1017: a Regional Transitway counts only where it is not
    # also a Regional Trafficway, which the map does not say.
    _transit_east(monkeypatch, code="RT")
    assert access_setback.barred_lines(_lot(corner=True), LANE_P, 5.0, PLACE)


def test_the_hold_lifts_on_a_lane_near_the_transit_street(corpus, policies, monkeypatch) -> None:  # noqa: F811
    from flats.ingest.quadfit import drive_setback_checked

    _transit_east(monkeypatch)
    policy, relief = policies
    s = _held(corpus, policies, _lot(corner=True), lane=_box(10, 5, 22, 60))
    got = drive_setback_checked(s, policy=policy, relief=relief)
    assert got.facts.drive_setback_lane_clear is True
    assert not _drive_flags(got)
    assert not flags(access_setback.checked(got))


def test_a_footpath_is_never_cleared_as_a_busier_street() -> None:
    """Its rank stands above every class, but it is not a street the city's
    map ranks above Local Service: the yard across from housing is owed."""
    from flats.geom.edges import FOOT_RANK

    place = access_setback.load()[PDX]
    e = _edge(0, 0, 100, 0, EdgeClass.front)
    assert place.local_rank is not None
    assert access_setback.unbarred(dataclasses.replace(e, street_rank=place.local_rank + 1), place)
    assert not access_setback.unbarred(dataclasses.replace(e, street_rank=FOOT_RANK), place)
