"""The corner a curb return dedicates (Milwaukie 19.708.1.D.3, PWS 5.0051;
mil-wl-read, 2026-11-29).

Contracts:

* every figure in ``flats/config/corner_radius.yaml`` is printed on the
  stored line its quote names;
* the arc's radius is the curb return less the narrowest printed width
  behind the curb (6 ft walk + 6 in), none in a downtown zone; 35 ft where
  either street is unread or wider than a collector, 25 ft otherwise;
* the arc is cut from the dedicated corner (each line moved in by its strip),
  so the strip is never counted twice;
* a GREEN whose building stands inside its street yard from the arc, or
  whose lane or court stands on the dedicated corner, is YELLOW with
  MEASURE-CORNER-RADIUS; a plan clear of it, a lot not on a corner, a lot
  in another city and a lot that is not GREEN are untouched.
"""

from __future__ import annotations

import dataclasses
import json
import math
import re
from pathlib import Path

import pytest
import yaml

shapely = pytest.importorskip("shapely")

from flats.geom import corner_radius as cr  # noqa: E402
from flats.geom import sight_triangle as sight  # noqa: E402
from flats.ingest.quadfit import (  # noqa: E402
    CORNER_RADIUS,
    corner_radius_checked,
    lot_from_row,
    screen_lot,
)
from flats.score.flags import Colour  # noqa: E402
from flats.score.screen import CLOSER_LOOK_CORNER_RADIUS, Triage  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    X0,
    Y0,
    corpus,  # noqa: F401  (fixture)
    pod,
    policies,  # noqa: F401  (fixture)
    row,
)
from flats.tests.test_split_zone import D, W  # noqa: E402
from flats.tests.test_sight_triangle import square  # noqa: E402
from flats.tests.test_shown_green_gates import held_on_its_own, triage_only_yellow  # noqa: E402

pytestmark = pytest.mark.unit

DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"
MILWAUKIE = "or/clackamas/milwaukie"


def _quoted(quote: str) -> str:
    path, _, lines = quote.partition("#")
    text = (DOCS / path).read_text(encoding="utf-8").splitlines()
    out = []
    for span in lines.split(","):
        a, _, b = span.partition("-")
        lo, hi = int(a.lstrip("L")), int((b or a).lstrip("L"))
        out.extend(text[lo - 1 : hi])
    return re.sub(r"\s+", " ", " ".join(out))


@pytest.mark.parametrize(
    "key, printed",
    [
        ("curb_radius_ft", "minimum curb radius of 25 ft"),
        ("curb_radius_large_ft", "35 ft on all"),
        ("small_radius_row_at_most_ft", "74"),
        ("behind_curb_min_ft", "6 feet on local streets"),
        ("property_gap_in", "6 inches"),
    ],
)
def test_every_figure_is_printed_where_it_is_quoted(key, printed) -> None:
    entry = yaml.safe_load(cr.CONFIG_PATH.read_text(encoding="utf-8"))["jurisdictions"][MILWAUKIE]
    assert printed in _quoted(entry[key]["quote"])
    assert str(entry[key]["value"]) in printed
    assert "turning radii" in _quoted(entry["dedication"]["quote"])


def test_the_rule_reads_its_figures() -> None:
    rule = cr.rule_for(MILWAUKIE)
    assert rule is not None and cr.rule_for("or/clackamas/oregon-city") is None
    assert rule.behind_curb("R-MD") == pytest.approx(6.5)
    assert rule.behind_curb("DMU") == 0.0
    # A collector and a local street: 25 ft; a transit row (89 ft), or an
    # unread street, on either side: 35 ft.
    assert rule.curb_radius((37.0, 34.0)) == 25.0
    assert rule.curb_radius((44.5, 34.0)) == 35.0
    assert rule.curb_radius((34.0, None)) == 35.0


def test_a_square_corner_rounds_at_the_radius() -> None:
    lot, edges = square()
    (c,) = sight.corners(lot, edges)
    f = cr.fillet(c, 25.0, 6.5)
    assert f is not None
    assert f.radius_ft == pytest.approx(18.5)
    assert (f.cx, f.cy) == pytest.approx((18.5, 18.5))
    assert [v for p in sorted([f.ta, f.tb]) for v in p] == pytest.approx([0.0, 18.5, 18.5, 0.0], abs=1e-9)
    assert f.ground.area == pytest.approx(18.5**2 * (1 - math.pi / 4), rel=0.01)
    # A building 15 ft off both lines stands in the yard from the arc; one
    # 15 ft off the south line but past the arc's span does not.
    barred = f.barred(15.0)
    assert barred.intersection(shapely.box(15, 15, 40, 40)).area > 1.0
    assert barred.intersection(shapely.box(19, 15, 60, 40)).area == pytest.approx(0.0, abs=1e-6)
    # Yards over the radius: the arc takes nothing past them.
    assert cr.fillet(c, 25.0, 6.5).barred(20.0).intersection(shapely.box(20, 20, 60, 60)).area == pytest.approx(
        0.0, abs=1e-6
    )


def test_the_arc_is_cut_from_the_dedicated_corner() -> None:
    lot, edges = square()
    (c,) = sight.corners(lot, edges)
    plain = cr.fillet(c, 25.0, 6.5)
    moved = cr.fillet(c, 25.0, 6.5, ded_a=10.0, ded_b=10.0)
    assert (moved.cx, moved.cy) == pytest.approx((plain.cx + 10, plain.cy + 10))
    assert moved.ground.area == pytest.approx(plain.ground.area, rel=0.01)


def test_no_curb_return_past_the_width_behind_it() -> None:
    lot, edges = square()
    (c,) = sight.corners(lot, edges)
    assert cr.fillet(c, 6.0, 6.5) is None


