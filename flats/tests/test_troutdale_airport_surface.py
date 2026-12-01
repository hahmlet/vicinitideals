"""Troutdale Airport's imaginary surfaces are drawn on the VISUAL runway reading.

TDC 4.114.A bars any structure from the TDC 1.030 airport imaginary surfaces,
and 1.030 sizes them by runway kind: 5,000 ft horizontal arcs and a 20:1
approach 5,000 ft long for a visual runway, 10,000 ft arcs and a 34:1
approach 10,000 ft long for a non-precision instrument one. Steph ruled
2026-11-30 (rulings.yaml ``2026-11-30-troutdale-ttd-visual-runway``) that
runway 7/25 is a visual runway on 14 CFR 77.3's meaning, other than utility
(the larger of the two visual sizes, 77.19).

What is guarded: every point of the traced area lies within the visual
reading's reach -- the 5,000 ft arc plus the 4,000 ft conical round the
primary surface, plus the trace's margin (about 55 ft) -- where the non-precision
trace reached out to 14,000 ft; the trace says it is the visual one and holds
about 734 acres, not the 1,627 the wider reading drew; and the ruling is in
the register, scoped to Troutdale, and named by the area's cite.
"""

from __future__ import annotations

import json
import math

import pytest
import shapely
import yaml
from pyproj import Transformer
from shapely.geometry import LineString

from flats.rules.loader import AREAS_ROOT, load_rules

pytestmark = pytest.mark.unit

TRACE = AREAS_ROOT / "or/multnomah/troutdale/airport-surface.geojson"
RULING = "2026-11-30-troutdale-ttd-visual-runway"
RULINGS = AREAS_ROOT.parent / "rulings.yaml"

# 14 CFR 77.19 (faa/14cfr.77.19.txt): (a)(1) 5,000 ft arcs for a visual runway,
# (b) the conical 4,000 ft beyond; (a)(2) 10,000 ft for a non-precision one.
VISUAL_ARC_FT = 5000
NON_PRECISION_ARC_FT = 10000
CONICAL_FT = 4000
# The trace's 30 ft growth is mitred, so a convex corner reaches 30 * sqrt(2); a
# 10 ft cell's corner lies 5 * sqrt(2) past its centre; the outline is simplified to 5 ft.
MARGIN_FT = 30 * math.sqrt(2) + 5 * math.sqrt(2) + 5


def _data() -> dict:
    return json.loads(TRACE.read_text(encoding="utf-8"))


def _primary_surface() -> LineString:
    """The primary surface's centreline, 200 ft past each paved end (77.19(c)),
    from the FAA NASR ends the trace's source block records."""
    to_ft = Transformer.from_crs("EPSG:4326", "EPSG:2913", always_xy=True)
    x0, y0 = to_ft.transform(-122.41178488, 45.54919983)  # end 07
    x1, y1 = to_ft.transform(-122.39071844, 45.54953952)  # end 25
    length = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    return LineString([(x0 - 200 * ux, y0 - 200 * uy), (x1 + 200 * ux, y1 + 200 * uy)])


def test_the_trace_lies_within_the_visual_reach() -> None:
    area = shapely.geometry.shape(_data()["features"][0]["geometry"])
    primary = _primary_surface()
    far = max(primary.distance(shapely.Point(p)) for p in shapely.get_coordinates(area))
    assert far <= VISUAL_ARC_FT + CONICAL_FT + MARGIN_FT
    # the conical surface is what reaches Troutdale's hills, so the trace goes
    # past the horizontal arc -- and nowhere near the non-precision arc
    assert far > VISUAL_ARC_FT
    assert far < NON_PRECISION_ARC_FT


def test_the_trace_says_it_is_the_visual_reading() -> None:
    data = _data()
    src = data["source"]
    assert src["ruling"] == RULING
    assert "VISUAL runway reading" in src["how"]
    assert "5,000 ft long at 20:1, widening from 500 ft to 1,500 ft" in src["how"]
    assert "within 5,000 ft arcs" in src["how"]
    assert "visual runway reading" in data["features"][0]["properties"]["name"]
    area = shapely.geometry.shape(data["features"][0]["geometry"])
    acres = area.area / 43560
    assert acres == pytest.approx(src["acres"]["drawn_with_30ft_margin"], abs=1)
    assert 700 < acres < 770  # the non-precision trace drew about 1,627
    assert src["acres"]["bv_reading"] < src["acres"]["np_reading"]


def test_the_ruling_is_registered_and_cited() -> None:
    rulings = {r["id"]: r for r in yaml.safe_load(RULINGS.read_text(encoding="utf-8"))}
    ruling = rulings[RULING]
    assert ruling["scope"]["city"] == "troutdale"
    assert ruling["scope"]["county"] == "multnomah"
    assert "77.3" in ruling["ruling"]
    drawn = load_rules()["or/multnomah/troutdale"].drawn_areas["airport_surface"]
    assert drawn.condition == "troutdale_airport_surface"
    assert RULING in (drawn.cite or "")
    assert set(drawn.zones) == {"LDR-1", "LDR-2", "MDR", "HDR"}
