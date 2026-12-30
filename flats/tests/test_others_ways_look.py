"""The reading list of neighbours with no street of their own
(scripts/flats_others_ways.py --look, FOLLOWUPS 562)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import LineString, box, mapping
from shapely.strtree import STRtree

from scripts import flats_others_ways as fow

#: A street along y = 0, 60 ft wide; lots stand on y = 30.
STREET = LineString([(-500, 0), (900, 0)])


def _maps(tmp_path: Path, *lots: tuple, ways: tuple = ()) -> fow.Maps:
    def write(name: str, rows: list) -> str:
        path = tmp_path / name
        path.write_text("\n".join(
            json.dumps({"type": "Feature", "properties": p, "geometry": mapping(g)}, separators=(",", ":"))
            for p, g in rows), encoding="utf-8")
        return str(path)

    taxlots = [({"TLID": t, "SITEADDR": f"{t} ST", "LANDVAL": 1.0, "BLDGVAL": 0, "BLDGSQFT": 0, **p}, g)
               for t, g, p in lots]
    return fow.Maps(write("lots", taxlots), write("streets", [({"TYPE": "1500"}, STREET)]),
                    write("osm", [({"fclass": "service"}, g) for g in ways]))


def _asked(maps: fow.Maps, *green: str, answered: tuple = ()) -> dict:
    return fow.to_look(maps, set(green), STRtree(np.array([STREET], dtype=object)), set(answered))


FRONT = ("A00100", box(0, 30, 60, 130), {})
SIDE = ("A00200", box(60, 30, 120, 130), {})
BACK = ("A00300", box(0, 130, 120, 230), {})


def test_a_lot_behind_with_no_street_is_listed_built_or_not(tmp_path) -> None:
    """1S3E07DB  -03700 carried the drive of a lot with no building."""
    got = _asked(_maps(tmp_path, FRONT, SIDE, BACK), "A00100")
    assert set(got) == {("A00100", "A00300")}
    contact, signal = got["A00100", "A00300"]
    assert contact == 0 and signal == "no way is mapped to it"


def test_the_only_lot_in_front_is_the_stronger_signal(tmp_path) -> None:
    got = _asked(_maps(tmp_path, ("A00100", box(0, 30, 120, 130), {}), BACK), "A00100")
    assert got["A00100", "A00300"][1] == "the only lot between it and a street"


def test_a_reserve_strip_is_not_an_open_street(tmp_path) -> None:
    """1N2E35DB  -07200 beside -07100: a 2 ft strip with no address read as road."""
    strip = ("A00900", box(120, 30, 122, 330), {"SITEADDR": "", "LANDVAL": 0})
    tract = ("A00900", box(120, 30, 150, 330), {"SITEADDR": "", "LANDVAL": 0})
    north = ("A00400", box(0, 230, 120, 330), {})
    side_street = LineString([(150, 0), (150, 400)])
    for beside, listed in ((strip, True), (tract, False)):
        maps = _maps(tmp_path, FRONT, SIDE, BACK, north, beside)
        got = fow.to_look(maps, {"A00100"}, STRtree(np.array([STREET, side_street], dtype=object)), set())
        assert bool(got) is listed


def test_slivers_do_not_add_up_and_a_seven_foot_pole_is_not_clear(tmp_path) -> None:
    pole = ("A00300", box(0, 130, 120, 230).union(box(57, 30, 64, 130)), {})
    maps = _maps(tmp_path, ("A00100", box(0, 30, 57, 130), {}), ("A00200", box(64, 30, 120, 130), {}), pole)
    contact, signal = _asked(maps, "A00100")["A00100", "A00300"]
    assert contact == pytest.approx(7, abs=0.2) and "too narrow" in signal
    wide = ("A00300", box(0, 130, 120, 230).union(box(50, 30, 64, 130)), {})
    maps = _maps(tmp_path, ("A00100", box(0, 30, 50, 130), {}), ("A00200", box(64, 30, 120, 130), {}), wide)
    assert not _asked(maps, "A00100")


@pytest.mark.parametrize("same", [{"SITEADDR": "1 OAK ST"}, {"SALEDATE": "202001", "SALEPRICE": 5}])
def test_one_property_over_both_lots_is_left_out(tmp_path, same) -> None:
    front, back = (FRONT[0], FRONT[1], same), (BACK[0], BACK[1], same)
    assert not _asked(_maps(tmp_path, front, SIDE, back), "A00100")


def test_an_empty_lot_sold_with_the_lot_beside_ours_is_left_out(tmp_path) -> None:
    """19 of rel40's 69 pairs: the lot next door, bought with it, is its way out."""
    sale = {"SALEDATE": "202001", "SALEPRICE": 5}
    side, back = (SIDE[0], SIDE[1], sale), (BACK[0], BACK[1], sale)
    assert not _asked(_maps(tmp_path, FRONT, side, back), "A00100")
    # with a building on it, or a seller's other lot that has no street either, it is asked
    assert _asked(_maps(tmp_path, FRONT, side, (BACK[0], BACK[1], {**sale, "BLDGSQFT": 900})), "A00100")
    behind = ("A00200", box(0, 230, 120, 330), sale)
    assert _asked(_maps(tmp_path, ("A00100", box(0, 30, 120, 130), {}), behind, back), "A00100")


