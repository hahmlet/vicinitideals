"""A street recorded under 20 ft of paving is held however wide its strip is
(FOLLOWUPS 515, flats.fit.narrow_paving; rulings.yaml
2026-12-24-recorded-paving-under-20-narrow)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, mapping

from flats.fit import fire, fire_roads, narrow_paving
from flats.geom import private_lanes
from flats.geom.curbs import StreetEdges
from flats.tests.test_fire_roads import MAIN, ROW_FT, _index, _loop, _main_road_lots
from shapely.geometry import box


def _thin(records, clear_ft=20.0):
    return narrow_paving.thin(StreetEdges.build(widths=records), clear_ft, more=())


def _build(lines, kinds, lots, thin, **kw):
    return fire_roads.build(lines, kinds, [], lots, [True] * len(lots), row_ft=ROW_FT, thin=thin, **kw)


def test_recorded_paving_under_20_ft_holds_a_street_on_a_wide_strip() -> None:
    lines, kinds, lots = _loop(50.0)
    assert all(p.stand for p in _build(lines, kinds, lots, None))
    pieces = _build(lines, kinds, lots, _thin([(g, 16.0) for g in lines[3:]]))
    held = [p for p in pieces if not p.stand]
    assert fire_roads.NARROW_PAVED in {p.why for p in held}
    assert {p.why for p in held} <= {fire_roads.NARROW_PAVED, fire_roads.CUT_OFF_ROW}
    # Held YELLOW, never RED: the row reading drives it as before.
    assert all(p.row for p in held) and not any(p.free for p in held)
    tree, geoms, walks = _index(pieces)
    far = np.array([[25.0, 150.0]])
    assert fire.hose_offsets(far, tree, geoms, None, walks)[0][0] > 120.0
    # The main road is not held: a lot on it reads as before.
    main = np.array([[-200.0, 25.0]])
    assert fire.hose_offsets(main, tree, geoms, None, walks)[0][0] == pytest.approx(
        fire.hose_offsets(main, tree, geoms)[0][0]
    )


def test_20_ft_or_no_record_reads_as_before() -> None:
    lines, kinds, lots = _loop(50.0)
    assert all(p.stand for p in _build(lines, kinds, lots, _thin([(g, 20.0) for g in lines[3:]])))
    assert all(p.stand for p in _build(lines, kinds, lots, _thin([])))
    # A cross street's narrow record is not this street's.
    cross = LineString([(-40, 150), (40, 150)])
    assert all(p.stand for p in _build(lines, kinds, lots, _thin([(cross, 12.0)])))


def test_canby_asks_26_ft_of_the_record() -> None:
    lines, kinds, lots = _loop(50.0)
    records = [(g, 24.0) for g in lines[3:]]
    assert all(p.stand for p in _build(lines, kinds, lots, _thin(records)))
    held = _build(lines, kinds, lots, _thin(records, 26.0), paved_ft=26.0)
    assert fire_roads.NARROW_PAVED in {p.why for p in held if not p.stand}


def test_a_street_reached_only_along_thin_paving_is_held_with_it() -> None:
    lane = [LineString([(0, 0), (0, 150)])]
    lots = [*_main_road_lots((-25, 25)), box(25, 125, 100, 150), box(-100, 125, -25, 150), box(-100, 150, 100, 250)]
    pieces = _build([*MAIN, *lane], [1400, 1400, 1500], lots, _thin([(LineString([(0, 20), (0, 90)]), 14.0)]))
    whys = {p.why for p in pieces if not p.stand}
    assert whys == {fire_roads.NARROW_PAVED, fire_roads.CUT_OFF_ROW}


def test_a_strip_under_20_ft_is_still_narrow_on_every_reading() -> None:
    lines, kinds, lots = _loop(16.0)
    pieces = _build(lines, kinds, lots, _thin([(g, 14.0) for g in lines[3:]]))
    narrow = [p for p in pieces if p.why == fire_roads.NARROW]
    assert narrow and not any(p.row for p in narrow)


def test_washington_countys_widths_are_read_the_set_aside_ones_too() -> None:
    rows = json.loads(narrow_paving.AREA.read_text(encoding="utf-8"))["features"]
    aside = [f for f in rows if f["properties"]["WIDTH_FT"] is None]
    assert aside
    thin = narrow_paving.thin(None, 20.0)
    under = sum(1 for f in rows if 10 <= (f["properties"]["WIDTH_FT"] or f["properties"]["UNUSED_FT"]) < 20)
    lanes = sum(1 for _, ft in private_lanes.widths() if ft < 20)
    assert len(thin.width_ft) - lanes == under > sum(1 for f in rows if 10 <= (f["properties"]["WIDTH_FT"] or 0) < 20)
    # SW 66th Ave, 18 ft, beside 1S124DD00503: the false GREEN this holds.
    assert any(f["properties"]["NAME"] == "066th Av" and f["properties"]["WIDTH_FT"] == 18 for f in rows)


def _snapshot(tmp_path, streets, drawn, county=()):
    def write(name, rows):
        (tmp_path / f"{name}.geojson").write_text(
            '{"type":"FeatureCollection","features":[\n'
            + ",\n".join(json.dumps({"type": "Feature", "properties": p, "geometry": mapping(g)}) for g, p in rows)
            + "\n]}",
            encoding="utf-8",
        )

    write("pave_width_portland", streets)
    write("curbs_portland", drawn)
    write("road_width_multnomah", county)
    return tmp_path


def test_a_curbed_streets_own_road_width_counts_where_the_drawn_curbs_agree(tmp_path) -> None:
    def street(y):
        return LineString([(0, y), (200, y)])

    def edges(y, half, kind=3110, style="STANDARD"):
        return [(street(y + s * half), {"CurbType": kind, "CurbStyle": style}) for s in (1, -1)]

    def rec(y, pave, road, curb="Y"):
        return (street(y), {"PaveWidth": pave, "RoadWidth": road, "Curb": curb})

    src = _snapshot(
        tmp_path,
        [
            rec(0, 10, 28),  # the drawn curbs are 28 ft apart: 28 ft
            rec(100, 14, 24),  # only shoulders are drawn: 14 ft
            rec(200, 16, 30),  # the curbs are 22 ft apart, not 30: 16 ft
            rec(300, 12, 28, "N"),  # no curb, the 28 is not paving: 12 ft
            rec(400, 16, 18),  # 18 either way: under 20
        ],
        [*edges(0, 14), *edges(100, 13.5, 3140, "SHOULDER"), *edges(200, 11), *edges(300, 14), *edges(400, 9)],
    )
    wide = narrow_paving.wider(src)
    assert {(shapely.from_wkb(line).coords[0][1], ft) for line, ft in wide} == {(0.0, 28.0), (400.0, 18.0)}
    from flats.geom import curbs

    held = curbs._read(src, {})
    kept = narrow_paving.thin(held, 20.0, more=(), wide=wide)
    assert sorted(g.coords[0][1] for g in kept.width_geoms) == [100.0, 200.0, 300.0, 400.0]
    # A place that asks 30 ft of the road is not cleared by 28.
    assert 0.0 in {g.coords[0][1] for g in narrow_paving.thin(held, 30.0, more=(), wide=wide).width_geoms}


def test_a_county_road_kept_one_side_at_a_time_is_twice_its_half(tmp_path) -> None:
    line = LineString([(0, 0), (500, 0)])
    other = LineString([(0, 90), (500, 90)])
    src = _snapshot(
        tmp_path, [], [], [(line, {"RoadWidth": 15.0, "ROWwidth": 30.0}), (other, {"RoadWidth": 15.0, "ROWwidth": 50.0})]
    )
    assert narrow_paving.wider(src) == [(line.wkb, 30.0)]
    assert narrow_paving.wider(None) == []


def test_the_guides_12_ft_surface_is_not_for_four_homes() -> None:
    docs = Path(__file__).resolve().parents[1] / "provenance" / "docs" / "or"
    ofc = (docs / "ofc.2025.applications-guide.txt").read_text(encoding="utf-8").splitlines()
    assert "20 feet" in ofc[171] and "three or less dwelling units" in ofc[173] and "12 feet" in ofc[174]
    tvfr = (docs / "tvfr.2025.residential-guide.txt").read_text(encoding="utf-8").splitlines()
    assert "not more than (2) one- or two-family" in tvfr[176] and "12" in tvfr[177]
