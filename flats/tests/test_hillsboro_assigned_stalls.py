"""Hillsboro's assigned stalls (12.50.360.A.2; Steph 2026-12-06, rulings.yaml
2026-12-06-hillsboro-assigned-stalls: "Yes, try assigned stalls").

Four stalls each beside their own unit and assigned to it owe only the space
dimensions, so neither the planted strip nor the row-end islands. The screen
tries that layout after the drawn-strip court and keeps it only where the
drawn plan really places every stall against its own unit's stretch of wall
(``flats.geom.assigned_stalls``; "adjacent" is a coordinator call).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("shapely")

import yaml  # noqa: E402

from flats.designs.model import load_catalog  # noqa: E402
from flats.geom.assigned_stalls import ADJACENT_GAP_FT, stalls_adjacent  # noqa: E402
from flats.score import flags as fp  # noqa: E402
from flats.score.screen import PARKING_STALLS_ASSIGNED_RULING  # noqa: E402
from flats.tests.test_strip_question import corpus, screened  # noqa: E402,F401

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
FLAG = "PARKING-STALLS-ASSIGNED"
HB = {"juris": "hillsboro", "zone": "R-7"}


@pytest.fixture(scope="module")
def pod80():
    return load_catalog().latest("pod80x25")


def rect(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


FIGS = {"units": 4, "stalls": 4, "stall_ft": 9.0, "stall_depth_ft": 18.0, "aisle_ft": 24.0, "gap_ft": 5.0}


def behind(court_x0: float = 0.0, court_x1: float = 92.0, court_deep: float = 49.0) -> dict:
    """The 80 x 25 pod across the lot, a lane down its low-x flank and a
    court behind its rear face (the drawing the bridge stores)."""
    return {
        "fits": True,
        "room": rect(6.5, 0.0, 92.0, 30.0),
        "building": rect(12.0, 0.0, 92.0, 25.0),
        "lane": rect(0.0, 0.0, 12.0, 25.0),
        "court": rect(court_x0, 25.0, court_x1, 25.0 + court_deep),
    }


def test_a_court_behind_the_whole_row_parks_each_stall_by_its_unit() -> None:
    assert stalls_adjacent(behind(), **FIGS)


def test_a_packed_court_behind_part_of_the_row_is_not_adjacent() -> None:
    # The row of four packed against the lane covers the first two units only,
    # and nothing the drawing holds lets it spread behind the other two.
    assert not stalls_adjacent(behind(court_x0=0.0, court_x1=48.0), **FIGS)


def test_a_court_too_shallow_for_stall_and_aisle_is_not_adjacent() -> None:
    assert not stalls_adjacent(behind(court_deep=40.0), **FIGS)


def test_a_court_behind_the_end_wall_reaches_one_unit_only() -> None:
    # End-on: the pod runs back from the street and the court stands behind
    # its 25 ft end, beside the last unit alone.
    drawing = {
        "fits": True,
        "room": rect(0.0, 0.0, 40.0, 85.0),
        "building": rect(12.0, 0.0, 37.0, 80.0),
        "lane": rect(0.0, 0.0, 12.0, 80.0),
        "court": rect(0.0, 80.0, 40.0, 129.0),
    }
    assert not stalls_adjacent(drawing, **FIGS)


def test_a_wider_walk_than_the_coordinator_call_is_not_adjacent() -> None:
    assert not stalls_adjacent(behind(), **{**FIGS, "gap_ft": ADJACENT_GAP_FT + 1.0})


def test_the_units_own_steps_may_stand_between_stall_and_wall() -> None:
    # The stair-room pass keeps 7 ft behind the rear wall for the steps
    # (Design.reserving): the stall faces its unit across its own steps,
    # which are not a building; wider than the steps is still too far.
    deep = behind(court_deep=51.0)
    deep["court"] = rect(0.0, 27.0, 92.0, 76.0)
    assert not stalls_adjacent(deep, **{**FIGS, "gap_ft": 7.0})
    assert stalls_adjacent(deep, **{**FIGS, "gap_ft": 7.0}, steps_ft=7.0)
    assert not stalls_adjacent(deep, **{**FIGS, "gap_ft": 8.0}, steps_ft=7.0)


def test_more_stalls_than_a_units_stretch_holds_are_not_adjacent() -> None:
    # Three stalls a unit at 9 ft is 27 ft, past a 20 ft unit's wall.
    assert not stalls_adjacent(behind(), **{**FIGS, "stalls": 12})


@pytest.mark.parametrize("drop", ["court", "building"])
def test_a_drawing_without_court_or_building_is_not_adjacent(drop: str) -> None:
    drawing = behind()
    drawing[drop] = None
    assert not stalls_adjacent(drawing, **FIGS)
    assert not stalls_adjacent(None, **FIGS)


class NoExemption:
    """``rules`` as Hillsboro before Steph's 2026-12-06 answer."""

    def __init__(self, rules) -> None:
        self._rules = rules

    def resolve(self, *args, **kwargs):
        import dataclasses

        got = self._rules.resolve(*args, **kwargs)
        values = {k: v for k, v in got.values.items() if k != "parking_assigned_stalls_exempt"}
        return dataclasses.replace(got, values=values)

    def __getattr__(self, name):
        return getattr(self._rules, name)


