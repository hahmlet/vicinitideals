"""The newest county lot map against the outlines the screen measured
(FOLLOWUPS 332, :mod:`flats.ingest.lot_map`)."""

from __future__ import annotations

import json

import pandas as pd
import pytest
import shapely

from flats.ingest import lot_map

pytestmark = pytest.mark.unit

LOT = shapely.box(0, 0, 50, 100)


def _frame(*lots):
    return pd.DataFrame(list(lots), columns=["county", "TLID", "geom"])


def _one(new, old=LOT):
    got = lot_map.compare(_frame(("multnomah", "A  -1", old)), _frame(*new))
    return None if got.empty else got.iloc[0].to_dict()


def test_the_same_outline_is_not_a_change():
    ring = shapely.Polygon([(50, 100), (0, 100), (0, 0), (50, 0)])
    assert _one([("multnomah", "A  -1", ring)]) is None


@pytest.mark.parametrize("dx,dy", [(0.3, 0.2), (-0.5, 0.5)])
def test_a_redraw_that_shifts_the_lot_is_not_a_change(dx, dy):
    assert _one([("multnomah", "A  -1", shapely.transform(LOT, lambda p: p + (dx, dy)))]) is None


def test_a_neighbourhood_redrawn_somewhere_else_is_not_a_change():
    """1N3E32CA in Gresham: every lot 13 ft over, each still itself."""
    got = _one([("multnomah", "A  -1", shapely.transform(LOT, lambda p: p + (10, 8)))])
    assert got["kind"] == "moved" and got["kind"] not in lot_map.HELD
    # ... but not when it comes back smaller, or too far off to be a redraw.
    assert _one([("multnomah", "A  -1", shapely.box(10, 8, 60, 107))])["kind"] == "cut"
    assert _one([("multnomah", "A  -1", shapely.transform(LOT, lambda p: p + (30, 0)))])["kind"] == "cut"


def test_a_one_foot_strip_taken_for_the_street_is_a_cut():
    assert _one([("multnomah", "A  -1", shapely.box(0, 1, 50, 100))])["lost_ft"] == 1.0
    assert _one([("multnomah", "A  -1", shapely.box(0, 0.4, 50, 100))]) is None


def test_a_lot_cut_for_a_new_lot_behind_is_held():
    got = _one([("multnomah", "A  -1", shapely.box(0, 0, 50, 60)), ("multnomah", "A  -2", shapely.box(0, 60, 50, 100))])
    assert (got["kind"], got["lost_sqft"], got["lost_ft"]) == ("cut", 2000, 40.0)
    assert "2,000 sq ft" in got["said"]


def test_a_lot_that_only_grew_is_written_down_and_not_held():
    got = _one([("multnomah", "A  -1", shapely.box(0, 0, 80, 100))])
    assert got["kind"] == "grew" and got["kind"] not in lot_map.HELD


def test_a_lot_whose_number_is_gone():
    halves = [("multnomah", "A  -2", shapely.box(0, 0, 25, 100)), ("multnomah", "A  -3", shapely.box(25, 0, 50, 100))]
    assert _one(halves)["kind"] == "gone"
    assert _one([("multnomah", "A  -9", LOT)])["kind"] == "renumbered"
    assert _one([("multnomah", "A  -9", shapely.box(0, 0, 200, 200))])["kind"] == "gone"  # merged into a bigger lot
    assert _one([("clackamas", "A  -1", LOT)])["kind"] == "gone"  # another county's number


def _green(tlid, **over):
    return {
        "TLID": tlid, "design": "d", "colour": "green", "triage": "unknown", "if_signed": "yellow",
        "reasons": "RULE_UNVERIFIED", "if_signed_reasons": "", "flags": "", "fits": True, **over,
    }


def test_only_a_green_lot_is_held_and_nothing_else_on_it_moves():
    frame = pd.DataFrame([
        _green("A  -1"), _green("A  -2"), _green("A  -3"),
        _green("A  -4", colour="red", if_signed="red"), _green("B  -1"),
    ])
    said = {"said": "x"}
    readings = {
        ("multnomah", "A  -1"): {"kind": "cut", **said}, ("multnomah", "A  -2"): {"kind": "grew", **said},
        ("multnomah", "A  -3"): {"kind": "renumbered", **said}, ("multnomah", "A  -4"): {"kind": "gone", **said},
        ("clackamas", "B  -1"): {"kind": "gone", **said},
    }
    county = {t: "multnomah" for t in frame["TLID"]}
    got, lots = lot_map.held(frame, readings, county, "2026-11-14")
    assert lots == {"A  -1": "cut"}
    assert got["colour"].tolist() == ["yellow", "green", "green", "red", "green"]
    row = got.iloc[0]
    assert (row["triage"], row["if_signed"], row["fits"]) == ("unknown", "unknown", True)
    assert row["reasons"] == "RULE_UNVERIFIED,LOT_OUTLINE_CHANGED"
    assert row["if_signed_reasons"] == "LOT_OUTLINE_CHANGED"
    flag, = json.loads(row["flags"])
    assert flag["code"] == "LOT-OUTLINE-CHANGED" and "2026-11-14" in json.dumps(flag)
    pd.testing.assert_frame_equal(got.iloc[1:], frame.iloc[1:], check_dtype=False)
    # Two counties share a number and nobody said which this is: either's change holds it.
    del county["B  -1"]
    assert lot_map.held(frame, readings, county, "2026-11-14")[1] == {"A  -1": "cut", "B  -1": "gone"}


def test_the_reading_is_written_and_read_back(tmp_path):
    src = tmp_path / "2026-11-14"
    src.mkdir()
    lots = [("A  -1", "M", LOT), ("A  -2", "M", LOT), ("B  -1", "W", LOT)]
    pd.DataFrame({
        "TLID": [t for t, _, _ in lots], "COUNTY": [c for _, c, _ in lots], "wkb": [shapely.to_wkb(g) for *_, g in lots],
    }).to_parquet(tmp_path / "s4.parquet")
    new = [("A  -1", "M", LOT), ("B  -1", "W", shapely.box(0, 0, 50, 90))]
    (src / "rlis_taxlots.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"TLID": t, "COUNTY": c}, "geometry": json.loads(shapely.to_geojson(g))}
        for t, c, g in new
    ]}))
    lot_map.run(tmp_path / "s4.parquet", src / "rlis_taxlots.geojson", tmp_path / "out", log=lambda _m: None)
    got, meta = lot_map.read(tmp_path / "out")
    # A -2 lay on A -1's ground: the same ground is still one lot.
    assert {k: r["kind"] for k, r in got.items()} == {("multnomah", "A  -2"): "renumbered", ("washington", "B  -1"): "cut"}
    assert meta["map_date"] == "2026-11-14" and meta["by_kind"] == {"multnomah:renumbered": 1, "washington:cut": 1}
