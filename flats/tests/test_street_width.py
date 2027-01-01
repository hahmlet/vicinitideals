"""``flats.ingest.street_width``: a GREEN lot is asked how wide the fire truck's street is.

The lots, streets and fire roads of ``fixtures/street_width_648.json`` are real ones, each
read by hand on aerial photos on 2026-12-30 and 31 (FOLLOWUPS 648): ten narrow, ten not
settled, ten clear, the 17 the table alone once held and a person cleared (a second street
in reach, or a photo of 22 ft or more against a city's survey), and the odd ones.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")
shapely = pytest.importorskip("shapely")
pytest.importorskip("pyarrow")

from flats.fit import fire_roads  # noqa: E402
from flats.geom.curbs import StreetEdges  # noqa: E402
from flats.ingest import street_width as sw  # noqa: E402
from flats.ingest.window_check import AGAIN, LOTS  # noqa: E402
from flats.tests.test_assign import DESIGNS, MEASURED, _streets_kept_up, assign, world  # noqa: E402, F401

pytestmark = pytest.mark.unit

REAL = json.loads((Path(__file__).parent / "fixtures" / "street_width_648.json").read_text(encoding="utf-8"))
#: The lots with something of their own to say, and what each must come out as.
NAMED = {
    "12E30DD00200": sw.NARROW,  # Trona, a private gravel road: held by name
    "1N2E19BA  -04100": sw.NARROW,  # Roselawn, a private road: held by name
    "21E01DB03800": sw.CLEAR,  # a narrow private road at its side, a wide street in front
    "22E21D 01401": sw.CLEAR,
    "1S121DD24000": sw.CLEAR,
    "21E01CC01001": sw.CLEAR,
    "1S201DB02700": sw.CLEAR,  # a private road read on the photo
    "32E08AD00800": sw.CLEAR,  # a private lane with a measured width
    "1S101DC00600": sw.UNSURE,  # 71st: 18.5 to 20 ft on three photos, 20 in the survey
    "21E01DB01401": sw.CLEAR,  # trees shade the lot; 25 ft or more either side of them
    "32E06DC01201": sw.CLEAR,  # Pease too
    "32E06DC01300": sw.CLEAR,  # Pease, 17 ft in the survey: 22 ft or more all along it on the photo of March 2026
    "21E12BB04100": sw.UNSURE,  # both ways in: Maple under trees, Rupert 18 to 20 ft
    "22E07DB00615": sw.CLEAR,  # Hillwood Circle, which ends where it starts
    "22E07BC08500": sw.NARROW,  # La Bonita turns narrow in front of the lot
    "22E07BC08000": sw.CLEAR,  # the next lots on it, served from the clear part, by name
    "12E32AC02100": sw.CLEAR,
    "21E02BB00500": sw.UNSURE,  # 20 ft by record at the lot, 18 on the way out: held by name
    "21E11DA06500": sw.UNSURE,  # Creighton, whose two edges show together on no photo
    "1S304AC01601": sw.UNSURE,  # Fawn: 18, 18.5, 17.5 and 20 ft on four photos
    "1S203CA15300": sw.CLEAR,  # Hillsboro's 54th, Pine and 51st, 28 ft or more
    "1N334DD06200": sw.CLEAR,  # 29th is 18 to 20 ft on its way in, 31st 29 or more
    "1N333DA01100": sw.UNSURE,  # the way in is a yard with a gate at each end
    "1S2E08DA  -02800": sw.UNSURE,  # 28 ft by record in front; the ways out are 16 to 19 ft, or about 20 beside parked cars
    "1S2E14BB  -02600": sw.CLEAR,  # gravel in front: the hose is walked back to where the truck stands
    "1S206DA03800": sw.CLEAR,  # 11th: a private lane by the scan's list, 30 ft on the photo
}
WANT = {"yes": sw.NARROW, "unsure": sw.UNSURE, "no": sw.CLEAR, "conflict": sw.CLEAR}


def _line(xy: list) -> object:
    return shapely.MultiLineString(xy) if isinstance(xy[0][0], list) else shapely.LineString(xy)


def _run_folder(at: Path, lots: list[dict], streets: list[tuple[str, int, object]], pieces: dict) -> tuple[Path, Path, Path]:
    """Quadfit's lot table, the street map and the scan's fire roads, as a run leaves them."""
    pd.DataFrame([{"TLID": r["tlid"], "wkb": shapely.to_wkb(r["outline"]), "street_kind_json": json.dumps(["street"] * len(r["lines"])),
                   "edges_json": json.dumps([[*e, "F"] for e in r["lines"]])} for r in lots]).to_parquet(at / LOTS)
    pd.DataFrame([{"name": n, "type": k, "wkb": shapely.to_wkb(g)} for n, k, g in streets]).to_parquet(at / "s1_streets.parquet")
    return at, at / "s1_streets.parquet", fire_roads.write(pieces, at / "fire_roads.parquet")


def _frame(lots: list[dict], **over: object) -> object:
    row = {"design": DESIGNS[1], "colour": "green", "reasons": "RULE_UNVERIFIED", "flags": "", "if_signed": "green", "if_signed_reasons": "", "forms": None, "triage": "", "head": ""}
    return pd.DataFrame([{**row, "TLID": r["tlid"], "layer_id": r["layer"], "drawing": json.dumps({"building": r["building"]}), **over} for r in lots])


@pytest.fixture(scope="module")
def real() -> dict[str, tuple[str, str]]:
    """Every real lot the repo's own table holds, on the fire roads of its run: the kind of hold and its words."""
    far = lambda v: math.inf if v is None else v  # noqa: E731
    nets = {}
    for cut, rows in REAL["pieces"].items():
        geoms = np.asarray([_line(g) for g, *_ in rows], dtype=object)
        walks = fire_roads.Walks(np.asarray([r[1] for r in rows]), *(np.asarray([far(r[k]) for r in rows], dtype=float) for k in (2, 3)))
        nets[cut] = fire_roads.Roads(shapely.STRtree(geoms), geoms, walks, walks)
    lines = np.asarray([_line(g) for _n, _k, _w, g, *_ in REAL["streets"]], dtype=object)
    rules = sw.load_rules()
    streets = sw.Streets(
        lines, np.asarray([r[0] for r in REAL["streets"]], dtype=object), np.asarray([r[1] for r in REAL["streets"]]),
        np.asarray([[math.nan if v is None else v for v in r[2] or (None,) * 3] for r in REAL["streets"]], dtype=float),
        sw.lay(rules.stretches, lines, shapely.STRtree(lines))[0], {i: r[4] for i, r in enumerate(REAL["streets"]) if r[4]},
        _drawn={i: bool(r[5]) for i, r in enumerate(REAL["streets"])},
    )
    near = StreetEdges.build([_line(c) for c in REAL["curbs"]], [(_line(g), w) for w, g in REAL["widths"]])
    net = SimpleNamespace(at=nets.__getitem__, edges=near)
    frame, table = [], {}
    for t, r in REAL["lots"].items():
        frame.append({"TLID": t, "layer_id": r["cut"], "drawing": json.dumps({"building": r["building"]}), "flags": ""})
        read = [{"edges_json": json.dumps([[*e, "F"] for e in way])} for way in r["lines"]]
        table[t] = {**read[0], **({AGAIN: read[1]} if len(read) > 1 else {})}
    return sw.plan(pd.DataFrame(frame), table, {t: shapely.Polygon(r["outline"]) for t, r in REAL["lots"].items()}, net, streets, near, rules)


