"""A lot fronting only local streets and Neighborhood Routes in unincorporated
Washington County takes its drive off either (CDC 430-84.3 B(4)(c)(iii),
FOLLOWUPS 365)."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")

from flats.geom import driveway_spacing as ds  # noqa: E402
from flats.geom.edges import EdgeClass, LotEdges  # noqa: E402
from flats.geom.street_class import FRONT_ACCESS, measured_access  # noqa: E402
from flats.ingest import busier_street, drive_elsewhere, either_street  # noqa: E402
from flats.tests.test_court_end import _edge  # noqa: E402
from flats.tests.test_quadfit_bridge import corpus  # noqa: E402, F401  (fixture)

pytestmark = pytest.mark.unit
WASH = "or/washington/_unincorporated"
DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"


def _corner(front, side, third=None) -> LotEdges:
    lines = [
        (_edge(0, 0, 100, 0, EdgeClass.front), front),
        (_edge(100, 0, 100, 150, EdgeClass.side), None),
        (_edge(100, 150, 0, 150, EdgeClass.rear if third is None else EdgeClass.street_side), third),
        (_edge(0, 150, 0, 0, EdgeClass.street_side), side),
    ]
    edges = tuple(dataclasses.replace(e, street_rank=r) for e, r in lines)
    return LotEdges(edges=edges, tier=1, front_bearings=(edges[0].bearing_deg,), frontage_ft=100.0, convexity=1.0)


def _rules(corpus, layer=WASH, zone="R-5"):  # noqa: F811
    got = corpus.resolve(layer, zone, ())
    assert got.get("corner_access_street") == "lowest_class"
    return got


def _bearing(edges) -> float:
    return edges.edges[0].bearing_deg


def test_the_sentence_is_the_codes_own() -> None:
    either = ds.load_rules()[WASH].corner_rank.either
    assert either.classes == ("local", "neighborhood_route")
    path, _, span = either.quote.partition("#")
    a, b = (int(x[1:]) for x in span.split("-"))
    text = " ".join((DOCS / path).read_text(encoding="utf-8").splitlines()[a - 1 : b])
    assert "frontages only on local streets and/or neighborhood routes may have either" in text
    assert either_street.ranks_of(WASH) == {0, 1}


def test_only_this_entry_names_classes() -> None:
    named = {k for k in ds.load_rules() if either_street.ranks_of(k)}
    assert named == {WASH}
    assert either_street.ranks_of("or/nowhere") == frozenset()


@pytest.mark.parametrize(
    ("front", "side", "third", "opens"),
    [
        (0, 1, None, True),
        (1, 0, None, True),
        (0, 0, None, False),  # one class: the lowest-class rule lets either
        (1, 1, None, False),
        (0, 2, None, False),  # a collector: "only" is not met
        (1, 2, None, False),
        (0, 1, 2, False),
        (0, None, None, False),  # a class unread
        (None, 1, None, False),
        (0, 1, 1, True),
    ],
)
def test_when_the_owner_may_choose(corpus, front, side, third, opens) -> None:  # noqa: F811
    rules = _rules(corpus)
    got = either_street.eased(rules, WASH, _corner(front, side, third))
    assert (got.get("corner_access_street") == "any") is opens
    assert opens or got is rules
    assert rules.get("corner_access_street") == "lowest_class"


def test_no_other_place_is_eased(corpus) -> None:  # noqa: F811
    rules = _rules(corpus)
    assert either_street.eased(rules, "or/washington/hillsboro", _corner(0, 1)) is rules
    assert either_street.eased(rules, WASH, None) is rules


@pytest.mark.parametrize(("front", "side"), [(0, 1), (1, 0)])
def test_both_ways_in_are_tried_the_old_one_first(corpus, front, side) -> None:  # noqa: F811
    rules, edges = _rules(corpus), _corner(front, side)
    got = either_street.eased(rules, WASH, edges)
    was = measured_access(rules, edges, _bearing(edges)).get("corner_access_street")
    ways = either_street.ways(got, edges, _bearing(edges))
    assert {w.get("corner_access_street") for w in ways} == {"any", FRONT_ACCESS}
    assert (ways[0].get("corner_access_street") == FRONT_ACCESS) is (was == FRONT_ACCESS)
    assert all(drive_elsewhere._code_access(w) == "any" for w in ways)


def test_no_second_way_where_nothing_was_eased(corpus) -> None:  # noqa: F811
    rules, edges = _rules(corpus), _corner(0, 1)
    assert either_street.ways(rules, edges, _bearing(edges)) == ()
    held = rules.values["corner_access_street"]
    plain = dataclasses.replace(
        rules, values={**rules.values, "corner_access_street": dataclasses.replace(held, value="any")}
    )
    assert either_street.ways(plain, edges, _bearing(edges)) == ()  # the code's own ``any``
    eased = either_street.eased(rules, WASH, edges)
    assert either_street.ways(eased, edges, None) == ()  # no named front


def test_the_better_plan_is_kept_and_a_tie_keeps_the_first() -> None:
    def rank(x):
        return x

    first, second = ("a", ((1, 0, 0, 5), None)), ("b", ((1, 0, 0, 0), None))
    assert either_street.better((first, second), rank)[0] == "a"
    assert either_street.better((("a", ((2, 0, 0), None)), second), rank)[0] == "b"


def test_the_drawn_drive_may_open_on_either(corpus) -> None:  # noqa: F811
    """The check of FOLLOWUPS 366 asks nothing of a lot whose code lets both."""
    rules, edges = _rules(corpus), _corner(1, 0)
    lot = SimpleNamespace(edges=edges, facts=SimpleNamespace(alley=None))
    assert busier_street.lets(SimpleNamespace(rules=rules), lot) is not None
    eased = either_street.eased(rules, WASH, edges)
    assert busier_street.lets(SimpleNamespace(rules=eased), lot) is None