def test_hillsboro_holds_the_exemption_on_its_quote(corpus) -> None:  # noqa: F811
    s = screened(corpus, load_catalog().latest("pod80x25"), 110, 155, **HB)
    got = s.rules.values["parking_assigned_stalls_exempt"]
    assert got.value is True
    assert got.prov.quote == "or/washington/hillsboro/12.50/12.50.360.txt#L7-L9"


def test_assigned_stalls_open_a_lot_the_drawn_strip_misses(corpus, pod80) -> None:  # noqa: F811
    # 110 x 155: the drawn-strip court misses by its strip at the rear line;
    # the court spans the whole row, so each stall stands behind its unit.
    held = screened(NoExemption(corpus), pod80, 110, 155, **HB)
    assert [b.check for b in held.signed.binds] == ["fit_ft"]
    s = screened(corpus, pod80, 110, 155, **HB)
    assert s.signed.binds == ()
    assert s.facts.stalls_assigned
    assert FLAG in [f.code for f in s.signed.flags]
    assert fp.colour(s.signed.binds, s.signed.flags) is not fp.Colour.red


def test_assigned_stalls_do_not_rescue_a_plan_that_misses_without_the_strip(corpus, pod80) -> None:  # noqa: F811
    s = screened(corpus, pod80, 110, 150, **HB)
    assert [b.check for b in s.signed.binds] == ["fit_ft"]
    assert not s.facts.stalls_assigned
    assert FLAG not in [f.code for f in s.signed.flags]


def test_the_assigned_stall_flag_is_a_note_below_the_yellow_line() -> None:
    types = yaml.safe_load((ROOT / "flats/config/flags.yaml").read_text(encoding="utf-8"))["types"]
    line = yaml.safe_load((ROOT / "flats/config/colour.yaml").read_text(encoding="utf-8"))["yellow_at_severity"]
    assert types[FLAG]["severity"] < line


def test_the_ruling_is_registered_and_answers_245_q5() -> None:
    rulings = yaml.safe_load((ROOT / "flats/config/rulings.yaml").read_text(encoding="utf-8"))
    entries = rulings if isinstance(rulings, list) else rulings.get("rulings", [])
    (got,) = [r for r in entries if r["id"] == PARKING_STALLS_ASSIGNED_RULING]
    assert got["source"] == "Steph 2026-12-06 (chat, question tool)"
    assert str(got["date"]) == "2026-12-06"
    assert "245 q5" in got["question"]
    assert got["encoded_in"] == ["flats/config/jurisdictions/or/washington/hillsboro.yaml"]


# --- the drawn strip (designed-in places, 2026-12-06) -----------------------

from types import SimpleNamespace  # noqa: E402

from shapely.geometry import box as _box  # noqa: E402

from flats.geom.edges import Edge, EdgeClass  # noqa: E402
from flats.ingest.quadfit import strip_drawn_clear  # noqa: E402


def _edge(x1, y1, x2, y2, cls, **kw) -> Edge:
    import math

    return Edge(
        x1=x1, y1=y1, x2=x2, y2=y2, length_ft=math.dist((x1, y1), (x2, y2)),
        bearing_deg=0.0, cls=cls, **kw,
    )


def _lot_100x150():
    edges = (
        _edge(0, 0, 100, 0, EdgeClass.front, street_rank=0),
        _edge(100, 0, 100, 150, EdgeClass.side),
        _edge(100, 150, 0, 150, EdgeClass.rear),
        _edge(0, 150, 0, 0, EdgeClass.side),
    )
    return SimpleNamespace(edges=SimpleNamespace(edges=edges), lot_geom=_box(0, 0, 100, 150), access=())


def _plan(court_x0: float = 5.0, lane=(88.0, 95.0)) -> SimpleNamespace:
    drawing = {
        "fits": True,
        "room": rect(5.0, 20.0, 95.0, 60.0),
        "building": rect(8.0, 20.0, 88.0, 45.0),
        "lane": rect(lane[0], 20.0, lane[1], 45.0),
        "court": rect(court_x0, 45.0, 95.0, 94.0),
    }
    # 2026-12-06 (rel17 fourth pack): drive-to-side-line's _drive_lines reads
    # the zone's drive width (s.rules, design lane); the drawn lane still sets
    # the width here, so an empty rule set and the pod's 12 ft lane stand in.
    design = SimpleNamespace(parking=SimpleNamespace(parks=True, lane_width_ft=12.0))
    return SimpleNamespace(
        drawing=drawing, design=design, fit=SimpleNamespace(angle_deg=0.0), street_edges=None, rules={}
    )


