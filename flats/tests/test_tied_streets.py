"""Two streets that meet at the lot, the hose reaching from one of them and not
the other: YELLOW, and RED only where it reaches from neither
(:mod:`flats.ingest.tied_streets`, FOLLOWUPS 595).
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("shapely")

import shapely  # noqa: E402
from shapely.geometry import LineString  # noqa: E402

from flats.designs.model import load_catalog  # noqa: E402
from flats.encode.load import load_trusted  # noqa: E402
from flats.fit import fire_roads  # noqa: E402
from flats.geom import curbs  # noqa: E402
from flats.ingest import tied_streets as ts  # noqa: E402
from flats.ingest.quadfit import lot_from_row, screen_lot  # noqa: E402
from flats.score import relief, slack  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.tests.test_dedication import X0, Y0  # noqa: E402
from flats.tests.test_widened_street import _row  # noqa: E402

CODE = "LOT-READING-UNSETTLED"


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def _screened(corpus, road_ft: float, *, stands=(True, True), widths=(40.0, 24.0)):
    """The lot of test_widened_street with two streets that come up to one
    point ``road_ft`` off its front, both as near every point of it: by a
    recorded 40 ft the hose starts 7 ft nearer than from the other's 24."""
    at = (X0 + 12, Y0 - road_ft)
    ways = [LineString([at, (at[0] + dx, at[1] - 400)]) for dx in (-150, 150)]
    geoms = np.array(ways, dtype=object)
    walks = fire_roads.Walks(np.array(stands), np.full(2, 300.0), np.full(2, 300.0))
    edges = curbs.StreetEdges.build(widths=list(zip(geoms, widths)))
    (s,) = screen_lot(
        lot_from_row(_row(45.0), corpus.layers), [load_catalog().latest("pod80x25")], rules=corpus,
        policy=slack.load_policy(), relief=relief.load_policy(), step_deg=30.0,
        roads=(shapely.STRtree(geoms), geoms, edges, walks),
    )
    return s


def test_reached_from_one_of_two_streets_the_lot_is_yellow_never_green(corpus) -> None:
    s = _screened(corpus, 47.0)
    for x in (s.screening, s.signed):
        assert x.colour is Colour.yellow and x.triage is not Triage.green
        (note,) = [f for f in x.flags if f.code == CODE]
        assert "two streets meet at the lot" in note.source and "misses fire_access_ft" in note.source
    # The figure kept is the longer one, so no later look can pass the lot on
    # the shorter.
    assert s.facts.fire_route_ft > 155.0 and not s.lot.nearer_street


def test_reached_from_neither_the_lot_is_red(corpus) -> None:
    assert _screened(corpus, 47.0, widths=(24.0, 24.0)).signed.colour is Colour.red


def test_a_street_the_truck_cannot_use_does_not_make_the_lot_yellow(corpus) -> None:
    # The wide one is gravel: judged on the other alone, which falls short.
    s = _screened(corpus, 47.0, stands=(False, True))
    assert s.signed.colour is Colour.red and CODE not in {f.code for f in s.signed.flags}


def test_reached_from_both_nothing_is_said(corpus) -> None:
    s = _screened(corpus, 42.0)
    assert s.facts.fire_route_ft <= 155.0
    assert CODE not in {f.code for f in s.signed.flags}


# --- who is asked ------------------------------------------------------------


def _answer(colour: Colour, *binds: str):
    signed = SimpleNamespace(colour=colour, binds=tuple(SimpleNamespace(check=b) for b in binds))
    return SimpleNamespace(
        signed=signed, facts=SimpleNamespace(fire_route_ft=158.0), design="pod", rules={"fire_access_max_ft": 150}
    )


@dataclasses.dataclass(frozen=True)
class _Lot:
    second: _Lot | None = None
    nearer_street: bool = False


def _asked(s, *, differs: bool = True):
    seen = []

    def again(lot, design):
        seen.append(lot)

    (got,) = ts.checked(_Lot(_Lot()), [s], lambda: differs, again, lambda _: 158.0)
    assert got is s
    return seen


def test_only_a_lot_red_on_the_hose_alone_is_asked() -> None:
    (lot,) = _asked(_answer(Colour.red, ts.CHECK))
    assert lot.nearer_street and lot.second.nearer_street
    assert _asked(_answer(Colour.red, ts.CHECK), differs=False) == []
    for other in (
        _answer(Colour.green), _answer(Colour.yellow), _answer(Colour.red, ts.CHECK, "fit_ft"), _answer(Colour.red),
    ):
        assert _asked(other) == []


def test_a_plan_reached_from_both_streets_is_not_held_for_the_street() -> None:
    # 12E30AB00100: the second screen found a plan 137 ft from either street.
    red, plan = _answer(Colour.red, ts.CHECK), _answer(Colour.yellow)
    plan.facts.fire_route_ft = 137.0
    (got,) = ts.checked(_Lot(), [red], lambda: True, lambda *_: plan, lambda _: 137.0)
    assert got is red
