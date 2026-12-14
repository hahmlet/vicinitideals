"""Unit tests for the s5o overlay/slope stage geometry helpers."""

from __future__ import annotations

import pytest

pytest.importorskip("yaml")
pytest.importorskip("shapely")
pytest.importorskip("pandas")

pytestmark = pytest.mark.unit


def _lots(rows):
    import pandas as pd

    return pd.DataFrame(rows)


def _spec(**over):
    from common import OverlaySpec

    base = dict(key="t", name="test", action="carve", jurisdictions=["gresham"])
    base.update(over)
    return OverlaySpec(**base)


def test_overlay_columns_any_touch_and_area():
    from shapely.geometry import box

    from s5o_overlays import overlay_columns

    lot_a = box(0, 0, 100, 100)        # half covered by the overlay
    lot_b = box(200, 0, 300, 100)      # boundary contact only (shares an edge)
    lot_c = box(0, 0, 100, 100)        # overlapped but wrong jurisdiction
    overlay = [box(50, 0, 200, 100)]
    lots = _lots([
        {"jurisdiction": "gresham", "lot_geom": lot_a},
        {"jurisdiction": "gresham", "lot_geom": lot_b},
        {"jurisdiction": "portland", "lot_geom": lot_c},
    ])
    flags, sqft = overlay_columns(lots, _spec(), overlay)
    assert list(flags) == [True, False, False]
    assert sqft[0] == pytest.approx(50 * 100, rel=1e-6)
    assert sqft[1] == 0.0 and sqft[2] == 0.0


def test_portland_1996_flood_area_flags_portland_lots_only():
    """PCC 24.50.040 E (FOLLOWUPS 202): the City's 1996 flood map is measured
    on Portland ground and nowhere else, as its own flag beside FEMA's."""
    from shapely.geometry import box

    from common import load_overlays
    from s0_acquire import PHASE2_LAYERS
    from s5o_overlays import overlay_columns

    [spec] = [o for o in load_overlays().overlays if o.key == "pdx_flood_1996"]
    assert spec.action == "flag" and spec.jurisdictions == ["portland"] and spec.buffer_ft == 0
    assert "24.50.040 E" in spec.citation
    assert PHASE2_LAYERS["overlay_pdx_flood_1996"]["url"].endswith("/Public/Hazard/MapServer/30")

    area = [box(50, 0, 200, 100)]
    lots = _lots([
        {"jurisdiction": "portland", "lot_geom": box(0, 0, 100, 100)},        # half inside
        {"jurisdiction": "portland", "lot_geom": box(400, 0, 500, 100)},      # outside
        {"jurisdiction": "gresham", "lot_geom": box(0, 0, 100, 100)},         # inside, not Portland
        {"jurisdiction": "multnomah_unincorporated", "home_jurisdiction": "portland",
         "lot_geom": box(0, 0, 100, 100)},                                    # a Portland pocket
    ])
    flags, sqft = overlay_columns(lots, spec, area)
    assert list(flags) == [True, False, False, True]
    assert sqft[0] == pytest.approx(50 * 100, rel=1e-6) and sqft[1] == sqft[2] == 0.0


def test_multnomah_county_part_5_maps_are_flags_on_county_ground():
    """MCC Part 5 (FOLLOWUPS 232, read 2026-11-29): the county's own overlay
    maps are published, so each is its own flag on unincorporated Multnomah.
    The SEC, WRG and GH rows are clipped to the county's zoning layer, which
    holds only county-administered land (the Portland pockets take Title 33);
    the 1996 flood row is not, since 39.5030 reaches all of the county."""
    from common import load_overlays
    from s0_acquire import PHASE2_LAYERS

    specs = {o.key: o for o in load_overlays().overlays if o.key.startswith("multco_")}
    layers = {
        "multco_flood_1996": "/AdditionalRegulatoryOverlays/MapServer/8",
        "multco_sec": "/EnvZoning/MapServer/0",
        "multco_sec_s": "/EnvZoning/MapServer/1",
        "multco_sec_h": "/EnvZoning/MapServer/2",
        "multco_sec_wr": "/EnvZoning/MapServer/5",
        "multco_willamette_greenway": "/EnvZoning/MapServer/8",
        "multco_geologic_hazard": "/EnvZoning/MapServer/15",
    }
    assert set(specs) == set(layers)
    for key, tail in layers.items():
        spec = specs[key]
        assert spec.action == "flag" and spec.jurisdictions == ["multnomah_unincorporated"]
        assert "MCC 39.5" in spec.citation
        assert PHASE2_LAYERS[f"overlay_{key}"]["url"].endswith(tail)
        clip = () if key == "multco_flood_1996" else ("multco_zoning",)
        assert tuple(spec.within_layers) == clip
    assert PHASE2_LAYERS["overlay_multco_zoning"]["url"].endswith("/BaseZoning/MapServer/0")