class _Rules(dict):
    def get(self, name, default=None):
        return super().get(name, default)


STRIP5 = _Rules(parking_lot_line_buffer_ft=5)


def test_a_drawn_plan_clear_of_the_strip_keeps_it() -> None:
    assert strip_drawn_clear(_plan(), _lot_100x150(), STRIP5)


def test_a_court_drawn_inside_the_strip_does_not() -> None:
    assert not strip_drawn_clear(_plan(court_x0=2.0), _lot_100x150(), STRIP5)


def test_the_lane_is_measured_unless_the_strip_names_spaces_only() -> None:
    hugging = _plan(lane=(93.0, 100.0))
    assert not strip_drawn_clear(hugging, _lot_100x150(), STRIP5)
    spaces_only = _Rules(parking_lot_line_buffer_ft=5, parking_lot_line_buffer_lane=False)
    assert strip_drawn_clear(hugging, _lot_100x150(), spaces_only)


def test_nothing_drawn_is_no_strip_kept() -> None:
    plan = _plan()
    plan.drawing = None
    assert not strip_drawn_clear(plan, _lot_100x150(), STRIP5)
    lot = _lot_100x150()
    lot.edges = None
    assert not strip_drawn_clear(_plan(), lot, STRIP5)


def test_the_strip_drawn_flag_is_a_note_below_the_yellow_line() -> None:
    types = yaml.safe_load((ROOT / "flats/config/flags.yaml").read_text(encoding="utf-8"))["types"]
    line = yaml.safe_load((ROOT / "flats/config/colour.yaml").read_text(encoding="utf-8"))["yellow_at_severity"]
    assert types["PARKING-STRIP-DRAWN"]["severity"] < line


def test_a_drive_is_not_read_against_the_line_it_enters_by(monkeypatch) -> None:
    # A drive from the lane east to a private road along the east line
    # (lot.access): its mouth meets that line, which is no strip boundary for
    # it; with no private road there, the same drive hugs a side line.
    import flats.ingest.quadfit as q

    drive = _box(95.0, 30.0, 100.0, 42.0)
    monkeypatch.setattr(q, "_front_drives", lambda s, lot, plan: (drive,))
    lot = _lot_100x150()
    assert not strip_drawn_clear(_plan(), lot, STRIP5)
    lot.access = ((100.0, 0.0, 100.0, 150.0),)
    assert strip_drawn_clear(_plan(), lot, STRIP5)


def test_a_drive_along_a_side_line_past_its_entrance_still_fails(monkeypatch) -> None:
    import flats.ingest.quadfit as q

    # In by a 20 ft private-road stretch, then running 40 ft beside the line.
    drive = _box(97.0, 30.0, 100.0, 90.0)
    monkeypatch.setattr(q, "_front_drives", lambda s, lot, plan: (drive,))
    lot = _lot_100x150()
    lot.access = ((100.0, 30.0, 100.0, 50.0),)
    assert not strip_drawn_clear(_plan(), lot, STRIP5)


def test_a_drive_that_hugs_a_line_is_drawn_on_the_route_that_keeps_the_strip() -> None:
    """FOLLOWUPS 373, 1N231AA00200: the drive run straight on to the street
    ends at the lot's front corner, inside the strip; bent a few feet it
    stands clear, and that is the drive the plan draws."""
    import dataclasses

    import shapely
    from flats.ingest import quadfit as q

    @dataclasses.dataclass(frozen=True)
    class S:
        drawing: dict
        design: object
        fit: object
        rules: dict
        street_edges: object = None

    def plan(building_x1: float, lane=(80.0, 92.0)) -> S:
        p = _plan()
        drawing = {**p.drawing, "building": rect(8.0, 20.0, building_x1, 45.0), "lane": rect(lane[0], 20.0, lane[1], 45.0)}
        return S(drawing, p.design, p.fit, {})

    # The east side line leans out from the front corner at (93, 0).
    ring = [(0, 0), (93, 0), (110, 60), (110, 150), (0, 150)]
    cls = [EdgeClass.front, EdgeClass.side, EdgeClass.side, EdgeClass.rear, EdgeClass.side]
    edges = tuple(
        _edge(*a, *b, c, **({"street_rank": 0} if c is EdgeClass.front else {}))
        for a, b, c in zip(ring, ring[1:] + ring[:1], cls)
    )
    lot = SimpleNamespace(
        edges=SimpleNamespace(edges=edges), lot_geom=shapely.Polygon(ring), access=(), steep=None, carve=None
    )
    s = plan(70.0)
    assert not strip_drawn_clear(s, lot, STRIP5)
    got = q._strip_kept_on_a_route(s, lot, STRIP5)
    drive = q._route_held(got.drawing)
    side = shapely.LineString([(93, 0), (110, 60)])
    assert shapely.Polygon(drive).distance(side.difference(shapely.box(-1, -1, 111, 1))) >= 5 - 0.1
    # The lane itself inside the strip: no drive on from it helps.
    assert q._strip_kept_on_a_route(plan(70.0, lane=(88.0, 100.0)), lot, STRIP5) is None


