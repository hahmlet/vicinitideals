"""Pipes, easements, power lines and towers a building may not stand on
(FOLLOWUPS 514, flats.geom.utility_ground, flats.ingest.clear_of_utility).

The false-GREEN read of 2026-12-24 found a transmission tower inside one drawn
building and a public sewer main under another. The building moves off that
ground; where no plan does, the lot is YELLOW, never GREEN and never RED on it.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, Point

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.fit.rectangle import Fitter
from flats.fit.searches import Searches
from flats.geom import dedication, sewer
from flats.geom import utility_ground as ug
from flats.geom import utility_maps as um
from flats.ingest import clear_of_utility as cu
from flats.ingest.quadfit import lot_from_row, screen_lot, shown_drawing
from flats.score import relief, slack
from flats.score.flags import Colour, registry
from flats.score.screen import Triage
from flats.tests.test_dedication import X0, Y0, row as county_row

ROOT = Path(__file__).resolve().parents[2]
W, D = 100.0, 150.0


def _part(geom, kind="main", off=7.5, paving=None, what="a public sewer main") -> ug.Part:
    return ug.Part(kind, what, off, paving, geom)


def _box(x0, y0, x1, y1) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


# --- the file ----------------------------------------------------------------


def test_every_layer_is_registered_and_every_main_the_sewer_screen_reads_is_here() -> None:
    from flats.ingest.sources import load_pipeline

    layers = {x.key: x for x in ug.load_layers()}
    assert set(layers) <= set(load_pipeline().datasets)
    spec = sewer.load_spec()
    assert set(spec.mains) <= set(layers)
    # What the sewer screen drops from a layer is dropped here too.
    assert all(drops.items() <= layers[k].exclude.items() for k, drops in spec.mains.items())


def test_a_printed_distance_is_the_one_used() -> None:
    import yaml

    doc = yaml.safe_load(ug.CONFIG.read_text(encoding="utf-8"))["layers"]
    for key, says in {
        "util_sewer_gresham": ("20-feet", "building or any other structure"),
        "util_sewer_oregon_city": ("shall a building or structure", "fifteen feet (15')", "easement width of twenty feet (20')"),
        "util_sewer_cws": ("minimum of 15-feet", "encroachment agreement"),
        "util_sewer_easement_portland": ("Encroach into a City sewer easement",),
    }.items():
        held = ""
        for q in doc[key]["quote"]:
            path, lines = q.split("#")
            text = (ROOT / "flats" / "provenance" / "docs" / path).read_text(encoding="utf-8").splitlines()
            for span in lines.split(","):
                a, _, b = span.replace("L", "").partition("-")
                held += " ".join(" ".join(text[int(a) - 1 : int(b or a)]).split()) + " "
        assert all(s in held for s in says), (key, held)
    layers = {x.key: x for x in ug.load_layers()}
    assert layers["util_sewer_gresham"].off_ft == 10.0 and layers["util_sewer_cws"].off_ft == 7.5
    city = layers["util_sewer_oregon_city"]
    assert [um._off(city, {"NTG_DIA": d}) for d in (8, 15, 18, None)] == [7.5, 7.5, 10.0, 7.5]


def test_a_layer_with_nothing_to_rest_on_is_refused() -> None:
    with pytest.raises(ValueError, match="rests on"):
        um.parse({"layers": {"x": {"kind": "main", "what": "a pipe", "off_ft": 5}}}, {})
    with pytest.raises(ValueError, match="none of"):
        um.parse({"layers": {"x": {"kind": "moat", "what": "a pipe", "off_ft": 5, "basis": "b"}}}, {})


# --- the maps ----------------------------------------------------------------

LAYERS = um.parse(
    {"layers": {
        "mains": {"kind": "main", "what": "a public sewer main", "off_ft": 7.5, "basis": "b"},
        "ease": {"kind": "easement", "what": "a city sewer easement", "off_ft": 0, "basis": "b",
                 "exclude": {"QuitClaim": ["1"]}, "name_field": "RwNumber"},
        "lines": {"kind": "power", "what": "a power line", "off_ft": 10, "basis": "b"},
        "poles": {"kind": "tower", "what": "a tower", "off_ft": 10, "paving_off_ft": 2, "basis": "b"},
    }},
    {"mains": {"SERVSTAT": frozenset({"ABAN"})}},
)


@pytest.fixture
def snap(tmp_path: Path, monkeypatch) -> Path:
    def write(key, feats):
        (tmp_path / f"{key}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": shapely.geometry.mapping(g), "properties": p} for g, p in feats
        ]}), encoding="utf-8")

    write("mains", [(LineString([(0, 50), (100, 50)]), {"SERVSTAT": "IN"}),
                    (LineString([(1000, 50), (1100, 50)]), {"SERVSTAT": "ABAN"})])
    write("ease", [(shapely.box(2000, 0, 2010, 100), {"QuitClaim": 0, "RwNumber": "R77"}),
                   (shapely.box(3000, 0, 3010, 100), {"QuitClaim": 1, "RwNumber": "R78"})])
    write("lines", [(shapely.MultiLineString([[(4000, 0), (4000, 100)], [(9000, 0), (9000, 9)]]), {})])
    write("poles", [(Point(4000, 50), {})])
    monkeypatch.setattr(ug, "load_layers", lambda: LAYERS)
    return tmp_path


def _kinds(snap: Path, *boxes) -> list[list[str]]:
    rows = [{"lot_wkb": shapely.to_wkb(shapely.box(*b))} for b in boxes]
    ug.with_utility(rows, snap)
    return [[p.kind for p in got.parts] if (got := ug.reading_of(r)) else [] for r in rows]


def test_each_lot_gets_only_what_reaches_it(snap: Path) -> None:
    assert _kinds(
        snap,
        (0, 0, 100, 40),  # 10 ft from the main: past its 7.5
        (0, 0, 100, 44),  # 6 ft from it
        (1000, 0, 1100, 100),  # an abandoned pipe
        (2005, 0, 2100, 100),  # a corner of an easement
        (2010, 0, 2100, 100),  # beside it, sharing the line
        (3000, 0, 3100, 100),  # one given back
        (4005, 0, 4100, 100),  # 5 ft from a line and its pole
    ) == [[], ["main"], [], ["easement"], [], [], ["power", "tower"]]


def test_the_row_carries_the_name_and_nothing_where_there_is_nothing(snap: Path) -> None:
    rows = [{"lot_wkb": shapely.to_wkb(shapely.box(*b))} for b in ((2005, 0, 2100, 100), (500, 500, 600, 600))]
    assert ug.with_utility(rows, snap) == {"main": 0, "easement": 1, "power": 0, "tower": 0}
    assert ug.reading_of(rows[0]).parts[0].what == "a city sewer easement (city record R77)"
    assert ug.ROW_KEY not in rows[1] and ug.reading_of(rows[1]) is None
    assert ug.with_utility(rows, None) == dict.fromkeys(um.KINDS, 0)


def test_the_bridge_refuses_a_snapshot_without_the_layers(snap: Path) -> None:
    assert ug.missing(snap) == ()
    (snap / "poles.geojson").unlink()
    assert ug.missing(snap) == ("poles",) and ug.missing(None) == ("mains", "ease", "lines", "poles")


def test_the_bridge_run_names_the_missing_layers(tmp_path: Path, monkeypatch) -> None:
    from flats.ingest import quadfit as qf

    for step in ("curbs", "pdx_overlays", "driveway_spacing", "sewer"):
        monkeypatch.setattr(f"flats.geom.{step}.missing", lambda _s: [])
    roads = tmp_path / "s1_streets.parquet"
    roads.write_bytes(b"")
    (tmp_path / "raw" / "dem").mkdir(parents=True)
    (tmp_path / "raw" / "dem" / "t.tif").write_bytes(b"")
    (tmp_path / "snap").mkdir()
    with pytest.raises(FileNotFoundError, match="util_power_pge_structures"):
        qf.run(tmp_path / "out", s4=tmp_path / "s4.parquet", roads=roads, dem=tmp_path / "raw", sources=tmp_path / "snap")


# --- a plan against it -------------------------------------------------------

PLAN = {"building": _box(0, 0, 80, 25), "lane": _box(80, 0, 92, 60), "court": _box(0, 25, 80, 60)}


def _on(*parts, plan=PLAN) -> list[str]:
    return [words for _, words in ug.Reading(parts).stands_on(plan)]


def test_only_the_building_keeps_off_a_pipe_or_a_line() -> None:
    def across(y):
        return LineString([(-50, y), (150, y)])

    assert _on(_part(across(10))) == ["a public sewer main is under the drawn building"]
    assert _on(_part(across(30))) == [
        "a public sewer main is 5.0 ft from the drawn building, which keeps 7.5 ft off it"
    ]
    assert _on(_part(across(33))) == []  # under the court and across the lane
    assert _on(_part(across(33), "power", 10)) != [] and _on(_part(across(36), "power", 10)) == []


def test_a_tower_keeps_the_paving_off_it_too() -> None:
    def tower(x, y):
        return _part(Point(x, y), "tower", 10.0, 2.0, "a tower")

    assert _on(tower(40, 45)) == ["a tower stands in the drawn parking court"]
    assert _on(tower(86, 45)) == ["a tower stands in the drawn drive"]
    assert _on(tower(40, 10)) == ["a tower is on or over the drawn building"]
    assert _on(tower(40, 70)) == []


def test_no_drawn_building_is_no_proof_of_a_clear_one() -> None:
    for plan in (None, {}, {"court": PLAN["court"]}):
        assert _on(_part(LineString([(0, 500), (1, 500)])), plan=plan)


# --- the search --------------------------------------------------------------


def test_the_closed_ground_is_the_buildings_alone_and_every_copy_keeps_it() -> None:
    room = shapely.box(0, 0, 60, 100)
    off = shapely.box(0, 0, 25, 100)
    got = Searches().fitter(room, [0.0, 90.0], room, building_off=off)
    assert got.building_off is off and Fitter(room, [0.0]).building_off is None
    for copy in (got.only([0.0]), got.turned(), got.facing([0.0], 5.0)):
        assert copy.building_off is off
    # The ground is part of what a held fitter is the answer to.
    held = Searches()
    assert held.fitter(room, [0.0], room, building_off=off) is held.fitter(room, [0.0], room, building_off=off)
    assert held.fitter(room, [0.0], room) is not held.fitter(room, [0.0], room, building_off=off)


def test_a_window_is_kept_where_only_its_lane_crosses() -> None:
    from flats.fit import draw

    fitter = Fitter(shapely.box(0, 0, 40, 80), [0.0], res=1.0, building_off=shapely.box(0, 0, 14, 80))
    (grid,) = fitter.grids
    d, w = 80, 37
    ways = draw._ways(grid, d, w, fitter, 0.0, None, across_b=25.0, deep_b=80.0)
    # The building at the low side stands on it; at the high side only the lane does.
    assert not ways[(True, True)].any() and ways[(True, False)].any()
    free = draw._ways(grid, d, w, _open(fitter), 0.0, None, across_b=25.0, deep_b=80.0)
    assert free[(True, True)].any()


def _open(fitter: Fitter) -> Fitter:
    """The same grids, nothing closed."""
    out = fitter.only(fitter.angles)
    out.building_off = None
    return out


# --- the whole screen --------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def lot(corpus):
    """100 by 150 ft on a street 45 ft to its middle: room for the pod on
    either flank."""
    lines = [(X0, Y0, X0 + W, Y0), (X0 + W, Y0, X0 + W, Y0 + D), (X0 + W, Y0 + D, X0, Y0 + D), (X0, Y0 + D, X0, Y0)]
    edges = [[*xy, cls] for xy, cls in zip(lines, "FSRS")]
    road = [*dedication.key(*lines[0]), 45.0, True, None, {"street_class_washington": "arterial"}]
    return lot_from_row({
        **county_row(45.0, "arterial", True),
        "zone": "R-6", "area_sqft": W * D, "frontage_ft": W, "lot_width_ft": W, "lot_depth_ft": D,
        "edges_json": json.dumps(edges), "road_widths_json": json.dumps([road]),
        "street_kind_json": json.dumps(["street", None, None, None]),
        "ovl_fema_sfha": False, "ovl_fema_floodway": False, "sewer_main_dist_ft": 12.0, "in_sewer_district": None,
        "wkb": shapely.to_wkb(shapely.box(X0 + 5, Y0 + 10, X0 + W - 5, Y0 + D - 5)),
        "lot_wkb": shapely.to_wkb(shapely.box(X0, Y0, X0 + W, Y0 + D)),
    }, corpus.layers)


def _screen(corpus, lot, *parts):
    street = np.array([LineString([(X0 - 500, Y0 - 45), (X0 + 500, Y0 - 45)])], dtype=object)
    (s,) = screen_lot(
        dataclasses.replace(lot, utility=ug.Reading(parts) if parts else None),
        [load_catalog().latest("pod80x25")], rules=corpus, policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=30.0, roads=(shapely.STRtree(street), street),
    )
    return s, shapely.Polygon(shown_drawing(s.drawing)["building"])


@pytest.fixture
def plain(corpus, lot):
    return _screen(corpus, lot)


def test_the_building_moves_off_the_pipe_and_nothing_is_held(corpus, lot, plain) -> None:
    s, body = plain
    pipe = LineString([(body.centroid.x, Y0 - 50), (body.centroid.x, Y0 + D + 50)])
    got, moved = _screen(corpus, lot, _part(pipe))
    assert pipe.distance(moved) >= 7.4 and pipe.distance(body) == 0
    assert got.signed.colour is s.signed.colour and got.signed.reasons == s.signed.reasons
    # The court or the lane may lie over it.
    paved = shapely.union_all([shapely.Polygon(got.drawing[k]) for k in ("court", "lane")])
    assert paved.intersects(pipe)


def test_a_plan_already_clear_is_not_touched(corpus, lot, plain) -> None:
    s, body = plain
    beside = LineString([(X0 + 3, Y0), (X0 + 3, Y0 + D)])
    assert beside.distance(body) > 7.5
    got, same = _screen(corpus, lot, _part(beside))
    assert same.equals(body)
    assert got.signed == s.signed


@pytest.mark.parametrize("kind, code, reason", [
    ("easement", cu.PIPE_FLAG, cu.PIPE_REASON), ("power", cu.POWER_FLAG, cu.POWER_REASON),
])
def test_no_clear_spot_is_yellow_with_its_reason_and_never_red(corpus, lot, plain, kind, code, reason) -> None:
    s, body = plain
    got, same = _screen(corpus, lot, _part(shapely.box(X0 - 9, Y0 - 9, X0 + W, Y0 + D), kind, 0.0))
    assert same.equals(body)
    for x in (got.screening, got.signed):
        assert x.colour is Colour.yellow and x.triage is not Triage.green
        assert reason in x.reasons
        (flag,) = [f for f in x.flags if f.code == code]
        assert "the drawn building" in flag.source and cu.RULING in flag.source
    assert registry()[code].severity >= 4


# --- who is asked, and what is taken -----------------------------------------


@dataclasses.dataclass(frozen=True)
class _Lot:
    utility: ug.Reading | None = ug.Reading((_part(LineString([(-9, 10), (99, 10)])),))
    utility_closed: str = ""
    pipe_maps_missing: tuple[str, ...] = ()
    second: _Lot | None = None
    searches: Searches = dataclasses.field(default_factory=Searches, compare=False)


OFF = {"building": _box(0, 40, 80, 65)}


def _said(colour: Colour, plan=PLAN):
    x = _Side(Triage.green if colour is Colour.green else Triage.yellow)
    return _Answer(x, dataclasses.replace(x, colour=colour), plan, SimpleNamespace(key="pod"))


@dataclasses.dataclass(frozen=True)
class _Side:
    triage: Triage
    flags: tuple = ()
    reasons: tuple = ()
    colour: Colour = Colour.yellow


@dataclasses.dataclass(frozen=True)
class _Answer:
    screening: _Side
    signed: _Side
    drawing: dict
    design: object


def _ask(s, *found, lot=_Lot(second=_Lot())):
    seen, left = [], list(found)

    def again(here, design):
        seen.append(here)
        return left.pop(0)

    (got,) = cu.checked(lot, [], [s], again=again, shown=lambda d: d)
    return got, seen


def test_only_a_plan_standing_on_it_that_is_not_red_is_screened_again() -> None:
    green, clear = _said(Colour.green), _said(Colour.green, OFF)
    got, seen = _ask(green, clear)
    assert got is clear and len(seen) == 1
    assert seen[0].utility_closed == seen[0].second.utility_closed == cu.BUILDING
    for s, lot in ((_said(Colour.red), _Lot()), (clear, _Lot()), (green, _Lot(utility=None)),
                   (green, _Lot(utility_closed=cu.ROOM))):
        assert _ask(s, lot=lot) == (s, [])


def test_a_worse_colour_or_a_plan_still_on_it_is_not_taken() -> None:
    green = _said(Colour.green)
    clear = _said(Colour.green, OFF)
    assert _ask(green, _said(Colour.yellow, OFF), clear)[0] is clear
    assert _ask(green, _said(Colour.green), clear)[0] is clear
    for found in ((None, None), (_said(Colour.red, OFF), _said(Colour.yellow, OFF)), (green, _said(Colour.green, {}))):
        got, seen = _ask(green, *found)
        assert [x.utility_closed for x in seen] == [cu.BUILDING, cu.ROOM]
        assert got.signed.triage is Triage.yellow and got.signed.reasons == (cu.PIPE_REASON,)
        assert got.drawing is green.drawing


# --- paving under a power line (Steph, 2026-12-24) ---------------------------


def _line(paving: str, off=10.0) -> ug.Part:
    return dataclasses.replace(_part(LineString([(-50, 50), (150, 50)]), "power", off, None, "a power line"), paving=paving)


def test_paving_under_a_line_is_noted_or_wants_approval() -> None:
    """The line runs over the court and the lane, clear of the building."""
    note, ask = ug.Reading((_line(um.NOTE),)), ug.Reading((_line(um.APPROVAL),))
    assert not list(note.stands_on(PLAN))
    assert note.over_paving(PLAN) == (
        "a power line is over or within 10 ft of the drawn parking court",
        "a power line is over or within 10 ft of the drawn drive",
    )
    assert ask.over_paving(PLAN) == ()
    assert [(p.kind, w) for p, w in ask.stands_on(PLAN)] == [
        (um.APPROVAL, "the drawn parking court is on or under a power line"),
    ]
    clear = {**PLAN, "court": _box(0, 25, 80, 39), "lane": _box(80, 0, 92, 39)}
    assert not note.over_paving(clear) and not list(ask.stands_on(clear))
    # Only the approval kind closes its ground to the paving.
    assert note.paving_off is None and ask.paving_off is not None


def test_bonnevilles_ground_wants_approval_and_the_others_lines_a_note() -> None:
    every = {x.key: x for x in ug.load_layers()}
    said = {k: x.paving for k, x in every.items() if x.paving}
    assert {v for k, v in said.items() if "bpa" in k} == {um.APPROVAL}
    assert {v for k, v in said.items() if "bpa" not in k} == {um.NOTE}
    assert {k for k, x in every.items() if x.kind == "power"} <= set(said)


def test_a_note_moves_no_colour_and_a_missing_approval_is_yellow() -> None:
    green = _said(Colour.green)
    got, seen = _ask(green, lot=_Lot(utility=ug.Reading((_line(um.NOTE),))))
    assert seen == [] and got.signed.triage is Triage.green and got.signed.reasons == ()
    assert [f.code for f in got.signed.flags] == [cu.NOTE_FLAG]
    yellow = _said(Colour.yellow)
    assert _ask(yellow, lot=_Lot(utility=ug.Reading((_line(um.NOTE),))))[0] is yellow
    bpa = _Lot(utility=ug.Reading((_line(um.APPROVAL),)))
    got, seen = _ask(green, None, None, lot=bpa)
    assert len(seen) == 2 and got.signed.triage is Triage.yellow
    assert got.signed.reasons == (cu.APPROVAL_REASON,) and [f.code for f in got.signed.flags] == [cu.APPROVAL_FLAG]
    clear = _said(Colour.green, {**PLAN, "court": _box(0, 25, 80, 39), "lane": _box(80, 0, 92, 39)})
    assert _ask(green, clear, lot=bpa)[0] is clear


def test_a_layer_says_note_or_approval_only() -> None:
    line = {"kind": "power", "what": "a power line", "off_ft": 10, "basis": "b"}
    with pytest.raises(ValueError, match="neither approval nor note"):
        um.parse({"layers": {"x": {**line, "paving": "fine"}}}, {})
    assert [x.paving for x in um.parse({"layers": {"x": {**line, "paving": um.NOTE}, "y": line}}, {})] == [um.NOTE, ""]


# --- a pipe keeps half its width and 1 ft (FOLLOWUPS 533) ---------------------

WATER = {"kind": "main", "what": "a public water main", "off_ft": 1, "basis": "b",
         "by_size": {"field": "MAINSIZE", "unit": "in", "plus_ft": 1, "unknown_ft": 4}}


def _water() -> um.Layer:
    (layer,) = um.parse({"layers": {"water": WATER}}, {})
    return layer


def _main_at(gap: float, size) -> ug.Part:
    """A water main of ``size`` running ``gap`` ft above PLAN's building."""
    return _part(LineString([(-50, 25 + gap), (150, 25 + gap)]), off=um._off(_water(), {"MAINSIZE": size}),
                 what="a public water main")


