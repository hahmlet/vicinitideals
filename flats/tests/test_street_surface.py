"""Portland's streets on record as gravel or impassable (FOLLOWUPS 540,
:mod:`flats.geom.street_surface`): no fire truck road where a second source
agrees, YELLOW with the question named where the old record stands alone, and
no built street under a drive where the record says impassable."""

from __future__ import annotations

import csv
import json

import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, box

from flats.fit import fire, fire_roads
from flats.geom import street_surface as ss
from flats.geom.curbs import StreetEdges
from flats.ingest import street_paved as sp
from flats.score.flags import registry
from flats.score.screen import FACT_UNOBSERVED, Triage
from flats.tests.test_each_reading_302 import green  # noqa: F401 -- the fixture
from flats.tests.test_fire import check, facts, run
from flats.tests.test_fire_roads import MAIN, _main_road_lots
from flats.tests.test_street_paved import FRONT, PLAN, SOUTH, _lot, _record, _shown

pytestmark = pytest.mark.unit

LANE = LineString([(0, 0), (0, 300)])
#: As the upkeep list draws some streets: off the centreline.
ASIDE = LineString([(17, 0), (17, 300)])
LOTS = [*_main_road_lots((-25, 25)), box(25, 125, 100, 300), box(-100, 125, -25, 300)]


def _surfaces(*lines, kind=ss.GRAVEL, seen=(), listed=(), read=""):
    return ss.Surfaces(
        np.asarray(lines, dtype=object), np.asarray([kind] * len(lines), dtype=object), seen,
        np.asarray([read] * len(lines), dtype=object), np.asarray(listed, dtype=object),
    )


def _said(*, paved=(), surfaces=None, **kw):
    edges = StreetEdges.build(widths=[(ln, 28.0) for ln in (LANE, *paved)])
    beside = ss.Beside.of(edges, surfaces or _surfaces(LANE, **kw))
    return set(beside.at(LANE, np.asarray([50.0, 150.0, 250.0])))


def test_the_records_own_gravel_width_is_no_pavement() -> None:
    """The snapshot keeps a width for a gravel street: read as pavement beside
    it, it cleared the street for the truck."""
    other = LineString([(4, 0), (4, 300)])
    widths = np.asarray([LANE, other], dtype=object)
    assert _surfaces(LANE).own(widths).tolist() == [True, False]


def test_two_sources_settle_it_and_one_does_not() -> None:
    assert _said(listed=[LANE]) == _said(listed=[ASIDE]) == {ss.KNOWN}
    assert _said() == {ss.UNSURE}
    assert _said(seen=((0.0, 100.0),)) == {ss.KNOWN, ss.UNSURE}  # no farther than SEEN_FT along it
    assert _said(read=ss.UNPAVED) == {ss.KNOWN}
    # Another street of the record, paved, runs there too: not settled.
    assert _said(listed=[LANE], paved=[LineString([(5, 0), (5, 300)])]) == {ss.UNSURE}
    # Paved in part, or paved-looking, on a photo: not settled, listed or not.
    assert _said(listed=[LANE], read=ss.UNSETTLED) == {ss.UNSURE}
    # Paved nearer the centreline than the gravel one is: that is the street.
    aside = _surfaces(LineString([(12, 0), (12, 300)]), listed=[LineString([(12, 0), (12, 300)])])
    assert _said(paved=[LineString([(1, 0), (1, 300)])], surfaces=aside) == {""}
    # A cross street is not beside it.
    cross = LineString([(-200, 150), (200, 150)])
    assert _said(surfaces=_surfaces(cross, listed=[cross])) == {""}


def test_the_upkeep_list_alone_settles_nothing() -> None:
    """A street the record calls paved, or lacks, on the city's gravel list."""
    far = LineString([(900, 0), (900, 300)])
    listed = _surfaces(far, listed=[ASIDE])
    assert _said(surfaces=listed) == {ss.UNSURE}
    assert _said(surfaces=_surfaces(far, listed=[LineString([(25, 0), (25, 300)])])) == {""}
    front, off = box(-12, 0, 12, 75), LineString([(-100, 40), (100, 40)])
    assert _surfaces(far, listed=[off]).ahead(0, 0, front, [LineString([(-100, 30), (100, 30)])]) == ss.GRAVEL
    assert _surfaces(far, listed=[off]).ahead(0, 0, front, [LineString([(-100, 15), (100, 15)])]) == ""