def test_portland_river_environmental_overlay_is_carved_on_portland_lots_only():
    """PCC 33.475.440.O (FOLLOWUPS 202, 2026-11-18): the River Environmental
    overlay "e" is carved whole on Portland ground and nowhere else."""
    from shapely.geometry import box

    from common import load_overlays
    from s0_acquire import PHASE2_LAYERS
    from s5o_overlays import carve_regions

    [spec] = [o for o in load_overlays().overlays if o.key == "pdx_river_e"]
    assert (spec.action, spec.layer, spec.within, spec.buffer_ft) == ("carve", "pdx_river_e", None, 0)
    assert spec.jurisdictions == ["portland"] and "33.475.440.O" in spec.citation
    assert PHASE2_LAYERS["overlay_pdx_river_e"]["url"].endswith("/BPS_Zoning_Code_Layers/MapServer/110")

    e = [box(50, 0, 200, 100)]
    lot = box(0, 0, 100, 100)
    lots = _lots([
        {"jurisdiction": "portland", "lot_geom": lot},                         # half inside
        {"jurisdiction": "portland", "lot_geom": box(400, 0, 500, 100)},       # clear of it
        {"jurisdiction": "gresham", "lot_geom": lot},                          # inside, not Portland
        {"jurisdiction": "multnomah_unincorporated", "home_jurisdiction": "portland",
         "lot_geom": lot},                                                     # a Portland pocket
    ])
    region = carve_regions(lots, [spec], {"pdx_river_e": e})
    assert region[0].equals(box(50, 0, 100, 100))
    assert region[1] is None and region[2] is None
    assert region[3].equals(box(50, 0, 100, 100))


def test_fill_holes_recovers_the_resource_a_buffer_ring_leaves_out():
    """A lot sitting inside a wetland must not read as clear ground.

    Wilsonville publishes SROZ_ImpactArea as the 25 ft ring around each
    Significant Resource and not the resource itself, so the polygon is a
    doughnut whose hole is the thing being protected. Screened as fetched, a
    lot entirely inside the resource intersects nothing and grades clear --
    the overlay reports the opposite of the truth on exactly the worst lots.

    Filling the interior rings recovers resource + buffer, which is the extent
    WDC 4.139.02 regulates. The check on the real layer: polygon 1 fetched as a
    ring is 3.12 acres, and filled it is 27.39 -- its own ACRES attribute says
    the resource is 24.27, and 24.27 + 3.12 = 27.39 to the penny.
    """
    from shapely.geometry import MultiPolygon, Polygon, box

    from s5o_overlays import _fill_holes

    ring = Polygon(
        box(0, 0, 100, 100).exterior.coords,
        [box(25, 25, 75, 75).exterior.coords],
    )
    assert ring.area == pytest.approx(10000 - 2500)
    filled = _fill_holes(ring)
    assert filled.area == pytest.approx(10000)
    assert not filled.interiors
    # A lot wholly inside the hole -- the case the unfilled layer misses.
    assert not ring.intersects(box(40, 40, 60, 60))
    assert filled.contains(box(40, 40, 60, 60))

    # Multipart geometry keeps every part.
    multi = MultiPolygon([ring, box(200, 0, 300, 100)])
    out = _fill_holes(multi)
    assert out.area == pytest.approx(20000)

    # Anything without interior rings is returned unchanged in area.
    plain = box(0, 0, 10, 10)
    assert _fill_holes(plain).area == pytest.approx(100)


def test_holes_only_keeps_the_resource_and_drops_the_ring():
    """Wilsonville's SROZ is the hole; the carve must take the hole alone."""
    from shapely.geometry import MultiPolygon, Polygon, box

    from s5o_overlays import _holes

    ring = Polygon(
        box(0, 0, 100, 100).exterior.coords,
        [box(25, 25, 75, 75).exterior.coords],
    )
    hole = _holes(ring)
    assert hole.area == pytest.approx(2500)
    assert hole.contains(box(40, 40, 60, 60))
    assert not hole.intersects(box(0, 0, 20, 20))
    multi = MultiPolygon([ring, box(200, 0, 300, 100)])
    assert _holes(multi).area == pytest.approx(2500)
    assert _holes(box(0, 0, 10, 10)).is_empty