@pytest.mark.parametrize("tlid", list(REAL["lots"]))
def test_a_lot_read_by_hand_comes_out_as_it_was_read(tlid: str, real: dict) -> None:
    group = REAL["lots"][tlid]["group"]
    assert real.get(tlid, (sw.CLEAR,))[0] == (NAMED[tlid] if group == "named" else WANT[group])


def test_the_real_lots_are_the_seventeen_and_ten_of_each_kind() -> None:
    of = [r["group"] for r in REAL["lots"].values()]
    assert {g: of.count(g) for g in set(of)} == {"conflict": 17, "yes": 10, "unsure": 10, "no": 10, "named": len(NAMED)}


def test_the_words_name_the_street_and_what_was_seen(real: dict) -> None:
    assert "it looks 15 to 19 feet wide in photos, of gravel" in real["12E30DD00200"][1]
    assert "for 71st, the street the fire truck comes by, and it reads 19 to 20 feet wide in photos, too close to tell" in real["1S101DC00600"][1]
    assert "in photos it shows as: a private yard with a gate at each end. A" in real["1N333DA01100"][1]
    assert "for Rupert, the street the fire truck comes by, and it reads 18 to 20 feet wide in photos, too close to tell" in real["21E12BB04100"][1]
    assert "for Creighton, the street the fire truck comes by, and its edge is hidden in the photos. A" in real["21E11DA06500"][1]
    assert "for Powell Blvd Frontage, the street the fire truck comes by, and it reads 19 to 20 feet wide in photos (beside the marked parking)" in real["1S2E08DA  -02800"][1]


# --- the rule, on a street drawn for it ---

LOT = {"tlid": MEASURED, "layer": "or/clackamas/_unincorporated", "outline": shapely.box(0, 0, 100, 100), "lines": [[0, 0, 100, 0]],
       "building": [[10, 30], [90, 30], [90, 55], [10, 55]]}
