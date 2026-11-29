"""A drive lane through the street setback Portland bars access through
(33.130.215.B.1.b(1); FOLLOWUPS 222, the 2026-11-27 green check's CM2/CE
corner can't-tell).

"Vehicle access is not allowed through the setback unless the local service
street facing the residential zone is the only frontage for the site"
(``portland/33.130/33.130.215.txt#L23``). The contracts:

* a GREEN CM2 corner lot whose drawn lane crosses a street line not read clear
  across the street is YELLOW with ACCESS-STREET-SETBACK, never RED;
* the same lane across a line read clear is untouched;
* an interior lot (one frontage) is untouched -- the only-frontage exception;
* CR and CM1 (where the setback does not apply) and other cities are untouched;
* a RED lot stays RED; nothing moves toward GREEN.
"""

from __future__ import annotations

import dataclasses

import pytest

pytest.importorskip("shapely")

from flats.geom import access_setback  # noqa: E402
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.tests.test_plan_on_lot import _box, _green, _with  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

PDX = "or/multnomah/portland"


def _edge(x1, y1, x2, y2, cls, *, clear=False):
    length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    return Edge(x1, y1, x2, y2, length, bearing_deg(x1, y1, x2, y2), cls, across_clear=clear)


def _lot(*, corner: bool, south_clear: bool = False, east_clear: bool = False) -> LotEdges:
    """A 100 x 100 lot on a street along its south line; on a street along
    its east line too when ``corner``."""
    east = EdgeClass.front if corner else EdgeClass.side
    edges = (
        _edge(0, 0, 100, 0, EdgeClass.front, clear=south_clear),
        _edge(100, 0, 100, 100, east, clear=east_clear and corner),
        _edge(100, 100, 0, 100, EdgeClass.rear),
        _edge(0, 100, 0, 0, EdgeClass.side),
    )
    bearings = (90.0, 0.0) if corner else (90.0,)
    return LotEdges(Tier.corner if corner else Tier.clean, edges, bearings, 100.0, 1.0)


#: A 12 ft lane off the south street, 10 ft in from the west line.
LANE = _box(10, 0, 22, 60)


def _on(s, edges: LotEdges, *, zone: str = "CM2", layer: str = PDX, lane=LANE):
    lot = dataclasses.replace(s.lot, zone=zone, layer_id=layer)
    return dataclasses.replace(_with(s, lane=lane), lot=lot, street_edges=edges)


def flags(s):
    return [f for f in s.signed.flags if f.code == access_setback.FLAG]


def test_the_yaml_holds_the_printed_figure_and_zones() -> None:
    place = access_setback.load()[PDX]
    assert place.depth_ft == 5
    assert place.zones == frozenset({"CM2", "CM3", "CE", "CX"})


def test_cm2_corner_lane_across_an_unread_line_is_yellow(corpus, policies) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    got = access_setback.checked(_on(s, _lot(corner=True)))

    (flag,) = flags(got)
    assert "33.130.215.txt" in flag.source
    assert got.signed.colour is flag_plan.Colour.yellow
    assert got.screening.triage is Triage.yellow
    assert access_setback.REASON in got.signed.reasons
    # Once only.
    assert len(flags(access_setback.checked(got))) == 1


@pytest.mark.parametrize("zone", ["CM3", "CE", "CX", "CM2d"])
def test_every_listed_zone_is_held(corpus, policies, zone) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    assert flags(access_setback.checked(_on(s, _lot(corner=True), zone=zone)))


def test_a_lane_across_a_line_read_clear_is_untouched(corpus, policies) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    # The east line still faces a residential zone, but the lane is 78 ft off it.
    s = _on(s, _lot(corner=True, south_clear=True))
    assert access_setback.checked(s) is s


def test_a_lane_running_inside_the_other_street_setback_is_held(corpus, policies) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    # Enters off the clear south street, but runs 3 ft off the east line.
    s = _on(s, _lot(corner=True, south_clear=True), lane=_box(85, 0, 97, 60))
    assert flags(access_setback.checked(s))


def test_an_interior_lot_is_untouched(corpus, policies) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    s = _on(s, _lot(corner=False))
    assert access_setback.checked(s) is s


@pytest.mark.parametrize(("zone", "layer"), [("CR", PDX), ("CM1", PDX), ("RM2", PDX), ("CM2", "or/clackamas/gladstone")])
def test_unlisted_zones_and_places_are_untouched(corpus, policies, zone, layer) -> None:  # noqa: F811
    _, s = _green(corpus, policies)
    s = _on(s, _lot(corner=True), zone=zone, layer=layer)
    assert access_setback.checked(s) is s


def test_the_reason_has_words_and_the_flag_is_declared() -> None:
    import yaml

    from app.api.routers.ui_flats import _REASON_WORDS

    assert access_setback.REASON in _REASON_WORDS
    declared = yaml.safe_load(
        (access_setback.CONFIG.parent / "flags.yaml").read_text(encoding="utf-8")
    )
    text = str(declared)
    assert access_setback.FLAG in text and access_setback.REASON in text


def test_a_red_lot_stays_red_with_the_flag(corpus, policies) -> None:  # noqa: F811
    _, s = _green(corpus, policies)

    def red(x):
        return dataclasses.replace(x, triage=Triage.red)

    s = dataclasses.replace(s, screening=red(s.screening), signed=red(s.signed))
    got = access_setback.checked(_on(s, _lot(corner=True)))
    assert got.signed.triage is Triage.red
    assert len(flags(got)) == 1