def test_holes_only_and_fill_holes_cannot_both_be_set():
    with pytest.raises(ValueError):
        _spec(fill_holes=True, holes_only=True)


def _write_layer(path, features):
    import json

    path.write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": props, "geometry": geom}
        for props, geom in features
    ]}), encoding="utf-8")


def test_keep_where_and_within_read_only_the_named_part(tmp_path, monkeypatch):
    """Title 3's flood-only polygons stay out of a corridor carve; West Linn's
    100 ft reads only the stream inside a corridor polygon."""
    from shapely.geometry import box, mapping

    import s5o_overlays

    monkeypatch.setattr(s5o_overlays, "RAW_DIR", tmp_path)
    _write_layer(tmp_path / "overlay_t3.geojson", [
        ({"RIPARIAN": 1, "WETBUF": 0, "FEMA": 0}, mapping(box(0, 0, 10, 10))),
        ({"RIPARIAN": 0, "WETBUF": 1, "FEMA": 1}, mapping(box(20, 0, 30, 10))),
        ({"RIPARIAN": 0, "WETBUF": 0, "FEMA": 1}, mapping(box(40, 0, 50, 10))),
    ])
    kept = s5o_overlays._load_layer_geoms(
        "overlay_t3", keep_where={"RIPARIAN": [1], "WETBUF": [1]})
    assert sorted(g.bounds[0] for g in kept) == [0, 20]
    assert len(s5o_overlays._load_layer_geoms("overlay_t3")) == 3

    _write_layer(tmp_path / "overlay_line.geojson", [
        ({}, {"type": "LineString", "coordinates": [[0, 5], [100, 5]]}),
    ])
    _write_layer(tmp_path / "overlay_corr.geojson", [
        ({}, mapping(box(0, 0, 40, 10))),
    ])
    clipped = s5o_overlays._load_layer_geoms("overlay_line", within="overlay_corr")
    assert sum(g.length for g in clipped) == pytest.approx(40)
    assert s5o_overlays._load_layer_geoms("overlay_line", within="overlay_absent") is None


def test_drop_matching_leaves_out_the_named_lines_and_only_them(tmp_path, monkeypatch):
    """Milwaukie and Troutdale protect an intermittent stream only where 50
    acres drain to it (lakes-drainage, 2026-12-07): the small lines NHDPlus
    names are taken out of the NHD layer by permanent identifier. A line the
    drop layer does not name stays, and an absent drop layer drops nothing."""
    import s5o_overlays

    monkeypatch.setattr(s5o_overlays, "RAW_DIR", tmp_path)
    line = {"type": "LineString", "coordinates": [[0, 5], [100, 5]]}
    _write_layer(tmp_path / "overlay_nhd.geojson", [
        ({"permanent_identifier": "a"}, line),
        ({"permanent_identifier": "b"}, line),
        ({"permanent_identifier": None}, line),
        ({}, line),
    ])
    _write_layer(tmp_path / "overlay_small.geojson", [
        ({"permanent_identifier": "b"}, line),
        ({"permanent_identifier": "z"}, line),  # not on the NHD layer
        ({"permanent_identifier": None}, line),  # names nothing
    ])
    kept = s5o_overlays._load_layer_geoms(
        "overlay_nhd", drop_matching=("overlay_small", "permanent_identifier"))
    assert len(kept) == 3  # a, and the two lines with no identifier
    gone = s5o_overlays._load_layer_geoms(
        "overlay_nhd", drop_matching=("overlay_absent", "permanent_identifier"))
    assert len(gone) == 4


def test_drop_matching_is_parsed_and_read_once_per_reading():
    from common import OverlaySpec

    spec = OverlaySpec(key="k", name="n", action="flag", source="nhd",
                       drop_matching={"layer": "small", "field": "permanent_identifier"})
    assert spec.layer == "nhd"
    assert (spec.drop_matching.layer, spec.drop_matching.field) == ("small", "permanent_identifier")
    assert OverlaySpec(key="k", name="n", action="flag").drop_matching is None