def test_a_street_whose_pavement_stops_short_of_its_line_is_unsettled_there_alone() -> None:
    """SE 84th Ave at SE Clay St: on record as paved, 32 ft, and bare ground at the end of the map's line."""
    far = LineString([(900, 0), (900, 300)])
    held = ss.Surfaces(np.asarray([far], dtype=object), np.asarray([ss.GRAVEL], dtype=object),
                       part=np.asarray([LineString([(0, 260), (0, 300)])], dtype=object))
    beside = ss.Beside.of(StreetEdges.build(widths=[(LANE, 32.0)]), held)
    at = np.asarray([0.0, 150.0, 250.0, 260.0, 280.0, 300.0])
    assert beside.at(LANE, at).tolist() == ["", "", "", ss.UNSURE, ss.UNSURE, ss.UNSURE]
    assert set(beside.at(LineString([(-200, 280), (200, 280)]), at)) == {""}  # a cross street
    # And as stored, along the street map's own line there.
    line = LineString([(7669683.3, 679355.3), (7669681.4, 679277), (7669693.6, 679251.7)])
    said = ss.Beside.of(StreetEdges.build(widths=[(line, 32.0)])).at(line, fire_roads._stations(line))
    assert said.tolist() == [""] * (len(said) - 2) + [ss.UNSURE] * 2
    with ss.PART_PATH.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == len(ss.load().part) and all(r["street"] and "aerial" in r["why"] for r in rows)


def test_a_street_seen_paved_is_on_neither_record() -> None:
    said = ss.read()
    held = ss.load()
    every = json.loads(ss.AREA.read_text(encoding="utf-8"))["features"]
    paved = {k for k, v in said.items() if v == ss.PAVED}
    assert paved and set(said) <= {f["properties"]["ASSET"] for f in every}
    for f in every:
        g = shapely.geometry.shape(f["geometry"])
        if f["properties"]["ASSET"] in paved:
            assert not any(g.equals(h) for h in held.geoms)
            assert all(g.hausdorff_distance(h) > ss.UPKEEP_FT for h in held.listed)
    assert sorted(set(held.reads)) == ["", ss.UNPAVED, ss.UNSETTLED]


def _pieces(listed):
    # The lane runs on to a paved street at its far end: no dead end.
    lines = [*MAIN, LANE, LineString([(0, 300), (500, 300)]), LineString([(500, 300), (500, 0)])]
    kinds = [1400, 1400, 2000 if listed else 1500, 1500, 1500]
    surfaces = _surfaces(LANE, listed=[LANE] if listed else ())
    return fire_roads.build(
        lines, kinds, [], LOTS, [True] * len(LOTS), rough=ss.Beside.of(None, surfaces),
    )


def _start(pieces, stand, a, b):
    """How far the hose starts from beside the middle of the lane."""
    geoms = np.asarray([p.geom for p in pieces], dtype=object)
    walks = fire_roads.Walks(
        np.asarray([getattr(p, stand) for p in pieces]),
        np.asarray([getattr(p, a) for p in pieces], dtype=float),
        np.asarray([getattr(p, b) for p in pieces], dtype=float),
    )
    return fire.hose_offsets(np.array([[25.0, 150.0]]), shapely.STRtree(geoms), geoms, None, walks)[0][0]


def test_known_gravel_is_walked_on_every_reading() -> None:
    pieces = _pieces(True)
    held = [p for p in pieces if not p.stand]
    assert held and {p.why for p in held} == {fire_roads.GRAVEL}
    assert not any(p.free or p.gravel or p.row for p in held)
    for reading in (("stand", "walk0", "walk1"), ("gravel", "gravel0", "gravel1"), ("row", "row0", "row1")):
        assert _start(pieces, *reading) > 150.0


def test_gravel_on_the_record_alone_is_driven_only_on_its_own_reading(tmp_path) -> None:
    pieces = _pieces(False)
    held = [p for p in pieces if not p.stand]
    assert held and {p.why for p in held} == {fire_roads.GRAVEL_UNSURE}
    assert not any(p.free for p in held) and all(p.gravel and p.row for p in held)
    assert _start(pieces, "stand", "walk0", "walk1") > 150.0
    assert _start(pieces, "gravel", "gravel0", "gravel1") == pytest.approx(25.0)
    roads = fire_roads.load_all(fire_roads.write({150.0: pieces}, tmp_path / "f.parquet"))[150.0]
    assert roads.gravel.stand.all() and not roads.freed.stand.all() and not roads.walks.stand.all()


