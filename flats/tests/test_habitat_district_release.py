"""Gladstone and Washington County habitat flags released where the chapter
does not reach the lot (2026-11-29, after the ZDO 706 release of
``test_clackamas_hca_district``).

Gladstone: GMC 17.25.020(A) (flats/provenance/docs/or/clackamas/gladstone/17.25.hcad.txt#L37)
reaches a parcel holding a High, Moderate or Low HCA and any area under 100 ft
outside one, as ZDO 706 does. Metro's map states no accuracy for its habitat
line, so a coordinator margin of 50 ft is added: the lot must stand 150.5 ft off.

Washington County: CDC 422-2 (cdc.422.significant-natural-resources.txt#L31-L33)
reaches properties in the UGB "that contain Significant Habitat" on the SNR
Maps and states no distance past it. The code calls the map the "general
location" (422-2.2), so the same 50 ft coordinator margin applies: the lot must
stand 50.5 ft clear of the county's adopted map, and only an unincorporated lot
is released.

Every unmeasured answer keeps the flag.
"""

from __future__ import annotations

import json

import pytest
import shapely
from shapely import affinity
from shapely.geometry import box

from flats.ingest import quadfit
from flats.rules.loader import AREAS_ROOT
from flats.tests.test_quadfit_bridge import row

pytestmark = pytest.mark.unit

LOT = box(0, 0, 100, 100)
COVER = LOT.buffer(400)


def _near(area, cover=COVER):
    shapely.prepare(area)
    shapely.prepare(cover)
    return lambda: (area, cover)


def _east(gap_ft: float):
    return box(100 + gap_ft, 0, 200 + gap_ft, 100)


def _gl(**over):
    return {
        "jurisdiction": "gladstone",
        "ovl_gladstone_hca": True,
        "lot_wkb": shapely.to_wkb(LOT),
        **over,
    }


def _wa(**over):
    return {
        "jurisdiction": "washington_unincorporated",
        "ovl_washington_habitat": True,
        "lot_wkb": shapely.to_wkb(LOT),
        **over,
    }


# --- Gladstone: 100 ft past the HCA ---------------------------------------


@pytest.mark.parametrize(
    "gap,released",
    # 100 ft district + 50 ft coordinator map margin + 0.5 ft rounding.
    [
        (300.0, True),
        (150.5, True),
        (150.4, False),
        (133.0, False),
        (100.5, False),
        (40.0, False),
    ],
)
def test_gladstone_releases_only_past_the_hcad_100_ft(
    monkeypatch, gap, released
) -> None:
    monkeypatch.setattr(quadfit, "_gladstone_hca_near", _near(_east(gap)))
    assert quadfit.gladstone_hca_released(_gl()) is released


def test_gladstone_lot_holding_an_hca_keeps_its_flag(monkeypatch) -> None:
    monkeypatch.setattr(quadfit, "_gladstone_hca_near", _near(box(40, 40, 60, 60)))
    assert not quadfit.gladstone_hca_released(_gl())


def test_gladstone_reach_leaving_the_file_keeps_its_flag(monkeypatch) -> None:
    monkeypatch.setattr(
        quadfit, "_gladstone_hca_near", _near(_east(300), LOT.buffer(50))
    )
    assert not quadfit.gladstone_hca_released(_gl())


def test_gladstone_release_needs_the_flag_a_shape_and_the_city(monkeypatch) -> None:
    monkeypatch.setattr(quadfit, "_gladstone_hca_near", _near(_east(300)))
    assert not quadfit.gladstone_hca_released(_gl(ovl_gladstone_hca=False))
    assert not quadfit.gladstone_hca_released(_gl(lot_wkb=None))
    assert not quadfit.gladstone_hca_released(_gl(jurisdiction="milwaukie"))


# --- Washington County: contains mapped Significant Habitat ---------------


@pytest.mark.parametrize(
    # 50 ft coordinator map margin ("general location", 422-2.2) + 0.5 ft rounding.
    "gap,released",
    [
        (300.0, True),
        (50.5, True),
        (50.4, False),
        (40.0, False),
        (0.5, False),
        (0.0, False),
    ],
)
def test_washington_releases_a_lot_clear_of_the_snr_map(
    monkeypatch, gap, released
) -> None:
    monkeypatch.setattr(quadfit, "_washington_snr", _near(_east(gap)))
    assert quadfit.washington_habitat_released(_wa()) is released


def test_washington_lot_holding_snr_keeps_its_flag(monkeypatch) -> None:
    monkeypatch.setattr(quadfit, "_washington_snr", _near(box(90, 90, 120, 120)))
    assert not quadfit.washington_habitat_released(_wa())


def test_washington_lot_outside_the_held_coverage_keeps_its_flag(monkeypatch) -> None:
    # A lot past the community plans or the UGB: the county map does not
    # answer for it.
    monkeypatch.setattr(
        quadfit, "_washington_snr", _near(_east(300), box(0.2, 0, 400, 400))
    )
    assert not quadfit.washington_habitat_released(_wa())


@pytest.mark.parametrize(
    "place",
    ["beaverton", "sherwood", "king_city", "durham", "tigard", "cornelius", None],
)
def test_washington_releases_only_unincorporated_lots(monkeypatch, place) -> None:
    monkeypatch.setattr(quadfit, "_washington_snr", _near(_east(300)))
    assert not quadfit.washington_habitat_released(_wa(jurisdiction=place))


# --- the bridge -----------------------------------------------------------