def test_within_several_layers_inset_keeps_only_the_resource_area(tmp_path, monkeypatch):
    """Portland 33.430.050: the transition area is the first 25 ft in from the
    combined outer edge of abutting p and c zones; the rest is resource area.

    p is x 0-100, c abuts it at x 100-200, both y 0-100. Inset from the merged
    outline, p keeps x 25-100 (no band along the shared edge) and y 25-75.
    """
    from shapely.geometry import box, mapping

    import s5o_overlays

    monkeypatch.setattr(s5o_overlays, "RAW_DIR", tmp_path)
    _write_layer(tmp_path / "overlay_p.geojson", [({}, mapping(box(0, 0, 100, 100)))])
    _write_layer(tmp_path / "overlay_c.geojson", [({}, mapping(box(100, 0, 200, 100)))])
    _write_layer(tmp_path / "overlay_far.geojson", [({}, mapping(box(500, 0, 510, 10)))])

    (core,) = s5o_overlays._load_layer_geoms(
        "overlay_p", within=("overlay_p", "overlay_c"), within_inset_ft=25)
    assert core.bounds == pytest.approx((25, 25, 100, 75))
    # Inset from p alone would also band the edge p shares with c.
    (alone,) = s5o_overlays._load_layer_geoms(
        "overlay_p", within=("overlay_p",), within_inset_ft=25)
    assert alone.bounds == pytest.approx((25, 25, 75, 75))
    # A feature the area never reaches is dropped, not kept whole.
    assert s5o_overlays._load_layer_geoms(
        "overlay_far", within=("overlay_p", "overlay_c"), within_inset_ft=25) == []
    assert s5o_overlays._load_layer_geoms(
        "overlay_p", within=("overlay_p", "overlay_absent"), within_inset_ft=25) is None


def test_within_inset_needs_a_within_and_shrinks_inward():
    with pytest.raises(ValueError):
        _spec(within_inset_ft=25)
    with pytest.raises(ValueError):
        _spec(within="x", within_inset_ft=-5)
    assert _spec(within=["a", "b"], within_inset_ft=25).within_layers == ("a", "b")
    assert _spec(within="a").within_layers == ("a",)
    assert _spec().within_layers == ()


def test_carve_envelopes_subtracts_buffered_overlay():
    from shapely.geometry import box

    from s5o_overlays import carve_envelopes

    env = box(0, 0, 100, 100)
    lots = _lots([
        {"jurisdiction": "gresham", "geom": env},
        {"jurisdiction": "portland", "geom": env},  # rule doesn't apply here
    ])
    spec = _spec(buffer_ft=10)
    carved = carve_envelopes(lots, [spec], {"t": [box(90, -10, 200, 110)]})
    # overlay edge at x=90 minus 10 ft buffer -> buildable ends at x=80
    assert carved[0].area == pytest.approx(80 * 100, rel=1e-3)
    assert carved[1].area == pytest.approx(100 * 100, rel=1e-9)


def test_the_carve_region_takes_off_what_the_carve_took():
    """(lot - strips) - region is s5o's envelope, and reaches past it.

    FLATS cuts its own setback strips and takes the recorded region off
    them; the region is measured against the lot so ground a looser
    setback leaves is still carved.
    """
    import pandas as pd
    from shapely.geometry import box

    from s5o_overlays import carve_envelopes, carve_regions

    lot = box(0, 0, 100, 100)
    env = box(10, 10, 90, 90)
    lots = pd.DataFrame(
        [
            {"jurisdiction": "gresham", "geom": env, "lot_geom": lot},
            {"jurisdiction": "portland", "geom": env, "lot_geom": lot},
            {"jurisdiction": "gresham", "geom": env, "lot_geom": box(500, 500, 600, 600)},
        ]
    )
    spec = _spec(buffer_ft=10)
    layer = {"t": [box(95, -10, 200, 110)]}
    carved = carve_envelopes(lots, [spec], layer)
    region = carve_regions(lots, [spec], layer)
    assert region[0].equals(box(85, 0, 100, 100))
    assert env.difference(region[0]).equals(carved[0])
    # A looser strip leaves ground behind x=85 the carve still takes.
    assert lot.difference(region[0]).area == pytest.approx(85 * 100)
    assert region[1] is None  # the layer does not apply here
    assert region[2] is None  # nothing touches this lot


def test_carve_can_empty_an_envelope():
    from shapely.geometry import box

    from s5o_overlays import carve_envelopes

    lots = _lots([{"jurisdiction": "gresham", "geom": box(0, 0, 50, 50)}])
    carved = carve_envelopes(lots, [_spec()], {"t": [box(-10, -10, 60, 60)]})
    assert carved[0].is_empty