def test_a_street_reached_only_over_doubtful_gravel_is_held_with_it() -> None:
    lines = [*MAIN, LineString([(0, 0), (0, 150)]), LineString([(0, 150), (0, 280)])]
    pieces = fire_roads.build(
        lines, [1400, 1400, 1500, 1500], [], LOTS, [True] * len(LOTS),
        rough=ss.Beside.of(None, _surfaces(lines[2])),
    )
    whys = {p.why for p in pieces if not p.stand}
    assert whys == {fire_roads.GRAVEL_UNSURE, fire_roads.CUT_OFF_GRAVEL}


@pytest.mark.parametrize("starts", [0, 22])
@pytest.mark.parametrize("listed", [False, True])
def test_a_street_whose_other_way_out_may_be_gravel_is_a_dead_end(listed, starts) -> None:
    """SE 47th Ave, Portland (1S2E18CD  -10700): 260 ft from its corner to a
    street the record calls impassable, and past it only gravel. Counted as a
    way out, that street stood the truck at the far end, and so did the few
    feet of it inside the crossing, where the record has not started."""
    lane = LineString([(0, 0), (0, 300)])
    out = LineString([(0, 300), (500, 300)])
    west = LineString([(0, 300), (-500, 300)])
    lines = [*MAIN, lane, out, LineString([(500, 300), (500, 0)]), west]
    record = [LineString([(starts, 300), (500, 300)]), LineString([(-starts, 300), (-500, 300)])]
    pieces = fire_roads.build(
        lines, [1400, 1400, 1500, 1500, 1500, 1500], [], LOTS, [True] * len(LOTS),
        rough=ss.Beside.of(None, _surfaces(*record, listed=record if listed else ())),
    )
    past = [p for p in pieces if p.geom.within(lane.buffer(1)) and p.geom.interpolate(0.5, normalized=True).y > 150]
    why, free = (fire_roads.DEAD_END, True) if listed else (fire_roads.DEAD_END_GRAVEL, False)
    assert [(p.why, p.stand, p.free, p.gravel, p.row) for p in past] == [(why, False, free, True, True)]
    # The first 150 ft are the truck's either way.
    assert any(p.stand and p.geom.length == pytest.approx(150.0) for p in pieces if p.geom.within(lane.buffer(1)))


def test_a_label_at_one_station_leaves_the_truck_nowhere_to_stand() -> None:
    """SE Henry St at SE 47th Ave (1S2E18CD  -10700): the next street's listed
    record reached over the corner to the first station of Henry St, which the
    record alone calls impassable, and the truck stood on those 5 ft."""
    at = np.arange(0.0, 60.0, 10.0)
    said = lambda *x: list(fire_roads._to_the_ends(np.array(x, dtype=object), at))  # noqa: E731
    k, u = ss.KNOWN, ss.UNSURE
    assert said(k, u, u, u, u, u) == [u] * 6
    assert said(u, u, u, u, u, k) == [u] * 6
    assert said(k, k, u, k, k, k) == [k] * 6
    assert said(k, k, k, u, u, u) == [k, k, k, u, u, u]
    # Nothing beside it says anything: one station is no stretch.
    at = np.arange(0.0, 90.0, 10.0)
    assert said("", "", "", "", u, "", "", "", "") == ["", "", "", "", u, "", "", "", ""]


def test_the_screen_holds_a_lot_reached_only_from_doubtful_gravel_yellow() -> None:
    codes = lambda r: {f.code for f in r.flags}  # noqa: E731
    result = run(facts(fire_route_ft=260.0, fire_route_tried=True, fire_route_gravel_ft=120.0))
    assert check(result, "fire_access_ft") is None and FACT_UNOBSERVED in result.reasons
    assert result.triage not in (Triage.green, Triage.red) and "FIRE-GRAVEL-STREET" in codes(result)
    # Missed with it paved too: RED, the ordinary rule.
    assert run(facts(fire_route_ft=260.0, fire_route_tried=True, fire_route_gravel_ft=170.0)).triage is Triage.red
    # Reached from a paved street: the question is never asked.
    result = run(facts(fire_route_ft=120.0, fire_route_tried=True, fire_route_gravel_ft=100.0))
    assert result.triage is Triage.green and "FIRE-GRAVEL-STREET" not in codes(result)