def test_the_bridge_drops_only_the_released_flag(monkeypatch) -> None:
    monkeypatch.setattr(quadfit, "_washington_snr", _near(_east(300)))
    got = quadfit.lot_from_row(
        row(
            jurisdiction="washington_unincorporated",
            lot_wkb=shapely.to_wkb(LOT),
            ovl_washington_habitat=True,
            ovl_washington_cws_corridor=True,
        )
    )
    assert "washington_habitat" not in got.facts.resource_permits
    assert "washington_cws_corridor" in got.facts.resource_permits


def test_the_bridge_keeps_the_flag_when_the_map_reaches(monkeypatch) -> None:
    monkeypatch.setattr(quadfit, "_gladstone_hca_near", _near(_east(40)))
    got = quadfit.lot_from_row(
        row(
            jurisdiction="gladstone",
            lot_wkb=shapely.to_wkb(LOT),
            ovl_gladstone_hca=True,
        )
    )
    assert "gladstone_hca" in got.facts.resource_permits


# --- the held files -------------------------------------------------------


def _held(file: str) -> dict:
    return json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))


def test_the_gladstone_file_holds_high_moderate_and_low_only() -> None:
    data = _held(quadfit.GLADSTONE_HCA_FILE)
    roles = [f["properties"]["role"] for f in data["features"]]
    assert roles.count("coverage") == 1 and roles.count("hca") > 0
    values = {
        f["properties"]["HCA_VALUE"]
        for f in data["features"]
        if f["properties"]["role"] == "hca"
    }
    assert values <= {"HIGH", "MODERATE", "LOW"}
    assert data["crs"]["properties"]["name"].endswith("2913")


def test_the_washington_file_holds_the_adopted_map() -> None:
    data = _held(quadfit.WASHINGTON_SNR_FILE)
    roles = [f["properties"]["role"] for f in data["features"]]
    assert roles.count("coverage") == 1 and roles.count("snr") > 10000
    kinds = {
        f["properties"]["habitat"]
        for f in data["features"]
        if f["properties"]["role"] == "snr"
    }
    assert kinds == {"Riparian Wildlife Habitat", "Upland Wildlife Habitat"}
    assert "Ordinance 901 & 902" in data["source"]["layer"]
    assert data["crs"]["properties"]["name"].endswith("2913")


#: Lots the live screen holds YELLOW on the habitat flag alone (rel14 s5o
#: shapes, EPSG:2913, rounded to 0.01 ft), measured against the held files.
GLADSTONE_CLEAR = {
    # 925.7 ft from the nearest High/Moderate/Low HCA; touches a NO HCA polygon.
    "22E17BD00300": "POLYGON ((7665399.39 638825.09, 7665441.72 638904.33, 7665511.51 638867.08, "
    "7665469.18 638787.84, 7665399.39 638825.09))",
}
#: 133.1 ft: past the 100 ft district but inside the 50 ft map margin.
GLADSTONE_HELD = {
    "22E19AA01600": "POLYGON ((7661927.65 634317.44, 7661962.54 634351.82, 7662059.07 634254.56, "
    "7662018.02 634226.39, 7661927.65 634317.44))",
}
WASHINGTON_CLEAR = {
    # 60.0 ft from the nearest adopted SNR polygon (Cedar Hills).
    "1N127DC03000": "POLYGON ((7614208.29 689621.46, 7614211.85 689740.46, 7614324.33 689735.79, "
    "7614320.88 689617.25, 7614208.29 689621.46))",
}
#: 37.9 ft: clear of the map but inside the 50 ft map margin.
WASHINGTON_HELD = {
    "1N127DC00100": "POLYGON ((7615007.46 690396.44, 7615010.28 690493.65, 7615220.4 690485.62, "
    "7615217.74 690388.4, 7615007.46 690396.44))",
}


@pytest.mark.parametrize("tlid", sorted(WASHINGTON_HELD))
def test_real_washington_lot_inside_the_map_margin_keeps_its_flag(tlid) -> None:
    quadfit._washington_snr.cache_clear()
    lot = shapely.from_wkt(WASHINGTON_HELD[tlid])
    assert not quadfit.washington_habitat_released(_wa(lot_wkb=shapely.to_wkb(lot)))


@pytest.mark.parametrize("tlid", sorted(GLADSTONE_CLEAR))
def test_real_gladstone_lots_on_no_hca_ground_are_released(tlid) -> None:
    quadfit._gladstone_hca_near.cache_clear()
    lot = shapely.from_wkt(GLADSTONE_CLEAR[tlid])
    assert quadfit.gladstone_hca_released(_gl(lot_wkb=shapely.to_wkb(lot)))


@pytest.mark.parametrize("tlid", sorted(GLADSTONE_HELD))
def test_real_gladstone_lot_inside_the_map_margin_keeps_its_flag(tlid) -> None:
    quadfit._gladstone_hca_near.cache_clear()
    lot = shapely.from_wkt(GLADSTONE_HELD[tlid])
    assert not quadfit.gladstone_hca_released(_gl(lot_wkb=shapely.to_wkb(lot)))


@pytest.mark.parametrize("tlid", sorted(WASHINGTON_CLEAR))
def test_real_washington_lots_clear_of_the_snr_map_are_released(tlid) -> None:
    quadfit._washington_snr.cache_clear()
    lot = shapely.from_wkt(WASHINGTON_CLEAR[tlid])
    assert quadfit.washington_habitat_released(_wa(lot_wkb=shapely.to_wkb(lot)))
    # Moved half again its distance toward the nearest mapped habitat, it
    # sits on it and is held again.
    area, _ = quadfit._washington_snr()
    from shapely.ops import nearest_points

    p, q = nearest_points(lot, area)
    moved = affinity.translate(lot, (q.x - p.x) * 1.5, (q.y - p.y) * 1.5)
    assert not quadfit.washington_habitat_released(_wa(lot_wkb=shapely.to_wkb(moved)))
