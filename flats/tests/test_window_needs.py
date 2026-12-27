"""How much window each place asks of a building of a given size (FOLLOWUPS 560;
:mod:`flats.encode.window_needs`)."""

from __future__ import annotations

import csv
import re
import shutil
from dataclasses import replace

import pytest

from flats.encode import design_catalog
from flats.encode import window_needs as n
from flats.ingest import window_check as w

pytestmark = pytest.mark.unit

NOW = "79.98x25"  # the size being built
SIZES, PLACES, DESIGNS = n.load_sizes(), n.load_places(), w.load_glass()
BY_ID = {p.id: p for p in PLACES}
CATALOG = {r["id"]: r for r in design_catalog.load()["rules"]}
MORE = n.load_more()
CORNER = "side_door with five far end windows"
CHECKED = [p for p in PLACES if p.source == n.CHECKED and p.id != n.APART]


def _size(name):
    return next(s for s in SIZES.sizes if s.name == name)


def _need(place, wall, facing, showing=0.0, size=NOW, of=n.WALL):
    p = BY_ID[place]
    return [n.owes(_size(size), wall, a, showing, p.base) for a in p.asks if a.of == of and a.reaches(wall, facing)]


# --- the files --------------------------------------------------------------------------


def test_every_window_rule_of_the_catalog_is_worked_out_held_or_said_to_be_left_out():
    worked = {o["from"] for s in MORE["shares"] for o in s["owes"]}
    held = {i for ids in MORE["held"].values() for i in ids}
    listed = [r["from"] for r in MORE["listed"]]
    assert len(listed) == len(set(listed)) and not (worked & held or worked & set(listed) or held & set(listed))
    glazing = {i for i, r in CATALOG.items() if r["topic"] == "glazing"}
    assert glazing <= worked | held | set(listed) <= set(CATALOG)
    assert set(MORE["held"]) <= {p.id for p in PLACES if p.source == n.CHECKED}


@pytest.mark.parametrize("row", [o for s in MORE["shares"] for o in s["owes"]], ids=lambda o: f"{o['from']}-{o.get('of', 'wall')}")
def test_every_figure_is_one_the_catalog_prints(row):
    source = CATALOG[row["from"]]
    says = f"{source.get('figure')} {source['rule']} {source['text']}".lower()
    if "figure_cite" in row:
        path, _, line = row["figure_cite"].partition("#L")
        says = (n.ROOT / n.STORED / path).read_text(encoding="utf-8").splitlines()[int(line) - 1]
    figure = f"{row['share'] * 100:g}" if "share" in row else f"{row.get('at_least_sqft') or row['every_ft']}"
    words = {"8": "eight", "10": "ten", "15": "fifteen", "20": "twenty", "25": "twenty-five"}
    assert re.search(rf"\b{figure}\b|\b{words.get(figure, figure)}\b", says)


def test_a_place_that_leaves_the_foundation_out_quotes_its_code():
    rows = [r for r in MORE["shares"] if r.get("base")]
    assert [r["id"] for r in rows] == ["tualatin"]
    path, _, line = rows[0]["base_cite"].partition("#L")
    assert rows[0]["base_quote"] in (n.ROOT / path).read_text(encoding="utf-8").splitlines()[int(line) - 1]
    assert _need("tualatin", "back", n.NO_STREET, 36.0) == _need("tualatin", "back", n.NO_STREET, 0.0)


def test_the_factory_sizes_are_there_with_the_wall_height_of_each_depth():
    assert len(SIZES.sizes) == 31 and {s.width_ft for s in SIZES.sizes} == {77.98, 79.98, 80.65, 83.98, 87.98, 91.98, 97.65}
    assert {s.depth_ft: round(s.wall_ft, 1) for s in SIZES.sizes} == {25: 18.6, 26: 19.0, 28: 19.3, 31: 19.6, 34: 20.0, 36.67: 20.3}
    assert {s.depth_ft: round(s.floor_ft * 12, 1) for s in SIZES.sizes} == {25: 111.8, 26: 113.8, 28: 115.8, 31: 117.8, 34: 119.8, 36.67: 121.8}