def test_dem_stats_on_synthetic_ramp(tmp_path):
    rasterio = pytest.importorskip("rasterio")
    import math

    import numpy as np
    from rasterio.transform import from_origin
    from shapely.geometry import box

    from s5o_overlays import DemIndex

    # 10% uniform ramp: elevation rises 0.1 ft per ft of x. Tile written in
    # the working CRS so the 2913->tile transform is the identity.
    minx, maxy = 7_000_000.0, 600_100.0
    cols = np.arange(100, dtype=np.float32)
    elev = np.tile(0.1 * cols, (100, 1))
    with rasterio.open(
        tmp_path / "ramp.tif", "w", driver="GTiff", height=100, width=100,
        count=1, dtype="float32", crs="EPSG:2913",
        transform=from_origin(minx, maxy, 1, 1),
    ) as ds:
        ds.write(elev, 1)

    dem = DemIndex(tmp_path)
    poly = box(minx + 20, maxy - 80, minx + 80, maxy - 20)
    mean, p85, mx = dem.stats(poly)
    for v in (mean, p85, mx):
        assert v == pytest.approx(10.0, abs=0.5)

    # Polygon outside every tile -> NaNs, not a crash.
    far = box(7_100_000, 700_000, 7_100_010, 700_010)
    assert all(math.isnan(v) for v in dem.stats(far))

    # Sliver narrower than one pixel rounds to a zero-size window —
    # rasterio's Window.intersection raises on empty overlap; must be NaNs,
    # not a WindowError (crashed the 2026-07-27 production run 60k lots in).
    sliver = box(minx + 50.0, maxy - 50.2, minx + 50.1, maxy - 50.0)
    assert all(math.isnan(v) for v in dem.stats(sliver))

    # tile_of: inside -> 0, outside -> None (drives the tile-sorted loop).
    assert dem.tile_of(poly) == 0
    assert dem.tile_of(far) is None


# --- FOLLOWUPS 204 (2026-11-18): Portland "s", Oregon City 17.44 and 17.48 ---


def _one(key):
    from common import load_overlays

    [spec] = [o for o in load_overlays().overlays if o.key == key]
    return spec


def test_portland_scenic_overlay_flags_portland_lots_only():
    """PCC 33.480: every Portland lot the "s" overlay touches is flagged; the
    scenic corridor setback itself is FLATS's, per street line."""
    from shapely.geometry import box

    from s0_acquire import PHASE2_LAYERS
    from s5o_overlays import overlay_columns

    spec = _one("pdx_scenic")
    assert spec.action == "flag" and spec.jurisdictions == ["portland"] and spec.buffer_ft == 0
    assert "33.480.035" in spec.citation
    assert PHASE2_LAYERS["overlay_pdx_scenic"]["url"].endswith("/BPS_Zoning_Code_Layers/MapServer/137")

    s = [box(50, 0, 200, 100)]
    lot = box(0, 0, 100, 100)
    lots = _lots([
        {"jurisdiction": "portland", "lot_geom": lot},                         # half inside
        {"jurisdiction": "portland", "lot_geom": box(400, 0, 500, 100)},       # clear of it
        {"jurisdiction": "gresham", "lot_geom": lot},                          # inside, not Portland
        {"jurisdiction": "portland", "lot_geom": box(-50, 0, 50, 100)},        # the overlay stops at its line
    ])
    flags, sqft = overlay_columns(lots, spec, s)
    assert list(flags) == [True, False, False, False]
    assert sqft[0] == pytest.approx(50 * 100, rel=1e-6)


