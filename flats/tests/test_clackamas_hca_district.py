"""A lot s5o flags ``clackamas_hca`` that stands outside ZDO 706's HCA District
(FOLLOWUPS 58, 2026-11-29).

ZDO 706.02(A) (flats/provenance/docs/or/clackamas/_unincorporated/zdo.706.txt#L7)
puts in the district "all parcels containing a Habitat Conservation Area (HCA)"
and "any area that is less than 100 feet outside the boundary of an HCA", and
706.06 (#L174-L186) owes its plan, map verification and permit only there.
quadfit's flag fires on any Title 13 polygon, ``NO HCA`` ones included, so the
bridge measures the flagged lot against the High, Moderate and Low HCAs held in
``flats/config/areas`` and drops the flag only where the lot holds none, stands
100 ft (plus the file's rounding) from every one, and the file covers that whole
reach. Every other answer keeps the flag. The WQRA flag (ZDO 709, whose
boundaries the text sets and the map only illustrates) is never touched.
"""

from __future__ import annotations

import json

import pytest
import shapely
from shapely.geometry import box

from flats.ingest import quadfit
from flats.rules.loader import AREAS_ROOT
from flats.tests.test_quadfit_bridge import row

pytestmark = pytest.mark.unit

LOT = box(0, 0, 100, 100)
#: Ground the file covers: 400 ft around the lot.
COVER = LOT.buffer(400)


def _near(hca, cover=COVER):
    shapely.prepare(hca)
    shapely.prepare(cover)
    return lambda: (hca, cover)


def _row(**over):
    return {"ovl_clackamas_hca": True, "lot_wkb": shapely.to_wkb(LOT), **over}


def _east(gap_ft: float):
    """An HCA ``gap_ft`` east of the lot."""
    return box(100 + gap_ft, 0, 200 + gap_ft, 100)


@pytest.fixture
def far(monkeypatch):
    monkeypatch.setattr(quadfit, "_hca_near", _near(_east(150)))


def test_a_lot_100_ft_and_more_from_every_hca_is_released(far) -> None:
    assert quadfit.clackamas_hca_released(_row())


@pytest.mark.parametrize("gap", [99.0, 100.0, 100.4, 60.0, 0.0])
def test_a_lot_within_the_district_keeps_its_flag(monkeypatch, gap) -> None:
    # 100.0 and 100.4: the file is rounded to 0.1 ft, so the lot must stand
    # half a foot further off than the code's 100 ft.
    monkeypatch.setattr(quadfit, "_hca_near", _near(_east(gap)))
    assert not quadfit.clackamas_hca_released(_row())


def test_a_lot_holding_an_hca_keeps_its_flag(monkeypatch) -> None:
    monkeypatch.setattr(quadfit, "_hca_near", _near(box(40, 40, 60, 60)))
    assert not quadfit.clackamas_hca_released(_row())


def test_a_lot_whose_reach_leaves_the_file_keeps_its_flag(monkeypatch) -> None:
    # Nothing is held near the lot, but the file covers only 50 ft round it:
    # an HCA 60 ft off would not be in it. Unmeasured keeps the flag.
    monkeypatch.setattr(quadfit, "_hca_near", _near(_east(300), LOT.buffer(50)))
    assert not quadfit.clackamas_hca_released(_row())


def test_no_flag_or_no_shape_releases_nothing(far) -> None:
    assert not quadfit.clackamas_hca_released(_row(ovl_clackamas_hca=False))
    assert not quadfit.clackamas_hca_released(_row(ovl_clackamas_hca=None))
    assert not quadfit.clackamas_hca_released(_row(lot_wkb=None))


def test_the_bridge_drops_only_the_hca_flag(far) -> None:
    got = quadfit.held_permits_on(_row(ovl_clackamas_wqra=True))
    assert got == ("clackamas_wqra",)
    got = quadfit.lot_from_row(row(lot_wkb=shapely.to_wkb(LOT), ovl_clackamas_hca=True, ovl_clackamas_wqra=True))
    assert got.facts.resource_permits == ("clackamas_wqra",)


def test_the_bridge_keeps_the_flag_within_the_district(monkeypatch) -> None:
    monkeypatch.setattr(quadfit, "_hca_near", _near(_east(40)))
    got = quadfit.lot_from_row(row(lot_wkb=shapely.to_wkb(LOT), ovl_clackamas_hca=True))
    assert got.facts.resource_permits == ("clackamas_hca",)


def test_the_held_file_holds_high_moderate_and_low_only() -> None:
    data = json.loads((AREAS_ROOT / quadfit.HCA_NEAR_FILE).read_text(encoding="utf-8"))
    roles = [f["properties"]["role"] for f in data["features"]]
    assert roles.count("coverage") == 1
    assert {f["properties"]["HCA_VALUE"] for f in data["features"] if f["properties"]["role"] == "hca"} <= {
        "HIGH",
        "MODERATE",
        "LOW",
    }
    assert data["crs"]["properties"]["name"].endswith("2913")
    quadfit._hca_near.cache_clear()
    hca, cover = quadfit._hca_near()
    assert not hca.is_empty and not cover.is_empty