def test_a_pipe_keeps_half_its_size_and_a_foot_off_the_building() -> None:
    assert um._off(_water(), {"MAINSIZE": 50}) == pytest.approx(25 / 12 + 1)
    assert um._off(_water(), {"MAINSIZE": "8"}) == pytest.approx(8 / 24 + 1)
    assert _on(_main_at(2.9, 50)) and not _on(_main_at(3.2, 50)) and not _on(_main_at(1.5, 8))
    got, _ = _ask(_said(Colour.green), None, None, lot=_Lot(utility=ug.Reading((_main_at(2.9, 50),))))
    assert got.signed.triage is Triage.yellow and got.signed.reasons == (cu.PIPE_REASON,)
    assert "which keeps 3.08 ft off it" in _on(_main_at(2.9, 50))[0]
    # Every other layer keeps its own figure; Portland's water main is sized.
    layers = {x.key: x for x in ug.load_layers()}
    assert layers["util_water_portland"].by_size is not None
    assert {k for k, x in layers.items() if x.by_size} == {"util_water_portland"}
    assert layers["util_storm_portland"].off_ft == 1.0


@pytest.mark.parametrize("props", [{}, {"MAINSIZE": None}, {"MAINSIZE": 0}, {"MAINSIZE": "unknown"},
                                   {"MAINSIZE": float("nan")}, {"MAINSIZE": -6}])