def test_oregon_city_geologic_hazards_flag_the_site_and_carve_the_core(tmp_path, monkeypatch):
    """OCMC 17.44: the whole overlay flags the property (17.44.025); the
    landslide, landslide-buffer and slope polygons are carved (17.44.060.H);
    the slope buffer alone is flagged and not carved."""
    from shapely.geometry import box, mapping

    import s5o_overlays
    from s0_acquire import PHASE2_LAYERS
    from s5o_overlays import carve_regions, overlay_columns

    site, core = _one("oregon_city_geohazard"), _one("oregon_city_geohazard_core")
    assert (site.action, site.layer) == ("flag", "oregon_city_geohazard")
    assert (core.action, core.layer, core.buffer_ft) == ("carve", "oregon_city_geohazard", 0)
    assert site.jurisdictions == core.jurisdictions == ["oregon_city"]
    assert not site.keep_where
    assert core.keep_where == {"IN_LANDSLIDE": ["Y"], "IN_LANDSLIDE_BUFFER": ["Y"], "IN_SLOPE": ["Y"]}
    held = PHASE2_LAYERS["overlay_oregon_city_geohazard"]
    assert held["url"].endswith("/HazardsAndFloodInfo_PUBLIC/MapServer/11")
    assert set(core.keep_where) <= set(held["fields"])

    def marks(**yes):
        base = dict.fromkeys(("IN_SLOPE", "IN_SLOPE_BUFFER", "IN_LANDSLIDE", "IN_LANDSLIDE_BUFFER"), "N")
        base.update({k: "Y" for k in yes})
        return base

    monkeypatch.setattr(s5o_overlays, "RAW_DIR", tmp_path)
    _write_layer(tmp_path / "overlay_oregon_city_geohazard.geojson", [
        (marks(IN_LANDSLIDE=1), mapping(box(0, 0, 20, 100))),            # a mapped landslide
        (marks(IN_LANDSLIDE_BUFFER=1), mapping(box(20, 0, 40, 100))),    # its buffer
        (marks(IN_SLOPE=1), mapping(box(200, 0, 220, 100))),             # a 25 percent slope
        (marks(IN_SLOPE_BUFFER=1), mapping(box(220, 0, 260, 100))),      # the slope's buffer
    ])
    whole = s5o_overlays._load_layer_geoms("overlay_oregon_city_geohazard")
    kept = s5o_overlays._load_layer_geoms("overlay_oregon_city_geohazard", keep_where=core.keep_where)
    assert len(whole) == 4 and sorted(g.bounds[0] for g in kept) == [0, 20, 200]

    lots = _lots([
        {"jurisdiction": "oregon_city", "lot_geom": box(0, 0, 100, 100)},      # landslide and buffer on it
        {"jurisdiction": "oregon_city", "lot_geom": box(210, 0, 300, 100)},    # slope and slope buffer
        {"jurisdiction": "oregon_city", "lot_geom": box(230, 0, 300, 100)},    # the slope buffer only
        {"jurisdiction": "oregon_city", "lot_geom": box(400, 0, 500, 100)},    # clear of the overlay
        {"jurisdiction": "west_linn", "lot_geom": box(0, 0, 100, 100)},        # inside, not Oregon City
    ])
    flags, _ = overlay_columns(lots, site, whole)
    assert list(flags) == [True, True, True, False, False]
    region = carve_regions(lots, [core], {"oregon_city_geohazard_core": kept})
    assert region[0].equals(box(0, 0, 40, 100))
    assert region[1].equals(box(210, 0, 220, 100))
    assert region[2] is None and region[3] is None and region[4] is None


def test_oregon_city_greenway_flags_oregon_city_lots_only():
    """OCMC 17.48.050: a Greenway permit for all developments, as Milwaukie's
    conditional use is -- a flag since Steph 2026-12-12 (a closer look, FLATS
    rulings.yaml 2026-12-12-greenway-permit-yellow-*), measured on Oregon City
    ground alone."""
    from shapely.geometry import box

    from s0_acquire import PHASE2_LAYERS
    from s5o_overlays import overlay_columns

    spec, mil = _one("oregon_city_greenway"), _one("milwaukie_greenway")
    assert spec.action == mil.action == "flag"
    assert spec.jurisdictions == ["oregon_city"] and "17.48.050" in spec.citation
    assert PHASE2_LAYERS["overlay_oregon_city_greenway"]["url"].endswith(
        "/WaterAndNaturalResources/MapServer/10")

    wrg = [box(0, 0, 150, 100)]
    lots = _lots([
        {"jurisdiction": "oregon_city", "lot_geom": box(0, 0, 100, 100)},      # whole lot inside
        {"jurisdiction": "oregon_city", "lot_geom": box(100, 0, 200, 100)},    # part inside
        {"jurisdiction": "oregon_city", "lot_geom": box(400, 0, 500, 100)},    # outside
        {"jurisdiction": "milwaukie", "lot_geom": box(0, 0, 100, 100)},        # inside, not Oregon City
    ])
    flags, _ = overlay_columns(lots, spec, wrg)
    assert list(flags) == [True, True, False, False]