@pytest.mark.parametrize(("column", "value", "said"), [
    ("wall_height_above_slab_ft", "19.14", "the wall's height"), ("glass_sqft_est", "53.0", "the glass"),
    ("windows_60x60", "3", "the whole windows"), ("finished_width_ft", "81.98", "the finished width"),
])
def test_a_factory_row_that_disagrees_stops_the_run_and_is_named(tmp_path, column, value, said):
    for f in (n.SIZES, n.SIZES.parent / "window_walls_by_size.csv"):
        shutil.copy(f, tmp_path)
    path = tmp_path / "window_walls_by_size.csv"
    rows = list(csv.DictReader(path.open(encoding="utf-8", newline="")))
    rows[0][column] = value
    n.write(path, rows)
    with pytest.raises(ValueError, match=f"line 2, front home 1: {said}"):
        n.load_sizes(tmp_path / "window_sizes.yaml")


def test_a_floor_nobody_told_is_no_figure_and_no_pass():
    ground = next(a for a in BY_ID["hillsboro"].asks if a.of == n.GROUND)
    assert n.counts(_size(NOW).built[n.STANDARD]["front"], ground, SIZES) is not None
    # The side-door wall was checked at 25 and 28 ft, and at two bigger sizes.
    told = {s.name for s in SIZES.sizes if n.counts(s.built[n.SIDE_DOOR]["stair_end"], ground, SIZES) is not None}
    assert told == {s.name for s in SIZES.sizes if s.depth_ft in (25, 28)} | {"79.98x31", "97.65x36.67"}
    rows = [r for r in n.table(replace(SIZES, sizes=(_size("79.98x34"),)), PLACES) if r.get("needed")]
    floors = [r for r in rows if r["facing"] != n.NO_STREET and "ground floor" in r["asks"] and r["wall"] == w.WORDS["stair_end"]]
    assert floors and {r[k] for r in floors for k in ("has: side_door", "short: side_door")} == {n.NOT_TOLD}
    assert n.NOT_TOLD not in {r["has: standard"] for r in floors}


def test_the_floors_are_the_factorys_word():
    def floors(size, design, wall):
        got = {True: {}, False: {}}
        for name, k, low in _size(size).built[design][wall]:
            got[low][name] = got[low].get(name, 0) + k
        return got[True], got[False]

    assert floors("77.98x34", n.STANDARD, "front") == ({"front": 4, "w60x60": 4}, {"w60x60": 4, "w36x60": 4})
    assert floors("97.65x31", n.STANDARD, "front") == ({"front": 4, "w60x60": 4, "w36x60": 4}, {"w60x60": 4, "w36x60": 4})
    assert floors("97.65x36.67", n.SIDE_DOOR, "front") == ({"front": 3, "w60x60": 4, "w36x60": 5}, {"w60x60": 5, "w36x60": 3})
    assert floors("79.98x31", n.SIDE_DOOR, "stair_end") == ({"front": 1, "w36x60": 2}, {"w60x60": 2, "w36x60": 1})
    assert floors("97.65x36.67", n.SIDE_DOOR, "stair_end") == ({"front": 1, "w36x60": 1, "w60x60": 1}, {"w60x60": 2, "w36x60": 2})
    assert floors("91.98x34", CORNER, "plumbing_end") == ({"w60x60": 2, "w36x60": 1}, {"w60x60": 1, "w36x60": 1})


