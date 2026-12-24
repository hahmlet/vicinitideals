"""A drive lane's gap to a lot line, against Beaverton S12's 3 or 6 ft
(FOLLOWUPS 201 add-on G).

fg4-rate-B lot 41, 1S112CC06300 (Beaverton RMC, interior, about 99.9 ft
wide): the lane was drawn about 1 ft off the east line, GREEN on run 128.
BDC Table 60.05.60.2 S12: "driveways may be located as close as 3 or 6 feet
from property lines depending on sidewalk type classified by the EDM"
(``beaverton/60.05/60.05.60.txt#L397-L399``); the sidewalk type is not held.
The contracts:

* a plan whose drawn lane clears 6 ft is untouched;
* a GREEN plan that would clear it only slid away from the line, as far as its
  building's side setback and its court allow, is YELLOW: no placement was
  found that draws it (FOLLOWUPS 319). Never RED on that alone;
* one that clears only 3 ft is YELLOW with ACCESS-DRIVEWAY-SIDEWALK-TYPE;
* one that misses 3 ft too, with the slide measured, is RED (DRIVEWAY_LOT_LINE);
  with no slide measured it is YELLOW, never RED;
* outside RMA / RMB / RMC / CM-RM in Beaverton nothing is asked.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

shapely = pytest.importorskip("shapely")

from flats.geom import driveway_lot_line as dll  # noqa: E402
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg  # noqa: E402
from flats.ingest.quadfit import DRIVEWAY_LOT_LINE_FLAG, DRIVEWAY_SIDEWALK, driveway_lot_line_checked  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import (  # noqa: E402
    CLOSER_LOOK_DRIVEWAY_LOT_LINE,
    CLOSER_LOOK_DRIVEWAY_SIDEWALK,
    DRIVEWAY_LOT_LINE,
    Triage,
)
from flats.tests.test_plan_on_lot import _green  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

STORE = Path(__file__).resolve().parents[1] / "provenance" / "docs"


def _edge(x1, y1, x2, y2, cls):
    length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    return Edge(x1, y1, x2, y2, length, bearing_deg(x1, y1, x2, y2), cls)


def _lot(*, west: bool = True) -> LotEdges:
    """100 x 150, street along the south; ``west`` False drops the west line
    (nothing opposite the east line to slide toward)."""
    edges = [
        _edge(0, 0, 100, 0, EdgeClass.front),
        _edge(100, 0, 100, 150, EdgeClass.side),
        _edge(100, 150, 0, 150, EdgeClass.rear),
    ]
    if west:
        edges.append(_edge(0, 150, 0, 0, EdgeClass.side))
    return LotEdges(Tier.clean, tuple(edges), (90.0,), 100.0, 1.0)


def _plan(building_x0: float, lane_x0: float):
    building = shapely.box(building_x0, 20, building_x0 + 80, 45)
    lane = shapely.box(lane_x0, 0, lane_x0 + 9, 60)
    court = shapely.box(building_x0, 60, lane_x0 + 9, 120)
    return building, lane, court


def test_the_figures_are_the_code_s_printed_ones() -> None:
    place = dll.place_for("or/washington/beaverton", "RMC")
    assert place is not None and place.figures_ft == (3.0, 6.0)
    path, lines = place.quote.split("#L")
    text = (STORE / path).read_text(encoding="utf-8").splitlines()
    first, last = (int(n) for n in lines.split("-L"))
    said = " ".join(text[first - 1 : last])
    assert "as close as 3 or 6 feet from property lines depending on sidewalk type" in said
    assert dll.place_for("or/washington/beaverton", "R5") is None
    assert dll.place_for("or/washington/hillsboro", "RMC") is None


def test_the_gap_and_the_slide_are_measured() -> None:
    building, lane, court = _plan(10, 91)  # lane 0 ft off east, room 5 ft west
    gap = dll.measure(_lot(), lane, building, court, building_clear_ft=5, court_clear_ft=5)
    assert gap is not None
    assert gap.drawn_ft == pytest.approx(0.0)
    assert gap.reach_ft == pytest.approx(5.0)
    # Nothing opposite: the slide is not measured.
    gap = dll.measure(_lot(west=False), lane, building, court, building_clear_ft=5, court_clear_ft=5)
    assert gap is not None and gap.reach_ft is None


def _beaverton(
    corpus,  # noqa: F811
    policies,  # noqa: F811
    building_x0: float,
    lane_x0: float,
    *,
    west: bool = True,
    zone="RMC",
    layer="or/washington/beaverton",
    edges: LotEdges | None = None,
):
    _, s = _green(corpus, policies)
    some = next(iter(s.rules.values.values()))
    side = dataclasses.replace(some, name="setback_side_ft", value=5.0)
    rules = dataclasses.replace(s.rules, values={**s.rules.values, "setback_side_ft": side})
    lot = dataclasses.replace(s.lot, layer_id=layer, zone=zone, edges=edges or _lot(west=west))
    building, lane, court = _plan(building_x0, lane_x0)

    def ring(g):
        return [list(p) for p in g.exterior.coords]

    drawing = {**(s.drawing or {}), "fits": True, "building": ring(building), "lane": ring(lane), "court": ring(court)}
    return dataclasses.replace(s, lot=lot, rules=rules, drawing=drawing)


def flags(s):
    return [f.code for f in s.signed.flags if f.code == DRIVEWAY_SIDEWALK]


def _undrawn(s, code):
    """The answer on ``s``, GREEN but for a gap only a slide gives: YELLOW on
    ``code``, marked, never RED."""
    assert s.signed.triage is Triage.green
    got = driveway_lot_line_checked(s)
    assert got.gap_undrawn and got.drawing == s.drawing
    for x in (got.signed, got.screening):
        assert x.triage is Triage.yellow and x.colour.value == "yellow"
        assert DRIVEWAY_LOT_LINE not in x.reasons
        assert DRIVEWAY_LOT_LINE not in [b.check for b in x.binds]
    held = [f for f in got.signed.flags if f.code in (DRIVEWAY_LOT_LINE_FLAG, DRIVEWAY_SIDEWALK)]
    assert [f.code for f in held] == [code]
    assert "no placement that draws it further off passes every other check" in held[0].source
    return got


def test_a_plan_drawn_six_feet_off_is_untouched(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 5, 85)  # 6 ft drawn, no room
    assert driveway_lot_line_checked(s) is s


def test_a_slide_to_six_feet_no_plan_draws_is_yellow(corpus, policies) -> None:  # noqa: F811
    # Beaverton's own miss is RED; one the lot has room for is not a miss.
    _undrawn(_beaverton(corpus, policies, 10, 90), DRIVEWAY_LOT_LINE_FLAG)  # 1 ft drawn, 5 ft room: 6
    _undrawn(_beaverton(corpus, policies, 10, 87), DRIVEWAY_SIDEWALK)  # 4 ft drawn: clears 3


def test_the_hold_left_for_the_end_marks_the_plan_and_no_more(corpus, policies) -> None:  # noqa: F811
    from flats.ingest import quadfit as q

    s = _beaverton(corpus, policies, 10, 90)
    with q.gap_hold_waits():
        got = driveway_lot_line_checked(s)
    assert got.gap_undrawn and got.signed is s.signed and got.screening is s.screening
    # Read outside, it is the YELLOW it always was: the mark alone lifts nothing.
    _undrawn(got, DRIVEWAY_LOT_LINE_FLAG)
    # A real miss is not waited for.
    with q.gap_hold_waits():
        assert driveway_lot_line_checked(_beaverton(corpus, policies, 5, 90)).signed.triage is Triage.red


def test_a_plan_not_green_keeps_its_slide(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 10, 90)
    held = flag_plan.Flag("FOUNDATION-NEAR-CAP", flag_plan.LOT, "FOUNDATION_NEAR_CAP", source="x")
    views = {k: dataclasses.replace(getattr(s, k), triage=Triage.yellow, flags=(held,)) for k in ("signed", "screening")}
    s = dataclasses.replace(s, **views)
    assert driveway_lot_line_checked(s) is s


def test_a_plan_clear_only_at_three_feet_is_yellow(corpus, policies) -> None:  # noqa: F811
    # The rate-B lot: fits by 1.9 ft at 3, misses by 1.1 ft at 6.
    s = _beaverton(corpus, policies, 8.9, 90)  # 1 ft drawn, 3.9 ft room: 4.9
    got = driveway_lot_line_checked(s)
    assert flags(got) == [DRIVEWAY_SIDEWALK]
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert CLOSER_LOOK_DRIVEWAY_SIDEWALK in got.signed.reasons


def test_a_plan_short_of_three_feet_fails(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 5, 90)  # 1 ft drawn, no room
    got = driveway_lot_line_checked(s)
    assert got.signed.triage is Triage.red
    assert DRIVEWAY_LOT_LINE in got.signed.reasons
    assert [b.check for b in got.signed.binds if b.check == DRIVEWAY_LOT_LINE] == [DRIVEWAY_LOT_LINE]


def test_with_no_slide_measured_it_is_yellow_not_red(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 5, 90, west=False)
    got = driveway_lot_line_checked(s)
    assert got.signed.triage is Triage.yellow
    assert flags(got) == [DRIVEWAY_SIDEWALK]


def test_other_zones_are_not_asked(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 5, 90, zone="R5")
    assert driveway_lot_line_checked(s) is s


# --- Gladstone (FOLLOWUPS 205): PWDS 5.0070(D)(5) plus Drawings 503A/503B ---


def test_gladstone_s_figures_are_the_cut_s_5_ft_plus_its_printed_wings() -> None:
    place = dll.place_for("or/clackamas/gladstone", "R-7.2")
    assert place is not None and dll.place_for("or/clackamas/gladstone", "C-2") is place  # every zone
    assert place.figures_ft == (8.0, 11.0)  # 5 + 3' (503A), 5 + 6' (503B)
    assert place.lines == frozenset({"side"}) and place.rear_at_street and place.miss == "yellow"
    path, line = place.quote.split("#L")
    said = (STORE / path).read_text(encoding="utf-8").splitlines()[int(line) - 1]
    assert "Curb cuts shall be a minimum of 5 ft. from the property line, unless a shared driveway is installed" in said
    body = __import__("yaml").safe_load(dll.CONFIG.read_text(encoding="utf-8"))["places"]["or/clackamas/gladstone"]
    assert [(w["value"], w["drawing"], w["page"]) for w in body["wings_ft"]] == [(3, "503A", 54), (6, "503B", 55)]
    text = (STORE / path).read_text(encoding="utf-8").splitlines()
    assert "top of approach wing" in " ".join(text[441:444])  # 5.0070(A), L442-L444
    assert "503A, 503B, 504A and 504B" in text[452]  # 5.0070(C), L453
    # Beaverton is untouched by the new options.
    beav = dll.place_for("or/washington/beaverton", "RMC")
    assert beav is not None and beav.lines == dll.LINES and beav.miss == "red"


def _gladstone(corpus, policies, building_x0, lane_x0, **kw):  # noqa: F811
    return _beaverton(corpus, policies, building_x0, lane_x0, zone="R-7.2", layer="or/clackamas/gladstone", **kw)


def test_gladstone_clear_at_eleven_feet_is_untouched(corpus, policies) -> None:  # noqa: F811
    s = _gladstone(corpus, policies, 5, 80)  # 11 ft drawn
    assert driveway_lot_line_checked(s) is s
    _undrawn(_gladstone(corpus, policies, 10, 85), DRIVEWAY_LOT_LINE_FLAG)  # 6 ft drawn, 5 ft room: 11


def test_gladstone_clear_only_at_eight_feet_is_yellow_on_the_sidewalk_type(corpus, policies) -> None:  # noqa: F811
    s = _gladstone(corpus, policies, 8, 85)  # 6 ft drawn, 3 ft room: 9
    got = driveway_lot_line_checked(s)
    assert flags(got) == [DRIVEWAY_SIDEWALK]
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert CLOSER_LOOK_DRIVEWAY_SIDEWALK in got.signed.reasons


def test_gladstone_short_of_eight_feet_is_yellow_never_red(corpus, policies) -> None:  # noqa: F811
    s = _gladstone(corpus, policies, 5, 90)  # 1 ft drawn, no room: the slide is measured
    got = driveway_lot_line_checked(s)
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert CLOSER_LOOK_DRIVEWAY_LOT_LINE in got.signed.reasons
    assert [f.code for f in got.signed.flags if f.code == DRIVEWAY_LOT_LINE_FLAG] == [DRIVEWAY_LOT_LINE_FLAG]
    assert DRIVEWAY_LOT_LINE not in got.signed.reasons
    assert not [b for b in got.signed.binds if b.check == DRIVEWAY_LOT_LINE]


def test_gladstone_s_miss_never_reads_the_fit_s_tolerance(corpus, policies) -> None:  # noqa: F811
    # rel11: the half-foot tolerance (bvt-drive-side) only ever spares a RED.
    # Gladstone's miss is YELLOW on its own flag whatever the shortfall, so a
    # plan 0.4 ft short of 8 answers the same with the policy as without it.
    policy = policies[0]
    s = _gladstone(corpus, policies, 11.6, 90)  # 1 ft drawn, 6.6 ft room: 7.6
    got = driveway_lot_line_checked(s, policy)
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    held = [f for f in got.signed.flags if f.code == DRIVEWAY_LOT_LINE_FLAG]
    assert len(held) == 1 and "tolerance" not in held[0].source
    assert flags(got) == [] and DRIVEWAY_LOT_LINE not in got.signed.reasons
    assert got.signed == driveway_lot_line_checked(s).signed


def test_gladstone_does_not_measure_an_interior_lot_s_rear_line(corpus, policies) -> None:  # noqa: F811
    # The rear line a foot off the lane is no curb cut's neighbour: with the
    # side lines far, the plan stands.
    edges = LotEdges(
        Tier.clean,
        (
            _edge(0, 0, 100, 0, EdgeClass.front),
            _edge(100, 0, 100, 61, EdgeClass.side),
            _edge(100, 61, 0, 61, EdgeClass.rear),
            _edge(0, 61, 0, 0, EdgeClass.side),
        ),
        (90.0,),
        100.0,
        1.0,
    )
    s = _gladstone(corpus, policies, 5, 40, edges=edges)  # lane 40-49: 40+ ft off each side
    assert driveway_lot_line_checked(s) is s


# --- Oregon City (cards-clack 2026-11-30): OCMC 16.12.035.A note 2 -----------


def test_oregon_city_s_figure_is_the_printed_five_feet_in_every_zone() -> None:
    place = dll.place_for("or/clackamas/oregon-city", "R-5")
    assert place is not None and dll.place_for("or/clackamas/oregon-city", "MUC-2") is place
    assert place.figures_ft == (5.0,) and place.unmeasured == ""
    assert place.lines == frozenset({"side"}) and place.rear_at_street and place.miss == "yellow"
    path, line = place.quote.split("#L")
    said = (STORE / path).read_text(encoding="utf-8").splitlines()[int(line) - 1]
    assert "All driveways, except for shared driveways, shall be placed a minimum of five feet from the property line" in said


def _oregon_city(corpus, policies, building_x0, lane_x0, **kw):  # noqa: F811
    return _beaverton(corpus, policies, building_x0, lane_x0, zone="R-5", layer="or/clackamas/oregon-city", **kw)


def test_oregon_city_clear_at_five_feet_is_untouched(corpus, policies) -> None:  # noqa: F811
    s = _oregon_city(corpus, policies, 6, 86)  # 5 ft drawn
    assert driveway_lot_line_checked(s) is s
    _undrawn(_oregon_city(corpus, policies, 10, 90), DRIVEWAY_LOT_LINE_FLAG)  # 1 ft drawn, 5 ft room: 6


def test_oregon_city_short_of_five_feet_is_yellow_never_red(corpus, policies) -> None:  # noqa: F811
    s = _oregon_city(corpus, policies, 8, 90)  # 1 ft drawn, 3 ft room: 4
    got = driveway_lot_line_checked(s)
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert CLOSER_LOOK_DRIVEWAY_LOT_LINE in got.signed.reasons
    assert DRIVEWAY_LOT_LINE not in got.signed.reasons
    assert flags(got) == []  # one figure: nothing unmeasured picks between two
    said = next(f.source for f in got.signed.flags if f.code == DRIVEWAY_LOT_LINE_FLAG)
    assert "the code asks 5 ft (or/clackamas/oregon-city/16.12/16.12.035.txt#L20)" in said



# --- West Linn PWDS 5.0070(F)(7) (coverage wave 1, cov-clack-a, 2026-12-05) ---


def test_west_linn_s_figure_is_the_cut_s_5_ft_plus_its_drawn_wing() -> None:
    place = dll.place_for("or/clackamas/west-linn", "R-10")
    assert place is not None and dll.place_for("or/clackamas/west-linn", "MU") is place  # every zone
    assert place.figures_ft == (10.0,) and place.unmeasured == ""  # 5 + 5' typ. (RD736)
    assert place.lines == frozenset({"side"}) and place.rear_at_street and place.miss == "yellow"
    path, line = place.quote.split("#L")
    text = (STORE / path).read_text(encoding="utf-8").splitlines()
    assert "Curb cuts shall be a minimum of 5 ft. from the property line, unless a shared driveway is installed" in text[int(line) - 1]
    assert "tops of the driveway wings" in " ".join(text[366:368])  # 5.0070(A), L367-L368
    assert "applicable standard drawings" in text[375]  # 5.0070(C), L376
    body = __import__("yaml").safe_load(dll.CONFIG.read_text(encoding="utf-8"))["places"]["or/clackamas/west-linn"]
    assert [(w["value"], w["drawing"]) for w in body["wings_ft"]] == [(5, "RD736")]
    via, at = body["via"].split("#L")
    assert "the West Linn Public Works Design Standards" in (STORE / via).read_text(encoding="utf-8").splitlines()[int(at) - 1]


def _west_linn(corpus, policies, building_x0, lane_x0, **kw):  # noqa: F811
    return _beaverton(corpus, policies, building_x0, lane_x0, zone="R-10", layer="or/clackamas/west-linn", **kw)


def test_west_linn_clear_at_ten_feet_is_untouched(corpus, policies) -> None:  # noqa: F811
    s = _west_linn(corpus, policies, 6, 81)  # 10 ft drawn
    assert driveway_lot_line_checked(s) is s
    _undrawn(_west_linn(corpus, policies, 10, 85), DRIVEWAY_LOT_LINE_FLAG)  # 6 ft drawn, 5 ft room: 11


def test_west_linn_short_of_ten_feet_is_yellow_never_red(corpus, policies) -> None:  # noqa: F811
    s = _west_linn(corpus, policies, 10, 90)  # 1 ft drawn, 5 ft room: 6
    got = driveway_lot_line_checked(s)
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert CLOSER_LOOK_DRIVEWAY_LOT_LINE in got.signed.reasons
    assert DRIVEWAY_LOT_LINE not in got.signed.reasons
    said = next(f.source for f in got.signed.flags if f.code == DRIVEWAY_LOT_LINE_FLAG)
    assert "the code asks 10 ft (or/clackamas/west-linn/pwds.5-street-requirements.txt#L401)" in said

# --- Milwaukie MMC 12.16.040.B.4 (lane cards-live-clack, 2026-12-10) ------------


MILWAUKIE = "or/clackamas/milwaukie"


def test_milwaukie_prints_five_feet_in_residential_districts_and_ten_elsewhere() -> None:
    res = dll.place_for(MILWAUKIE, "R-MD")
    assert res is not None and dll.place_for(MILWAUKIE, "R-HD") is res
    assert res.figures_ft == (5.0,) and res.lines == frozenset({"side"}) and res.miss == "yellow"
    # "the side property line": a corner lot's rear line is not one (FOLLOWUPS 387).
    assert not res.rear_at_street
    other = dll.place_for(MILWAUKIE, "GMU")
    assert other is not None and other.figures_ft == (10.0,) and other.miss == "yellow"
    assert dll.place_for(MILWAUKIE, "DMU") is other and dll.place_for(MILWAUKIE, "C-G") is other
    path, line = res.quote.split("#L")
    said = (STORE / path).read_text(encoding="utf-8").splitlines()[int(line) - 1]
    assert "at least five (5) feet from the side property line in residential districts" in said
    assert "at least ten (10) feet from the side property line in all other districts" in said
    body = __import__("yaml").safe_load(dll.CONFIG.read_text(encoding="utf-8"))["places"][MILWAUKIE]
    pws, at = body[0]["quote_also"].split("#L")
    a, b = (int(x.lstrip("L")) for x in at.split("-"))
    copy = " ".join((STORE / pws).read_text(encoding="utf-8").splitlines()[a - 1 : b])
    assert "at least 5 feet from the side property line" in copy and "at least 10 feet" in copy


def test_milwaukie_rejects_two_catch_all_entries(tmp_path) -> None:
    bad = tmp_path / "dll.yaml"
    bad.write_text(
        "places:\n  x:\n    - {figures_ft: [5], quote: a#L1}\n    - {figures_ft: [10], quote: a#L1}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="at most one entry"):
        dll.load.__wrapped__(bad)


def test_milwaukie_r_md_short_of_five_feet_is_yellow_never_red(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 8, 90, zone="R-MD", layer=MILWAUKIE)  # 1 ft drawn, 3 ft room: 4
    got = driveway_lot_line_checked(s)
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert CLOSER_LOOK_DRIVEWAY_LOT_LINE in got.signed.reasons and DRIVEWAY_LOT_LINE not in got.signed.reasons
    said = next(f.source for f in got.signed.flags if f.code == DRIVEWAY_LOT_LINE_FLAG)
    assert "the code asks 5 ft (or/clackamas/milwaukie/12.16/12.16.040.txt#L50)" in said


def test_milwaukie_r_md_clear_at_five_feet_is_untouched(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 6, 86, zone="R-MD", layer=MILWAUKIE)  # 5 ft drawn
    assert driveway_lot_line_checked(s) is s
    # 1 ft drawn, 5 ft room: 6
    _undrawn(_beaverton(corpus, policies, 10, 90, zone="R-MD", layer=MILWAUKIE), DRIVEWAY_LOT_LINE_FLAG)


def test_milwaukie_mixed_use_asks_ten_feet(corpus, policies) -> None:  # noqa: F811
    s = _beaverton(corpus, policies, 10, 90, zone="GMU", layer=MILWAUKIE)  # 6 ft: clears 5, not 10
    got = driveway_lot_line_checked(s)
    assert got.signed.triage is Triage.yellow
    said = next(f.source for f in got.signed.flags if f.code == DRIVEWAY_LOT_LINE_FLAG)
    assert "the code asks 10 ft" in said


# --- Clackamas County Standard Drawings D600 / D650 (FOLLOWUPS 354, 2026-12-23) ---


COUNTY = "or/clackamas/_unincorporated"


def test_the_county_s_drawings_keep_a_driveway_two_feet_off_the_line() -> None:
    place = dll.place_for(COUNTY, "R-8.5")
    assert place is not None and dll.place_for(COUNTY, "R-20") is place  # every zone
    # The 2 ft itself: the sheets measure to the driveway, not to its wing.
    assert place.figures_ft == (2.0,) and place.unmeasured == ""
    assert place.lines == frozenset({"side", "rear"}) and place.miss == "yellow"
    body = __import__("yaml").safe_load(dll.CONFIG.read_text(encoding="utf-8"))["places"][COUNTY]

    def said(ref: str) -> str:
        path, at = ref.split("#L")
        a, _, b = at.partition("-L")
        lines = (STORE / path).read_text(encoding="utf-8").splitlines()
        return " ".join(" ".join(lines[int(a) - 1 : int(b or a)]).split())

    assert "SEPARATION OF 2 FT FROM THE" in said(body["quote"])
    assert "NO PORTION OF A DRIVEWAY SHALL BE PERMITTED" in said(body["quote_also"])
    assert "2 FEET OF A PROPERTY LINE" in said(body["quote_also"])
    assert "Standard Drawings D250 through D700" in said(body["via"])
    # The pod's frontage gets a sidewalk, and a sidewalk goes with a curb.
    assert "quadplexes" in said(f"{COUNTY}/1007/1007.04.txt#L15")
    assert "adjacent to a curb" in said(f"{COUNTY}/zdo.202.definitions.txt#L501")


def _county(corpus, policies, building_x0, lane_x0, **kw):  # noqa: F811
    return _beaverton(corpus, policies, building_x0, lane_x0, zone="R-8.5", layer=COUNTY, **kw)


def test_the_county_s_two_feet_clear_is_untouched(corpus, policies) -> None:  # noqa: F811
    s = _county(corpus, policies, 6, 89)  # 2 ft drawn
    assert driveway_lot_line_checked(s) is s
    # Half a foot drawn with room to slide: not GREEN as it is drawn.
    _undrawn(_county(corpus, policies, 10, 90.5), DRIVEWAY_LOT_LINE_FLAG)


def test_short_of_the_county_s_two_feet_is_yellow_never_red(corpus, policies) -> None:  # noqa: F811
    s = _county(corpus, policies, 5.5, 90.5)  # half a foot drawn, half a foot of room
    got = driveway_lot_line_checked(s)
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert CLOSER_LOOK_DRIVEWAY_LOT_LINE in got.signed.reasons and DRIVEWAY_LOT_LINE not in got.signed.reasons
    said = next(f.source for f in got.signed.flags if f.code == DRIVEWAY_LOT_LINE_FLAG)
    assert "the code asks 2 ft (or/clackamas/_unincorporated/roadway.d650.txt#L20-L22)" in said


# --- bvt-drive-side: other placements, the slide's stop, the reason shown ------
#
# rel10 move read (rel10-full-moves.findings.md, findings 1 and 2): 31 Beaverton
# greens and 52 yellows went RED on the one drawn plan, slid; no other placement
# was tried. The plan is now stood elsewhere where another spot keeps the gap
# (``driveway_lot_line_placed``), measured on that drawing, never on a slide.


def test_the_slide_stops_at_the_first_stretch_of_the_far_side() -> None:
    # 99 ft wide for 60 ft, then 115 ft: the building at the front meets the
    # 99 ft stretch first. Slid toward the farthest line it was credited room
    # it does not have (a GREEN the plan could not stand on).
    edges = LotEdges(
        Tier.clean,
        (
            _edge(0, 0, 99, 0, EdgeClass.front),
            _edge(99, 0, 99, 60, EdgeClass.side),
            _edge(99, 60, 115, 60, EdgeClass.side),
            _edge(115, 60, 115, 260, EdgeClass.side),
            _edge(115, 260, 0, 260, EdgeClass.rear),
            _edge(0, 260, 0, 0, EdgeClass.side),
        ),
        (90.0,),
        99.0,
        1.0,
    )
    building = shapely.box(12, 10, 92, 35)
    lane = shapely.box(0, 10, 12, 35)
    court = shapely.box(0, 35, 92, 88)
    gap = dll.measure(edges, lane, building, court, building_clear_ft=5, court_clear_ft=5)
    assert gap is not None
    assert gap.drawn_ft == pytest.approx(0.0)
    assert gap.reach_ft == pytest.approx(2.0)  # 99 - 92 - 5, not 115 - 92 - 5


def _screened(corpus, pts, labels, zone: str = "RMC"):  # noqa: F811
    import json

    from flats.designs.model import load_catalog
    from flats.ingest.quadfit import lot_from_row, screen_lot
    from flats.score import relief, slack
    from flats.tests.test_fire import X0, Y0, bridge_row

    pts = [(X0 + x, Y0 + y) for x, y in pts]
    poly = shapely.Polygon(pts)
    whole = shapely.to_wkb(poly)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    row = bridge_row(
        TLID="1S199AA99999", jurisdiction="beaverton", zone=zone, area_sqft=poly.area,
        lot_depth_ft=max(ys) - min(ys), frontage_ft=max(xs) - min(xs),
        lot_width_ft=max(xs) - min(xs),
        edges_json=json.dumps([[*pts[i], *pts[(i + 1) % len(pts)], labels[i]] for i in range(len(pts))]),
        wkb=whole, lot_wkb=whole,
        # Mid-block on a local street; these tests are not about spacing.
        driveway_spacing="clear",
    )
    lot = lot_from_row(row, corpus.layers)
    (s,) = screen_lot(
        lot, load_catalog().active(), rules=corpus, policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=30.0,
    )
    return s


def _drawn_gap(s) -> float:
    from flats.ingest.quadfit import _driveway_measured

    got = _driveway_measured(s, s.drawing)
    assert got is not None
    return got[1].drawn_ft


def test_a_plan_with_another_spot_that_keeps_six_feet_stands_there(corpus) -> None:  # noqa: F811
    # The front 60 ft is 99 ft wide: there the 80 ft pod, its 12 ft lane and a
    # 5 ft side yard leave 2 ft for the drive (RED on the drawn plan, slid).
    # Behind, 115 ft: the fit's other placements are tried, and the plan
    # stands where its DRAWN lane is 6 ft off the line, every other check kept.
    s = _screened(
        corpus,
        [(0, 0), (99, 0), (99, 60), (115, 60), (115, 260), (0, 260)],
        ["F", "S", "S", "S", "R", "S"],
    )
    assert s.fit.fits
    assert s.signed.colour.value != "red" and s.screening.colour.value != "red"
    assert DRIVEWAY_LOT_LINE not in s.signed.reasons
    assert flags(s) == []
    assert _drawn_gap(s) + 0.1 >= 6.0


def test_a_lot_too_narrow_for_the_drive_either_way_stays_red(corpus, monkeypatch) -> None:  # noqa: F811
    # 99 ft square to the street the whole way: 5 + 80 + 12 leaves 2 ft for the
    # drive on whichever flank it runs; no placement keeps 3. (Turned end-on,
    # the building leaves it room: the test below.)
    from flats.ingest import turned

    monkeypatch.setattr(turned, "TURNED", False)
    s = _screened(corpus, [(0, 0), (99, 0), (99, 220), (0, 220)], ["F", "S", "R", "S"])
    assert s.signed.colour.value == "red"
    assert DRIVEWAY_LOT_LINE in s.signed.reasons
    assert [b.check for b in s.signed.binds if b.check == DRIVEWAY_LOT_LINE] == [DRIVEWAY_LOT_LINE]


def test_that_lot_takes_the_building_turned_end_on(corpus) -> None:  # noqa: F811
    # FOLLOWUPS 279: the same lot with the building the other way round keeps
    # its drive 4 ft off the line: past the 3 ft that fails, short of the
    # 6 ft that is sure, so YELLOW.
    from flats.designs.model import Orientation

    s = _screened(corpus, [(0, 0), (99, 0), (99, 220), (0, 220)], ["F", "S", "R", "S"])
    assert s.fit.orientation is Orientation.depth_facing
    assert s.signed.colour.value == "yellow"
    assert DRIVEWAY_LOT_LINE not in s.signed.reasons
    assert 3.0 <= _drawn_gap(s) < 6.0


def test_a_sideways_plan_lost_on_its_drive_is_shown_red_on_the_drive(corpus) -> None:  # noqa: F811
    # 43 ft wide (1S115CD10900 / 10901, 1S128AB11200): the pod misses facing
    # the street; turned sideways it fits, but its drive keeps about 1 ft. RED
    # either way -- the reason shown is the drive, not the street-facing fit.
    s = _screened(corpus, [(0, 0), (43, 0), (43, 220), (0, 220)], ["F", "S", "R", "S"], zone="RMA")
    assert s.signed.colour.value == "red"
    # 2026-12-11 (rel19 pack): since cards-live-wash (2026-12-10) holds Beaverton's court
    # 6 ft off the side and rear lines, the sideways plan no longer fits a 43 ft lot at all
    # (bisected: fails on flats/cards-live-wash alone), so the RED rests on the fit; where
    # it still fits, the drive is the reason shown.
    assert not s.fit.fits or DRIVEWAY_LOT_LINE in s.signed.reasons


def test_a_miss_of_three_feet_inside_the_fit_s_half_foot_is_yellow(corpus, policies) -> None:  # noqa: F811
    # 2.6 ft at most against 3 (a 100 ft lot the plan needs exactly 100 ft of,
    # drawn on the fit's raster): inside slack.yaml's fit_ft tolerance, REVIEW
    # not RED; never a pass (the 6 ft figure still holds it out of GREEN).
    policy = policies[0]
    assert policy.tolerance_for("fit_ft", "or/washington/beaverton") == pytest.approx(0.5)
    s = _beaverton(corpus, policies, 6.6, 90)  # 1 ft drawn, 1.6 ft room: 2.6
    got = driveway_lot_line_checked(s, policy)
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert flags(got) == [DRIVEWAY_SIDEWALK]
    assert DRIVEWAY_LOT_LINE not in got.signed.reasons
    # Without the policy (the check alone), and past the half foot, still RED.
    assert driveway_lot_line_checked(s).signed.triage is Triage.red
    s = _beaverton(corpus, policies, 6.4, 90)  # 2.4 ft: short by 0.6
    assert driveway_lot_line_checked(s, policy).signed.triage is Triage.red


# --- the drive's run out to the street (FOLLOWUPS 340) ------------------------


def _skewed(corpus, policies, *, lane=True, bend: float | None = None):  # noqa: F811
    """An Oregon City plan whose lane keeps 5 ft off a side line that closes in
    on it toward the street (32E08AB02201), or ``bend``: whose line stands
    square until ``bend`` ft from the street and cuts across the lane there."""
    s = _beaverton(corpus, policies, 10, 85, zone="R-6", layer="or/clackamas/oregon-city")
    side = [(90, 0), (110, 100), (110, 150)] if bend is None else [(70, 0), (110, bend), (110, 150)]
    pts = [(-20, 0), *side, (-20, 150)]
    cls = [EdgeClass.front, EdgeClass.side, EdgeClass.side, EdgeClass.rear, EdgeClass.side]
    edges = LotEdges(
        Tier.clean,
        tuple(_edge(*pts[i], *pts[(i + 1) % len(pts)], c) for i, c in enumerate(cls)),
        (90.0,), 110.0, 1.0,
    )
    lot = dataclasses.replace(s.lot, edges=edges, lot_geom=shapely.Polygon(pts))

    def ring(*b):
        return [list(p) for p in shapely.box(*b).exterior.coords]

    x, y = (88.5, 20) if bend is None else (100.0, 60)
    drawing = {
        "fits": True, "building": ring(x - 92, y, x - 12, y + 25), "court": ring(x - 92, y + 25, x, y + 70),
        "lane": ring(x - 12, y, x, y + 25) if lane else None,
    }
    return dataclasses.replace(s, lot=lot, drawing=drawing, fit=dataclasses.replace(s.fit, angle_deg=0.0), street_edges=None)


def test_the_drive_is_measured_all_the_way_to_the_street(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import _driveway_measured, drive_gap_kept

    s = _skewed(corpus, policies)
    place, gap, reach = _driveway_measured(s, s.drawing)
    # Beside the building the lane is 5.4 ft off; at the street, 1.5.
    lane = shapely.Polygon(s.drawing["lane"])
    assert dll.gap_ft(s.lot.edges, lane, place.lines) == pytest.approx(5.39, abs=0.02)
    assert gap.drawn_ft == pytest.approx(1.5, abs=0.02)
    assert drive_gap_kept(s, s.drawing) is False
    _undrawn(s, DRIVEWAY_LOT_LINE_FLAG)


def test_the_run_out_never_makes_a_plan_red(corpus, policies) -> None:  # noqa: F811
    # Beaverton, whose own miss of 3 ft is RED: the lane clears 5.4 ft and the
    # run out 1.5, so the plan is one to slide, not one that fails.
    s = _skewed(corpus, policies)
    s = dataclasses.replace(s, lot=dataclasses.replace(s.lot, layer_id="or/washington/beaverton", zone="RMC"))
    drawn = {k: v and [[x - 1, y] for x, y in v] if isinstance(v, list) else v for k, v in s.drawing.items()}
    got = driveway_lot_line_checked(dataclasses.replace(s, drawing=drawn))
    assert got.signed.triage is Triage.yellow and not got.signed.binds


def test_a_drive_the_drawing_holds_is_the_one_measured(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import STRIP_ROUTE_KEY, drive_gap_kept

    s = _skewed(corpus, policies)
    ring = [list(p) for p in shapely.box(60, 0, 72, 20).exterior.coords]
    own = {**s.drawing, STRIP_ROUTE_KEY: {"building": s.drawing["building"], "drive": ring}}
    assert drive_gap_kept(s, own) is True
    # A route past a building that has since moved is not this plan's drive.
    assert drive_gap_kept(s, {**own, "building": s.drawing["court"]}) is not True
    assert drive_gap_kept(s, {**s.drawing, "drive": ring}) is True


def test_a_drive_the_line_cuts_off_is_measured_on_its_route(corpus, policies) -> None:  # noqa: F811
    from flats.ingest import quadfit as q

    s = _skewed(corpus, policies, bend=40)
    # No straight run: asked cheaply only the lane is read, asked in full the route.
    assert q._run_out(s, s.drawing, route=False) == ()
    (run,) = q._run_out(s, s.drawing, route=True)
    place = dll.place_for(s.lot.layer_id, s.lot.zone)
    assert q._driveway_measured(s, s.drawing)[1].drawn_ft == pytest.approx(10.0)
    off = dll.gap_ft(s.lot.edges, run, place.lines)
    assert q._driveway_measured(s, s.drawing, route=True)[1].drawn_ft == pytest.approx(min(10.0, off))
    # And one routed at the figure off the line is drawn as the plan's drive.
    got = q._gap_routed(s, place)
    assert got is not None and q.drive_gap_kept(got, got.drawing, route=True) is True
    assert "drive" in q.shown_drawing(got.drawing)
    # Never where the lane itself is the part too near.
    near = {**s.drawing, "lane": [[x + 6, y] for x, y in s.drawing["lane"]]}
    assert q._gap_routed(dataclasses.replace(s, drawing=near), place) is None


def test_a_court_with_no_lane_needs_room_for_one_drive_not_its_whole_band() -> None:
    from flats.fit.front_drive import corridors, straight

    def ring(*b):
        return [list(p) for p in shapely.box(*b).exterior.coords]

    plan = {"fits": True, "building": ring(5, 20, 30, 100), "court": ring(30, 20, 98, 100)}
    lot = shapely.box(0, 0, 100, 150)
    how = {"lines": (), "streets": ((0, 0, 100, 0),), "width_ft": 20.0}
    (band,) = corridors(plan, lot, angle_deg=0.0, **how)
    assert band.bounds == pytest.approx((30, 0, 98, 20), abs=0.1)  # 2 ft off the east line
    runs = straight(plan, lot, angle_deg=0.0, one_drive=True, **how)
    assert all(r.bounds[2] - r.bounds[0] == pytest.approx(20.0) for r in runs)
    assert max(100 - r.bounds[2] for r in runs) == pytest.approx(50.0)
    assert straight(plan, lot, angle_deg=0.0, **how)[0].equals(band)


# --- a corner lot's rear line beside a drive off the side street (FOLLOWUPS 387) ---


def _corner(*, jog: float = 0.0, street: EdgeClass = EdgeClass.street_side) -> LotEdges:
    """100 x 150, streets on the south and the east; the north line is the
    rear one, starting ``jog`` ft down the east side where there is a jog."""
    top = [_edge(100, 0, 100, 150, street), _edge(100, 150, 0, 150, EdgeClass.rear)]
    if jog:
        top = [
            _edge(100, 0, 100, 150 - jog, street), _edge(100, 150 - jog, 96, 150 - jog, EdgeClass.side),
            _edge(96, 150 - jog, 96, 150, EdgeClass.side), _edge(96, 150, 0, 150, EdgeClass.rear),
        ]
    edges = (_edge(0, 0, 100, 0, EdgeClass.front), *top, _edge(0, 150, 0, 0, EdgeClass.side))
    return LotEdges(Tier.corner, edges, (90.0, 0.0), 250.0, 1.0)


def _side_fed(corpus, policies, off_rear: float, layer: str, zone: str, edges: LotEdges | None = None):  # noqa: F811
    """A corner plan whose court opens on the east street by a 12 ft drive
    ``off_rear`` ft from the rear line, no lane beside the building."""
    from flats.ingest import side_drive

    s = _beaverton(corpus, policies, 5, 80, zone=zone, layer=layer, edges=edges or _corner())

    def ring(*b):
        return [list(p) for p in shapely.box(*b).exterior.coords]

    y = 150 - off_rear
    drawing = {
        "fits": True, "building": ring(10, 10, 90, 35), "court": ring(20, y - 45, 70, y), "lane": None,
        side_drive.KEY: ring(70, y - 12, 100, y),
    }
    return dataclasses.replace(s, drawing=drawing, street_edges=None)


@pytest.mark.parametrize(
    ("layer", "zone", "asks"),
    [
        ("or/clackamas/oregon-city", "R-10", 5.0),
        ("or/clackamas/gladstone", "R-7.2", 11.0),
        ("or/clackamas/west-linn", "R-10", 10.0),
    ],
)
def test_a_side_street_drive_keeps_off_a_corner_lot_s_rear_line(corpus, policies, layer, zone, asks) -> None:  # noqa: F811
    # 31E12AD02400: 2.5 ft, GREEN on rel29.
    got = driveway_lot_line_checked(_side_fed(corpus, policies, 2.5, layer, zone))
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    held = [f for f in got.signed.flags if f.code == DRIVEWAY_LOT_LINE_FLAG]
    assert len(held) == 1 and "drive drawn 2.5 ft from a lot line" in held[0].source
    s = _side_fed(corpus, policies, asks, layer, zone)
    assert driveway_lot_line_checked(s) is s


def test_a_short_jog_at_the_corner_hides_no_rear_line() -> None:
    place = dll.place_for("or/clackamas/oregon-city", "R-10")
    streets = ((0, 0, 100, 0), (100, 0, 100, 147))
    drive = shapely.box(60, 133, 95, 148)
    seen = dll.beside_the_drive(_corner(jog=3), place, streets)
    assert dll.gap_ft(seen, drive, place.lines) == pytest.approx(1.0)
    assert [e.cls for e in seen.edges].count(EdgeClass.rear) == 0


def test_a_rear_line_that_meets_no_street_or_is_one_is_left_alone() -> None:
    place = dll.place_for("or/clackamas/oregon-city", "R-10")
    lot = _lot()
    assert dll.beside_the_drive(lot, place, ((0, 0, 100, 0),)) is lot
    # A through lot's far end, named the rear: a street, not a neighbour's line.
    far = _corner()
    assert dll.beside_the_drive(far, place, ((0, 0, 100, 0), (100, 0, 100, 150), (100, 150, 0, 150))) is far
    # Milwaukie's sentence names the side line.
    milwaukie = dll.place_for(MILWAUKIE, "R-MD")
    assert dll.beside_the_drive(far, milwaukie, ((0, 0, 100, 0), (100, 0, 100, 150))) is far


def test_the_rear_line_is_not_measured_in_milwaukie(corpus, policies) -> None:  # noqa: F811
    s = _side_fed(corpus, policies, 2.5, MILWAUKIE, "R-MD")
    assert driveway_lot_line_checked(s) is s
