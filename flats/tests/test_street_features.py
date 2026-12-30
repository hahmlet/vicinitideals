"""Trim on every window, grids where a city requires them, and the lists of design
features they are counted against (FOLLOWUPS 606; Steph 2026-12-30, rulings.yaml
``2026-12-30-trim-everywhere-grids-by-place``)."""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

import pytest
import shapely
import yaml
from shapely.geometry import box

from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier
from flats.ingest import end_door, window_check
from flats.ingest.quadfit import townhouse
from flats.rules import end_door as table
from flats.rules import street_features as features
from flats.score.flags import registry
from flats.score.screen import WINDOW_GRIDS
from flats.tests.test_door_far import _said
from flats.tests.test_entrance_orientation import POD

pytestmark = pytest.mark.unit

OC = "or/clackamas/oregon-city"
LISTS = features.load().lists


def _flat(text: str) -> str:
    return "".join(text.replace("­", "").replace("-", "").split())


@pytest.mark.parametrize("one", LISTS, ids=lambda x: x.section)
def test_every_words_are_on_the_lines_cited(one) -> None:
    assert _flat(one.says) in _flat(_said(one.asks)) and one.asks.startswith(one.document)
    for item in one.counts:
        assert _flat(item.says) in _flat(_said(item.cite)), item.item


def test_only_oregon_citys_list_is_met_and_only_it_has_grids() -> None:
    assert [x.layer for x in LISTS if x.met] == [OC]
    assert [x.layer for x in LISTS if x.grids] == [OC]
    (one,) = [x for x in LISTS if x.met]
    # Five, each thing of ours once: without any one of them it is not met.
    assert sum(i.worth for i in one.counts) == one.wants == 5
    assert not any(dataclasses.replace(one, counts=tuple(i for i in one.counts if i is not gone)).met for gone in one.counts)


def test_each_list_the_end_door_table_holds_is_one_we_do_not_meet() -> None:
    held = {h.document for h in table.load().held}
    for one in LISTS:
        if not one.met:
            assert one.document in held


def test_a_thing_counted_twice_or_grids_nobody_counts_is_an_error(tmp_path) -> None:
    doc = yaml.safe_load(features.PATH.read_text(encoding="utf-8"))
    for change in (
        lambda x: x["counts"].append({"item": "9", "by": "trim", "worth": 1, "cite": "a#L1", "says": "b"}),
        lambda x: x.update(grids=False),
        lambda x: x["counts"][-1].pop("within_ft"),
    ):
        bad = yaml.safe_load(yaml.safe_dump(doc))
        change(bad["lists"][0])
        path = tmp_path / "f.yaml"
        path.write_text(yaml.safe_dump(bad), encoding="utf-8")
        features.load.cache_clear()
        with pytest.raises(ValueError):
            features.load(path)
    features.load.cache_clear()


# --- Oregon City ------------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    from flats.encode.load import load_trusted

    return load_trusted(strict=False).rules


def test_a_fourplex_passes_in_the_home_zones_and_townhouses_never(corpus) -> None:
    for zone in ("R-10", "R-8", "R-6", "R-5", "R-3.5", "R-2"):
        got = table.read(corpus.resolve(OC, zone), POD)
        assert got.passes and got.place.features.near_front_ft == 5
        assert table.read(corpus.resolve(OC, zone), townhouse(POD)).why == table.TOWNHOUSES
    for zone in ("MUC-1", "C", "MUD"):
        assert "Oregon City" in table.read(corpus.resolve(OC, zone), POD).why


def test_the_note_never_moves_the_colour() -> None:
    kind = registry()["WINDOW-GRIDS"]
    assert kind.severity < 3 and kind.raised_from == (WINDOW_GRIDS,)


# The building end-on, its 25 ft end `back_ft` behind the street along the x axis.
def _ring(back_ft: float) -> list[list[float]]:
    return [[40.0, back_ft], [65.0, back_ft], [65.0, back_ft + 80], [40.0, back_ft + 80], [40.0, back_ft]]