def test_a_band_of_the_wall_is_read_from_the_finished_ground():
    size, front = _size(NOW), _size(NOW).built[n.STANDARD]["front"]
    two_to_ten = BY_ID["beaverton-commercial-mixed-use"].asks[0]
    assert n.owes(size, "front", two_to_ten, 8.0, "") == n.owes(size, "front", two_to_ten, 36.0, "") == pytest.approx(0.3 * 79.98 * 8)
    # Every ground-floor pane is inside it, the part of each door above 2 ft, and no window upstairs:
    # their sills are 142.3 in up. At 36 in the panes start at 58.5 and end at 118.5, under 120.
    assert n.counts(front, two_to_ten, SIZES, size, 8.0) == pytest.approx(4 * 19.9 + 4 * 3.0 * (90.5 - 24) / 82.5)
    assert n.counts(front, two_to_ten, SIZES, size, 36.0) == pytest.approx(4 * 19.9 + 4 * 3.0)
    low, high = BY_ID["washington-county-nmu-ccmu"].asks
    assert size.band(low, 8.0) == pytest.approx((0, 105.1 / 12)) and size.band(high, 8.0) == pytest.approx((14, 18.64 + 8 / 12))
    # Upstairs panes run 142.3 to 202.3 in up: 34.3 of their 60 in are over 14 ft.
    assert n.counts(front, high, SIZES, size, 8.0) == pytest.approx(4 * (19.9 + 10.5) * 34.3 / 60)
    length = BY_ID["fairview-village-commercial"].asks[1]
    assert n.owes(size, "front", length, 8.0, "") == pytest.approx(39.99) and n.counts(front, length, SIZES, size, 8.0) == 20
    row = next(r for r in n.table(replace(SIZES, sizes=(size,)), PLACES) if r["place"] == "washington-county-nmu-ccmu" and r.get("needed"))
    assert row["asks"] == "25% of the wall from 0 ft to 14 ft up or the ceiling" and row["foundation"] == n.FROM_GROUND


def test_a_place_not_read_is_never_a_pass():
    rows = [r for r in n.table(replace(SIZES, sizes=(_size(NOW),)), PLACES) if r["place"] == "forest-grove-town-center"]
    assert rows and {r["state"] for r in rows} == {"NOT READ: never a pass"} and all(r["note"] for r in rows)


# --- the sums ---------------------------------------------------------------------------


def test_by_the_finished_faces_the_table_asks_what_the_lot_check_asks():
    size, rules, seen = _size(NOW), {r.id: r for r in w.load_rules().rules}, 0
    for mine, name in ((n.STANDARD, "front_70"), (n.SIDE_DOOR, "side_door+front_70+stair_end_4")):
        glass = DESIGNS["pod80x25@3"][name]
        for p in (p for p in PLACES if p.source == n.CHECKED):
            for wall in w.WALLS:
                for facing in n.FACINGS:
                    street = () if facing == n.NO_STREET else (wall,)
                    at = w.Stand(street, street if facing == n.FRONT_STREET else (), dict.fromkeys(w.WALLS, 1.5))
                    theirs = [m for _, m in w.owed(rules[p.id], glass, at) if m.walls == (wall,)]
                    ours = [a for a in p.asks if a.reaches(wall, facing)]
                    assert [n.counts(size.built[mine][wall], a, SIZES) for a in ours] == pytest.approx([m.has for m in theirs])
                    assert [n.owes(size, wall, a, 18.0, p.base, n.FINISHED) for a in ours] == pytest.approx([m.owes for m in theirs], abs=0.1)
                    seen += len(ours)
    assert seen > 200


def test_the_finished_face_asks_about_one_percent_more_than_the_framing():
    size = _size(NOW)
    assert _need("clackamas-county", "stair_end", n.FRONT_STREET) == pytest.approx([25 * 18.64 * 0.15])
    for wall in w.WALLS:
        assert 1.005 < size.wide[n.FINISHED][wall] / size.wide[n.FRAMING][wall] < 1.015


def test_which_wall_owes_what_by_the_street_it_faces():
    assert _need("washington-county", "plumbing_end", n.FRONT_STREET, 8) == pytest.approx([72.4], abs=0.05)
    assert _need("washington-county", "plumbing_end", n.SIDE_STREET, 8) == pytest.approx([24.1], abs=0.05)
    assert _need("washington-county", "plumbing_end", n.NO_STREET) == []
    assert _need("sherwood", "front", n.SIDE_STREET)[0] / _need("sherwood", "back", n.SIDE_STREET)[0] == pytest.approx(1.5)
    assert _need("gresham", "back", n.NO_STREET, 8) == pytest.approx([77.2], abs=0.05)
    # A ground floor has no foundation in it.
    assert _need("hillsboro", "front", n.FRONT_STREET, 36, of=n.GROUND) == pytest.approx([0.2 * 79.98 * 9.32], abs=0.01)
    # A count of windows goes up with the wall, and one more end window is owed past 30 ft.
    count = BY_ID["oregon-city-concept-plan-areas"].asks
    assert len(count) == 1 and [n.owes(_size(s), "back", count[0], 0, "") for s in ("77.98x25", "91.98x25")] == [6, 7]
    assert [n.owes(_size(s), "stair_end", count[0], 0, "") for s in ("79.98x28", "79.98x31")] == [2, 3]