OWN = ("OWN", 1500, shapely.LineString([(-300, -25), (500, -25)]))
MAIN = ("MAIN", 1400, shapely.LineString([(500, -600), (500, -25)]))
SIDE = ("SIDE", 1500, shapely.LineString([(-300, -25), (-300, -600)]))
ROW = "OWN,clackamas,a,b,{len},{kind},,{photo},{least},{survey},2024,\"LINESTRING ({at})\"\n"
#: What it takes to be sure, as the yaml has it on 2026-12-31.
SURE = sw.Red(True, 1.0, 4.0, 50.0, "A fire truck needs 20 feet, and the homes have no sprinklers")
HEAD = "# notes\nstreet,county,from,to,length_ft,verdict,why_unsure,photo_ft,photo_ft_least,survey_ft,photos,line_epsg2913\n"


def _stretch(kind: str, a: float = -300, b: float = 500, y: float = -25, **over: object) -> sw.Stretch:
    return sw.Stretch("OWN", kind, shapely.LineString([(a, y), (b, y)]), **{"seen": "18", **over})


def _rules(*stretches: sw.Stretch, **over: object) -> sw.Rules:
    return replace(sw.load_rules(), **{"held": {}, "passed": {}, "by_stretch": frozenset(), "stretches": stretches, **over})


def _piece(geom: object, why: str = "", **over: object) -> fire_roads.Piece:
    return fire_roads.Piece(geom=geom, why=why, **{"stand": not why, "walk0": 0.0, "walk1": 0.0, **over})


def _ask(at: Path, rules: sw.Rules, streets: tuple = (OWN, MAIN), widths: tuple = (), lot: dict = LOT, frame: object = None,
         curbs: tuple = (), pieces: list | None = None) -> str:
    folder, roads, fire = _run_folder(at, [lot], list(streets), {150.0: pieces or [_piece(g) for _n, _k, g in streets]})
    with pytest.MonkeyPatch.context() as m:
        m.setattr(sw, "recorded", lambda _dir: (StreetEdges.build(curbs) if curbs else None, StreetEdges.build(widths=widths)))
        frame, held, _off = sw.run(_frame([lot]) if frame is None else frame, folder, roads, None, fire, rules)
    return held if held is None else next((k for k, v in held.items() if v), sw.CLEAR)


@pytest.mark.parametrize("kind", sw.KINDS)
def test_a_street_is_what_it_was_read_as_and_one_never_read_is_held(kind: str, tmp_path: Path) -> None:
    said = {sw.UNDER: sw.RED}.get(kind, kind)
    assert _ask(tmp_path, _rules(*([] if kind == sw.UNREAD else [_stretch(kind)]))) == said


@pytest.mark.parametrize(("feet", "said"), [(20.0, sw.CLEAR), (24.0, sw.CLEAR), (18.0, sw.CLEAR)])
def test_a_width_in_the_runs_own_data_outranks_the_photos(feet: float, said: str, tmp_path: Path) -> None:
    """Under 20 the scan has already asked it: a place it lets the truck stand passes."""
    assert _ask(tmp_path, _rules(_stretch(sw.NARROW)), widths=((OWN[2], feet),)) == said


def test_the_way_in_counts_and_the_better_way_is_taken(tmp_path: Path) -> None:
    ways = (_stretch(sw.CLEAR, 150, 500), _stretch(sw.CLEAR, -300, 150))
    assert _ask(tmp_path, _rules(*ways)) == sw.CLEAR
    assert _ask(tmp_path, _rules(replace(ways[0], kind=sw.NARROW), ways[1])) == sw.NARROW
    out = ("OUT", 1400, shapely.LineString([(-300, -25), (-300, 900)]))
    assert _ask(tmp_path, _rules(replace(ways[0], kind=sw.NARROW), ways[1]), (OWN, MAIN, out)) == sw.CLEAR
    side = sw.Stretch("SIDE", sw.UNSURE, SIDE[2], seen="19 to 20")
    far = ("FAR", 1400, shapely.LineString([(-300, -600), (-900, -600)]))
    assert _ask(tmp_path, _rules(replace(ways[0], kind=sw.NARROW), ways[1], side), (OWN, MAIN, SIDE, far)) == sw.UNSURE
    assert _ask(tmp_path, _rules(replace(ways[0], kind=sw.NARROW), ways[1]), (OWN, MAIN, SIDE, far)) == sw.UNREAD


