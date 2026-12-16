"""Lane holds-misc (2026-12-05): three holds read again.

1. Hillsboro's station bands read the station as the land its code defines,
   both ways (:mod:`flats.geom.station_land`), instead of a point with 100 ft
   of doubt.
2. A lot depth nobody measured releases a design that clears at the deepest
   depth of every band the lot can reach (:func:`depth_checked`).
3. Washington County's Local Street Connectivity hold keeps its question,
   with CDC 408 read and cited.
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

import pytest
import shapely
from shapely.geometry import box, shape
from shapely.ops import unary_union

from flats.geom import station_land
from flats.ingest.quadfit import depth_bound_ft, depth_readings_to, transit_from_row
from flats.rules.loader import load_rules
from flats.rules.model import Band
from flats.rules.resolver import RuleSet
from flats.score import flags as flag_plan

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "provenance/docs"
HILLSBORO = "or/washington/hillsboro"
POD = ("multi_story", "attached_wall", "low_rise")
LAND = "lrt_station_land_ft"


@pytest.fixture(scope="module")
def rules() -> RuleSet:
    return RuleSet(load_rules())


def _line(ref: str) -> str:
    """The stored text a ``path#Lnn`` (or ``#La-Lb``) citation names."""
    path, _, lines = ref.partition("#L")
    text = (DOCS / path).read_text(encoding="utf-8").splitlines()
    first, _, last = lines.partition("-L")
    return "\n".join(text[int(first) - 1 : int(last or first)])


# --- 1. the station as land ---------------------------------------------------


def test_hillsboro_measures_to_the_nearest_point_of_a_station_that_is_land() -> None:
    assert "measured from nearest point to nearest point" in _line(
        "or/washington/hillsboro/12.01/12.01.400.txt#L10"
    )
    definition = _line("or/washington/hillsboro/12.01/12.01.500.txt#L654")
    assert definition.startswith("Transit Station. Land owned or held")
    assert "station platform, park and ride lots" in definition


@pytest.mark.parametrize(
    ("far", "near", "want"),
    [
        (1290.0, 1100.0, False),  # the platform is within 1,300 ft: inside
        (1400.0, 1310.0, True),  # even the widest land is beyond
        (1350.0, 1250.0, None),  # the readings straddle the line
        (1300.0, 0.0, False),
    ],
)
def test_a_band_on_an_interval_places_a_lot_only_where_both_ends_agree(far, near, want) -> None:
    band = Band(measure=LAND, more_than=1300)
    assert band.holds({LAND: far, f"{LAND}:near": near}) is want


def test_without_its_near_end_the_measure_keeps_the_points_doubt() -> None:
    band = Band(measure=LAND, more_than=1300)
    assert band.holds({LAND: 1350.0}) is None
    assert band.holds({LAND: 1450.0}) is True


def test_every_hillsboro_station_band_reads_the_land() -> None:
    text = (ROOT / "config/jurisdictions/or/washington/hillsboro.yaml").read_text(encoding="utf-8")
    assert "measure: lrt_station_ft" not in text
    assert text.count(f"measure: {LAND},") == 7


def test_the_land_file_traces_a_platform_at_every_station_it_names() -> None:
    data = json.loads(station_land.LAND_FILE.read_text(encoding="utf-8"))
    assert set(data["source"]) >= {"built_by", "retrieved", "stations", "osm", "taxlots", "traced"}
    readings = {f["properties"]["reading"] for f in data["features"]}
    assert readings == {"platform", "land"}
    for name in data["source"]["traced"]:
        platforms = [
            f for f in data["features"]
            if f["properties"]["station"] == name and f["properties"]["reading"] == "platform"
        ]
        assert platforms, name


def _platforms():
    data = json.loads(station_land.LAND_FILE.read_text(encoding="utf-8"))
    return [shape(f["geometry"]) for f in data["features"] if f["properties"]["reading"] == "platform"]


def test_the_far_end_is_the_platform_and_the_near_end_never_passes_the_points_doubt() -> None:
    platform = _platforms()[0]
    x, y = platform.centroid.x, platform.centroid.y
    lot = box(x + 2000, y + 2000, x + 2060, y + 2100)
    to_platform = lot.distance(unary_union(_platforms()))
    point = to_platform + 90.0
    far, near = station_land.bounds(lot, point)
    assert far == pytest.approx(to_platform + station_land.TOL_FT, abs=0.1)
    assert near <= point - 100.0
    # The point distance caps the far end: an untraced station counts.
    far2, near2 = station_land.bounds(lot, 500.0)
    assert far2 == 500.0 and near2 == 400.0


def test_only_a_hillsboro_lot_with_a_shape_and_a_point_distance_is_measured() -> None:
    platform = _platforms()[0]
    lot = box(platform.centroid.x + 900, platform.centroid.y, platform.centroid.x + 950, platform.centroid.y + 100)
    row = {"jurisdiction": "hillsboro", "lot_wkb": shapely.to_wkb(lot), "lrt_station_ft": 1000.0}
    got = dict(transit_from_row(row))
    assert set(got) == {"lrt_station_ft", LAND, f"{LAND}:near"}
    assert got[f"{LAND}:near"] <= got[LAND] <= 1000.0
    assert station_land.from_row({**row, "lrt_station_ft": None}, HILLSBORO) == ()
    assert station_land.from_row({**row, "lot_wkb": None}, HILLSBORO) == ()
    assert station_land.from_row(row, "or/washington/beaverton") == ()


