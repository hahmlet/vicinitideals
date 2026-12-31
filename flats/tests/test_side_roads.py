"""Parking is kept behind the building along a private road only OpenStreetMap shows, as
along any street, where the place's own parking rule reaches one (FOLLOWUPS 627)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import shapely
import yaml

from flats.fit.draw import court_between, draw
from flats.fit.rectangle import Fitter
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier
from flats.ingest import side_lanes, side_roads
from flats.ingest import window_check as wc
from flats.ingest.quadfit import court_behind_lines, court_in_front_yard, court_yard_lines

ROOT = Path(__file__).resolve().parents[2]
PDX = "or/multnomah/portland"
F, S, R = EdgeClass.front, EdgeClass.side, EdgeClass.rear
#: A 50 x 100 lot, its street along the south and a lane down its east side.
RING = [(0, 0, 50, 0, "F"), (50, 0, 50, 100, "S"), (50, 100, 0, 100, "R"), (0, 100, 0, 0, "S")]
FRONT, EAST = (0, 0, 50, 0), (50, 0, 50, 100)
LOT = LotEdges(
    Tier.clean,
    tuple(Edge(*e[:4], 1.0, 0.0, {"F": F, "S": S, "R": R}[e[4]]) for e in RING), (0.0,), 50.0, 1.0,
)


def _lane(**more):
    return {"lines": [list(EAST)], "lots": 2, "on": side_lanes.TRACT, "own": False, "osm": "1", "name": "", "class": side_lanes.LANE, **more}


class _Rules(dict):
    exempted: tuple[str, ...] = ()


def _ring(g):
    return [list(p) for p in g.exterior.coords][:-1]


def _screened(rules, court, roads=((EAST,),)):
    return SimpleNamespace(
        lot=SimpleNamespace(edges=LOT, access=(), side_roads=roads, tlid="T", facts=SimpleNamespace(corner=False)),
        rules=_Rules(rules), street_edges=None,
        drawing={"fits": True, "building": _ring(shapely.box(5, 10, 30, 50)), "court": _ring(court)},
    )


BEHIND = {"parking_front_prohibited": True, "parking_behind_building_lines": True}
BAN = {"parking_front_prohibited": True}
#: Behind the building off the street, and 15 ft nearer the lane than it.
PAST_FLANK = shapely.box(5, 55, 45, 90)


def test_parking_nearer_the_lane_than_the_building_is_held() -> None:
    assert court_in_front_yard(_screened(BEHIND, PAST_FLANK))
    assert not court_in_front_yard(_screened(BEHIND, PAST_FLANK, roads=()))
    assert not court_in_front_yard(_screened(BEHIND, shapely.box(5, 55, 30, 90)))


def test_a_ban_between_building_and_street_reaches_the_lane_and_no_further() -> None:
    """Milwaukie's and Hillsboro's words: between the building and the lane, not past its flank."""
    beside = shapely.box(33, 15, 45, 45)
    assert court_in_front_yard(_screened(BAN, beside))
    assert not court_in_front_yard(_screened(BAN, beside, roads=()))
    assert not court_in_front_yard(_screened(BAN, PAST_FLANK))


def test_a_rule_of_the_front_yard_or_of_one_street_reads_no_lane() -> None:
    lanes = _screened({"parking_behind_building_lines": True}, PAST_FLANK)
    assert EAST in court_behind_lines(lanes)
    for street in ("front", "SE Eagle Creek Rd"):
        named = _screened({"parking_behind_building_lines": True, "parking_behind_building_lines_street": street}, PAST_FLANK)
        assert EAST not in court_behind_lines(named) and not court_in_front_yard(named)
    assert court_yard_lines(_screened({}, PAST_FLANK)) == (FRONT,)
    waived = _screened(BEHIND, PAST_FLANK)
    waived.rules.exempted = tuple(BEHIND)
    assert not court_in_front_yard(waived)


def test_another_spot_is_drawn_before_the_lot_is_held() -> None:
    """The lane's line is among those the drawing keeps the court behind, so the building
    takes the lane's side where the lot has room."""
    street, lane = (0.0, -10.0, 60.0, -10.0), (70.0, 0.0, 70.0, 140.0)
    fitter = Fitter(shapely.box(0, 0, 60, 140), angles=(0.0,))
    fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)
    s = _screened(BEHIND, PAST_FLANK, roads=((lane,),))
    assert lane in court_behind_lines(s)
    got = draw(fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0, court_beyond_ft=10.0,
               street=(street,), behind=(street, lane))
    assert got.fits and not court_between(got.building, got.court, (lane,), building_line=True)