def test_the_way_in_is_asked_past_a_street_with_a_recorded_width(tmp_path: Path) -> None:
    """The lot's own street is 24 ft by record and so is the next one: neither is a main road, so the
    way in goes on, by one nobody has read."""
    side, far = ("SIDE", 1500, SIDE[2]), ("FAR", 1500, shapely.LineString([(-300, -600), (-900, -600)]))
    main = ("MAIN", 1400, shapely.LineString([(-900, -600), (-900, -2000)]))
    streets, wide = (OWN, side, far, main), ((OWN[2], 24.0), (side[2], 24.0))
    read = lambda kind: _rules(sw.Stretch("FAR", kind, far[2], seen="18"))  # noqa: E731
    assert _ask(tmp_path, _rules(), streets, wide) == sw.UNREAD
    assert [_ask(tmp_path, read(k), streets, wide) for k in sw.KINDS if k != sw.UNREAD] == [sw.CLEAR, sw.UNSURE, sw.NARROW, sw.RED]
    assert _ask(tmp_path, _rules(), streets, (*wide, (far[2], 24.0))) == sw.CLEAR
    assert _ask(tmp_path, _rules(), streets[:3], (*wide, (far[2], 24.0))) == sw.UNREAD  # it comes out nowhere


@pytest.mark.parametrize(("why", "said"), [("narrow", sw.NARROW), ("gravel", sw.NARROW), ("cut_off", sw.NARROW), ("lane_unread", sw.CLEAR), ("dead_end", sw.CLEAR)])
def test_a_street_the_scan_lets_no_truck_through_is_no_way_in(why: str, said: str, tmp_path: Path) -> None:
    """A private lane nobody had measured is one the table can read; a gravel street stays shut."""
    side, main = SIDE, ("MAIN", 1400, shapely.LineString([(-300, -600), (-900, -600)]))
    rules = _rules(_stretch(sw.CLEAR), sw.Stretch("SIDE", sw.CLEAR, side[2]))
    assert _ask(tmp_path, rules, (OWN, side, main), pieces=[_piece(OWN[2]), _piece(side[2], why), _piece(main[2])]) == said


def test_a_private_lane_nobody_read_is_unread_not_narrow(tmp_path: Path) -> None:
    main = ("MAIN", 1400, shapely.LineString([(-300, -600), (-900, -600)]))
    pieces = [_piece(OWN[2]), _piece(SIDE[2], "lane_unread"), _piece(main[2])]
    assert _ask(tmp_path, _rules(_stretch(sw.CLEAR)), (OWN, SIDE, main), pieces=pieces) == sw.UNREAD


def test_a_drawn_curb_passes_no_spot_where_the_truck_cannot_stand(tmp_path: Path) -> None:
    """A curb is drawn beside the lot, where the truck may not stand: the hose is walked back to the
    narrow street west of it, and that one is asked."""
    here = shapely.LineString([(-20, -25), (500, -25)])
    west = shapely.LineString([(-300, -25), (-20, -25)])
    streets = (("OWN", 1500, west), ("OWN", 1500, here), ("MAIN", 1400, SIDE[2]))
    curbs = (shapely.LineString([(-20, -11), (500, -11)]), shapely.LineString([(-20, -39), (500, -39)]))
    rules = _rules(sw.Stretch("OWN", sw.NARROW, west, seen="18"), sw.Stretch("OWN", sw.CLEAR, here))
    pieces = [_piece(west), _piece(here, "narrow_row", walk1=math.inf), _piece(SIDE[2])]
    near = {**LOT, "building": [[2, 12], [27, 12], [27, 60], [2, 60]]}
    assert _ask(tmp_path, rules, streets, curbs=curbs, pieces=pieces, lot=near) == sw.NARROW
    assert _ask(tmp_path, replace(rules, stretches=(replace(rules.stretches[0], kind=sw.CLEAR), rules.stretches[1])), streets, curbs=curbs, pieces=pieces, lot=near) == sw.CLEAR


def test_the_hose_is_walked_over_every_piece_the_truck_cannot_drive(tmp_path: Path) -> None:
    """Two gravel pieces lie between the lot and the truck: the way in is asked from where it stands."""
    cuts = [shapely.LineString([(a, -25), (b, -25)]) for a, b in ((-300, -30), (-30, -10), (-10, 500))]
    out = ("OUT", 1400, SIDE[2])
    pieces = [_piece(cuts[0]), _piece(cuts[1], "gravel_unsure", walk1=math.inf), _piece(cuts[2], "gravel", walk0=20.0, walk1=math.inf), _piece(out[2])]
    near = {**LOT, "building": [[2, 12], [27, 12], [27, 60], [2, 60]]}
    assert _ask(tmp_path, _rules(_stretch(sw.CLEAR)), (OWN, out), pieces=pieces, lot=near) == sw.CLEAR
    assert _ask(tmp_path, _rules(_stretch(sw.CLEAR, -30, 500), _stretch(sw.NARROW, -300, -30)), (OWN, out), pieces=pieces, lot=near) == sw.NARROW