# --- the strip's other readings kept only where no worse (2026-12-06) -------

from flats.score.flags import Colour, Flag  # noqa: E402
from flats.score.slack import Verdict  # noqa: E402


def _answer(colour: Colour, *, fails=(), flags=(), drawn: bool = False) -> SimpleNamespace:
    reading = SimpleNamespace(
        colour=colour,
        checks=tuple(SimpleNamespace(check=c, verdict=Verdict.fails) for c in fails),
        flags=tuple(Flag(code, "k", "r", severity=sev) for code, sev in flags),
    )
    facts = SimpleNamespace(strip_drawn=drawn, stalls_assigned=False)
    return SimpleNamespace(screening=reading, signed=reading, facts=facts)


DRAWN = ("PARKING-STRIP-DRAWN", 1)


def test_a_drawn_strip_answer_red_on_the_steps_cap_leaves_the_yellow() -> None:
    # 1N127DB04600 (WashCo R-9): the drawn-strip plan's door lands 55.1 in
    # against the 51.5 in cap; without it the side-door search stood a
    # YELLOW plan.
    from flats.ingest.quadfit import strip_alternate_kept

    alt = _answer(Colour.red, fails=("foundation_steps_cap",), flags=(DRAWN,), drawn=True)
    plain = _answer(Colour.yellow, flags=(("ENTRANCE-SIDE-DOOR", 3),))
    assert strip_alternate_kept(alt, plain) is plain


def test_a_drawn_strip_answer_yellow_leaves_the_green() -> None:
    # 1S113BB05000 (WashCo R-5): GREEN without the drawn strip, YELLOW with it.
    from flats.ingest.quadfit import strip_alternate_kept

    alt = _answer(Colour.yellow, flags=(DRAWN, ("FIT-TIGHT", 3)), drawn=True)
    plain = _answer(Colour.green)
    assert strip_alternate_kept(alt, plain) is plain


def test_a_drawn_strip_answer_better_than_the_strips_red_is_kept() -> None:
    from flats.ingest.quadfit import strip_alternate_kept

    alt = _answer(Colour.yellow, flags=(DRAWN, ("FIT-TIGHT", 3)), drawn=True)
    plain = _answer(Colour.red, fails=("fit_ft",))
    assert strip_alternate_kept(alt, plain) is alt
    green = _answer(Colour.green, flags=(DRAWN,), drawn=True)
    assert strip_alternate_kept(green, plain) is green


def test_at_the_same_colour_a_new_fail_or_holding_flag_leaves_the_plain_answer() -> None:
    from flats.ingest.quadfit import strip_alternate_kept

    plain = _answer(Colour.yellow, flags=(("FIT-TIGHT", 3),))
    assert strip_alternate_kept(_answer(Colour.yellow, flags=(DRAWN, ("FIT-TIGHT", 3), ("FIRE-HOSE-VALIDATE", 3)), drawn=True), plain) is plain
    assert strip_alternate_kept(_answer(Colour.yellow, flags=(DRAWN, ("FIT-TIGHT", 3)), drawn=True), plain).facts.strip_drawn
    red = _answer(Colour.red, fails=("fit_ft",))
    assert strip_alternate_kept(_answer(Colour.red, fails=("fit_ft", "foundation_stair_room"), drawn=True), red) is red


def test_the_whole_lot_screen_keeps_the_plain_answer_where_the_swap_is_worse(monkeypatch) -> None:
    # Wiring: the whole-lot screen is run again with the strip's other
    # readings off, and the worse swap is dropped (1N127DB04600's shape).
    import flats.ingest.quadfit as q

    alt = _answer(Colour.red, fails=("foundation_steps_cap",), flags=(DRAWN,), drawn=True)
    plain = _answer(Colour.yellow)

    def whole_once(lot, designs, **kw):
        return [alt if q._STRIP_ALTERNATES.get() else plain]

    monkeypatch.setattr(q, "_screen_lot_whole_once", whole_once)
    got = q._screen_lot_whole(None, [None], rules=None, policy=None, relief=None)
    assert got == [plain]
    assert q._STRIP_ALTERNATES.get() is True