def test_a_pipe_of_no_size_takes_the_cautious_distance(props) -> None:
    assert um._off(_water(), props) == 4.0 == _water().reach_ft


def test_by_size_with_wider_or_without_a_field_is_refused() -> None:
    with pytest.raises(ValueError, match="two ways"):
        um.parse({"layers": {"w": {**WATER, "wider": {"field": "X", "over": 1, "off_ft": 2}}}}, {})
    for bad in ({"unit": "in", "unknown_ft": 4}, {"field": " ", "unit": "in", "unknown_ft": 4}):
        with pytest.raises(ValueError, match="names no field"):
            um.parse({"layers": {"w": {**WATER, "by_size": bad}}}, {})
    with pytest.raises(ValueError, match="unit"):
        um.parse({"layers": {"w": {**WATER, "by_size": {**WATER["by_size"], "unit": "cm"}}}}, {})
    with pytest.raises(ValueError, match="unknown_ft"):
        um.parse({"layers": {"w": {**WATER, "by_size": {"field": "MAINSIZE", "unit": "in", "plus_ft": 1}}}}, {})


def _water_snap(tmp_path: Path, monkeypatch, feats) -> Path:
    (tmp_path / "water.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": shapely.geometry.mapping(g), "properties": p} for g, p in feats
    ]}), encoding="utf-8")
    layers = um.parse({"layers": {"water": WATER}}, {})
    monkeypatch.setattr(ug, "load_layers", lambda: layers)
    return tmp_path