def test_a_gap_in_a_streets_readings_is_unread(tmp_path: Path) -> None:
    ways = (_stretch(sw.CLEAR, -300, 150), _stretch(sw.CLEAR, 300, 500))
    assert _ask(tmp_path, _rules(*ways)) == sw.UNREAD
    assert _ask(tmp_path, _rules(*ways, _stretch(sw.CLEAR, 150, 300))) == sw.CLEAR
    # A record over the gap, or two curbs drawn 28 ft apart along the street, tell of it as well.
    assert _ask(tmp_path, _rules(*ways), widths=((shapely.LineString([(80, -25), (320, -25)]), 24.0),)) == sw.CLEAR
    curbs = tuple(shapely.LineString([(-300, y), (500, y)]) for y in (-11, -39))
    assert _ask(tmp_path, _rules(*ways), curbs=curbs) == sw.CLEAR


def test_part_of_the_lots_street_narrow_is_all_of_it_unless_the_lot_is_named(tmp_path: Path) -> None:
    rules = _rules(_stretch(sw.CLEAR, 30, 500), _stretch(sw.NARROW, -300, 30))
    assert _ask(tmp_path, rules) == sw.NARROW
    assert _ask(tmp_path, replace(rules, by_stretch=frozenset({MEASURED}))) == sw.CLEAR
    # Named, and yet reached only from the narrow part: held.
    far = {**LOT, "building": [[2, 30], [27, 30], [27, 98], [2, 98]]}
    turned = _rules(_stretch(sw.CLEAR, 92, 500), _stretch(sw.NARROW, -300, 92), by_stretch=frozenset({MEASURED}))
    assert _ask(tmp_path, turned, lot=far) == sw.NARROW


def test_the_switch_the_named_lots_and_the_colours_it_asks(tmp_path: Path) -> None:
    rules = _rules(_stretch(sw.NARROW))
    assert _ask(tmp_path, replace(rules, hold=False)) is None
    assert _ask(tmp_path, replace(rules, passed={MEASURED: "seen"})) == sw.CLEAR
    assert _ask(tmp_path, _rules(_stretch(sw.CLEAR))) == sw.CLEAR
    assert _ask(tmp_path, replace(_rules(_stretch(sw.CLEAR)), held={MEASURED: (sw.UNSURE, "seen")})) == sw.UNSURE
    for colour in ("red", "yellow", "unknown"):
        frame = _frame([LOT], colour=colour)
        got, _held, _off = sw.run(frame, None, Path("no.parquet"), None, None, rules)
        assert got.equals(frame)
    wide = json.dumps([{"code": sw.WIDE_ROAD, "key": "k"}])
    assert _ask(tmp_path, rules, frame=_frame([LOT], flags=wide)) == sw.CLEAR


def test_a_plan_that_cannot_be_asked_is_held(tmp_path: Path) -> None:
    clear = _rules(_stretch(sw.CLEAR))
    assert _ask(tmp_path, clear, lot={**LOT, "lines": []}) == sw.UNREAD
    assert _ask(tmp_path, clear, frame=_frame([LOT], drawing=None)) == sw.UNREAD
    # Too far for the hose as this step measures it: nothing is known of how it is reached.
    assert _ask(tmp_path, _rules(_stretch(sw.NARROW)), lot={**LOT, "building": [[10, 230], [90, 230], [90, 255], [10, 255]], "outline": shapely.box(0, 0, 100, 300)}) == sw.UNREAD


def test_a_green_lot_and_a_file_missing_is_refused(tmp_path: Path) -> None:
    folder, roads, fire = _run_folder(tmp_path, [LOT], [OWN], {150.0: [fire_roads.Piece(geom=OWN[2], stand=True, walk0=0.0, walk1=0.0, why="")]})
    for args in ((None, roads, None, fire), (folder, roads, None, None), (folder, tmp_path / "none.parquet", None, fire), (folder, None, None, fire)):
        with pytest.raises(ValueError, match="cannot be asked how wide"):
            sw.run(_frame([LOT]), *args, _rules())
    assert sw.run(_frame([LOT]), folder, None, None, fire, replace(_rules(), hold=False))[1] is None  # switched off, and only then


@pytest.mark.parametrize(("kind", "least", "survey", "ok"), [
    ("clear", "", "24", True), ("clear", "23", "16", True), ("clear", "21", "16", False), ("clear", "", "19", False),
    ("narrow", "", "17", True), ("wide", "", "", False),
])
def test_a_photo_beats_a_low_survey_only_from_22_ft(kind: str, least: str, survey: str, ok: bool, tmp_path: Path) -> None:
    table = tmp_path / "t.csv"
    table.write_text(HEAD + ROW.format(len=800, kind=kind, photo=least, least=least, survey=survey, at="-300 -25, 500 -25"), encoding="utf-8")
    if ok:
        assert [s.kind for s in sw.load_table(table, 22, 20, SURE)] == [kind]
    else:
        with pytest.raises(ValueError, match="row 1"):
            sw.load_table(table, 22, 20, SURE)


