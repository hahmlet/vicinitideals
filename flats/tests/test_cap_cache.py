"""The doors' facts never turn on which lots were screened first (FOLLOWUPS 310).

1N128CD08400 (Portland R5, a corner) came out of the rel24 pool scan RED on
``FOUNDATION_STAIR_ROOM`` and YELLOW from every rerun of the same code. The
facts kept per drawing (:data:`flats.ingest.foundation_cap._CACHE`) were keyed
on the setbacks and not on the ground they cut, and the search that stands a
plan where its doors read clear (:mod:`flats.ingest.passing_plan`) read the
doors on the corner's named-front yards while the cap at the end reads them on
the lot with every street a front. The search moved the plan only where it met
the cap's own answer, kept from the pass before; a worker whose store filled
up and emptied in between answered RED.

Covered: one drawing on two readings of the yards gives each its own facts,
in either order; the search reads the doors on the lot the pass was handed;
a lot starts with nothing kept.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
import shapely

from flats.foundation import cap as caps
from flats.foundation import lowered
from flats.geom.envelope import Setbacks
from flats.ingest import foundation_cap as fc
from flats.ingest import passing_plan as pp
from flats.ingest import quadfit
from flats.tests.test_foundation_cap import _Plane
from flats.tests.test_passing_plan import green  # noqa: F401
from flats.tests.test_step_projections import _screened, plain_lines  # noqa: F401

pytestmark = pytest.mark.unit

#: A front yard deeper than a side yard, in a city whose code lets no step
#: into either.
SB = Setbacks(front_ft=20.0, side_ft=5.0, rear_ft=20.0)
STREET = ((0.0, 0.0, 100.0, 0.0),)
#: A building 14 ft off the south line, its doors facing it.
PLAN = {"building": [[10, 14], [90, 14], [90, 39], [10, 39], [10, 14]], "fits": True}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    fc._CACHE.clear()
    monkeypatch.setattr(fc, "dem_of", lambda terrain: terrain)
    yield
    fc._CACHE.clear()


def _classed(lot, south):
    """``lot`` with its south line read as ``south`` and the rest as held."""
    first, *rest = lot.edges.edges
    edges = dataclasses.replace(lot.edges, edges=(dataclasses.replace(first, cls=south), *rest))
    return SimpleNamespace(**{**vars(lot), "edges": edges})


def _facts(s, here, terrain):
    yards = quadfit.stair_yards_of(s, here)
    return fc.facts_for(
        PLAN, terrain=terrain, streets=STREET, lot=here.lot_geom, required=True, classes=("FIRM", None),
        tlid="1N1E01AA  -00100", yards=yards.ground, yards_key=yards.key, yard_rule=yards.rule,
    )


@pytest.mark.parametrize("front_first", [True, False])
def test_two_readings_of_the_yards_keep_their_own_facts(plain_lines, front_first) -> None:  # noqa: F811
    """The same drawing, setbacks and street: the steps stand in the yard
    where the line they face is a front, and clear of it where it is a side."""
    from flats.geom.edges import EdgeClass

    s = _screened("or/clackamas/gladstone", "R-7.2", setbacks=SB)
    as_front, as_side = _classed(s.lot, EdgeClass.front), _classed(s.lot, EdgeClass.side)
    ground = _Plane(0.05)
    readings = [as_front, as_side] if front_first else [as_side, as_front]
    got = {id(here): _facts(s, here, ground) for here in readings}
    assert {h["hits"] for h in got[id(as_front)]["stair_room"]["hits"]} == {fc.YARD}
    assert got[id(as_side)]["stair_room"]["hits"] == []


def test_the_search_reads_the_doors_on_the_lot_the_pass_was_handed(green, monkeypatch) -> None:  # noqa: F811
    """1N128CD08400: the plan stood on the named-front corner, the cap at the
    end reads the lot handed. The doors have no room there, so the plan is
    stood elsewhere, with nothing kept from any pass before."""
    from flats.ingest import wall_openings

    handed = dataclasses.replace(green.lot, tlid="handed")
    asked = []

    def facts_of(s, *, tlid, **kw):
        asked.append((tlid, s.screened_on))
        hits = [{"door": "front door 1", "hits": fc.YARD}] if tlid == "handed" else []
        return {"state": caps.FITS, "stair_room": {"hits": hits, "need": {}}}

    elsewhere = dataclasses.replace(green, drawing={**green.drawing, "moved": True})
    monkeypatch.setattr(fc, "facts_of", facts_of)
    monkeypatch.setattr(wall_openings, "stood_elsewhere", lambda *a, **kw: elsewhere)
    with pp.spot_pass() as search:
        got = pp.spot_checked(green, handed, object(), object(), rules=None, policy=None, relief=None,
                              step_deg=30.0, roads=None)
    assert search.moved == 1
    assert asked and all(t == "handed" and on is handed for t, on in asked)
    assert got is elsewhere


def test_a_lot_starts_with_nothing_kept(green, monkeypatch) -> None:  # noqa: F811
    """The worker's store is emptied before each lot, so how full the lots
    before left it cannot reach an answer."""
    seen = []

    def screen_lot(lot, designs, **kw):
        seen.append(len(fc._CACHE))
        fc._CACHE[lot.tlid] = {}
        return ()

    monkeypatch.setattr(quadfit, "lot_from_row",
                        lambda row, layers, corridors: dataclasses.replace(green.lot, tlid=row["TLID"]))
    monkeypatch.setattr(quadfit, "with_steep", lambda lot, terrain: lot)
    monkeypatch.setattr(quadfit, "screen_lot", screen_lot)
    monkeypatch.setattr(quadfit, "_WORKER", {
        "rules": SimpleNamespace(layers=()), "corridors": None, "designs": (), "policy": None, "relief": None,
        "step_deg": 30.0,
    })
    fc._CACHE["a lot before"] = {}
    quadfit._work_chunk([{"TLID": "1N1E01AA  -00100"}, {"TLID": "1N1E01AA  -00200"}])
    assert seen == [0, 0]


def test_the_ground_under_a_building_is_measured_once(monkeypatch) -> None:
    """The same building asked for two standoffs is measured once, and one
    lower floor, another ring or the next lot are each measured for
    themselves (FOLLOWUPS 528)."""
    asked = []
    measured = fc.place.place

    def place(ring, *a, **kw):
        asked.append((ring[0], kw["lower_in"]))
        return measured(ring, *a, **kw)

    monkeypatch.setattr(fc.place, "place", place)
    terrain, lot = _Plane(0.02), shapely.box(0, 0, 100, 100)

    def facts(plan=PLAN, **kw):
        return fc.facts_for(plan, terrain=terrain, streets=STREET, lot=lot, required=False, classes=("B", None), **kw)

    near, far = facts(), facts(standoff_ft=3.0)
    assert len(asked) == 1
    fc.forget()
    assert facts(standoff_ft=3.0) == far and facts() == near
    assert len(asked) == 2
    with lowered.to(12):
        assert facts() != near
    facts({**PLAN, "building": [[x, y + 1] for x, y in PLAN["building"]]})
    assert asked[2:] == [([10, 14], 12), ([10, 15], 0.0)]