def _lot(wide: float, deep: float, west: EdgeClass = EdgeClass.side, strip: float = 0.0):
    lines = [
        (0.0, 0.0, wide, 0.0, EdgeClass.front), (wide, 0.0, wide, deep, EdgeClass.side),
        (wide, deep, 0.0, deep, EdgeClass.rear), (0.0, deep, 0.0, 0.0, west),
    ]
    ring = tuple(
        Edge(x1, y1, x2, y2, abs(x2 - x1) + abs(y2 - y1), 0.0 if y1 == y2 else 90.0, cls,
             dedication_ft=strip if cls is EdgeClass.front else 0.0)
        for x1, y1, x2, y2, cls in lines
    )
    corner = west is EdgeClass.front
    return LotEdges(edges=ring, tier=Tier.corner if corner else Tier.clean, front_bearings=(0.0, 90.0) if corner else (0.0,),
                    frontage_ft=wide, convexity=1.0)


def _near(corpus, back_ft: float, lot, front_deg=None, zone: str = "R-6") -> bool:
    s = SimpleNamespace(
        rules=corpus.resolve(OC, zone), design=POD, front_deg=front_deg,
        lot=SimpleNamespace(edges=lot, facts=SimpleNamespace(corner=len(lot.front_bearings) > 1)),
    )
    return end_door.near_front(s, _ring(back_ft), 5.0)


def test_the_home_stands_within_five_feet_of_its_front_setback(corpus) -> None:
    """R-6: 10 ft. The room is 0.65 ft behind the outside of its wall."""
    lot = _lot(100.0, 150.0)
    assert _near(corpus, 10.0, lot) and _near(corpus, 14.3, lot)
    assert not _near(corpus, 14.5, lot) and not _near(corpus, 30.0, lot)
    # Another zone's own setback: R-10's 20 ft.
    assert _near(corpus, 24.0, lot, zone="R-10") and not _near(corpus, 14.5, lot, zone="R-6")


def test_a_strip_given_to_the_road_does_not_carry_the_line_back(corpus) -> None:
    """The code does not say which line: 10 ft given up, the building stands at the
    new setback, 20 ft off today's line. Not shown to be within five feet."""
    assert not _near(corpus, 20.0, _lot(100.0, 150.0, strip=10.0))


def test_on_a_corner_the_narrowest_frontage_is_the_front(corpus) -> None:
    """17.04.490. The end is 10 ft off the south street and the long wall 40 ft off
    the west one."""
    wide_west = _lot(100.0, 150.0, EdgeClass.front)
    assert _near(corpus, 10.0, wide_west)
    narrow_west = _lot(150.0, 100.0, EdgeClass.front)
    assert not _near(corpus, 10.0, narrow_west)


def test_no_setback_or_no_front_line_is_never_near(corpus) -> None:
    rules = corpus.resolve(OC, "R-6")
    lot = _lot(100.0, 150.0)
    bare = dataclasses.replace(lot, edges=tuple(e for e in lot.edges if e.cls is not EdgeClass.front))
    assert not _near(corpus, 10.0, bare)
    blind = SimpleNamespace(get=lambda name: None, exempted=rules.exempted)
    s = SimpleNamespace(rules=blind, front_deg=None, lot=SimpleNamespace(edges=lot))
    assert not end_door.near_front(s, _ring(10.0), 5.0)


# --- the glass grids take -----------------------------------------------------------


def test_grids_take_a_tenth_of_the_clear_glass() -> None:
    windows = window_check.load_glass()["pod80x25@3"]["side_door"].windows
    for name, left in features.load().grid_glass.items():
        assert left == pytest.approx(windows[name]["glass"] * 0.9, abs=0.06)