# --- sure of it: RED (Steph, 2026-12-31) ---


@pytest.mark.parametrize(("readings", "survey", "said"), [
    ("2018 16; 2024 15.5 to 17", "", (15.5, 17.0)),  # two photos that agree
    ("2024 17", "18", (17.0, 18.0)),  # a photo and the city's survey
    ("2018 18.5; 2024 18.9", "", (18.5, 18.9)),  # the error added, still under 20
    ("2018 18; 2024 19", "", None),  # 19 and a foot is 20: close
    ("2018 17; 2024 17 to 20", "", None),
    ("2024 16", "", None),  # one photo
    ("2024 16; 2024 17", "", None),  # the same photo twice is one
    ("", "16", None),  # a survey no photo backs
    ("2018 13; 2024 18", "", None),  # they disagree by over 4 ft
    ("2018 14; 2022 15; 2024 14", "18.5", None),
    ("2018 16; 2024 17", "20", None),  # a record says 20
])
def test_a_street_is_surely_under_20_only_where_two_agree_and_none_is_close(readings: str, survey: str, said: tuple | None) -> None:
    assert sw.sure_ft(readings, survey, 20, SURE) == said


@pytest.mark.parametrize(("readings", "ok"), [("2018 16; 2024 17", True), ("2024 16", False), ("2018 16; 2024 19", False), ("2018 11; 2024 17", False), ("", False)])
def test_the_table_takes_no_under_its_readings_are_not_sure_of(readings: str, ok: bool, tmp_path: Path) -> None:
    table = tmp_path / "t.csv"
    row = ROW.format(len=800, kind="under", photo="16 to 17", least="", survey="", at="-300 -25, 500 -25").rstrip("\n")
    table.write_text(HEAD.rstrip("\n") + f",readings\n{row},{readings}\n", encoding="utf-8")
    if ok:
        (s,) = sw.load_table(table, 22, 20, SURE)
        assert (s.kind, s.least_ft, s.most_ft, s.read_on) == (sw.UNDER, 16.0, 17.0, readings)
    else:
        with pytest.raises(ValueError, match="under, and its readings are not sure"):
            sw.load_table(table, 22, 20, SURE)


@pytest.mark.parametrize("bad", ["16", "2018: 16", "2018 sixteen", "2018 16-17"])
def test_a_reading_with_no_year_or_no_feet_is_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="is no reading"):
        sw.sure_ft(bad, "", 20, SURE)


UNDER = _stretch(sw.UNDER, least_ft=16.0, most_ft=17.0, read_on="2018 16; 2024 17")


def _turn(at: Path, rules: sw.Rules, streets: tuple = (OWN, MAIN), widths: tuple = (), lot: dict = LOT, **row: object) -> object:
    """The lot's row after the step, a YELLOW one before unless ``row`` says otherwise."""
    folder, roads, fire = _run_folder(at, [lot], list(streets), {150.0: [_piece(g) for _n, _k, g in streets]})
    with pytest.MonkeyPatch.context() as m:
        m.setattr(sw, "recorded", lambda _dir: (None, StreetEdges.build(widths=widths)))
        frame, _held, _off = sw.run(_frame([lot], **{"colour": "yellow", "triage": "yellow", "if_signed": "yellow", **row}), folder, roads, None, fire, rules)
    return frame.iloc[0]


@pytest.mark.parametrize("colour", ["green", "yellow"])
def test_a_lot_with_no_other_way_in_is_red_and_says_why(colour: str, tmp_path: Path) -> None:
    row = _turn(tmp_path, _rules(UNDER), colour=colour, binds="[]")
    assert row["colour"] == "red" and sw.RED_REASON in row["reasons"].split(",") and sw.REASON not in row["reasons"]
    (bind,) = json.loads(row["binds"])
    assert sw.RED_CHECK in json.dumps(bind)
    assert "Own, the fire truck's only way in, is 16 to 17 feet wide in photos of 2018 and 2024. A fire truck needs 20 feet, and the homes have no sprinklers" in json.dumps(bind)


def test_a_yellow_lot_on_a_street_that_is_only_close_stays_as_it_was(tmp_path: Path) -> None:
    for kind in (sw.NARROW, sw.UNSURE, sw.UNREAD, sw.CLEAR):
        row = _turn(tmp_path, _rules(*([] if kind == sw.UNREAD else [_stretch(kind)])))
        assert (row["colour"], row["reasons"]) == ("yellow", "RULE_UNVERIFIED")


