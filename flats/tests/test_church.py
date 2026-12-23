"""Church land: a tag from OpenStreetMap's places of worship, never a colour (FOLLOWUPS 293)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from flats.ingest import church

shapely = pytest.importorskip("shapely")
pd = pytest.importorskip("pandas")
pytest.importorskip("pyarrow")
from shapely.geometry import Point, box, mapping  # noqa: E402


def osm(geom, ident: str, **tags) -> dict:
    return {"type": "Feature", "properties": {"osm": ident, **tags}, "geometry": mapping(geom)}


def test_what_counts_as_a_place_of_worship() -> None:
    assert church.is_worship({"amenity": "place_of_worship"})
    assert church.is_worship({"building": "church"})
    assert church.is_worship({"landuse": "religious"})
    assert not church.is_worship({"amenity": "school", "religion": "christian"})  # a church's school is a school
    assert not church.is_worship({"building": "house"})


def test_a_lot_is_church_land_by_share_by_a_point_or_by_its_building() -> None:
    lots = [
        box(0, 0, 100, 100),  # campus outline covers 60%: share
        box(200, 0, 300, 100),  # a point stands on it
        box(400, 0, 700, 300),  # a church building covers 4% of it: its own point stands on it
        box(800, 0, 900, 100),  # a campus brushes 20% of it: nothing
        box(1000, 0, 1100, 100),  # a school: nothing
    ]
    features = [
        osm(box(0, 0, 60, 100), "way/1", landuse="religious", name="St A"),
        osm(Point(250, 50), "node/2", amenity="place_of_worship", name="Chapel B", religion="christian"),
        osm(box(500, 100, 560, 130), "way/3", amenity="place_of_worship", building="church", name="C"),
        osm(box(880, 0, 1000, 100), "way/4", landuse="religious"),
        osm(box(1000, 0, 1100, 100), "way/5", amenity="school"),
    ]
    got = church.classify(lots, features, share=0.5)
    assert [g and g["how"] for g in got] == ["share", "point", "outline", None, None]
    assert got[0]["share"] == pytest.approx(0.6) and got[0]["name"] == "St A"
    assert got[1]["religion"] == "christian"


def test_a_lot_both_ways_keeps_the_share() -> None:
    got = church.classify([box(0, 0, 100, 100)], [osm(box(0, 0, 100, 80), "way/1", amenity="place_of_worship")],
                          share=0.5)
    assert got[0]["how"] == "share"


def test_the_share_is_the_institutional_layers() -> None:
    from flats.geom.institutional import load_rules

    assert church.min_share() == load_rules().min_share


def test_the_step_writes_one_row_per_church_lot(tmp_path: Path) -> None:
    snap = tmp_path / "snap"
    snap.mkdir()
    (snap / "osm_worship.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        osm(Point(50, 50), "node/9", amenity="place_of_worship", name="Grace"),
    ]}), encoding="utf-8")
    (snap / "manifest.json").write_text(json.dumps({"datasets": {"osm_worship": {
        "status": "acquired", "file": "osm_worship.geojson", "sha256": "abc"}}}), encoding="utf-8")
    lots = pd.DataFrame([
        {"county": "washington", "tlid": "GRACE ", "wkb": shapely.to_wkb(box(0, 0, 100, 100))},
        {"county": "washington", "tlid": "HOUSE", "wkb": shapely.to_wkb(box(200, 0, 300, 100))},
    ])
    lots.to_parquet(tmp_path / "lots.parquet", index=False)

    meta = church.run(tmp_path / "lots.parquet", snap, tmp_path / "out", log=lambda _m: None)

    assert meta["church"] == 1 and meta["by_how"] == {"point": 1} and meta["sha256"] == "abc"
    assert church.keys(tmp_path / "out") == {("washington", "GRACE")}
    # The live api container has no parquet reader: the text copy alone must do.
    whole = church.read(tmp_path / "out").astype(object).fillna("").to_dict("records")
    (tmp_path / "out" / church.CHURCH).write_bytes(b"unreadable")
    assert church.read(tmp_path / "out").astype(object).fillna("").to_dict("records") == whole
    assert whole[0]["name"] == "Grace"
    with pytest.raises(SystemExit, match="osm_worship"):
        church.run(tmp_path / "lots.parquet", tmp_path, tmp_path / "none", log=lambda _m: None)


def test_the_dataset_is_fetched_beside_the_institutional_one() -> None:
    from flats.ingest.sources import Provides, load_pipeline

    ds = load_pipeline().datasets[church.OSM_KEY]
    assert ds.provides is Provides.worship
    assert "place_of_worship" in str(ds.query) and "religious" in str(ds.query)
    # The institutional extract does not select places of worship: churches are not institutional land.
    assert "place_of_worship" not in str(load_pipeline().datasets["osm_land_use"].query)
