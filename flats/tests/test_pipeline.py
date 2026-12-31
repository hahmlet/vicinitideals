"""The data-source registry.

Its job is to make coverage claimable and checkable. An enabled city with no
zoning source must be a named finding rather than an empty result set that
reads like an answer — the same failure, one layer up, that put 88,947 lots in
a bucket nobody looked at.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from flats.ingest.sources import (
    CONFIG_PATH,
    Dataset,
    PipelineError,
    Provides,
    describe,
    load_pipeline,
)

pytestmark = pytest.mark.unit


def config(body: str, tmp_path: Path) -> Path:
    p = tmp_path / "pipeline.yaml"
    p.write_text(body, encoding="utf-8")
    return p


MINIMAL = """
working_srid: 2913
display_srid: 4326
jurisdictions:
  or/multnomah/portland: true
datasets:
  zoning_portland:
    kind: arcgis
    label: Portland zoning
    provides: zoning
    url: https://example.gov/zoning/0
    zone_field: ZONE
    fields: [ZONE]
    serves: [or/multnomah/portland]
"""


# --- the shipped registry ---------------------------------------------


def test_the_shipped_registry_loads() -> None:
    p = load_pipeline()

    assert p.working_srid == 2913, "the working CRS is in feet; every measurement depends on it"
    assert p.display_srid == 4326
    assert CONFIG_PATH.is_file()


def test_every_enabled_jurisdiction_has_a_zoning_source() -> None:
    # The check the registry exists for.
    assert load_pipeline().unserved(Provides.zoning) == ()


def test_a_city_with_its_own_service_does_not_fall_back() -> None:
    p = load_pipeline()

    assert p.for_layer("or/multnomah/portland", Provides.zoning)[0].key == "zoning_portland"


def test_a_jurisdiction_that_publishes_nothing_falls_back_to_the_region() -> None:
    # Neither county publishes unincorporated zoning, and Fairview's code is
    # PDF only. The Metro layer is what stands in — a legitimate choice, but
    # one that has to be visible.
    p = load_pipeline()

    assert p.for_layer("or/multnomah/_unincorporated", Provides.zoning)[0].key == "rlis_zoning_metro"
    assert p.for_layer("or/multnomah/fairview", Provides.zoning)[0].key == "rlis_zoning_metro"


def test_a_county_wide_dataset_reaches_a_city_with_no_local_layer() -> None:
    # Happy Valley is WES-served and publishes no sanitary mains. The county
    # district polygons are what keep it from reading as unsewered. The power
    # lines and their poles (FOLLOWUPS 514, 637) cross every county.
    p = load_pipeline()

    keys = [d.key for d in p.for_layer("or/clackamas/happy-valley", Provides.utility)]
    assert [k for k in keys if not k.startswith(("util_power_", "util_wires_", "util_poles_"))] == ["util_sewer_district_clackamas"]


def test_switching_a_jurisdiction_off_removes_it_from_the_run() -> None:
    p = load_pipeline()

    assert not p.enabled("or/multnomah/maywood-park")
    assert "or/multnomah/maywood-park" not in p.active()
    assert p.enabled("or/multnomah/portland")


def test_a_jurisdiction_nobody_declared_is_off() -> None:
    # Coverage is claimed, never assumed. Defaulting an unknown city to "on"
    # would have it screened against nothing.
    assert not load_pipeline().enabled("or/washington/north-plains")
    assert load_pipeline().enabled("or/washington/beaverton"), "declared 2026-09-30"


def test_tigard_and_cornelius_are_on_and_read_a_zoning_map() -> None:
    # Both layers were encoded 2026-10-01 but sat off until 2026-10-07, which
    # gated every lot JURISDICTION_OFF. An enabled layer with no zoning map
    # would be a worse silence (every lot NO_ZONE), so pin both halves.
    p = load_pipeline()
    for layer in ("or/washington/tigard", "or/washington/cornelius"):
        assert p.enabled(layer), layer
        assert p.for_layer(layer, Provides.zoning), layer
    assert not p.unserved()


def test_every_source_lands_in_the_working_crs() -> None:
    # A service publishing something else declares native_srid and is
    # reprojected on the way in. A mismatch that slipped through would put
    # every lot in the wrong place without raising anything.
    p = load_pipeline()

    for ds in p.datasets.values():
        assert ds.native_srid != p.working_srid


#: County path -> the FIPS FEMA keys its flood panels by.
_FIPS = {"or/multnomah": "41051C", "or/clackamas": "41005C", "or/washington": "41067C"}

#: Every jurisdiction pipeline.yaml lists -> the FEMA studies its flood areas
#: are filed under. A countywide study is the county FIPS plus C; a community
#: FEMA maps on its own is filed under its NFIP community ID, and the county
#: studies then hold only slivers of it. Portland is one (410183): the clause
#: named the three county studies alone until 2026-11-18, so every Portland lot
#: was measured against no FEMA data and 13 read GREEN in the 100-year zone.
#: Source: NFHL MapServer layer 22 (Political Jurisdictions), queried
#: 2026-11-18 with ``"CO_FIPS" IN ('051', '005', '067') AND "ST_FIPS" = '41'``:
#: 559 rows, four studies. Portland is listed under its own study alone (the
#: county studies name its boundary but marked 7 of its 183,300 lots).
_FEMA_STUDIES = {
    "or/multnomah/portland": ("410183",),
    "or/multnomah/gresham": ("41051C",),
    "or/multnomah/troutdale": ("41051C",),
    "or/multnomah/fairview": ("41051C",),
    "or/multnomah/wood-village": ("41051C",),
    "or/multnomah/maywood-park": ("41051C", "410183"),
    "or/multnomah/_unincorporated": ("41051C", "410183"),
    "or/clackamas/happy-valley": ("41005C",),
    "or/clackamas/milwaukie": ("41005C", "41051C"),
    "or/clackamas/oregon-city": ("41005C",),
    "or/clackamas/gladstone": ("41005C",),
    "or/clackamas/canby": ("41005C",),
    "or/clackamas/sandy": ("41005C",),
    "or/clackamas/estacada": ("41005C",),
    "or/clackamas/molalla": ("41005C",),  # 2026-12-09 (molalla-encode)
    "or/clackamas/west-linn": ("41005C",),
    "or/clackamas/tualatin": ("41005C", "41067C"),
    "or/clackamas/wilsonville": ("41005C", "41067C"),
    "or/clackamas/lake-oswego": ("41005C", "41051C", "41067C"),
    "or/clackamas/johnson-city": ("41005C",),
    "or/clackamas/rivergrove": ("41005C", "41067C"),
    "or/clackamas/_unincorporated": ("41005C",),
    "or/washington/_unincorporated": ("41067C", "41005C", "410183"),
    "or/washington/hillsboro": ("41067C",),
    "or/washington/beaverton": ("41067C",),
    "or/washington/sherwood": ("41067C",),
    "or/washington/king-city": ("41067C",),
    "or/washington/durham": ("41067C",),
    "or/washington/tigard": ("41067C",),
    "or/washington/cornelius": ("41067C",),
    # NFHL layer 22: "City of Forest Grove", CID 410241, in 41067C (queried
    # 2026-12-09, forest-grove-encode).
    "or/washington/forest-grove": ("41067C",),
}


def test_every_jurisdiction_is_inside_a_fetched_flood_study() -> None:
    # The county test below could not see a city filed under its own study
    # ID: Portland passed it while its flood maps were never fetched. Every
    # jurisdiction the registry lists (on or off) must be in the map above,
    # and every study it is filed under must be in the FEMA clause.
    p = load_pipeline()
    fema = p.datasets["overlay_fema_flood"]
    named = set(re.findall(r"'(\d{5}[0-9A-Z])'", fema.where or ""))
    missing = []
    for j in sorted(p.jurisdictions):
        assert j in _FEMA_STUDIES, f"{j}: look its FEMA study up in NFHL layer 22 and add it here"
        assert fema.covers(j), f"{j}: the FEMA layer does not serve it"
        missing += [(j, s) for s in _FEMA_STUDIES[j] if s not in named]
    assert not missing, f"jurisdictions whose FEMA study is not fetched: {missing}"
    used = {s for studies in _FEMA_STUDIES.values() for s in studies}
    assert named <= used, f"FEMA clause fetches studies nothing uses: {named - used}"
    assert "410183" in named


def test_a_where_clause_that_names_a_county_names_every_county_it_serves() -> None:
    # The FEMA clause named Multnomah alone while the dataset served both
    # counties; every Clackamas lot read "not in a floodplain" and nothing
    # said so. Found by the first acquire snapshot (2026-09-18), 3,476
    # features where 6,068 were owed.
    for ds in load_pipeline().datasets.values():
        if not ds.where or not any(f in ds.where for f in _FIPS.values()):
            continue
        for county, fips in _FIPS.items():
            if ds.covers(county):
                assert fips in ds.where, f"{ds.key}: serves {county} but its where clause omits {fips}"


def test_the_registry_can_be_read_aloud() -> None:
    lines = describe(load_pipeline())

    assert any(line.startswith("or/multnomah/portland: Portland Maps zoning") for line in lines)
    assert not any("NOTHING" in line for line in lines)


# --- what the loader refuses ------------------------------------------


def test_a_minimal_registry_is_enough(tmp_path: Path) -> None:
    p = load_pipeline(config(MINIMAL, tmp_path))

    assert p.active() == ("or/multnomah/portland",)


def test_an_arcgis_layer_without_fields_is_refused(tmp_path: Path) -> None:
    bad = MINIMAL.replace("    fields: [ZONE]\n", "")

    with pytest.raises(PipelineError, match="geometry nobody can use"):
        load_pipeline(config(bad, tmp_path))


def test_zoning_without_a_zone_field_is_refused(tmp_path: Path) -> None:
    # The field is called ZONE, zonecode, DESIGNATION and PLANDIST.CZONE across
    # fourteen cities. Guessing is not a strategy.
    bad = MINIMAL.replace("    zone_field: ZONE\n", "")

    with pytest.raises(PipelineError, match="must name the field"):
        load_pipeline(config(bad, tmp_path))


def test_a_zone_field_missing_from_its_own_field_list_is_refused(tmp_path: Path) -> None:
    bad = MINIMAL.replace("zone_field: ZONE", "zone_field: ZONECODE")

    with pytest.raises(PipelineError, match="not among its fields"):
        load_pipeline(config(bad, tmp_path))


def test_a_dataset_that_serves_nothing_is_refused(tmp_path: Path) -> None:
    bad = MINIMAL.replace("    serves: [or/multnomah/portland]\n", "")

    with pytest.raises(PipelineError, match="serves nothing"):
        load_pipeline(config(bad, tmp_path))


def test_an_rlis_member_is_required(tmp_path: Path) -> None:
    bad = MINIMAL.replace("kind: arcgis", "kind: rlis_zip")

    with pytest.raises(PipelineError, match="must name the member"):
        load_pipeline(config(bad, tmp_path))


def test_a_pointless_reprojection_is_refused(tmp_path: Path) -> None:
    # Declaring native_srid equal to the working CRS implies a reprojection
    # that never happens, which is worse than saying nothing.
    bad = MINIMAL.replace("    serves:", "    native_srid: 2913\n    serves:")

    with pytest.raises(PipelineError, match="drop it rather than"):
        load_pipeline(config(bad, tmp_path))


def test_a_jurisdiction_no_dataset_covers_is_refused(tmp_path: Path) -> None:
    bad = MINIMAL.replace(
        "  or/multnomah/portland: true\n",
        "  or/multnomah/portland: true\n  or/multnomah/gresham: true\n",
    )

    with pytest.raises(PipelineError, match="no dataset covers it"):
        load_pipeline(config(bad, tmp_path))


def test_a_registry_without_a_working_crs_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PipelineError, match="working_srid"):
        load_pipeline(config("display_srid: 4326\n", tmp_path))


def test_every_problem_is_reported_at_once(tmp_path: Path) -> None:
    # Fixing config one error per run is how a fourteen-city registry takes an
    # afternoon instead of ten minutes.
    bad = MINIMAL.replace("    fields: [ZONE]\n", "").replace(
        "  or/multnomah/portland: true\n",
        "  or/multnomah/portland: true\n  or/multnomah/gresham: true\n",
    )

    with pytest.raises(PipelineError) as exc:
        load_pipeline(config(bad, tmp_path))

    assert "geometry nobody can use" in str(exc.value)
    assert "no dataset covers it" in str(exc.value)


# --- coverage semantics -----------------------------------------------


def test_a_county_serves_every_jurisdiction_under_it() -> None:
    ds = Dataset(
        key="x",
        kind="arcgis",
        label="regional",
        provides="overlay",
        url="https://example.gov/x/0",
        fields=["A"],
        serves=["or/multnomah"],
    )

    assert ds.covers("or/multnomah")
    assert ds.covers("or/multnomah/portland")
    assert not ds.covers("or/clackamas/milwaukie")


def test_a_similar_name_is_not_the_same_jurisdiction() -> None:
    ds = Dataset(
        key="x",
        kind="arcgis",
        label="city",
        provides="overlay",
        url="https://example.gov/x/0",
        fields=["A"],
        serves=["or/multnomah/wood"],
    )

    assert not ds.covers("or/multnomah/wood-village")
