"""Which private drives beside a lot are no street for its windows (FOLLOWUPS 649;
:mod:`flats.ingest.drive_off`)."""

from __future__ import annotations

import json

import pytest
import shapely
from shapely.geometry import LineString, box

from flats.ingest import drive_off as d
from flats.ingest import side_lanes
from flats.ingest import window_check as wc

pytestmark = pytest.mark.unit

PORTLAND, WASHINGTON = "or/multnomah/portland", "or/washington/_unincorporated"


@pytest.mark.parametrize(("text", "want"), [
    ("STEELE STREET COMMONS, LOT 8", d.PLAT_LOT),
    ("PARTITION PLAT 2007-160, LOT 1", d.PLAT_LOT),
    ("BURRELL HTS, BLOCK 1, S 120.3' OF LOT 4-6, LAND ONLY", d.PLAT_LOT),
    ("VILLAS AT FOREST PARK CONDOMINIUM, GENERAL COMMON ELEMENTS", d.COMMON),
    ("LORILL LANE, BLOCK 1, TRACT A", d.TRACT),
    ("LORILL LANE, BLOCK 1, LOT 3, INC UND 1/3 INT TRACT A", d.TRACT),
    ("BLACKBERRY BLUFF, LOT C, COMMON AREA-NO VALUE", d.TRACT),
    ("SECTION 20 1S 2E, TL 7800 0.11 ACRES", d.UNREAD),
    ("FOREST HEIGHTS ESTATES NO 3, LOT BB", d.UNREAD),
    ("", d.UNREAD),
    (None, d.UNREAD),
])
def test_what_the_countys_words_make_of_the_ground(text, want):
    assert d.says([text]) == want


def test_one_number_with_two_descriptions_is_unread():
    assert d.says(["A PLAT, LOT 1", "A PLAT, TRACT A"]) == d.UNREAD and d.says([]) == d.UNREAD


#: Our lot is 100 x 100; the drive runs up x = 115 from the street at y = -20.
WAY = LineString([(115, -20), (115, 200)])
MAIN = [LineString([(-500, -40), (500, -40)])]
HOUSE = ("HOUSE", 200_000, 12_000, box(100, 0, 160, 200))
OURS = ("OURS", 0, 10_000, box(0, 0, 100, 100))
LEGAL = {"HOUSE": ["SOME PLAT, LOT 2"], "OURS": ["SOME PLAT, LOT 1"]}


def _under(*lots, way=WAY, joined=None):
    names, built, area, polys = zip(*lots, strict=True)
    return d.unders({"w": (way, joined or way)}, [(names, built, area, list(polys))], MAIN)["w"]


def test_a_drive_on_a_house_lot_is_no_street_and_its_mouth_is_not_asked():
    u = _under(OURS, HOUSE)
    assert u.over == {"HOUSE": 200.0} and u.off_ft == 0 and d.ground(u, "OURS", LEGAL) == d.PLAT_LOT


@pytest.mark.parametrize(("lots", "legal"), [
    # A tract, and a tract the way was drawn a few feet off.
    ([HOUSE], {"HOUSE": ["SOME PLAT, TRACT A"]}),
    ([HOUSE, ("T", 0, 2_000, box(90, 0, 107, 200))], {"T": ["SOME PLAT, TRACT A"]}),
    # Ground the county describes by its acres, or not at all.
    ([HOUSE], {"HOUSE": ["SECTION 20 1S 2E, TL 7800 0.11 ACRES"]}),
    ([HOUSE], {"HOUSE": [None]}),
    ([HOUSE, ("N", 0, 2_000, box(90, 0, 107, 200))], {"N": ["SECTION 20 1S 2E, TL 1"]}),
    # Part of it on no tax lot.
    ([("HOUSE", 200_000, 12_000, box(100, 0, 160, 120))], {}),
    # 8000 SE 62nd Ave and 1S2E10DA -04700: an empty strip cut for the drive.
    ([("HOUSE", 0, 4_100, box(105, 0, 125, 200))], {}),
])
def test_a_drive_whose_ground_may_be_a_tract_stays_a_street(lots, legal):
    assert d.ground(_under(OURS, *lots), "OURS", LEGAL | legal) is None