# --- the one set --------------------------------------------------------------------------


def test_the_one_set_is_fifteen_percent_by_glass_of_every_wall_and_a_fifth_of_the_ground_floor():
    size = _size(NOW)
    got = n.one_set(size, CHECKED, 36.0, front_doors=(80.0, 12.0))
    high = 18.64 + 3
    assert got["front"].all == got["back"].all == pytest.approx(0.15 * 79.98 * high)
    assert got["stair_end"].all == pytest.approx(0.15 * 25 * high) and got["stair_end"].ground == pytest.approx(46.6)
    assert got["front"].glass == pytest.approx(got["front"].all - 80)
    assert {"clackamas-county", "wilsonville", "portland-houses"} <= set(got["back"].strictest) and "sherwood" not in got["back"].strictest
    quiet = n.one_set(size, CHECKED, 36.0, front_doors=(80.0, 12.0), facings={"back": (n.NO_STREET,)})
    assert quiet["back"].all == 0 and quiet["front"] == got["front"]


@pytest.mark.parametrize("showing", [8.0, 36.0])
@pytest.mark.parametrize("size", ["77.98x25", "80.65x26", "97.65x36.67"])
def test_the_one_set_answers_every_place_it_was_made_for_and_says_what_it_leaves(size, showing):
    every = [p for p in PLACES if p.source == n.CHECKED]
    without = n.one_set(_size(size), CHECKED, showing, front_doors=(80.0, 12.0))
    assert n.left(_size(size), CHECKED, without, showing) == []
    assert {m.place.id for m in n.left(_size(size), every, without, showing)} == {"gresham"}
    assert n.left(_size(size), every, n.one_set(_size(size), every, showing, front_doors=(80.0, 12.0)), showing) == []


def test_what_the_set_leaves_is_told_with_its_size():
    size = _size(NOW)
    got = n.one_set(size, CHECKED, 8.0, front_doors=(80.0, 12.0))
    says = n.missed(n.left(size, PLACES, got, 8.0))
    assert says["wood-village-homes"] == "20% (front 77, back 77, each end 24)"
    assert "both ends together 48" in says["south-hillsboro"] and says["tualatin"] == "12% (front 27)"  # its front counts no door
    assert not {"fairview", "tigard", "happy-valley", "king-city"} & set(says)


def test_the_fewest_windows_that_reach_a_figure():
    assert n.fewest(0.0, SIZES.windows) == {}
    assert n.fewest(10.0, SIZES.windows) == {"w36x60": 1} and n.fewest(30.0, SIZES.windows) == {"w60x60": 1, "w36x60": 1}
    assert n.fewest(72.4, SIZES.windows) == {"w60x60": 4}


def test_a_wall_past_what_the_factory_has_laid_out_says_so():
    rows, _ = n.sets(replace(SIZES, sizes=(_size(NOW), _size("79.98x36.67"))), PLACES)
    past = "more than the factory has laid out on this wall at any size"
    far = {(r["size"], r["foundation showing, in"]): r for r in rows if r["wall"] == w.WORDS["plumbing_end"] and r["set"] == "without Gresham"}
    # The most laid out on the far end is the corner version's 80.7, at every size.
    assert [far[NOW, "8"][past], far[NOW, "36"][past], far["79.98x36.67", "8"][past]] == ["no", "yes", "yes"]
    assert far[NOW, "8"]["short: standard"] == "72.4" and far[NOW, "8"][f"short: {CORNER}"] == "0.0"


def test_the_tables_are_written(tmp_path):
    assert n.main(["--out", str(tmp_path)]) == 0
    assert {p.name for p in tmp_path.iterdir()} == {"window-needs.csv", "window-set.csv", "window-set-misses.csv", "window-not-worked-out.csv"}
    lines = (tmp_path / "window-set.csv").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 + 31 * 4 * 2 * 2  # sizes, walls, foundations, with and without Gresham