@pytest.mark.parametrize(
    ("zone", "field", "far", "near", "want"),
    [
        ("SCR-V", "min_density_du_per_acre", 1290.0, 1150.0, 24),
        ("SCR-V", "min_density_du_per_acre", 2590.0, 2480.0, 15),
        ("SCR-V", "min_far", 1296.0, 1100.0, 0.5),
        ("SCR-DNC", "min_density_du_per_acre", 1281.0, 1222.4, 15),
    ],
)
def test_a_lot_whose_platform_is_inside_the_line_takes_the_inside_row(
    rules, zone, field, far, near, want
) -> None:
    got = rules.resolve(HILLSBORO, zone, POD, lot={LAND: far, f"{LAND}:near": near})
    assert got.values[field].value == want


def test_a_lot_whose_readings_straddle_the_line_stays_held(rules) -> None:
    got = rules.resolve(HILLSBORO, "SCR-V", POD, lot={LAND: 1350.0, f"{LAND}:near": 1250.0})
    assert "min_density_du_per_acre" in got.ambiguous


# --- 2. a depth nobody measured, read at its deepest ---------------------------


def test_portland_measures_depth_between_two_lot_lines() -> None:
    assert "measured from the midpoints of opposite lot lines" in _line(
        "or/multnomah/portland/33.930.txt#L376-L377"
    )


def test_the_deepest_a_lot_can_be_is_its_diameter() -> None:
    from flats.tests.test_portland_map_120 import _lot, load_trusted

    corpus = load_trusted(strict=False).rules
    lot = _lot(corpus, "RM1", 60, 80)
    assert depth_bound_ft(lot) == pytest.approx(100.0)
    assert depth_bound_ft(dataclasses.replace(lot, lot_geom=None)) is None


def test_the_deepest_readings_stop_at_the_bound(rules) -> None:
    got = depth_readings_to(rules, 120.0)
    assert {99.99, 100.0, 120.0} <= set(got)
    assert max(got) == 120.0 and 160.0 not in got


@pytest.fixture(scope="module")
def corpus():
    from flats.encode.load import load_trusted

    return load_trusted(strict=False).rules


def _undepthed_rm1(corpus, w, d):
    from flats.tests.test_portland_map_120 import EASTERN, FRONTAGE, _answered, _lot, _undepthed

    # Each its own TLID: a screen keeps what it read per lot.
    lot = dataclasses.replace(_lot(corpus, "RM1", w, d), tlid=f"1N2E21AD  -9{w:03d}{d:03d}")
    return _answered(_undepthed(lot), **{FRONTAGE: True, EASTERN: True, "corner_lot": False})


def test_a_lot_that_clears_at_its_deepest_reading_is_no_longer_held_for_depth(corpus) -> None:
    from flats.tests.test_portland_map_120 import _screen

    got = _screen(corpus, _undepthed_rm1(corpus, 90, 98))
    assert "RULE-AMBIGUOUS" not in {f.code for f in got.flags}
    assert not got.binds


def test_a_lot_that_misses_at_its_deepest_reading_is_never_green(corpus) -> None:
    # 85 x 86 ft is GREEN measured; unmeasured, its 120.9 ft diameter puts a
    # quarter of that behind the building and the fit misses, so it is held.
    # (2026-12-16, rel21: was 100 x 90 ft, which now clears at its deepest --
    # the court takes 1,210 of the 1,682 sq ft its yard gives vehicles, and the
    # drawing charges it by the lot's width as the fit already did.)
    # (A lot that misses past a band and clears short of it keeps
    # RULE-AMBIGUOUS: test_portland_map_120, 60 x 166 ft.)
    from flats.tests.test_portland_map_120 import _screen

    lot = _undepthed_rm1(corpus, 85, 86)
    deepest = dataclasses.replace(lot.facts, lot_depth_ft=depth_bound_ft(lot))
    missed = _screen(corpus, dataclasses.replace(lot, tlid="1N2E21AD  -99001", facts=deepest))
    assert missed.colour is flag_plan.Colour.red
    assert _screen(corpus, lot).colour is flag_plan.Colour.yellow


# --- 3. Washington County's Local Street Connectivity -------------------------


def test_the_connectivity_hold_cites_cdc_408_for_each_reading() -> None:
    text = (ROOT / "config/jurisdictions/or/washington/_unincorporated.yaml").read_text(encoding="utf-8")
    note = text[text.index("CDC 408 read 2026-12-05") : text.index("# Clear-vision areas at corners")]
    doc = "or/washington/_unincorporated/cdc.408.neighborhood-circulation.txt"
    for ref, words in [
        ("#L63", "Middle Housing"),
        ("#L64-L66", "parking lots"),
        ("#L68-L71", "five acres"),
        ("#L323-L327", "Local Street Connectivity"),
    ]:
        assert ref.lstrip("#") in note.replace("\n", " ") or ref in note
        assert words.lower() in re.sub(r"\s+", " ", _line(doc + ref)).lower(), ref
    assert "parking lot" in flag_plan.registry().types["FACT-WASHINGTON-LOCAL-STREET-CONNECTIVITY"].path
