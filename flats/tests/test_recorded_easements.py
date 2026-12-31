"""Buildings drawn in an easement the city's own map shows (FOLLOWUPS 646,
rulings.yaml 2026-12-30-building-in-a-recorded-easement-coordinator-call).

Release 41 drew GREEN buildings in a power line corridor (12777 Myrtlewood Way),
a gas strip (20197 Quinalt Dr) and a water easement (3440 Riverknoll Way). The
fixture holds each lot, the plan it was GREEN with, and the city's shapes.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest
import shapely
from shapely.geometry import shape

from flats.geom import utility_ground as ug
from flats.geom import utility_maps as um
from flats.ingest import clear_of_utility as cu
from flats.score.flags import Colour, registry
from flats.score.screen import Triage
from flats.tests.test_utility_ground import OFF, PLAN, _ask, _Lot, _said, _screen, corpus, lot, plain  # noqa: F401

LOTS = json.loads((Path(__file__).parent / "fixtures" / "recorded_easement_lots.json").read_text(encoding="utf-8"))
EVERY = {x.key: x for x in ug.load_layers()}
CITY = EVERY["util_easement_oregon_city"]


def _snap(tmp_path: Path, monkeypatch, feats: dict[str, list[tuple]]) -> Path:
    for key, held in feats.items():
        (tmp_path / f"{key}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": shapely.geometry.mapping(g), "properties": p} for g, p in held
        ]}), encoding="utf-8")
    monkeypatch.setattr(ug, "load_layers", lambda: tuple(EVERY[k] for k in feats))
    return tmp_path


def _read(tmp_path, monkeypatch, feats, ground) -> ug.Reading | None:
    row = {"lot_wkb": shapely.to_wkb(ground)}
    ug.with_utility([row], _snap(tmp_path, monkeypatch, feats))
    return ug.reading_of(row)


def _city(tmp_path, monkeypatch, ground, *held) -> ug.Reading | None:
    """``ground`` read against Oregon City shapes ``held``: (geometry, kind, notes)."""
    feats = [(g, {"EasementType": kind, "Notes": notes, "PlatNum": "77"}) for g, kind, notes in held]
    return _read(tmp_path, monkeypatch, {CITY.key: feats}, ground)


def _lot(tlid, tmp_path, monkeypatch) -> tuple[ug.Reading, dict]:
    held = LOTS[tlid]
    feats: dict[str, list[tuple]] = {}
    for e in held["easements"]:
        feats.setdefault(e["layer"], []).append((shape(e["geometry"]), e["properties"]))
    return _read(tmp_path, monkeypatch, feats, shape(held["lot"])), held["plan"]


# --- the lots that set it off ------------------------------------------------


@pytest.mark.parametrize("tlid, says", [
    ("32E18AB11000", "PGE"),  # 12777 Myrtlewood Way: the tower line's corridor
    ("32E16AA02000", "Gas"),  # 20197 Quinalt Dr
    ("21E36CB00700", "WATER"),  # 3440 Riverknoll Way
    ("31E12AD02300", "PUE/Sewer/Storm"),  # 19494 Westling Dr, before it moved
    ("31E02BB00101", "TREE"),  # 1890 13th St
])
def test_a_green_building_in_an_easement_is_found_and_waits(tlid, says, tmp_path, monkeypatch) -> None:
    ground, plan = _lot(tlid, tmp_path, monkeypatch)
    on = [(p.kind, w) for p, w in ground.stands_on(plan) if p.kind == um.RECORDED]
    assert any(says in w and w.endswith("is under the drawn building") for _, w in on)
    # Nowhere else to stand: YELLOW with the flag, never RED.
    got, seen = _ask(_said(Colour.green, plan), None, None, lot=_Lot(utility=ground))
    assert [x.utility_closed for x in seen] == [cu.BUILDING, cu.ROOM]
    assert got.signed.triage is Triage.yellow and cu.RECORDED_REASON in got.signed.reasons
    assert cu.RECORDED_FLAG in {f.code for f in got.signed.flags}


def test_westling_stays_green_with_its_building_slid_clear(tmp_path, monkeypatch) -> None:
    """19494 Westling Dr: 9 ft off the line the building clears the strip, and
    the parking that crosses it is said."""
    ground, plan = _lot("31E12AD02300", tmp_path, monkeypatch)
    room = shape(LOTS["31E12AD02300"]["lot"]).difference(ground.building_off)
    body = shapely.Polygon(plan["building"])
    x0, y0 = plan["building"][1]
    x1, y1 = plan["building"][0]
    ft = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    slid = next(
        b for n in range(-120, 121)
        if room.contains(b := shapely.affinity.translate(body, (y1 - y0) / ft * n / 10, -(x1 - x0) / ft * n / 10))
    )
    moved = {**plan, "building": [list(c) for c in slid.exterior.coords]}
    got, _ = _ask(_said(Colour.green, plan), _said(Colour.green, moved), lot=_Lot(utility=ground))
    assert got.signed.colour is Colour.green and got.drawing is moved
    (note,) = [f for f in got.signed.flags if f.code == cu.RECORDED_NOTE_FLAG]
    assert "the drawn parking court crosses a recorded easement (PUE/Sewer/Storm" in note.source


def test_the_tree_easement_keeps_the_parking_off_it_too(tmp_path, monkeypatch) -> None:
    ground, plan = _lot("31E02BB00101", tmp_path, monkeypatch)
    away = {**plan, "building": [[0, 0], [80, 0], [80, 25], [0, 25], [0, 0]]}
    assert [p.kind for p, _ in ground.stands_on(away)] == [um.HOLD]


# --- the whole screen --------------------------------------------------------


def test_the_building_moves_off_it_first(corpus, lot, plain) -> None:  # noqa: F811
    s, body = plain
    x = body.centroid.x
    strip = ug.Part(um.RECORDED, "a recorded easement (Water)", 0.0, None, shapely.box(x - 8, -9e6, x + 8, 9e6), um.NOTE)
    got, moved = _screen(corpus, lot, strip)
    assert strip.geom.intersection(body).area > 100 and strip.geom.intersection(moved).area <= ug.TOUCH_SQFT
    assert got.signed.colour is s.signed.colour and got.signed.reasons == s.signed.reasons


def test_with_no_clear_spot_it_is_yellow_and_never_red(corpus, lot, plain) -> None:  # noqa: F811
    s, body = plain
    whole = ug.Part(um.RECORDED, "a recorded easement (Water)", 0.0, None, body.buffer(500), um.NOTE)
    got, same = _screen(corpus, lot, whole)
    assert same.equals(body) and got.signed.colour is Colour.yellow and cu.RECORDED_REASON in got.signed.reasons
    assert registry()[cu.RECORDED_FLAG].severity >= 4 and registry()[cu.RECORDED_PAVING_FLAG].severity >= 4
    assert registry()[cu.RECORDED_NOTE_FLAG].severity == 1


# --- what each kind of easement does -----------------------------------------


GROUND = shapely.box(0, 0, 100, 120)
#: Across the court and the lane of PLAN, clear of the building.
BEHIND = shapely.box(-50, 30, 150, 50)


@pytest.mark.parametrize("kind, notes, paving", [
    ("Water", None, um.NOTE), ("PUE", None, um.NOTE), ("Slope", None, um.NOTE), (None, "Gas", um.NOTE),
    ("PUE/Other", "PGE", um.NOTE), ("Conservation", None, um.HOLD), ("Access", None, um.HOLD),
    ("PUE/Private Access", None, um.HOLD), ("Other", None, um.HOLD), (None, None, um.HOLD),
    ("BPA/PGE", "Electric Transmission Line", um.APPROVAL), ("PUE/Other", "PGE & BPA", um.APPROVAL),
])
def test_paving_crosses_with_a_note_but_not_every_kind(kind, notes, paving, tmp_path, monkeypatch) -> None:
    ground = _city(tmp_path, monkeypatch, GROUND, (BEHIND, kind, notes))
    held = [p.kind for p, _ in ground.stands_on(PLAN)]
    assert held == ([] if paving == um.NOTE else [paving])
    assert any("crosses a recorded easement" in w for w in ground.over_recorded(PLAN))
    assert not ground.over_paving(PLAN)  # The power lines' own note, in their own words.


def test_a_street_tree_is_a_tree_and_a_street_is_not() -> None:
    city = EVERY["util_easement_wilsonville"]
    fits = {t: next((x.paving for x in city.terms if x.fits(t.upper())), None) for t in (
        "Street Tree Easement", "Street Light Easement", "Stormwater Easement", "B.P.A. Easement", "Unknown Easement",
    )}
    assert fits == {
        "Street Tree Easement": um.HOLD, "Street Light Easement": None, "Stormwater Easement": None,
        "B.P.A. Easement": um.APPROVAL, "Unknown Easement": um.HOLD,
    }


def _plat(*boxes) -> shapely.Geometry:
    return shapely.union_all([shapely.box(*b) for b in boxes])


def test_the_strip_along_the_street_is_not_the_neighbours_way(tmp_path, monkeypatch) -> None:
    """A plat's easements are one shape: its 10 ft street strip is crossed by
    every drive, its 20 ft way is not, and the building keeps off both."""
    plat = _plat((-300, 0, 300, 10), (95, 0, 115, 200))
    drive = {"building": [[0, 40], [80, 40], [80, 65], [0, 65], [0, 40]]}
    drive["drive"] = [[20, 0], [32, 0], [32, 40], [20, 40], [20, 0]]
    ground = _city(tmp_path, monkeypatch, GROUND, (plat, "PUE/Storm/Access", None))
    assert not ground.stands_on(drive)
    assert ground.over_recorded(drive) == ("the drawn drive crosses a recorded easement (PUE/Storm/Access, record 77)",)
    on_way = {**drive, "drive": [[88, 0], [100, 0], [100, 40], [88, 40], [88, 0]]}
    assert [p.kind for p, _ in ground.stands_on(on_way)] == [um.HOLD]
    in_strip = {**drive, "building": [[0, 5], [80, 5], [80, 30], [0, 30], [0, 5]]}
    assert um.RECORDED in [p.kind for p, _ in ground.stands_on(in_strip)]


def test_a_mixed_record_with_no_wide_way_holds_all_of_it(tmp_path, monkeypatch) -> None:
    """Two 10 ft strips that meet are wider at the corner, which is no way."""
    plat = _plat((-300, 0, 300, 10), (90, 0, 100, 200))
    ground = _city(tmp_path, monkeypatch, GROUND, (plat, "PUE/Access", None))
    assert {p.paving for p in ground.parts} == {um.HOLD}


def test_bonnevilles_corridor_in_a_plat_is_its_wide_part(tmp_path, monkeypatch) -> None:
    plat = _plat((-300, 0, 300, 10), (-300, 110, 300, 235))
    ground = _city(tmp_path, monkeypatch, GROUND, (plat, "PUE/Storm/Other", "PGE & BPA"))
    asked = [p for p in ground.parts if p.paving == um.APPROVAL]
    assert asked and all(p.geom.bounds[1] >= 109 for p in asked)


def test_a_whole_corridor_is_kept_off_not_ten_feet_of_wire(tmp_path, monkeypatch) -> None:
    """The recorded strip of the PGE tower line stands 50 ft one side of the
    wires and 75 ft the other; 10 ft was a working figure."""
    ground = _city(tmp_path, monkeypatch, GROUND, (shapely.box(-300, 50, 300, 175), "PUE/Other", "PGE"))
    plan = {"building": [[0, 30], [80, 30], [80, 55], [0, 55], [0, 30]]}
    wires = shapely.LineString([(-300, 100), (300, 100)])
    assert wires.distance(shapely.Polygon(plan["building"])) > 10 and ground.stands_on(plan)


# --- the traps ---------------------------------------------------------------


def test_an_upkeep_paper_drawn_as_the_site_is_a_note(tmp_path, monkeypatch) -> None:
    site = shapely.box(-5, -5, 105, 125)
    ground = _city(tmp_path, monkeypatch, GROUND, (site, "Maintenance/Access", "Private Stormwater Facility"))
    assert [p.kind for p in ground.parts] == [um.PAPER]
    assert not ground.stands_on(PLAN) and not ground.stands_on(None) and not ground.no_wall
    assert ground.building_off.is_empty and "the whole lot is in" in ground.over_recorded(PLAN)[0]
    got, seen = _ask(_said(Colour.green), lot=_Lot(utility=ground))
    assert not seen and got.signed.colour is Colour.green and got.signed.flags[-1].code == cu.RECORDED_NOTE_FLAG
    # On a strip of the lot it says where, and the building keeps off it.
    strip = _city(tmp_path, monkeypatch, GROUND, (shapely.box(0, 0, 100, 20), "Maintenance/Access", None))
    assert strip.stands_on(PLAN)


@pytest.mark.parametrize("kind, notes", [("Access/Other", None), ("Sewer", None), ("Conservation", None), ("BPA/PGE", None)])
def test_any_other_easement_over_the_whole_lot_still_holds(kind, notes, tmp_path, monkeypatch) -> None:
    ground = _city(tmp_path, monkeypatch, GROUND, (shapely.box(-5, -5, 105, 125), kind, notes))
    assert ground.stands_on(PLAN)[0][0].kind == um.RECORDED


def test_one_given_back_is_not_read(tmp_path, monkeypatch) -> None:
    strip = shapely.box(0, 0, 100, 20)
    kinds = [
        ("Quitclaim of Easement", "1"), ("Termination of Pipeline Easement", "1"), ("Pipeline Easement", "0"),
        ("Partial Termination of Easement", "1"), ("Pipeline Easement", None),
    ]
    got = [
        _read(tmp_path, monkeypatch, {"util_easement_wilsonville": [(strip, {"EASEMENT_TYPE": k, "STATUS": s})]}, GROUND)
        for k, s in kinds
    ]
    assert [g is None for g in got] == [True, True, True, False, False]
    assert _city(tmp_path, monkeypatch, GROUND, (strip, "Sewer", "Vacated by 2017-005123")) is None
    assert _city(tmp_path, monkeypatch, GROUND, (strip, "Sewer", "Partially Vacated - See Quitclaim")) is not None


def test_a_sliver_between_two_maps_is_no_easement(tmp_path, monkeypatch) -> None:
    assert _city(tmp_path, monkeypatch, GROUND, (shapely.box(-20, 0, 0.6, 120), "Access", None)) is None
    assert _city(tmp_path, monkeypatch, GROUND, (shapely.box(-20, 0, 3, 120), "Access", None)) is not None


def test_a_shape_that_crosses_itself_is_still_ground(tmp_path, monkeypatch) -> None:
    """The city's traced shapes loop back on themselves; made valid, one can be
    ground with a stray line in it, which nothing after can measure."""
    looped = shapely.Polygon([(0, 0), (40, 0), (40, 30), (70, 30), (40, 30), (40, 40), (0, 40), (0, 0)])
    assert shapely.make_valid(looped).geom_type == "GeometryCollection"
    ground = _city(tmp_path, monkeypatch, GROUND, (looped, "PUE/Access", None))
    assert ground.stands_on(PLAN) and all(p.geom.area > 0 for p in ground.parts)


# --- the config --------------------------------------------------------------


def test_the_five_maps_are_read_and_each_says_its_owner_and_date() -> None:
    from flats.ingest.sources import load_pipeline

    layers = {k: x for k, x in EVERY.items() if x.kind == um.RECORDED}
    assert set(layers) == {
        f"util_easement_{c}" for c in ("oregon_city", "west_linn", "wilsonville", "troutdale", "portland_parks")
    }
    for k, x in layers.items():
        spec = load_pipeline().datasets[k]
        assert x.off_ft == 0 and x.paving == um.NOTE and x.terms == CITY.terms
        # What it reads is what the snapshot keeps.
        assert {*x.read, *x.record, *(x.exclude or {})} <= set(spec.fields)
        assert "2026-12-30" in spec.notes


def test_a_term_with_no_words_or_no_answer_is_refused() -> None:
    def layer(**more):
        return {"layers": {"x": {"kind": "recorded", "what": "e", "off_ft": 0, "basis": "b", "read": ["T"], **more}}}

    for bad in ({"words": ["A"], "paving": "maybe"}, {"paving": "hold"}, {"words": ["A"], "paving": "hold", "wide_ft": 9}):
        with pytest.raises(ValueError, match="term|wide_ft"):
            um.parse(layer(terms=[bad]), {})
    with pytest.raises(ValueError, match="read"):
        um.parse(layer(read=[]), {})
    assert dataclasses.is_dataclass(um.parse(layer(), {})[0])