def test_clackamas_landslides_flag_the_lot_and_carve_the_mapped_ground():
    """ZDO 1003.02: no development in an area of land movement short of a
    Type II permit -- the state's mapped deposits and scarp flanks are carved,
    and the unincorporated lot holding any of either is flagged."""
    from shapely.geometry import box

    from s0_acquire import DSL_BBOX_4326, PHASE2_LAYERS
    from s5o_overlays import carve_regions, overlay_columns

    for key, layer in (("clackamas_landslide", "/SLIDO_Inventory/MapServer/11"),
                       ("clackamas_landslide_scarp", "/SLIDO_Inventory/MapServer/3")):
        site, core = _one(key), _one(f"{key}_core")
        assert (site.action, site.layer) == ("flag", key)
        assert (core.action, core.layer, core.buffer_ft) == ("carve", key, 0)
        assert site.jurisdictions == core.jurisdictions == ["clackamas_unincorporated"]
        assert not site.keep_where and not core.keep_where
        assert "1003.02(A)" in site.citation and "No development or grading shall be allowed" in core.citation
        held = PHASE2_LAYERS[f"overlay_{key}"]
        assert held["url"].endswith(layer) and held["bbox"] == DSL_BBOX_4326

    site, core = _one("clackamas_landslide"), _one("clackamas_landslide_core")
    slide = [box(0, 0, 60, 100)]
    lots = _lots([
        {"jurisdiction": "clackamas_unincorporated", "lot_geom": box(0, 0, 50, 100)},     # whole lot on it
        {"jurisdiction": "clackamas_unincorporated", "lot_geom": box(40, 0, 140, 100)},   # a fan across one end
        {"jurisdiction": "clackamas_unincorporated", "lot_geom": box(61, 0, 161, 100)},   # a foot clear of it
        {"jurisdiction": "clackamas_unincorporated", "lot_geom": box(400, 0, 500, 100)},  # clear
        {"jurisdiction": "gladstone", "lot_geom": box(0, 0, 50, 100)},                    # on it, a city's lot
    ])
    flags, _ = overlay_columns(lots, site, slide)
    assert list(flags) == [True, True, False, False, False]
    region = carve_regions(lots, [core], {"clackamas_landslide_core": slide})
    assert region[0].equals(box(0, 0, 50, 100))       # nothing left to stand on
    assert region[1].equals(box(40, 0, 60, 100))      # the pod must stand clear of this
    assert region[2] is None and region[3] is None and region[4] is None


def test_gladstone_landslide_ground_is_flagged_and_never_carved():
    """GMC 17.58.020(2): a study before the building permit on unstable soils,
    ruled YELLOW with a note (2026-11-18-gladstone-landslide-yellow-note). The
    county's SLIDO layers flag a Gladstone lot that holds any of them and carve
    nothing; the county's own keys still pass Gladstone by."""
    from shapely.geometry import box

    from s5o_overlays import carve_regions, overlay_columns

    slide = [box(0, 0, 60, 100)]
    lots = _lots([
        {"jurisdiction": "gladstone", "lot_geom": box(40, 0, 140, 100)},                 # holds some of it
        {"jurisdiction": "gladstone", "lot_geom": box(61, 0, 161, 100)},                 # a foot clear
        {"jurisdiction": "clackamas_unincorporated", "lot_geom": box(0, 0, 50, 100)},    # the county's own
    ])
    for key, county in (("gladstone_landslide", "clackamas_landslide"),
                        ("gladstone_landslide_scarp", "clackamas_landslide_scarp")):
        site = _one(key)
        assert (site.action, site.layer, site.jurisdictions) == ("flag", county, ["gladstone"])
        assert "17.58.020(2)" in site.citation
        flags, _ = overlay_columns(lots, site, slide)
        assert list(flags) == [True, False, False]
    region = carve_regions(lots, [_one("clackamas_landslide_core")], {"clackamas_landslide_core": slide})
    assert region[0] is None and region[1] is None


def test_sandy_and_estacada_flag_the_dogami_landslide_ground_and_never_carve():
    """Sandy SDC 17.56.10 applies the hillside chapter to slope hazards mapped
    by DOGAMI (an engineering geology report, 17.56.40 Table 1 row C);
    Estacada EMC 16.68.030 4.1 asks a geotechnical analysis of a recent
    landslide and of all property within 100 ft of it. Both ruled YELLOW with
    a note (2026-12-08-sandy- / estacada-landslide-yellow-note): the county's
    SLIDO layers flag the lot, Estacada's grown by the 100 ft the code states,
    and nothing is carved."""
    import shapely
    from shapely.geometry import box

    from s5o_overlays import overlay_columns

    slide = [box(0, 0, 60, 100)]
    lots = _lots([
        {"jurisdiction": "sandy", "lot_geom": box(40, 0, 140, 100)},       # holds some of it
        {"jurisdiction": "sandy", "lot_geom": box(61, 0, 161, 100)},       # a foot clear
        {"jurisdiction": "estacada", "lot_geom": box(150, 0, 250, 100)},   # 90 ft off: within 100
        {"jurisdiction": "estacada", "lot_geom": box(170, 0, 270, 100)},   # 110 ft off: clear
        {"jurisdiction": "gladstone", "lot_geom": box(40, 0, 140, 100)},   # not theirs
    ])
    for key, county, city, buffer_ft, want in (
            ("sandy_landslide", "clackamas_landslide", "sandy", 0, [True, False, False, False, False]),
            ("sandy_landslide_scarp", "clackamas_landslide_scarp", "sandy", 0, [True, False, False, False, False]),
            ("estacada_landslide", "clackamas_landslide", "estacada", 100, [False, False, True, False, False]),
            ("estacada_landslide_scarp", "clackamas_landslide_scarp", "estacada", 100, [False, False, True, False, False])):
        site = _one(key)
        assert (site.action, site.layer, site.jurisdictions, site.buffer_ft) == ("flag", county, [city], buffer_ft)
        assert ("17.56.10" if city == "sandy" else "16.68.030") in site.citation
        measured = [shapely.buffer(g, buffer_ft) for g in slide] if buffer_ft else slide
        flags, _ = overlay_columns(lots, site, measured)
        assert list(flags) == want, key


