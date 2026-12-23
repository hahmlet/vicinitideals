"""cards-live-wash (2026-12-10): the Washington County side of the
card-readings work orders, held as printed.

- Tualatin RH-HR: TDC 44.315's 40/50 percent building frontage share.
- North Bethany: Road A (NW Shackelford Road) at 39 ft from centreline
  (coordinator call 2026-12-10-north-bethany-road-a-39ft).
- Beaverton: EDM 210.21.N.4, the parking curb 6 ft off the property line,
  held but not bound (YELLOW where only the strip decides).
- Hillsboro 12.50.130 J.1: the building 10 ft from a narrow alley's
  centreline, on the drawn plan.
- Beaverton 60.05.20.7.A: a 10 ft walkway before the door wall in the
  Commercial and Multiple Use zones, on the drawn plan.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

shapely = pytest.importorskip("shapely")

from flats.geom import plan_clearances as pc  # noqa: E402
from flats.geom.edges import Edge, EdgeClass  # noqa: E402
from flats.rules.loader import load_rules  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.score.flags import colour as flag_colour  # noqa: E402
from flats.score.screen import (  # noqa: E402
    CLOSER_LOOK_ALLEY_CENTRELINE,
    CLOSER_LOOK_ENTRANCE_WALKWAY,
    Triage,
)

pytestmark = pytest.mark.unit

DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"
NB = ("R-6 NB", "R-9 NB", "R-15 NB", "R-24 NB")
RC = ("RC-BC", "RC-OT", "RC-MU", "RC-DT")
HILLSBORO = "or/washington/hillsboro"
BEAVERTON = "or/washington/beaverton"


@pytest.fixture(scope="module")
def corpus():
    return load_rules()


def _value(corpus, layer: str, zone: str, key: str):
    got = corpus[layer].zones[zone].values.get(key) or corpus[layer].defaults.get(key)
    assert got is not None, f"{layer} {zone} holds no {key}"
    return got


def _quoted(quote: str) -> str:
    path, lines = quote.split("#")
    text = (DOCS / path).read_text(encoding="utf-8").splitlines()
    out = []
    for part in lines.split(","):
        a, _, b = part.lstrip("L").partition("-L")
        out.extend(text[int(a) - 1 : int(b or a)])
    return " ".join(" ".join(out).split())


# --- yaml, as printed -------------------------------------------------------


def test_tualatin_rh_hr_holds_the_frontage_share(corpus) -> None:
    top = _value(corpus, "or/clackamas/tualatin", "RH/HR", "building_frontage_min_pct")
    least = _value(corpus, "or/clackamas/tualatin", "RH/HR", "building_frontage_min_pct_least")
    assert (top.value, least.value) == (50, 40)
    assert "at least 50 percent of the site width" in _quoted(top.prov.quote)
    assert "at least 40 percent of the site width" in _quoted(least.prov.quote)


@pytest.mark.parametrize("zone", NB)
def test_north_bethany_shackelford_takes_the_plan_s_39_ft(corpus, zone: str) -> None:
    got = _value(corpus, "or/washington/_unincorporated", zone, "row_to_centerline_named_ft")
    rows = [list(x) for x in got.value]
    assert ["NW Shackelford Road", 39] in rows
    assert ["NW Springville Road", 53] in rows
    assert "37 to 39 feet from centerline" in _quoted(got.prov.quote)


def test_beaverton_parking_curb_is_held_not_bound(corpus) -> None:
    got = _value(corpus, BEAVERTON, "RMA", "parking_lot_line_buffer_ft")
    assert got.value == 6
    assert "not less than six (6) feet from the property line" in _quoted(got.prov.quote)
    assert _value(corpus, BEAVERTON, "RMA", "parking_lot_line_buffer_lane").value is False
    # Unbound: a plan that fits only without the strip is YELLOW, never RED.
    assert corpus[BEAVERTON].zones["RMA"].values.get("parking_lot_line_buffer_binds") is None
    assert corpus[BEAVERTON].defaults.get("parking_lot_line_buffer_binds") is None


@pytest.mark.parametrize("zone", RC)
def test_beaverton_downtown_takes_the_stricter_curb(corpus, zone: str) -> None:
    got = _value(corpus, BEAVERTON, zone, "parking_lot_line_buffer_ft")
    assert got.value == 6
    assert [(v.when, v.value) for v in got.variants] == [(("abuts_residential_zone",), 10)]


def test_plan_clearances_hold_the_printed_figures() -> None:
    alley = pc.alley_places()[HILLSBORO]
    assert (alley.from_centreline_ft, alley.below_width_ft) == (10, 20)
    assert "less than 20 feet in width, the setback from the centerline of the alley shall be a minimum of 10 feet" in _quoted(alley.quote)
    walk = pc.walkway_places()[BEAVERTON]
    assert walk.width_ft == 10
    assert "The walkway shall be a minimum of 10 feet wide" in _quoted(walk.quote)
    assert not walk.zones & set(RC)
    assert {"CC", "GC", "TC-MU", "SC-MU"} <= walk.zones


def test_every_walkway_zone_is_a_beaverton_zone(corpus) -> None:
    assert pc.walkway_places()[BEAVERTON].zones <= set(corpus[BEAVERTON].zones)


# --- the drawn-plan checks --------------------------------------------------


@dataclass(frozen=True)
class _Screening:
    triage: Triage
    reasons: tuple[str, ...] = ()
    flags: tuple[Any, ...] = ()

    @property
    def colour(self) -> Colour:
        return Colour.red if self.triage is Triage.red else flag_colour((), self.flags)


@dataclass(frozen=True)
class _S:
    screening: _Screening
    signed: _Screening
    drawing: dict[str, Any] | None
    design: Any = None
    extra: dict[str, Any] = field(default_factory=dict)


def _box(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [list(p) for p in shapely.box(x0, y0, x1, y1).exterior.coords]


def _s(drawing, triage=Triage.green, door_face="width") -> _S:
    design = SimpleNamespace(door_face=door_face, footprint=SimpleNamespace(width_ft=80.0))
    return _S(_Screening(triage), _Screening(triage), drawing, design)


def _edge(x1, y1, x2, y2, cls=EdgeClass.rear, alley=False) -> Edge:
    import math

    return Edge(x1, y1, x2, y2, math.hypot(x2 - x1, y2 - y1), 0.0, cls, alley=alley)


#: A 100 x 150 lot, street at y=0, alley along the rear (y=150).
LOT = shapely.box(0, 0, 100, 150)
EDGES = SimpleNamespace(
    edges=[
        _edge(0, 0, 100, 0, EdgeClass.front),
        _edge(100, 0, 100, 150, EdgeClass.side),
        _edge(100, 150, 0, 150, EdgeClass.rear, alley=True),
        _edge(0, 150, 0, 0, EdgeClass.side),
    ]
)


def _lot(layer=HILLSBORO, zone="R-7", width=None, edges=EDGES, on_alley=True):
    facts = SimpleNamespace(alley_width_ft=width, alley_at_rear=on_alley, alley_at_side=False)
    return SimpleNamespace(layer_id=layer, zone=zone, facts=facts, edges=edges, lot_geom=LOT)


#: Building 25 x 80 standing 6 ft off the alley line; lane and court at the front.
NEAR_ALLEY = {
    "fits": True,
    "building": _box(10, 119, 90, 144),
    "lane": _box(0, 0, 10, 40),
    "court": _box(10, 10, 90, 40),
}


def _held(s, code, flag) -> bool:
    return (
        s.signed.triage is Triage.yellow
        and s.screening.triage is Triage.yellow
        and code in s.signed.reasons
        and any(f.code == flag for f in s.signed.flags)
    )


def test_a_building_near_an_unmeasured_alley_is_not_green() -> None:
    out = pc.alley_centreline_checked(_s(NEAR_ALLEY), _lot())
    assert _held(out, CLOSER_LOOK_ALLEY_CENTRELINE, pc.ALLEY_FLAG)
    (flag,) = [f for f in out.signed.flags if f.code == pc.ALLEY_FLAG]
    assert "building 6.0 ft off an alley line (alley width unmeasured; 10 ft owed)" in flag.source


def test_a_measured_alley_puts_the_centreline_half_its_width_out() -> None:
    # 16 ft alley: centreline 8 ft out, so 2 ft owed and 6 ft clears it.
    assert pc.alley_centreline_checked(_s(NEAR_ALLEY), _lot(width=16.0)).signed.triage is Triage.green
    # 20 ft or wider owes nothing.
    assert pc.alley_centreline_checked(_s(NEAR_ALLEY), _lot(width=20.0)).signed.triage is Triage.green
    # 6 ft alley: 7 ft owed, the building at 6 ft is held.
    assert _held(pc.alley_centreline_checked(_s(NEAR_ALLEY), _lot(width=6.0)), CLOSER_LOOK_ALLEY_CENTRELINE, pc.ALLEY_FLAG)


def test_the_alley_check_is_hillsboro_s_only_and_never_reddens() -> None:
    assert pc.alley_centreline_checked(_s(NEAR_ALLEY), _lot(layer=BEAVERTON)).signed.triage is Triage.green
    no_alley = SimpleNamespace(edges=[dataclasses.replace(e, alley=False) for e in EDGES.edges])
    assert pc.alley_centreline_checked(_s(NEAR_ALLEY), _lot(edges=no_alley)).signed.triage is Triage.green
    red = pc.alley_centreline_checked(_s(NEAR_ALLEY, Triage.red), _lot())
    assert red.signed.triage is Triage.red and not red.signed.reasons
    far = dict(NEAR_ALLEY, building=_box(10, 110, 90, 135))
    assert pc.alley_centreline_checked(_s(far), _lot()).signed.triage is Triage.green


def test_an_untraced_lot_on_an_alley_is_held_and_one_off_it_is_not() -> None:
    assert _held(pc.alley_centreline_checked(_s(NEAR_ALLEY), _lot(edges=None)), CLOSER_LOOK_ALLEY_CENTRELINE, pc.ALLEY_FLAG)
    assert pc.alley_centreline_checked(_s(NEAR_ALLEY), _lot(edges=None, on_alley=False)).signed.triage is Triage.green


#: Building 80 x 25 with 20 ft clear behind it and the court in front: the
#: rear wall carries the walkway.
CLEAR_BEHIND = {
    "fits": True,
    "building": _box(10, 100, 90, 125),
    "lane": _box(0, 0, 10, 100),
    "court": _box(10, 40, 90, 100),
}
#: The same building with the court flush in front and 4 ft to the rear line.
BOXED_IN = {
    "fits": True,
    "building": _box(10, 121, 90, 146),
    "lane": _box(0, 0, 10, 121),
    "court": _box(10, 61, 90, 121),
}


def test_a_clear_strip_before_either_long_wall_passes() -> None:
    out = pc.entrance_walkway_checked(_s(CLEAR_BEHIND), _lot(layer=BEAVERTON, zone="CC"))
    assert out.signed.triage is Triage.green


def test_no_clear_strip_before_any_door_wall_is_not_green() -> None:
    out = pc.entrance_walkway_checked(_s(BOXED_IN), _lot(layer=BEAVERTON, zone="CC"))
    assert _held(out, CLOSER_LOOK_ENTRANCE_WALKWAY, pc.WALKWAY_FLAG)
    (flag,) = [f for f in out.signed.flags if f.code == pc.WALKWAY_FLAG]
    assert "sq ft on the lane or court" in flag.source and "sq ft off the lot" in flag.source


def test_the_walkway_is_asked_only_in_the_listed_zones() -> None:
    for zone in ("RMA", "RC-BC"):
        assert pc.entrance_walkway_checked(_s(BOXED_IN), _lot(layer=BEAVERTON, zone=zone)).signed.triage is Triage.green
    assert pc.entrance_walkway_checked(_s(BOXED_IN), _lot(layer=HILLSBORO, zone="CC")).signed.triage is Triage.green


def test_no_fitting_plan_is_held() -> None:
    out = pc.entrance_walkway_checked(_s({"fits": False}), _lot(layer=BEAVERTON, zone="CC"))
    assert _held(out, CLOSER_LOOK_ENTRANCE_WALKWAY, pc.WALKWAY_FLAG)