def test_only_street_walls_lose_glass_and_only_where_glass_is_counted() -> None:
    glass = window_check.load_glass()["pod80x25@3"]["side_door"]
    at = window_check.Stand(("stair_end",), ("stair_end",), grids=True)
    here = at.of(glass)
    for how, loss in (("glass", 1.1 + 2 * 2.0), ("unsaid", 1.1 + 2 * 2.0), ("frame", 0.0)):
        plain = glass.has("stair_end", window=how, door="none")
        assert plain - here.has("stair_end", window=how, door="none") == pytest.approx(loss)
        assert here.has("front", window=how, door="none") == glass.has("front", window=how, door="none")
    # Turned end for end the other end faces the street, and the plain building is as it was.
    assert at.turned().of(glass).grids == ("plumbing_end",)
    assert dataclasses.replace(at, grids=False).of(glass) == glass


def test_a_wall_that_only_just_has_its_glass_misses_with_grids() -> None:
    glass = window_check.load_glass()["pod80x25@3"]["side_door"]
    has, area = glass.has("stair_end", window="glass", door="none"), glass.area["stair_end"]
    rule = SimpleNamespace(owes=(window_check.Owe("street", has / area, "glass", "none"),))
    at = window_check.Stand(("stair_end",), ("stair_end",))
    assert not window_check.misses(rule, glass, at)
    assert window_check.misses(rule, glass, dataclasses.replace(at, grids=True))


def test_nowhere_with_grids_counts_glass_today() -> None:
    """Oregon City asks no share of the wall, so its grids cost no lot its windows.
    A place that did would be named here, and its lots read."""
    rules = window_check.load_rules()
    for one in LISTS:
        if one.grids:
            assert all(rules.of(one.layer, zone).none for zone in one.zones)


@pytest.fixture(scope="module")
def fourplex(corpus, tmp_path_factory):
    """An R-10 lot of 80 by 150 ft, screened whole: the building fits it end-on,
    20 ft back, on the front setback."""
    from flats.fit.slope import Terrain
    from flats.ingest.quadfit import lot_from_row, screen_lot
    from flats.score import relief, slack
    from flats.tests.dem import plane, write_dem
    from flats.tests.test_fire import X0, Y0, bridge_row
    from flats.tests.test_quadfit_bridge import wide_streets

    ground = box(X0, Y0, X0 + 80.0, Y0 + 150.0)
    lines = [
        [X0, Y0, X0 + 80.0, Y0, "F"], [X0 + 80.0, Y0, X0 + 80.0, Y0 + 150.0, "S"],
        [X0 + 80.0, Y0 + 150.0, X0, Y0 + 150.0, "R"], [X0, Y0 + 150.0, X0, Y0, "S"],
    ]
    row = bridge_row(
        TLID="22E05AA99179", jurisdiction="oregon_city", zone="R-10", area_sqft=12000.0, lot_depth_ft=150.0,
        frontage_ft=80.0, lot_width_ft=80.0, edges_json=json.dumps(lines), wkb=shapely.to_wkb(ground),
        lot_wkb=shapely.to_wkb(ground), road_widths_json=wide_streets(lines),
    )
    where = write_dem(tmp_path_factory.mktemp("oc") / "dem" / "tile.tif", ground.bounds, plane(1.0))
    (s,) = screen_lot(
        lot_from_row(row, corpus.layers), [POD], rules=corpus, policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=30.0, terrain=Terrain(where.parent, None),
    )
    return s


def test_an_oregon_city_lot_is_no_longer_held_on_its_end_door(fourplex) -> None:
    codes = {f.code for f in fourplex.signed.flags}
    assert {"END-DOOR", "WINDOW-GRIDS"} <= codes and "ENTRANCE-SIDE-DOOR" not in codes


def test_the_same_plan_farther_back_is_held_for_a_spot_nearer_the_street(fourplex) -> None:
    from flats.ingest.quadfit import drawn_door_turned

    def back(ft: float) -> dict:
        return {**fourplex.drawing, "building": [[x, y + ft] for x, y in fourplex.drawing["building"]]}

    assert drawn_door_turned(fourplex, back(4.0)) is False
    assert drawn_door_turned(fourplex, back(4.6)) is True