def test_clackamas_floodplain_district_carves_the_flood_fringe_there_only():
    """ZDO 845.01(3): no quadplex or townhouse development in the Floodplain
    Management District, which 703.04 applies to FEMA's flood area. The
    fringe every other jurisdiction builds in with a raised floor is carved
    in the unincorporated county, and stays fema_sfha's flag on the lot."""
    from shapely.geometry import box

    from s5o_overlays import carve_regions, overlay_columns

    fmd, fringe = _one("clackamas_fmd"), _one("fema_sfha")
    assert (fmd.action, fmd.layer, fmd.buffer_ft) == ("carve", "fema_sfha", 0)
    assert fmd.jurisdictions == ["clackamas_unincorporated"]
    assert "845.01(3)" in fmd.citation and "703.04" in fmd.citation and "703.05(J)" in fmd.citation
    assert (fringe.action, fringe.layer, fringe.jurisdictions) == ("flag", "fema_sfha", "all")

    sfha = [box(0, 0, 30, 100)]
    lots = _lots([
        {"jurisdiction": "clackamas_unincorporated", "lot_geom": box(0, 0, 30, 100)},    # wholly in the district
        {"jurisdiction": "clackamas_unincorporated", "lot_geom": box(10, 0, 110, 100)},  # the district on one end
        {"jurisdiction": "clackamas_unincorporated", "lot_geom": box(200, 0, 300, 100)}, # clear
        {"jurisdiction": "gresham", "lot_geom": box(10, 0, 110, 100)},                   # fringe, by right there
    ])
    region = carve_regions(lots, [fmd], {"clackamas_fmd": sfha})
    assert region[0].equals(box(0, 0, 30, 100))
    assert region[1].equals(box(10, 0, 30, 100))
    assert region[2] is None and region[3] is None
    flags, _ = overlay_columns(lots, fringe, sfha)
    assert list(flags) == [True, True, False, True]


def test_gresham_s_hgro_is_carved_on_its_own_layer_beside_the_high_slope_subarea():
    """GDC 5.0210(A)(1) and 5.0211(A) (FOLLOWUPS 222, 2026-11-28): layer 8 is
    HSS alone, layer 9 the whole HGRO; each is carved on Gresham ground only."""
    from shapely.geometry import box

    from common import load_overlays
    from s0_acquire import PHASE2_LAYERS
    from s5o_overlays import carve_regions

    specs = {o.key: o for o in load_overlays().overlays}
    hgro, hss = specs["gresham_hgro"], specs["gresham_hillside"]
    assert (hgro.action, hgro.layer, hgro.buffer_ft) == ("carve", "gresham_hgro", 0)
    assert (hss.action, hss.layer) == ("carve", "gresham_hillside")
    assert specs["gresham_hgro_site"].layer == "gresham_hgro"
    assert specs["gresham_hgro_site"].action == "flag"
    assert PHASE2_LAYERS["overlay_gresham_hgro"]["url"].endswith("/Environmental/MapServer/9")
    assert PHASE2_LAYERS["overlay_gresham_hillside"]["url"].endswith("/Environmental/MapServer/8")
    for key, n in (("gresham_pra", 13), ("gresham_butte_scenic", 6), ("gresham_open_space", 4)):
        assert PHASE2_LAYERS[f"overlay_{key}"]["url"].endswith(f"/Environmental/MapServer/{n}")

    lot = box(0, 0, 100, 100)
    lots = _lots([
        {"jurisdiction": "gresham", "lot_geom": lot},                          # half inside
        {"jurisdiction": "portland", "lot_geom": lot},                         # inside, not Gresham
    ])
    region = carve_regions(lots, [hgro], {"gresham_hgro": [box(50, 0, 200, 100)]})
    assert region[0].equals(box(50, 0, 100, 100))
    assert region[1] is None