def test_a_red_lot_keeps_its_own_reasons(tmp_path: Path) -> None:
    row = _turn(tmp_path, _rules(UNDER), colour="red", reasons="POD_DOES_NOT_FIT")
    assert (row["colour"], row["reasons"]) == ("red", "POD_DOES_NOT_FIT")


def test_the_switch_a_named_lot_and_a_wide_main_road_leave_it_yellow(tmp_path: Path) -> None:
    rules = _rules(UNDER)
    assert _turn(tmp_path, rules)["colour"] == "red"
    assert _turn(tmp_path, replace(rules, red=replace(rules.red, turn=False)))["colour"] == "yellow"
    assert _ask(tmp_path, replace(rules, red=replace(rules.red, turn=False))) == sw.NARROW  # a GREEN is still held
    assert _turn(tmp_path, replace(rules, held={MEASURED: (sw.NARROW, "seen")}))["colour"] == "yellow"
    assert _turn(tmp_path, replace(rules, passed={MEASURED: "seen"}))["colour"] == "yellow"
    assert _turn(tmp_path, rules, flags=json.dumps([{"code": sw.WIDE_ROAD, "key": "k"}]))["colour"] == "yellow"


def test_a_record_of_20_ft_anywhere_beside_the_street_makes_it_close(tmp_path: Path) -> None:
    beside = shapely.LineString([(-300, -25), (-50, -25)])
    assert _turn(tmp_path, _rules(UNDER), widths=((beside, 20.0),))["colour"] == "yellow"
    assert _turn(tmp_path, _rules(UNDER), widths=((beside, 18.0),))["colour"] == "red"


def test_any_other_way_in_makes_it_close(tmp_path: Path) -> None:
    # The way in to the west is only narrow: not sure of it.
    out = ("OUT", 1400, SIDE[2])
    split = (_stretch(sw.NARROW, -300, 150), replace(UNDER, line=shapely.LineString([(150, -25), (500, -25)])))
    assert _turn(tmp_path, _rules(*split), (OWN, MAIN, out))["colour"] == "yellow"
    # With no road out at that end the truck comes only over the part that is surely under 20 ft.
    assert _turn(tmp_path, _rules(*split))["colour"] == "red"
    # A second street of the lot's, 24 ft by record.
    back = ("BACK", 1500, shapely.LineString([(-300, 125), (500, 125)]))
    up = ("UP", 1400, shapely.LineString([(500, 125), (500, 900)]))
    corner = {**LOT, "lines": [[0, 0, 100, 0], [0, 100, 100, 100]]}
    assert _turn(tmp_path, _rules(UNDER), (OWN, MAIN, back, up), ((back[2], 24.0),), corner)["colour"] == "yellow"
    # A wide street 60 ft up the way: the hose may reach from it, though no truck comes down the lot's own.
    near = ("NEAR", 1400, shapely.LineString([(160, -25), (160, 600)]))
    own = (("OWN", 1500, shapely.LineString([(-300, -25), (160, -25)])), ("OWN", 1500, shapely.LineString([(160, -25), (500, -25)])))
    assert _turn(tmp_path, _rules(replace(UNDER, line=own[0][2])), (*own, near))["colour"] == "yellow"


def test_a_private_lane_is_red_only_past_the_part_surely_under_20_ft(tmp_path: Path) -> None:
    """The scan stands no truck on a lane measured under 20 ft, so the lane across from the lot is asked."""
    lane = [_piece(OWN[2], "narrow_paving", walk0=9000.0, walk1=0.0), _piece(MAIN[2])]

    def turn(at: str, *stretches: sw.Stretch, wide: float = 17.0) -> str:
        (tmp_path / at).mkdir()
        folder, roads, fire = _run_folder(tmp_path / at, [LOT], [OWN, MAIN], {150.0: lane})
        with pytest.MonkeyPatch.context() as m:
            m.setattr(sw, "recorded", lambda _dir: (None, StreetEdges.build(widths=((OWN[2], wide),))))
            frame, _held, _off = sw.run(_frame([LOT], colour="yellow", triage="yellow", if_signed="yellow"), folder, roads, None, fire, _rules(*stretches))
        return frame.iloc[0]["colour"]

    part = lambda a, b: replace(UNDER, line=shapely.LineString([(a, -25), (b, -25)]))  # noqa: E731
    assert turn("one_photo") == "yellow"  # held as before: nobody is sure of it
    assert turn("all", UNDER) == "red"
    assert turn("mouth", part(350, 500)) == "red"  # the only way in, though the lot's own part is not sure
    assert turn("near", part(130, 200)) == "red"
    assert turn("far_side", part(-300, -100)) == "yellow"  # the truck comes from the other end
    assert turn("record", UNDER, wide=22.0) == "yellow"  # a record says 20


