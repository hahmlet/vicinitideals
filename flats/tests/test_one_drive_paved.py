"""The front yard's paving is read on the one drive a plan needs, not across
its whole car park (FOLLOWUPS 605).

1S2E03AC  -04500, Portland R5: 72 by 128 ft, its building end-on at the street
and its court beside it. The fit's lane lies behind the building and reaches no
street; a car comes in off the court's end. With no drive drawn the paving was
read across the court's 36 ft, half the yard, and Portland lets 40 percent be
paved (PCC 33.266.120.C.1.b, ``portland/33.266/33.266.120.txt#L20``): 77 lots
stood YELLOW on that alone in run 173."""

from __future__ import annotations

import dataclasses
import json

import pytest
import shapely
from shapely.geometry import LineString, Polygon

from flats.fit.slope import Terrain
from flats.ingest import quadfit as q
from flats.score import relief, slack
from flats.tests.dem import plane, write_dem
from flats.tests.test_end_door import corpus  # noqa: F401  (fixture)
from flats.tests.test_entrance_orientation import POD
from flats.tests.test_fire import bridge_row

pytestmark = pytest.mark.unit

CORNERS = [
    (7678210.25, 679508.60), (7678208.31, 679380.63), (7678136.24, 679381.96), (7678138.18, 679509.93),
]
FRONT = (*CORNERS[3], *CORNERS[0])


@pytest.fixture(scope="module")
def shown(corpus, tmp_path_factory):  # noqa: F811
    """The lot screened, and every plan :func:`flats.ingest.quadfit.
    _one_drive_paved` was asked of, with its answer."""
    lot, front = Polygon(CORNERS), LineString([FRONT[:2], FRONT[2:]])
    yards = lot.buffer(-5, join_style=2).difference(front.buffer(10, cap_style=3))
    edges = [
        [*CORNERS[0], *CORNERS[1], "S"], [*CORNERS[1], *CORNERS[2], "R"], [*CORNERS[2], *CORNERS[3], "S"], [*FRONT, "F"],
    ]
    row = bridge_row(
        TLID="1S2E03AC  -04500", zone="R5", area_sqft=lot.area, frontage_ft=72.1, lot_width_ft=72.08, lot_depth_ft=127.98,
        edges_json=json.dumps(edges), front_bearings_json="[178.95]", wkb=shapely.to_wkb(yards),
        lot_wkb=shapely.to_wkb(lot), one_street=True, driveway_spacing="clear", driveway_spacing_why="local_service: clear",
        driveway_spacing_at=(((FRONT,), "clear", (), None),), street_ranks_json="[null, null, null, 0]",
    )
    where = write_dem(tmp_path_factory.mktemp("paved") / "dem" / "tile.tif", lot.bounds, plane(1.0))
    asked, plain = [], q._one_drive_paved
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(q, "_one_drive_paved", lambda s, at: asked.append((s, plain(s, at))) or asked[-1][1])
        (s,) = q.screen_lot(
            q.lot_from_row(row, corpus.layers), [POD], rules=corpus, policy=slack.load_policy(),
            relief=relief.load_policy(), step_deg=30.0, terrain=Terrain(where.parent, None),
        )
    return s, asked


def test_the_lot_is_not_held_on_a_drive_as_wide_as_its_car_park(shown) -> None:
    s, _ = shown
    assert "MEASURE-TOLERANCE" not in {f.code for f in s.signed.flags} and not s.signed.binds
    # 12 ft of a 72 ft yard, and never less than the drive takes.
    assert 100 * 12 / 72.1 - 0.5 <= s.facts.front_yard_paved_most_pct <= 40.0


def test_the_drive_read_is_the_one_shown_and_a_car_can_use_it(shown) -> None:
    s, _ = shown
    drive = Polygon(q.shown_drawing(s.drawing)["drive"])
    street = LineString([FRONT[:2], FRONT[2:]])
    assert street.intersection(drive.buffer(0.5)).length >= 12.0
    assert s.lot.lot_geom.buffer(0.2).covers(drive)
    assert drive.intersection(Polygon(s.drawing["building"])).area < 0.5
    assert drive.distance(Polygon(s.drawing["court"])) < 0.5
    assert q._mouth_open(s, s.lot)


def test_only_a_plan_with_no_drive_to_the_street_is_read_so(shown, monkeypatch) -> None:
    _, asked = shown
    over, one = next((s, got) for s, got in asked if got is not None)
    assert q._paving_clear(over, over.lot, over.drawing) is False and q._paving_clear(one, over.lot, one.drawing) is True
    # Where it stands is where it stood: the drive alone is added.
    assert {k: v for k, v in one.drawing.items() if k != q.STRIP_ROUTE_KEY} == over.drawing
    # Nothing to add to a plan that shows its drive.
    assert q._one_drive_paved(one, over.lot) is None
    # A drive taking more than the zone lets it is no answer.
    capped = dataclasses.replace(over.rules, values={**over.rules.values, "parking_front_yard_max_pct": dataclasses.replace(
        over.rules.values["parking_front_yard_max_pct"], value=10)})
    assert q._one_drive_paved(dataclasses.replace(over, rules=capped), over.lot) is None
    # Nor is one no car was found to use every stall from.
    monkeypatch.setattr(q.side_drive, "opened", lambda *a, **k: None)
    assert q._one_drive_paved(over, over.lot) is None