MOUTH = (66.0, 0.0, 0.0, -1.0)


def test_an_impassable_street_is_no_built_street_whatever_its_width(monkeypatch) -> None:
    monkeypatch.setattr(ss, "load", lambda: _surfaces(SOUTH, kind=ss.IMPASSABLE))
    assert sp.street(*MOUTH, _record(SOUTH)) == ss.IMPASSABLE
    assert not sp.built(*MOUTH, _record(SOUTH)) and not sp.built(*MOUTH, _record(SOUTH), kept=False)
    # A paved street as near is the street; one across the block is not.
    assert sp.street(*MOUTH, _record(SOUTH, LineString([(-100, -30), (300, -30)]))) == "paved"
    assert sp.street(*MOUTH, _record(SOUTH, LineString([(-200, -70), (300, -70)]))) == ss.IMPASSABLE
    monkeypatch.setattr(sp, "seen", lambda: ((66.0, -20.0),))
    assert sp.built(*MOUTH, _record(SOUTH))


def test_a_place_with_no_record_is_asked_only_of_an_impassable_street() -> None:
    empty = _record(LineString([(5000, 0), (5000, 100)]))
    assert not sp.built(*MOUTH, empty) and sp.built(*MOUTH, empty, kept=False)


def test_a_drive_onto_gravel_keeps_its_green_with_a_note(green, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ss, "load", lambda: _surfaces(SOUTH))
    assert sp.street(*MOUTH, _record(SOUTH)) == ss.GRAVEL and sp.built(*MOUTH, _record(SOUTH))
    here = _shown(green)
    monkeypatch.setattr(sp, "why", lambda s, lot, edges: "")
    monkeypatch.setattr(sp, "gravel", lambda s, lot, edges: True)
    out = sp.checked(here, _record(SOUTH))
    for was, x in ((here.screening, out.screening), (here.signed, out.signed)):
        assert x.triage is was.triage and x.colour is was.colour and x.reasons == was.reasons
        assert sp.GRAVEL_FLAG in {f.code for f in x.flags}
    assert registry()[sp.GRAVEL_FLAG].severity < registry()[sp.FLAG].severity


def test_the_stored_record_is_portlands_two_unpaved_kinds() -> None:
    data = json.loads(ss.AREA.read_text(encoding="utf-8"))
    assert data["source"]["fetched"] and data["source"]["url"].startswith("https://")
    kinds = [f["properties"]["SURFACE"] for f in data["features"]]
    assert {k: kinds.count(k) for k in ss.KINDS} == {"GRAVEL": 1060, "UNKNOWN": 1032}
    paved = sum(v == ss.PAVED for v in ss.read().values())
    assert len(ss.load().geoms) + paved == len(kinds) == 2092


def test_the_stored_upkeep_list_is_the_citys_whole_layer() -> None:
    data = json.loads(ss.UPKEEP.read_text(encoding="utf-8"))
    assert data["source"]["fetched"] and "Gravel Street Maintenance" in data["source"]["map"]
    assert len({f["properties"]["ID"] for f in data["features"]}) == 1033
    assert sum(bool(f["properties"]["WORKED"]) for f in data["features"]) == 142
    held = ss.load()
    assert 40 < len(held.alone) < 80  # on streets the record calls paved, or lacks


def test_each_street_seen_unpaved_is_one_of_the_records() -> None:
    held = ss.load()
    with ss.SEEN_PATH.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == len(held.seen) > 0
    for r in rows:
        assert r["street"] and "aerial" in r["why"], r
        assert held.tree.query(shapely.Point(float(r["x"]), float(r["y"])), "dwithin", 60.0).size, r


def test_a_lot_is_asked_only_beside_the_record() -> None:
    lot = _lot(FRONT)
    lot.jurisdiction = "gresham"
    assert not sp._asked(lot, _record(SOUTH))
    assert PLAN["drive"] and sp._asked(_lot(FRONT), _record(SOUTH))
