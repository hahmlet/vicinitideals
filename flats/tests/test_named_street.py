"""The named-street fact: Estacada's NCR fourplex path, "within 200 feet of Eagle
Creek Rd, Hinman Rd, or a major collector". These tests pin what is measured
(only the two named streets, matched on RLIS name and type), that the answer is
True or False by the code's own 200 ft, and that nothing measured is nothing
answered."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import shapely
from shapely.geometry import LineString, box

from flats.geom.named_street import (
    BAND_ZONES,
    NAMED_STREET_FACT,
    REACH_FT,
    beyond_reach,
    beyond_reach_column,
    named_street_column,
    named_street_lines,
    observed_named_street,
    street_distances,
)
from flats.ingest.quadfit import OBSERVABLE, S4_COLUMNS, iter_rows, observed_facts
from flats.rules.conditions import CONDITIONS

EAGLE = LineString([(0, 0), (1000, 0)])
HINMAN = LineString([(0, 1000), (1000, 1000)])
EAGLE_LANE = LineString([(0, 500), (1000, 500)])


def test_only_the_two_named_streets_are_origins() -> None:
    lines = named_street_lines(
        ["EAGLE CREEK", "HINMAN", "EAGLE CREEK", "CURRIN", None],
        ["RD", "RD", "LN", "RD", None],
        [EAGLE, HINMAN, EAGLE_LANE, LineString([(0, 2000), (10, 2000)]), None],
    )
    assert lines == [EAGLE, HINMAN]


def test_the_answer_is_the_codes_own_two_hundred_feet() -> None:
    assert REACH_FT == 200.0
    assert observed_named_street(200.0) == {NAMED_STREET_FACT: True}
    assert observed_named_street(0.0) == {NAMED_STREET_FACT: True}
    assert observed_named_street(200.5) == {NAMED_STREET_FACT: False}
    assert observed_named_street(None) == {}
    assert observed_named_street(float("nan")) == {}


def test_distance_to_the_nearest_named_street() -> None:
    near = box(100, 150, 150, 190)
    far = box(100, 400, 150, 450)
    got = street_distances([near, far, None], [EAGLE, HINMAN])
    assert got[0] == 150.0
    assert got[1] == 400.0
    assert got[2] is None
    assert street_distances([near], []) == [None]


def test_the_fact_is_registered_and_observable() -> None:
    assert NAMED_STREET_FACT in CONDITIONS
    assert NAMED_STREET_FACT in OBSERVABLE


def test_the_rows_carry_each_lots_distance(tmp_path: Path) -> None:
    lots = pd.DataFrame(
        [
            {"TLID": "near", "jurisdiction": "estacada", "zone": "NCR", "wkb": shapely.to_wkb(box(100, 50, 150, 100))},
            {"TLID": "far", "jurisdiction": "estacada", "zone": "NCR", "wkb": shapely.to_wkb(box(100, 400, 150, 450))},
        ]
    )
    s4 = tmp_path / "s4_lots.parquet"
    s5o = tmp_path / "s5o_lots.parquet"
    lots[[c for c in S4_COLUMNS if c in lots] + ["wkb"]].to_parquet(s4, index=False)
    lots[["TLID"]].to_parquet(s5o, index=False)
    streets = tmp_path / "s1_streets.parquet"
    pd.DataFrame(
        {
            "name": ["EAGLE CREEK", "OTHER"],
            "ftype": ["RD", "ST"],
            "type": [1400, 1500],
            "alley": [False, False],
            "wkb": [shapely.to_wkb(EAGLE), shapely.to_wkb(LineString([(0, 420), (1000, 420)]))],
        }
    ).to_parquet(streets, index=False)

    got = {r["TLID"]: r for r in iter_rows(s4, s5o, streets=streets)}
    assert got["near"]["named_street_ft"] == 50.0
    assert got["far"]["named_street_ft"] == 400.0
    assert observed_facts(got["near"])[NAMED_STREET_FACT] is True
    assert observed_facts(got["far"])[NAMED_STREET_FACT] is False
    plain = {r["TLID"]: r for r in iter_rows(s4, s5o)}
    assert "named_street_ft" not in plain["far"]
    assert NAMED_STREET_FACT not in observed_facts(plain["far"])


def test_a_street_file_without_names_measures_nothing(tmp_path: Path) -> None:
    streets = tmp_path / "s1_streets.parquet"
    pd.DataFrame({"type": [1500], "alley": [False], "wkb": [shapely.to_wkb(EAGLE)]}).to_parquet(streets, index=False)
    frame = pd.DataFrame({"lot_wkb": [shapely.to_wkb(box(0, 0, 10, 10))]})
    assert named_street_column(frame, streets) == [None]


def test_the_dwelling_must_stand_inside_the_band_not_just_the_lot() -> None:
    # A lot that reaches the band but runs far beyond it: the ground past
    # 200 ft is what comes off, the ground inside stays.
    big = box(0, 50, 100, 900)
    off = beyond_reach(big, [EAGLE])
    assert off.bounds[1] == 200.0
    assert off.area == 100 * 700
    assert beyond_reach(box(0, 10, 50, 150), [EAGLE]).is_empty
    assert beyond_reach(big, []).equals(big)


def test_only_the_band_zones_carry_the_ground_beyond_reach(tmp_path: Path) -> None:
    assert ("estacada", "NCR") in BAND_ZONES
    big = shapely.to_wkb(box(0, 50, 100, 900))
    frame = pd.DataFrame(
        {
            "jurisdiction": ["estacada", "estacada", "canby"],
            "zone": ["NCR", "C-2", "NCR"],
            "lot_wkb": [big, big, big],
        }
    )
    streets = tmp_path / "s1_streets.parquet"
    pd.DataFrame(
        {"name": ["EAGLE CREEK"], "ftype": ["RD"], "wkb": [shapely.to_wkb(EAGLE)]}
    ).to_parquet(streets, index=False)
    got = beyond_reach_column(frame, streets)
    assert got[1] is None and got[2] is None
    assert shapely.from_wkb(got[0]).area == 100 * 700
    nameless = tmp_path / "bare.parquet"
    pd.DataFrame({"wkb": [shapely.to_wkb(EAGLE)]}).to_parquet(nameless, index=False)
    assert shapely.from_wkb(beyond_reach_column(frame, nameless)[0]).equals(shapely.from_wkb(big))


# --- the major-collector half (HUMAN_TODO 30 item 5, 2026-12-07) -------------


def _classed(name: str, cls: str):
    import json

    from shapely.geometry import shape

    from flats.geom.named_street import COLLECTOR_MAP
    from flats.rules.loader import AREAS_ROOT

    feats = json.loads((AREAS_ROOT / COLLECTOR_MAP).read_text(encoding="utf-8"))["features"]
    return [
        shape(f["geometry"])
        for f in feats
        if f["properties"]["STREETNAME"] == name and f["properties"]["tsp_class"] == cls
    ]


def test_the_collector_origins_are_the_figures_major_collectors_and_arterials() -> None:
    from flats.geom.named_street import COLLECTOR_CLASSES, collector_lines

    assert COLLECTOR_CLASSES == {"Major Collector", "Arterial"}
    got = collector_lines()
    assert got, "the traced 2024 TSP Figure 12 is held"
    duus = _classed("DUUS", "Major Collector")
    hwy = _classed("HWY 224", "Arterial")
    assert duus and hwy
    assert all(any(g.equals(d) for g in got) for d in duus + hwy)
    # Currin Creek Dr is a Minor Collector: not "major collector or higher".
    for currin in _classed("CURRIN CREEK", "Minor Collector"):
        assert not any(g.equals(currin) for g in got)


def test_a_planned_collector_is_not_an_origin(tmp_path: Path) -> None:
    import json

    from flats.geom.named_street import collector_lines

    line = {"type": "LineString", "coordinates": [[0, 0], [100, 0]]}
    fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "geometry": line, "properties": {"tsp_class": "Major Collector", "drawn_as": "Major Collector (planned)"}},
            {"type": "Feature", "geometry": line, "properties": {"tsp_class": "Minor Collector", "drawn_as": "Minor Collector"}},
            {"type": "Feature", "geometry": line, "properties": {"tsp_class": "Private", "drawn_as": "Local"}},
            {"type": "Feature", "geometry": line, "properties": {"tsp_class": "Arterial", "drawn_as": "Arterial"}},
        ],
    }
    path = tmp_path / "classes.geojson"
    path.write_text(json.dumps(fc), encoding="utf-8")
    assert len(collector_lines(path)) == 1
    assert collector_lines(tmp_path / "absent.geojson") == []


def test_an_estacada_lot_by_a_major_collector_is_within_reach(tmp_path: Path) -> None:
    """A small lot on SE Duus Rd (a Major Collector on Figure 12) is within
    reach in Estacada; the same lot filed under another city measures only to
    the named streets (Eagle Creek Rd here, far off)."""
    duus = _classed("DUUS", "Major Collector")[0]
    mid = duus.interpolate(0.5, normalized=True)
    near = shapely.to_wkb(shapely.buffer(shapely.Point(mid.x, mid.y), 5))
    streets = tmp_path / "s1_streets.parquet"
    pd.DataFrame(
        {"name": ["EAGLE CREEK"], "ftype": ["RD"], "wkb": [shapely.to_wkb(EAGLE)]}
    ).to_parquet(streets, index=False)
    frame = pd.DataFrame(
        {"jurisdiction": ["estacada", "canby"], "zone": ["NCR", "NCR"], "lot_wkb": [near, near]}
    )
    got = named_street_column(frame, streets)
    assert got[0] is not None and got[0] <= 5.0
    assert got[1] is not None and got[1] > REACH_FT
    assert observed_named_street(got[0]) == {NAMED_STREET_FACT: True}
    off = beyond_reach_column(frame, streets)
    assert shapely.from_wkb(off[0]).is_empty
    assert off[1] is None


def test_ncr_holds_the_eagle_creek_parking_ban_on_eagle_creek_only() -> None:
    """Steph 2026-12-08 (2026-12-08-estacada-ncr-eagle-creek-side-only): the
    Eagle Creek side only; the 2026-12-07 every-street ban is gone."""
    from flats.provenance.store import ProvenanceStore
    from flats.encode.load import load_trusted

    got = load_trusted(strict=False).rules.resolve("or/clackamas/estacada", "NCR")
    assert got.get("parking_front_prohibited") is None
    assert got.get("parking_behind_building_lines") is True
    assert got.get("parking_behind_building_lines_street") == "EAGLE CREEK RD"
    text = " ".join(ProvenanceStore().quote(got.values["parking_behind_building_lines"].prov.quote).split())
    assert "parking areas fronting Eagle Creek Rd" in text
    assert "only by landscaping and/or fencing" in text
