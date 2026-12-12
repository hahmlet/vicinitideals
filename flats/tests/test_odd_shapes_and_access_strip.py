"""Two of Steph's 2026-12-05 rulings (lane rulings-1205-shapes).

* "Screen decides" (rulings.yaml 2026-12-05-odd-shapes-screen-decides): an
  odd-shaped lot quadfit s4 labelled itself (``lines_by``) is no longer held
  for GEOM-UNREADABLE; it carries the GEOM-LINES-BY-RULE note, and the
  imaginary rear lot line s4 drew (``rear_lines_json``) takes the rear yard in
  the envelope.
* "Hold only close calls" (2026-12-05-west-linn-access-strip-close-calls):
  a West Linn lot that passes an area-based limit only by less than an unseen
  access strip is held YELLOW (AREA-ACCESS-STRIP-UNSEEN); a roomy lot is not.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace

import pytest

shapely = pytest.importorskip("shapely")

from shapely.geometry import Polygon  # noqa: E402

from flats.geom import EdgeClass, Setbacks, Tier, access_strip, buildable  # noqa: E402
from flats.geom.edges import Edge, LotEdges, bearing_deg  # noqa: E402
from flats.ingest.quadfit import S4_COLUMNS, rear_lines_of  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.score.screen import (  # noqa: E402
    AREA_ACCESS_STRIP_UNSEEN,
    GEOMETRY_UNREADABLE,
    LINES_BY_RULE,
)
from flats.tests.test_screen import LOT, rules, run  # noqa: E402

pytestmark = pytest.mark.unit


def _edge(a, b, cls) -> Edge:
    (x1, y1), (x2, y2) = a, b
    return Edge(x1=x1, y1=y1, x2=x2, y2=y2, length_ft=math.hypot(x2 - x1, y2 - y1),
                bearing_deg=bearing_deg(x1, y1, x2, y2), cls=cls)


def _square(rear_lines=(), side=EdgeClass.side, tier=Tier.clean) -> LotEdges:
    pts = [(0, 0), (100, 0), (100, 100), (0, 100)]
    classes = [EdgeClass.front, side, side, side]
    edges = tuple(_edge(a, b, c) for a, b, c in zip(pts, pts[1:] + pts[:1], classes, strict=True))
    return LotEdges(tier=tier, edges=edges, front_bearings=(0.0,), frontage_ft=100.0,
                    convexity=1.0, rear_lines=tuple(rear_lines))


# --- odd shapes: the screen labels the lines ----------------------------------


def test_the_imaginary_rear_line_takes_the_rear_yard() -> None:
    """A lot whose back is all side lines (a peaked back) keeps the rear yard
    from the 10 ft line s4 drew at its greatest depth."""
    lot = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    yards = Setbacks(front_ft=10, side_ft=5, rear_ft=20)
    plain = buildable(lot, _square(), yards)
    drawn = buildable(lot, _square(rear_lines=[(0.0, 99.5, 100.0, 99.5)]), yards)
    assert plain.bounds[3] == pytest.approx(95.0, abs=0.01)
    assert drawn.bounds[3] == pytest.approx(79.5, abs=0.01)
    # On the uniform (tier C) envelope too.
    uniform = buildable(lot, _square(rear_lines=[(0.0, 99.5, 100.0, 99.5)], tier=Tier.irregular),
                        Setbacks(front_ft=10, side_ft=5, rear_ft=20))
    assert uniform.bounds[3] <= 79.5 + 0.01


def test_s4s_new_columns_are_read_and_the_rear_lines_parse() -> None:
    assert {"tier_why", "lines_by", "rear_lines_json"} <= set(S4_COLUMNS)
    got = rear_lines_of({"rear_lines_json": json.dumps([[1, 2, 3, 4], [5, 6, 7, 8.5]])})
    assert got == ((1.0, 2.0, 3.0, 4.0), (5.0, 6.0, 7.0, 8.5))
    assert rear_lines_of({"rear_lines_json": None}) == ()
    assert rear_lines_of({"rear_lines_json": "not json"}) == ()
    assert rear_lines_of({}) == ()


def test_a_labelled_outline_is_a_note_not_a_hold() -> None:
    held = replace(LOT, geometry=Tier.irregular, geometry_why="concave outline (area 0.71)")
    s = run(lot=held)
    assert "GEOM-UNREADABLE" in {f.code for f in s.flags}
    assert GEOMETRY_UNREADABLE in s.reasons
    by = "imaginary: concave outline (area 0.71) (flag lot: the largest yard on every line)"
    labelled = replace(held, geometry_lines_by=by)
    s = run(lot=labelled)
    codes = {f.code for f in s.flags}
    assert "GEOM-UNREADABLE" not in codes and GEOMETRY_UNREADABLE not in s.reasons
    (note,) = [f for f in s.flags if f.code == "GEOM-LINES-BY-RULE"]
    assert note.source == by and LINES_BY_RULE == "LINES_BY_RULE"
    assert s.colour is Colour.green
    # A labelled lot on a clean tier (a non-flag lot) carries the note too.
    s = run(lot=replace(LOT, geometry_lines_by="nearly_opposite: concave outline"))
    assert "GEOM-LINES-BY-RULE" in {f.code for f in s.flags}
    assert s.colour is Colour.green


# --- West Linn: the unseen access strip -----------------------------------------


def test_the_strip_runs_twenty_feet_wide_the_lots_depth() -> None:
    lot = Polygon([(0, 0), (60, 0), (60, 100), (0, 100)])
    edges = _square()
    assert access_strip.depth_from_front(lot, edges) == pytest.approx(100.0)
    assert access_strip.strip_sqft(access_strip.WEST_LINN, lot, edges, 6000.0) == pytest.approx(2000.0)
    # Nowhere else; never more than the lot; s4's depth where no outline.
    assert access_strip.strip_sqft("or/clackamas/gladstone", lot, edges, 6000.0) == 0.0
    assert access_strip.strip_sqft(access_strip.WEST_LINN, lot, edges, 1500.0) == 1500.0
    assert access_strip.strip_sqft(access_strip.WEST_LINN, None, None, 6000.0, 90.0) == 1800.0
    assert access_strip.STRIP_WIDTH_FT == 20.0
    assert access_strip.LOT_AREA_CITE.endswith("02.definitions.txt#L614")


def test_the_cites_hold_the_words() -> None:
    from pathlib import Path

    docs = Path(__file__).resolve().parents[1] / "provenance" / "docs"

    def line(cite: str) -> str:
        path, n = cite.split("#L")
        return (docs / path).read_text(encoding="utf-8").splitlines()[int(n) - 1]

    assert "easements of access to other property" in line(access_strip.LOT_AREA_CITE)
    words = " ".join(line(c) for c in access_strip.WIDTH_CITES)
    assert "20-foot" in words and "20 feet" in words and "15 feet" in words


def test_a_close_call_on_lot_size_is_held_yellow() -> None:
    lot = replace(LOT, access_strip_sqft=2000.0)          # 6,000 sq ft less 2,000
    s = run(rules(min_lot_sqft=5000), lot=lot)
    assert AREA_ACCESS_STRIP_UNSEEN in s.reasons
    (f,) = [f for f in s.flags if f.code == "AREA-ACCESS-STRIP-UNSEEN"]
    assert "2,000 sq ft" in f.source and "min_lot_area_sqft" in f.source
    assert s.colour is Colour.yellow


def test_a_lot_with_room_to_spare_is_not_held() -> None:
    lot = replace(LOT, access_strip_sqft=2000.0)
    s = run(rules(min_lot_sqft=3000), lot=lot)
    assert AREA_ACCESS_STRIP_UNSEEN not in s.reasons
    assert "AREA-ACCESS-STRIP-UNSEEN" not in {f.code for f in s.flags}
    assert s.colour is Colour.green
    # And no strip at all (any other place) holds nothing.
    s = run(rules(min_lot_sqft=5000), lot=LOT)
    assert AREA_ACCESS_STRIP_UNSEEN not in s.reasons and s.colour is Colour.green


def test_a_lot_already_failing_is_not_called_close() -> None:
    lot = replace(LOT, access_strip_sqft=2000.0)
    s = run(rules(min_lot_sqft=7000), lot=lot)
    assert AREA_ACCESS_STRIP_UNSEEN not in s.reasons
    assert s.colour is Colour.red