def test_both_readings_of_the_lots_lines_must_be_shut_in() -> None:
    """A lot whose street lines are read two ways is RED only where both have no way in."""
    lines = np.asarray([OWN[2], MAIN[2]], dtype=object)
    streets = lambda *s: sw.Streets(lines, ["OWN", "MAIN"], [1500, 1400], np.full((2, 3), math.nan), sw.lay(s, lines, shapely.STRtree(lines))[0])  # noqa: E731
    walks = fire_roads.Walks(np.ones(2, dtype=bool), np.zeros(2), np.zeros(2))
    net = SimpleNamespace(at=lambda _cut: cut, edges=None)
    cut = fire_roads.Roads(shapely.STRtree(lines), lines, walks, walks)
    frame, none = _frame([LOT]), StreetEdges.build(widths=())
    one = {"edges_json": json.dumps([[0, 0, 100, 0, "F"]])}
    got = lambda *s, **t: sw.shut_in(frame, {MEASURED: {**one, **t}}, {MEASURED: LOT["outline"]}, net, streets(*s), none, _rules(*s))  # noqa: E731
    assert set(got(UNDER)) == {MEASURED} == set(got(UNDER, **{AGAIN: one}))
    assert got(UNDER, **{AGAIN: {"edges_json": "[]"}}) == {} == got(_stretch(sw.NARROW))


def test_stretches_are_matched_by_where_they_lie() -> None:
    ring = shapely.LineString([(0, 1000), (200, 1000), (200, 1200), (0, 1200), (0, 1000)])
    lines = np.asarray([OWN[2], MAIN[2], ring], dtype=object)
    lay = lambda *s: sw.lay(s, lines, shapely.STRtree(lines))  # noqa: E731
    got, off = lay(_stretch(sw.CLEAR, 0, 200), _stretch(sw.NARROW, 200, 500, y=-27), sw.Stretch("RING", sw.CLEAR, ring))
    assert off == 0 and [(round(a), round(b), s.kind) for a, b, s in got[0]] == [(300, 500, sw.CLEAR), (500, 800, sw.NARROW)]
    assert [(round(a), round(b)) for a, b, _s in got[2]] == [(0, 800)]
    assert lay(_stretch(sw.CLEAR, 0, 200, y=-35)) == ({}, 1)  # the street was moved: read it again
    assert lay(sw.Stretch("X", sw.CLEAR, shapely.LineString([(100, -300), (100, 300)]))) == ({}, 1)


def test_the_table_and_its_yaml_load() -> None:
    rules = sw.load_rules()
    kinds = [s.kind for s in rules.stretches]
    assert rules.hold and len(kinds) > 7_000 and {k: kinds.count(k) for k in (sw.NARROW, sw.UNSURE, sw.UNDER)} == {sw.NARROW: 410, sw.UNSURE: 287, sw.UNDER: 61}
    assert set(rules.held) == {"1N2E19BA  -04100", "12E30DD00200", "21E02BB00500", "1S206D000900"} and set(rules.passed) == {"12E34CD00104", "12E34CD00106", "12E34CD00107"} and len(rules.by_stretch) == 9
    assert (sw.CONFIG.parent / "street_widths.csv").stat().st_size < 5_000_000


def test_the_assign_step_asks_it(world: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    frame = pd.read_parquet(world["bridge"] / "lots.parquet")
    frame["drawing"] = json.dumps({"building": LOT["building"]})
    frame.to_parquet(world["bridge"] / "lots.parquet", index=False)
    meta = json.loads((world["bridge"] / "meta.json").read_text(encoding="utf-8"))
    _folder, roads, fire = _run_folder(world["quadfit"], [LOT], [OWN, MAIN], {150.0: [fire_roads.Piece(geom=g, stand=True, walk0=0.0, walk1=0.0, why="") for _n, _k, g in (OWN, MAIN)]})
    (world["bridge"] / "meta.json").write_text(json.dumps({**meta, "roads": str(roads)}), encoding="utf-8")
    fire.rename(tmp_path / "elsewhere.parquet")
    with pytest.raises(ValueError, match="fire_roads.parquet"):
        assign(world["normalized"], world["bridge"], world["out"], quadfit_dir=world["quadfit"])
    got = assign(world["normalized"], world["bridge"], world["out"], quadfit_dir=world["quadfit"], fire_roads=tmp_path / "elsewhere.parquet")
    assert MEASURED in got["assign"]["street_width_held_lots"][sw.UNREAD]
    rows = pd.read_parquet(world["out"] / "lots.parquet")
    row = rows[(rows["TLID"] == MEASURED) & (rows["design"] == DESIGNS[0])].iloc[0]
    assert row["colour"] == "yellow" and sw.REASON in row["reasons"]