def test_the_query_finds_a_big_pipe_past_a_foot_and_one_bigger_than_expected(tmp_path: Path, monkeypatch) -> None:
    snap = _water_snap(tmp_path, monkeypatch, [
        (LineString([(0, 102.5), (100, 102.5)]), {"MAINSIZE": 50}),  # 2.5 ft off the lot, keeps 3.08
        (LineString([(500, 108), (600, 108)]), {"MAINSIZE": 144}),  # 8 ft off, keeps 7: past unknown_ft
        (LineString([(1000, 103), (1100, 103)]), {"MAINSIZE": 8}),  # 3 ft off, keeps 1.33
    ])
    rows = [{"lot_wkb": shapely.to_wkb(shapely.box(x, 0, x + 100, 100))} for x in (0, 500, 1000)]
    rows.append({"lot_wkb": shapely.to_wkb(shapely.box(500, 0, 600, 101.5))})  # 6.5 ft off the 144 in main
    ug.with_utility(rows, snap)
    got = [ug.reading_of(r) for r in rows]
    assert got[0] is not None and got[0].parts[0].off_ft == pytest.approx(25 / 12 + 1)
    assert got[1] is None and got[2] is None
    assert got[3] is not None and got[3].parts[0].off_ft == pytest.approx(7.0)
    drawn = um.load_maps(snap, ug.load_layers())["water"]
    assert um.query_ft(_water(), drawn) == pytest.approx(7.0) and um.query_ft(_water(), drawn) >= max(drawn.off_ft)