def test_a_neighbour_who_owns_a_share_of_a_tract_elsewhere_is_no_tract():
    share = ("N", 300_000, 5_000, box(90, 100, 107, 200))
    assert d.ground(_under(OURS, HOUSE, share), "OURS", LEGAL | {"N": ["SOME PLAT, LOT 4, INC UND 1/4 INT TRACT A"]}) == d.PLAT_LOT


def test_a_condominiums_common_ground_and_its_units_are_one():
    ground = box(100, 0, 160, 200).difference(box(110, 50, 120, 80))
    lots = [("1S2E10DA  -90000", 0, 11_000, ground), ("1S2E10DA  -90043", 190_000, 300, box(110, 50, 120, 80))]
    legal = {"1S2E10DA  -90000": ["A CONDOMINIUM, GENERAL COMMON ELEMENTS"]}
    assert d.ground(_under(OURS, *lots), "OURS", legal) == d.COMMON
    # Another number of no plat under the same drive is not one of its units.
    lots[1] = ("1S2E10DA  -04300", *lots[1][1:])
    assert d.ground(_under(OURS, *lots), "OURS", legal) is None


def test_a_drive_is_one_homes_only_where_it_can_be_nobody_elses():
    assert d.one_home(_under(OURS, HOUSE), "OURS")
    behind = ("BEHIND", 0, 9_000, box(100, 210, 200, 300))
    assert not d.one_home(_under(OURS, HOUSE, behind), "OURS")  # It may run on to that one.
    assert d.one_home(_under(OURS, HOUSE, ("SCRAP", 0, 300, box(100, 210, 110, 240))), "OURS")
    # The drives it joins are asked of too.
    far = ("FAR", 1, 9_000, box(400, 180, 500, 300))
    on = shapely.union_all([WAY, LineString([(115, 200), (410, 200)])])
    assert not d.one_home(_under(OURS, HOUSE, far, joined=on), "OURS")
    # Over our own land to a neighbour: his way over somebody else's, a road in Clackamas' words.
    ours = LineString([(90, -20), (90, 98)])
    assert not d.one_home(_under(OURS, HOUSE, way=ours), "OURS")
    assert d.one_home(_under(OURS, way=ours), "OURS")


# --- the window check -----------------------------------------------------------------------------

EDGES = [[0, 0, 100, 0, "F"], [100, 0, 100, 100, "F"], [100, 100, 0, 100, "R"], [0, 100, 0, 0, "S"]]


def _lot(kinds=("street", "drive_off_lot", None, None)):
    return {"TLID": "1S2E14AC  -01500", "edges_json": json.dumps(EDGES), "street_kind_json": json.dumps(list(kinds))}


def _off(monkeypatch, why=d.PLAT_LOT, line=(100, 100, 100, 0)):
    monkeypatch.setattr(d, "load", lambda path=None: {"1S2E14AC  -01500": d.Off({"77": why}, ((tuple(map(float, line)), why),))})


def _kinds(lot, layer=PORTLAND):
    return json.loads(wc.without_drives(lot, "1S2E14AC  -01500", layer, wc.load_rules())["street_kind_json"])


@pytest.mark.parametrize("kind", ["drive", "drive_on_lot", "drive_off_lot"])
def test_a_drive_read_off_is_a_driveway_for_the_windows(monkeypatch, kind):
    _off(monkeypatch)
    lot = _lot(("street", kind, None, None))
    assert _kinds(lot) == ["street", wc.DRIVEWAY, None, None] and not wc.load_rules().is_street("F", wc.DRIVEWAY)
    assert json.loads(lot["street_kind_json"])[1] == kind  # The lot table's own is left as it is.