# --- which lanes, and where ----------------------------------------------------------


@pytest.fixture
def lanes(monkeypatch):
    def put(*rows):
        monkeypatch.setattr(side_lanes, "load", lambda: {"T": list(rows)})
    return put


EDGES = json.dumps(RING)


def test_a_lane_the_place_calls_a_street_is_read_and_a_drive_to_one_home_is_not(lanes) -> None:
    lanes(_lane())
    assert side_roads.beside("T", PDX, "R5", EDGES) == ((tuple(map(float, EAST)),),)
    lanes(_lane(lots=1))
    assert side_roads.beside("T", PDX, "R5", EDGES) == ()
    lanes(_lane(on=side_lanes.LOT))  # Portland: a private street is on a tract of its own
    assert side_roads.beside("T", PDX, "R5", EDGES) == ()


def test_a_way_somebody_looked_at_and_found_no_street_is_not_read(lanes, monkeypatch) -> None:
    lanes(_lane())
    rules = wc.load_rules()
    monkeypatch.setattr(side_roads, "_rules", lambda: rules.__class__(**{**rules.__dict__, "no_street": {"T": frozenset({"1"})}}))
    assert side_roads.beside("T", PDX, "R5", EDGES) == ()


def test_a_line_that_is_a_street_already_is_not_read_twice(lanes) -> None:
    lanes(_lane())
    street = json.dumps([[*e[:4], "F"] for e in RING])
    assert side_roads.beside("T", PDX, "R5", street) == ()


def test_a_lot_whose_lines_moved_keeps_the_line_of_the_file(lanes) -> None:
    lanes(_lane())
    moved = json.dumps([[x1 + 500, y1, x2 + 500, y2, c] for x1, y1, x2, y2, c in RING])
    assert side_roads.beside("T", PDX, "R5", moved) == ((tuple(map(float, EAST)),),)


def test_only_the_places_whose_parking_rule_reaches_a_private_street_read_a_lane(lanes) -> None:
    lanes(_lane())
    read = {layer for layer in wc.load_rules().lanes if side_roads.beside("T", layer, "R5", EDGES)}
    assert read == {PDX, "or/multnomah/_unincorporated", "or/clackamas/milwaukie"}
    assert side_roads.beside("T", "or/washington/hillsboro", "SCC-DT", EDGES)
    assert side_roads.beside("T", "or/clackamas/gladstone", "R-5", EDGES) == ()


def test_each_parking_rule_quotes_stored_code() -> None:
    import yaml

    doc = yaml.safe_load(wc.RULES.read_text(encoding="utf-8"))["lanes"]
    rows = {layer: row["parking"] for layer, row in doc.items() if "parking" in row}
    assert len(rows) == 4
    rows["a condominium's drive"] = doc[PDX]["condominium"]
    for layer, row in rows.items():
        path, at = row["cite"].split("#")
        text = (ROOT / path).read_text(encoding="utf-8").splitlines()
        held = " ".join(
            line.strip() for part in at.split(",") for a, _, b in [part.partition("-")]
            for line in text[int(a[1:]) - 1 : int((b or a)[1:])]
        )
        assert row["quote"] in held, layer


def test_a_parking_row_says_its_zones_and_its_words() -> None:
    row = {"from_lots": 2, "ground": "any", "cite": "c", "quote": "q"}
    good = {"zones": ["R5"], "cite": "c", "quote": "q"}
    assert wc._lane("x", {**row, "parking": good}).keeps_parking("R5")
    assert not wc._lane("x", {**row, "parking": good}).keeps_parking("R7")
    for bad in ({**good, "zones": []}, {**good, "quote": ""}):
        with pytest.raises(ValueError, match="parking"):
            wc._lane("x", {**row, "parking": bad})
    with pytest.raises(ValueError, match="parking"):
        wc._lane("x", {**row, "from_lots": "never", "parking": good})


def _held_by_name(tlid: str) -> bool:
    """Whether the lot is held by name for its lane; one held for another thing (a fence, a wire) is not."""
    held = yaml.safe_load((ROOT / "flats" / "config" / "reader_holds.yaml").read_text(encoding="utf-8"))["lots"].get(tlid)
    return held is not None and held["item"] in (610, 627)