# --- a note where no pipe map is held (FOLLOWUPS 533) --------------------------


def test_a_green_with_no_pipe_map_says_so_and_nothing_else_moves() -> None:
    green, yellow, red = _said(Colour.green), _said(Colour.yellow), _said(Colour.red)
    for utility in (None, ug.Reading((_line(um.NOTE),))):
        got, seen = _ask(green, lot=_Lot(utility=utility, pipe_maps_missing=("water", "storm")))
        assert seen == [] and got.signed.triage is green.signed.triage and got.signed.reasons == ()
        assert got.signed.colour is green.signed.colour
        assert cu.UNMAPPED_FLAG in [f.code for f in got.signed.flags]
        (flag,) = [f for f in got.signed.flags if f.code == cu.UNMAPPED_FLAG]
        assert "water or storm" in flag.source
    for s in (yellow, red):
        got, _ = _ask(s, lot=_Lot(utility=None, pipe_maps_missing=("water",)))
        assert got is s
    assert _ask(green, lot=_Lot(utility=None))[0] is green


def test_the_note_is_registered_below_the_yellow_line() -> None:
    from flats.score import screen

    flag = registry()[cu.UNMAPPED_FLAG]
    assert flag.severity < registry()[cu.PIPE_FLAG].severity and flag.severity == registry()[cu.NOTE_FLAG].severity
    assert screen.PIPE_MAP_NOT_HELD in flag.raised_from