def test_a_drive_nobody_read_a_public_street_and_a_lots_only_street_stay(monkeypatch):
    lot = _lot()
    assert wc.without_drives(lot, "1S2E14AC  -01599", PORTLAND, wc.load_rules()) is lot
    _off(monkeypatch, line=(100, 40, 100, 0))
    assert _kinds(lot)[1] == "drive_off_lot"
    _off(monkeypatch)
    assert _kinds(_lot(("street", "street", None, None)))[1] == "street"
    assert _kinds(_lot(("freeway", "drive", None, None)))[1] == "drive"


def test_only_a_place_whose_street_lies_in_a_tract_asks_what_the_ground_is(monkeypatch):
    _off(monkeypatch)
    assert _kinds(_lot(), WASHINGTON)[1] == "drive_off_lot"
    _off(monkeypatch, d.ONE_HOME)
    assert _kinds(_lot(), WASHINGTON)[1] == wc.DRIVEWAY and _kinds(_lot())[1] == wc.DRIVEWAY


def test_a_lane_of_the_map_on_such_ground_is_no_street_and_another_is(monkeypatch):
    _off(monkeypatch)
    rows = [{"osm": "77"}, {"osm": "78"}]
    assert wc.load_rules().ways("1S2E14AC  -01500", rows) == [{"osm": "78"}]
    assert wc.load_rules().ways("1S2E14AC  -01599", rows) == rows


# --- the file --------------------------------------------------------------------------------------

#: Read by hand 2026-12-30 (window-streets-649.md): on lots or common ground, and on a tract, a
#: strip of its own or unsettled.
FREED = (
    "1N2E36AD  -06400", "1S2E14AC  -01500", "1S2E10DA  -04000", "1S2E14AC  -01400", "1S2E14AC  -01300", "1N2E27AC  -02900",
    "1S2E11CB  -02300", "1S2E11AA  -02000", "1N2E33BD  -08300", "1S1E01CA  -06300", "1S2E05DC  -12900", "1S2E03DA  -03500",
)
HELD = (
    "1S2E20CB  -08100", "1S2E10DA  -04700", "1S2E12DA  -00500", "1S2E12DA  -00400", "1S1E27CD  -01800", "1S2E02CC  -00300",
    "1S2E09DD  -08500", "1S2E02CC  -00200", "1S3E06CA  -07000", "1S2E14CC  -00400", "1S2E15AB  -07700", "1S2E02CC  -00100",
    "1S3E07BA  -05500", "1S2E01CC  -12301", "1S2E12CB  -06900", "1S2E10CB  -02600", "1S1E32DA  -07800", "1S2E10BB  -00600",
    "1S2E12DA  -03100", "1S2E08DD  -11600", "1N2E19DB  -09300", "1S2E06AA  -14000", "1N2E35BD  -04600", "1N2E35BD  -04900",
    "1N2E25BD  -00313", "22E05CC04500", "1S125CA04500",
)


@pytest.mark.parametrize("tlid", FREED)
def test_the_lots_the_text_frees_are_in_the_file(tlid):
    assert tlid in d.load()


@pytest.mark.parametrize("tlid", HELD)
def test_the_lots_on_a_tract_or_unsettled_are_not(tlid):
    assert tlid not in d.load()


def test_the_file_names_lanes_the_map_has_and_nothing_else():
    side = side_lanes.load()
    held = d.load()
    assert len(held) > 1_000
    for tlid, off in held.items():
        assert not off.osm or set(off.osm) <= {x["osm"] for x in side[tlid] if x["on"] == side_lanes.TRACT}
        assert set(off.osm.values()) <= {d.PLAT_LOT, d.COMMON}


@pytest.mark.parametrize("row", [{"osm": "1", "is": "tract"}, {"is": "lot"}, {"osm": "1", "line": [0, 0, 1, 1], "is": "lot"}])
def test_a_row_nobody_can_read_stops_the_run(row, tmp_path):
    path = tmp_path / "off.jsonl"
    path.write_text(json.dumps({"tlid": "A", **row}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no way"):
        d.load(path)