#: Of the twelve lots held by name until the rule read their lanes (FOLLOWUPS 610, 627), the four beside a street.
WERE_HELD = ("1S2E05DA  -05700", "1S1E27CD  -01700", "1S1E27CD  -01800", "1S2E12DA  -00400")


@pytest.mark.parametrize("tlid", WERE_HELD)
def test_the_lots_that_were_held_by_name_are_reached_by_the_rule(tlid) -> None:
    assert not _held_by_name(tlid)
    assert side_roads.beside(tlid, PDX, "R5", "[]")


#: The lots beside a condominium's drive, each looked at on the city's 2024 and 2025 photos:
#: a driveway from the street to that condominium's own homes and to nobody else's.
CONDO_DRIVES = (
    "1S2E12BC  -09200", "1S2E11DB  -05300", "1S2E09BD  -07800", "1N2E27AC  -00601", "1S2E03AD  -10200",
    "1S1E12DC  -03100", "1N2E35DD  -05100", "1S2E08DB  -04200", "1N2E19BD  -12500", "1S2E10AB  -01400",
    "1S2E10BB  -01900", "1N2E36CB  -07700", "1S2E11DB  -06000", "1N2E36CB  -07800",
    "1N1E14BC  -01800", "1N2E27AC  -00501", "1S2E10CD  -08900", "1N1E35AA  -00700", "1S2E01AB  -03000",
)


@pytest.mark.parametrize("tlid", CONDO_DRIVES)
def test_a_lot_beside_a_condominiums_drive_has_no_street_there(tlid) -> None:
    lanes = side_lanes.load()[tlid]
    assert lanes and all(x["condo"].endswith("0000") for x in lanes)
    assert not _held_by_name(tlid)
    assert not side_roads.beside(tlid, PDX, "R5", "[]") and not wc.streets_beside(tlid, PDX, wc.load_rules())


@pytest.mark.parametrize("tlid", ["1S2E11CB  -02300", "1S2E10DA  -04000", "1S2E11CB  -03500", "1S2E03DA  -03500"])
def test_a_way_on_ground_the_county_shows_is_no_tract_is_a_driveway_whoever_uses_it(tlid) -> None:
    """Three on a condominium's common ground another lot may go out by, one an apartment
    lot's own drive. Portland's private street lies in a tract, whoever drives on it; the
    county's legal description names none of these one (FOLLOWUPS 649)."""
    lanes = side_lanes.load()[tlid]
    assert lanes and not any("condo" in x for x in lanes)
    assert not side_roads.beside(tlid, PDX, "R5", "[]") and not wc.streets_beside(tlid, PDX, wc.load_rules())


def test_portlands_condominium_drive_is_a_driveway_for_the_windows_and_the_parking(monkeypatch) -> None:
    rules = wc.load_rules()
    lane = _lane(lots=6, condo="1S2E12BC  -70000")
    monkeypatch.setattr(side_lanes, "load", lambda: {"T": [lane]})
    assert not wc.streets_beside("T", PDX, rules) and not side_roads.beside("T", PDX, "R5", None)
    # A name, or a line drawn as a road, is a street's all the same; and no other place has said this of a condominium.
    for more in ({"name": "SE Elm Ln"}, {"class": "residential"}):
        monkeypatch.setattr(side_lanes, "load", lambda more=more: {"T": [{**lane, **more}]})
        assert wc.streets_beside("T", PDX, rules) and side_roads.beside("T", PDX, "R5", None)
    assert [k for k, v in rules.lanes.items() if v.condo_drive] == [PDX]
    assert all(v.counts(lane) for k, v in rules.lanes.items() if k != PDX and v.from_lots)


@pytest.mark.parametrize("bad", [{"is": "street"}, {"quote": ""}, {"ruling": None}])
def test_a_condominium_row_says_driveway_with_its_words_and_its_ruling(bad) -> None:
    row = {"from_lots": 2, "ground": "tract", "cite": "a#L1", "quote": "b"}
    good = {"is": "driveway", "cite": "a#L1", "quote": "b", "ruling": "r"}
    assert wc._lane("x", {**row, "condominium": good}).condo_drive
    with pytest.raises(ValueError, match="condominium"):
        wc._lane("x", {**row, "condominium": {**good, **bad}})
