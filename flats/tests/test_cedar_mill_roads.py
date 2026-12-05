"""Cedar Mill ASC 12 road widths (cedar-mill-roads, 2026-12-04).

The Cedar Hills - Cedar Mill Community Plan, Area of Special Concern 12,
sets "ROW shall be 98 feet" for land development actions on three stretches:
subsection b Murray Boulevard (Sherry Street to Cornell Road), c Barnes Road
(Saltzman Road to 117th Avenue) and h Cornell Road (Dale Avenue to 143rd
Avenue) -- community-plan.cedar-hills-cedar-mill.txt#L881, L887-L888,
L891-L893, L898-L899, L966, L978-L979. Wider than the county standard, so the
wider figure is taken (Steph 2026-12-04, "Cedar Mill: 98'",
rulings.yaml 2026-12-04-cedar-mill-asc12-98ft), and only on a lot within 60 ft
of the traced stretch lines (drawn area cedar_mill_asc12_road).
"""

from __future__ import annotations

import json

import pytest

from flats.geom import dedication
from flats.rules import loader
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

LAYER = "or/washington/_unincorporated"
FILE = "or/washington/_unincorporated/cedar-mill-asc12-road.geojson"
LABELS = {
    "Murray Boulevard (between Sherry Street and Cornell Road)",
    "Barnes Road (between Saltzman Road and 117th Avenue)",
    "Cornell Road (between Dale Avenue and 143rd Avenue)",
}
ZONES = ["R-5", "R-6", "R-9", "R-15", "R-24", "R-25+", "TO:R9-12", "TO:R18-24", "TO:R24-40", "TO:BUS"]


@pytest.fixture(scope="module")
def rules() -> RuleSet:
    return RuleSet(load_rules())


@pytest.mark.parametrize("zone", ZONES)
def test_the_98_ft_rows_hold_only_inside_the_drawn_area(rules: RuleSet, zone: str) -> None:
    base = rules.resolve(LAYER, zone)
    assert "cedar_mill_asc12_road" in base.levers, zone
    inside = dedication.rule_of(rules.resolve(LAYER, zone, ("cedar_mill_asc12_road",)))
    assert inside is not None
    named = dict(inside.named)
    for street in ("MURRAY BLVD", "BARNES RD", "CORNELL RD"):
        assert named[street] == 49.0, (zone, street)
    assert LABELS <= set(inside.stretch_labels())
    outside = dedication.rule_of(base)
    assert outside is None or not (LABELS & set(outside.labels)), zone


def test_a_line_read_off_the_stretch_drops_the_row(rules: RuleSet) -> None:
    rule = dedication.rule_of(rules.resolve(LAYER, "TO:BUS", ("cedar_mill_asc12_road",)))
    assert rule is not None
    on = {label: True for label in LABELS}
    off = {label: False for label in LABELS}
    assert rule.required(["CORNELL RD"], {}, on) == 49.0
    assert rule.required(["CORNELL RD"], {}, off) == 0.0
    # Not read at all: the row holds (the conservative answer).
    assert rule.required(["CORNELL RD"], {}, {}) == 49.0
    # An unread street name inside the area takes the deepest row.
    assert rule.required(None, {}) == 49.0


def test_the_bridge_reads_the_three_stretches() -> None:
    from flats.ingest.quadfit import stretch_labels

    assert LABELS <= set(stretch_labels())


def test_the_traced_lines_are_the_printed_stretches() -> None:
    from shapely.geometry import Point

    from flats.geom.drawn import observed_within

    data = json.loads((loader.AREAS_ROOT / FILE).read_text(encoding="utf-8"))
    assert data["source"]["drawn"] is False
    got = {f["properties"]["SUBSECTION"]: f for f in data["features"]}
    assert set(got) == {"b", "c", "h"}
    assert all(f["properties"]["ROW_FT"] == 98 for f in got.values())
    x, y = got["h"]["geometry"]["coordinates"][len(got["h"]["geometry"]["coordinates"]) // 2]
    near = Point(x + 40, y).buffer(5)
    far = Point(x + 3000, y + 3000).buffer(5)
    assert observed_within(near, FILE, 60) is True
    assert observed_within(far, FILE, 60) is False
    assert observed_within(None, FILE, 60) is None


def test_the_ruling_is_registered_as_steph_s() -> None:
    import yaml

    rows = yaml.safe_load((loader.AREAS_ROOT.parent / "rulings.yaml").read_text(encoding="utf-8"))
    rows = rows if isinstance(rows, list) else rows.get("rulings", [])
    (got,) = [r for r in rows if r.get("id") == "2026-12-04-cedar-mill-asc12-98ft"]
    assert "Steph 2026-12-04" in got["ruling"] and "pending" not in got["ruling"]
    assert got["source"].startswith("Steph 2026-12-04")
