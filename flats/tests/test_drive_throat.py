"""Wilsonville's stall-free drive throat (PWS 201.2.23(m); Steph 2026-12-08,
rulings.yaml ``2026-12-08-wilsonville-drive-throat-no-stalls``).

"for the length of a driveway, up to 50 feet, no parking slots; once the
driveway ends, you can have parking slots right away". Guarded: the value and
its quote; a court at the drawn lane's end is clear however near the street;
a court alongside the lane within 50 ft is held, beyond it clear; a court
meeting the street with no lane is held; a held dedication moves the band;
no field, no hold; and the screen carries the reason with its words.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import shapely

from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier
from flats.ingest.quadfit import court_in_drive_throat

pytestmark = pytest.mark.unit

WV = "or/clackamas/wilsonville"


def _ring(g):
    return [list(p) for p in g.exterior.coords]


def _lot(dedication_ft: float = 0.0) -> LotEdges:
    F, S, R = EdgeClass.front, EdgeClass.side, EdgeClass.rear
    spec = ((0, 0, 100, 0, F), (100, 0, 100, 150, S), (100, 150, 0, 150, R), (0, 150, 0, 0, S))
    edges = tuple(
        Edge(x1, y1, x2, y2, 1.0, 0.0, cls, dedication_ft=dedication_ft if cls is F else 0.0)
        for x1, y1, x2, y2, cls in spec
    )
    return LotEdges(Tier.clean, edges, (0.0,), 100.0, 1.0)


def _s(court, lane, rules=None, dedication_ft: float = 0.0, fits: bool = True):
    drawing = {
        "fits": fits,
        "building": _ring(shapely.box(40, 100, 90, 125)),
        "court": None if court is None else _ring(court),
        "lane": None if lane is None else _ring(lane),
    }
    return SimpleNamespace(
        lot=SimpleNamespace(edges=_lot(dedication_ft), access=()),
        rules={"parking_drive_clear_ft": 50} if rules is None else rules,
        drawing=drawing,
    )


LANE = shapely.box(10, 0, 30, 60)


def test_the_value_and_its_quote() -> None:
    from flats.encode.load import load_trusted
    from flats.provenance.store import ProvenanceStore

    got = load_trusted(strict=False).rules.resolve(WV, "R")
    assert got.get("parking_drive_clear_ft") == 50
    text = " ".join(ProvenanceStore().quote(got.values["parking_drive_clear_ft"].prov.quote).split())
    assert "containing no parking spaces" in text
    assert "Within 50 feet of the back of sidewalk or right-of-way boundary" in text


def test_a_court_at_the_lane_s_end_is_clear_however_near_the_street() -> None:
    assert not court_in_drive_throat(_s(shapely.box(0, 60, 60, 90), LANE))
    # The drive ends 30 ft in: stalls "right away" after it.
    assert not court_in_drive_throat(_s(shapely.box(0, 30, 60, 60), shapely.box(10, 0, 30, 30)))


def test_a_court_alongside_the_lane_within_50_ft_is_held_and_beyond_it_clear() -> None:
    assert court_in_drive_throat(_s(shapely.box(30, 20, 70, 50), LANE))
    assert not court_in_drive_throat(_s(shapely.box(30, 55, 70, 90), LANE))


def test_a_held_dedication_moves_the_band_in() -> None:
    court = shapely.box(30, 52, 70, 90)
    assert not court_in_drive_throat(_s(court, LANE))
    assert court_in_drive_throat(_s(court, LANE, dedication_ft=5.0))


def test_a_court_on_the_street_with_no_lane_is_held() -> None:
    assert court_in_drive_throat(_s(shapely.box(0, 0, 40, 20), None))
    assert not court_in_drive_throat(_s(shapely.box(0, 20, 40, 50), None))


def test_no_field_no_hold_and_no_drawing_held() -> None:
    assert not court_in_drive_throat(_s(shapely.box(30, 20, 70, 50), LANE, rules={}))
    assert court_in_drive_throat(_s(None, None, fits=True))
    assert court_in_drive_throat(_s(shapely.box(0, 60, 60, 90), LANE, fits=False))


def test_the_reason_has_words_a_flag_and_a_cite() -> None:
    import yaml

    from flats.rules import loader
    from flats.score.screen import COURT_IN_DRIVE_THROAT, COURT_IN_DRIVE_THROAT_RULING

    root = loader.CONFIG_ROOT.parent
    flags = yaml.safe_load((root / "flags.yaml").read_text(encoding="utf-8"))
    assert flags["types"]["PARKING-COURT-IN-DRIVE-THROAT"]["raised_from"] == [COURT_IN_DRIVE_THROAT]
    rulings = yaml.safe_load((root / "rulings.yaml").read_text(encoding="utf-8"))
    assert COURT_IN_DRIVE_THROAT_RULING in {r["id"] for r in rulings}