def test_a_sale_nobody_recorded_is_not_a_shared_one(tmp_path) -> None:
    none = {"SALEDATE": None, "SALEPRICE": 0}
    maps = _maps(tmp_path, (FRONT[0], FRONT[1], none), SIDE, (BACK[0], BACK[1], none))
    assert _asked(maps, "A00100")


#: One driveway up the line between FRONT and SIDE, which both have the street.
SHARED = LineString([(61, 20), (61, 125)])


def test_a_neighbour_with_a_street_that_shares_the_drive_is_listed(tmp_path) -> None:
    """1N1E15AC  -05700 and -05600 (6923 and 6909 N Vancouver Ave): two GREENs whose
    cars back out over one court, each with a front line of its own."""
    maps = _maps(tmp_path, FRONT, SIDE, ways=(SHARED,))
    got = _asked(maps, "A00100", "A00200")
    assert set(got) == {("A00100", "A00200"), ("A00200", "A00100")}
    contact, signal = got["A00100", "A00200"]
    assert contact >= fow.OPEN_FT and signal == "a mapped driveway runs 100 ft along the line between them"
    assert not _asked(maps, "A00100", answered=("A00100",))


@pytest.mark.parametrize("way", [
    LineString([(70, 20), (70, 125)]),  # next door's own, 10 ft off the line
    LineString([(0, 80), (120, 80)]),  # across the line, 10 ft of it near
    LineString([(61, 20), (61, 38)]),  # an apron the two share at the curb
])
def test_a_drive_that_does_not_run_along_the_line_is_not_a_sign(tmp_path, way) -> None:
    assert not _asked(_maps(tmp_path, FRONT, SIDE, ways=(way,)), "A00100", "A00200")


@pytest.mark.parametrize("same", [("1 OAK ST", "1 WI/ OAK ST"), ("1  OAK ST", "1 OAK ST")])
def test_one_property_that_shares_its_own_drive_is_left_out(tmp_path, same) -> None:
    two = [(t, g, {"SITEADDR": a}) for (t, g, _), a in zip((FRONT, SIDE), same)]
    assert not _asked(_maps(tmp_path, *two, ways=(SHARED,)), "A00100", "A00200")
    other = [two[0], (SIDE[0], SIDE[1], {"SITEADDR": "3 WI/ OAK ST"})]
    assert _asked(_maps(tmp_path, *other, ways=(SHARED,)), "A00100")


def test_a_condominium_unit_and_an_answered_lot_are_left_out(tmp_path) -> None:
    unit = ("A90001", BACK[1], {})
    assert not _asked(_maps(tmp_path, FRONT, SIDE, unit), "A00100")
    assert not _asked(_maps(tmp_path, FRONT, SIDE, BACK), "A00100", answered=("A00100",))


def test_an_answered_pair_is_kept_and_not_asked_again(tmp_path) -> None:
    path = tmp_path / "look.csv"
    assert fow.write_look(path, {}, {("A", "B"): (0.0, "x"), ("C", "D"): (3.0, "y")}, "2026-12-27") == 2
    text = path.read_text(encoding="utf-8").replace("A,B,0.0,x,look", "A,B,0.0,x,clear")
    path.write_text(text, encoding="utf-8")
    done = fow.looked(path)
    assert set(done) == {("A", "B")}
    assert fow.write_look(path, done, {("A", "B"): (0.0, "x"), ("E", "F"): (1.0, "z")}, "2027-01-01") == 1
    with path.open(encoding="utf-8") as src:
        rows = {(r["tlid"], r["neighbour"]): r["status"] for r in csv.DictReader(x for x in src if x[0] != "#")}
    assert rows == {("A", "B"): "clear", ("E", "F"): "look"}


def test_the_list_colours_nothing_and_every_row_is_whole() -> None:
    from flats.geom import others_way

    assert fow.LOOK not in (others_way.TABLE, others_way.UNSEEN)
    with fow.LOOK.open(encoding="utf-8") as src:
        rows = list(csv.DictReader(x for x in src if x[0] != "#"))
    assert rows and {r["status"] for r in rows} <= {"look", "clear"}
    assert all(r["tlid"] and r["neighbour"] and r["seen"] and (r["note"] or r["status"] == "look") for r in rows)
    assert len({(r["tlid"], r["neighbour"]) for r in rows}) == len(rows)