# --- the check, on the bridge's own screened lot -------------------------

CORNER_EDGES = [
    [X0, Y0, X0 + W, Y0, "F"],
    [X0 + W, Y0, X0 + W, Y0 + D, "S"],
    [X0 + W, Y0 + D, X0, Y0 + D, "R"],
    [X0, Y0 + D, X0, Y0, "F"],
]


def _greened(s):
    def green(x):
        return dataclasses.replace(x, triage=Triage.green, reasons=(), flags=(), binds=())

    return dataclasses.replace(s, screening=green(s.screening), signed=green(s.signed))


def _ring(geom) -> list[list[float]]:
    return [list(p) for p in geom.exterior.coords]


def _screened(corpus, policies, *, jurisdiction="milwaukie", edges=CORNER_EDGES, corner=True):  # noqa: F811
    lot = lot_from_row(
        row(
            jurisdiction=jurisdiction,
            zone="R-MD",
            area_sqft=W * D,
            frontage_ft=W,
            lot_width_ft=W,
            lot_depth_ft=D,
            edges_json=json.dumps(edges),
            lot_wkb=shapely.to_wkb(shapely.box(X0, Y0, X0 + W, Y0 + D)),
            # s4's corner tier and its two street bearings.
            **({"tier": "B", "front_bearings_json": "[0.0, 90.0]"} if corner else {}),
        ),
        corpus.layers,
    )
    # The streets measured at their full width: no straight strip.
    wide = tuple(
        dataclasses.replace(e, half_width_ft=60.0) if e.cls.value in ("front", "street_side") else e
        for e in lot.edges.edges
    )
    lot = dataclasses.replace(lot, edges=dataclasses.replace(lot.edges, edges=wide))
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return lot, _greened(s)


def _with(s, **rings):
    drawing = dict(s.drawing or {})
    drawing["fits"] = True
    for k in ("building", "lane", "court"):
        drawing.pop(k, None)
    drawing.update(rings)
    return dataclasses.replace(s, drawing=drawing)


def _yard(s) -> float:
    sb = s.envelope.setbacks
    return max(sb.front_ft, sb.street_side_ft if sb.street_side_ft is not None else sb.front_ft)


def test_a_building_in_the_arcs_yard_is_held(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies)
    y = _yard(s)
    # 35 ft return (the streets' classes unread) less 6.5 ft: a 28.5 ft arc,
    # deeper than the zone's street yard.
    assert y < 28.5
    got = corner_radius_checked(_with(s, building=_ring(shapely.box(X0 + y, Y0 + y, X0 + y + 80, Y0 + y + 25))), lot)
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert CLOSER_LOOK_CORNER_RADIUS in got.signed.reasons
    (flag,) = [f for f in got.signed.flags if f.code == CORNER_RADIUS]
    assert "building" in flag.source and "35 ft" in flag.source


def test_a_map_green_lot_whose_triage_is_not_green_is_measured(corpus, policies) -> None:  # noqa: F811
    """GREEN on the map, its triage not: measured now (court-setback lane
    2026-12-17; the lost-green-fix read's never-measured gates)."""
    lot, s = _screened(corpus, policies)
    y = _yard(s)
    held = _with(triage_only_yellow(s), building=_ring(shapely.box(X0 + y, Y0 + y, X0 + y + 80, Y0 + y + 25)))
    got = corner_radius_checked(held, lot)
    assert any(f.code == CORNER_RADIUS for f in got.signed.flags)
    assert got.signed.colour is not Colour.green and got.screening.colour is not Colour.green


def test_paving_on_the_dedicated_corner_is_held(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies)
    got = corner_radius_checked(_with(s, lane=_ring(shapely.box(X0, Y0, X0 + 12, Y0 + 60))), lot)
    assert got.signed.triage is Triage.yellow
    assert "lane" in [f for f in got.signed.flags if f.code == CORNER_RADIUS][0].source


def test_a_plan_clear_of_the_arc_stands(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies)
    y = _yard(s)
    clear = _with(s, building=_ring(shapely.box(X0 + 30, Y0 + y, X0 + W - 5, Y0 + y + 25)))
    got = corner_radius_checked(clear, lot)
    assert got.signed.triage is Triage.green and got.screening.triage is Triage.green
    assert not [f for f in got.signed.flags if f.code == CORNER_RADIUS]


def test_no_fitting_drawing_on_a_corner_is_held(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies)
    got = corner_radius_checked(dataclasses.replace(s, drawing=None), lot)
    assert got.signed.triage is Triage.yellow


def test_only_milwaukie_corner_greens_are_asked(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies)
    y = _yard(s)
    held = _with(s, building=_ring(shapely.box(X0 + y, Y0 + y, X0 + y + 80, Y0 + y + 25)))
    # Not GREEN on its triage or the map: untouched.
    yellow = held_on_its_own(held, Triage.yellow, CORNER_RADIUS, CLOSER_LOOK_CORNER_RADIUS)
    assert corner_radius_checked(yellow, lot) is yellow
    # One street: no corner.
    inside = [[X0, Y0, X0 + W, Y0, "F"], *CORNER_EDGES[1:3], [X0, Y0 + D, X0, Y0, "S"]]
    one, s1 = _screened(corpus, policies, edges=inside, corner=False)
    assert corner_radius_checked(_with(s1, building=held.drawing["building"]), one).signed.triage is Triage.green
    # Another city: no corner dedication read.
    other, s2 = _screened(corpus, policies, jurisdiction="oregon_city")
    assert corner_radius_checked(_with(s2, building=held.drawing["building"]), other).signed.triage is Triage.green