def test_the_row_says_which_maps_are_missing_or_far(tmp_path: Path, monkeypatch) -> None:
    snap = _water_snap(tmp_path, monkeypatch, [(LineString([(0, 130), (100, 130)]), {"MAINSIZE": 8})])
    pipes = ug.PipeMaps({"water": ("water",), "storm": ("storm",), "sewer": ("water",)},
                        {"water": ("or/x/city",), "storm": ()}, 100.0)
    monkeypatch.setattr(ug, "load_pipe_maps", lambda: pipes)
    rows = [
        {"lot_wkb": shapely.to_wkb(shapely.box(0, 0, 100, 100)), "p": "or/x/city"},  # 30 ft from the main
        {"lot_wkb": shapely.to_wkb(shapely.box(0, -500, 100, -400)), "p": "or/x/city"},  # past its edge
        {"lot_wkb": shapely.to_wkb(shapely.box(0, 0, 100, 100)), "p": "or/y/town"},  # no map serves it
    ]
    counts = ug.with_utility(rows, snap, layer_id_of=lambda r: r["p"])
    assert [ug.unmapped_of(r) for r in rows] == [("storm",), ("water", "storm"), ("water", "storm", "sewer")]
    assert counts["unmapped"] == 3
    # A row without the fact (an older run, a test) raises nothing.
    assert ug.unmapped_of({}) == () and ug.with_utility([dict(rows[0])], snap)["main"] == 0


def test_the_config_names_the_pipe_maps_and_their_places() -> None:
    pipes = ug.load_pipe_maps()
    assert pipes.layers["water"] == ("util_water_portland",) and pipes.near_ft > 0
    portland = "or/multnomah/portland"
    assert pipes.missing(portland, dict.fromkeys(("util_water_portland", "util_storm_portland",
                                                  "util_sewer_portland"), True)) == ()
    # No storm drain or sewer near is no edge of the map: only water has one in every street.
    assert pipes.missing(portland, {"util_water_portland": True}) == ()
    assert pipes.missing(portland, {"util_storm_portland": True, "util_sewer_portland": True}) == ("water",)
    assert pipes.missing("or/multnomah/gresham", {"util_sewer_gresham": True}) == ("water", "storm")
    with pytest.raises(ValueError, match="not under layers"):
        ug.parse_pipe_maps({"pipe_maps": {"water": ["nope"], "storm": ["x"], "sewer": ["x"], "near_ft": 1}},
                           {}, um.parse({"layers": {"x": WATER}}, {}))
