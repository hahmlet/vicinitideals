"""A corner's lowest-class driveway rule reads the class the spacing check read
(lane corner-class-359, FOLLOWUPS 359; :mod:`flats.geom.corner_rank`;
rulings.yaml 2026-12-23-corner-class-from-the-spacing-reading, coordinator call).
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from shapely.geometry import LineString

from flats.geom import driveway_spacing as ds
from flats.geom.corner_rank import Classed, filled, rank_of
from flats.geom.street_class import build, edge_rank
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

HILLSBORO = "or/washington/hillsboro"
PORTLAND = "or/multnomah/portland"
TROUTDALE = "or/multnomah/troutdale"
SHERWOOD = "or/washington/sherwood"

SOUTH = (X0, Y0, X0 + 100, Y0)
CHORD = (X0 + 100, Y0, X0 + 106, Y0 + 6)
EAST = (X0 + 106, Y0 + 6, X0 + 106, Y0 + 90)
FRONT_ST = LineString(((X0 - 600, Y0 - 25), (X0 + 700, Y0 - 25)))
SIDE_ST = LineString(((X0 + 131, Y0 - 300), (X0 + 131, Y0 + 400)))
EDGES = [[*SOUTH, "F"], [*CHORD, "F"], [*EAST, "F"], [X0 + 106, Y0 + 90, X0, Y0 + 90, "R"]]


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules(strict=True))


def _map(layer, ranks, types=(1500, 1500), **kw):
    drawn = [(g, r) for g, r in zip((FRONT_ST, SIDE_ST), ranks) if r != "none"]
    return build(
        [layer], [g for g, _ in drawn], ["other"] * len(drawn), [""] * len(drawn),
        [FRONT_ST, SIDE_ST], ["FRONT ST", "SIDE ST"], list(types), [r for _, r in drawn],
        key="street_class_test", **kw,
    )


def _fill(layer, cmap, classed, held=None):
    rules = ds.rules_for(layer)
    return filled(EDGES, held, classed, cmap, rules, ds.spec_of(rules.map))


def test_a_city_whose_map_was_held_for_spacing_only_ranks_its_corners() -> None:
    cmap = _map(HILLSBORO, (3, 0))
    got = _fill(HILLSBORO, cmap, [Classed((SOUTH, CHORD), "arterial"), Classed((EAST,), "local")])
    # The rounded corner's chord lies beside no street: its frontage's class.
    assert got == [3, 3, 0, None]


def test_a_rank_already_read_stands() -> None:
    cmap = _map(HILLSBORO, (3, 0))
    got = _fill(HILLSBORO, cmap, [Classed((SOUTH, CHORD), "arterial"), Classed((EAST,), "local")], [1, None, None, None])
    assert got == [1, 3, 0, None]


def test_an_unread_or_maybe_industrial_frontage_stays_unranked() -> None:
    cmap = _map(HILLSBORO, (3, "none"))
    assert _fill(HILLSBORO, cmap, [Classed((SOUTH, CHORD), "arterial"), Classed((EAST,), None)]) == [3, 3, None, None]
    cmap = _map(HILLSBORO, (3, 0))
    got = _fill(HILLSBORO, cmap, [Classed((SOUTH, CHORD), "arterial"), Classed((EAST,), None, industrial=True)])
    assert got == [3, 3, None, None]
    # A frontage nothing classed at all, and no map: nothing read.
    assert _fill(HILLSBORO, cmap, []) == [None] * 4
    assert _fill(HILLSBORO, None, [Classed((EAST,), "local")]) == [None] * 4


def test_a_private_road_takes_the_lowest_class_where_the_code_reads_it_as_local() -> None:
    cmap = _map(TROUTDALE, (2, "none"), (1450, 1700))
    got = _fill(TROUTDALE, cmap, [Classed((SOUTH,), "collector"), Classed((EAST,), "local", private_road=True)])
    assert got == [2, None, 0, None]


@pytest.mark.parametrize(("public", "want"), [(0, 0), (1, None), (None, None)])
def test_portlands_private_road_ties_the_quietest_public_street_only(public, want) -> None:
    """D.6 chooses among the public frontages alone: beside a Local Service
    street a private road is no quieter; beside a busier one it is not
    called busy, and stays unread."""
    cmap = _map(PORTLAND, ("none", "none"), (1500, 1700))
    rules = ds.rules_for(PORTLAND)
    got = filled(
        EDGES, [public, public, None, None], [Classed((SOUTH, CHORD), None), Classed((EAST,), None, private=True)],
        cmap, rules, ds.spec_of(rules.map),
    )
    assert got == [public, public, want, None]


def test_a_word_for_two_ranks_is_read_off_the_frontages_own_lines() -> None:
    rules = ds.rules_for(TROUTDALE)
    spec = ds.spec_of(rules.map)
    assert rank_of("local", rules, spec) is None and rank_of("collector", rules, spec) == 2
    cmap = _map(TROUTDALE, (1, 0))
    got = _fill(TROUTDALE, cmap, [Classed((SOUTH, CHORD), "local"), Classed((EAST,), "local")])
    assert got == [1, 1, 0, None]


def test_an_entry_without_the_sentence_ranks_nothing() -> None:
    """Sherwood's map is not adopted; its corners keep their reading."""
    rules = ds.rules_for(SHERWOOD)
    assert rules.corner_rank is None
    cmap = _map(SHERWOOD, (2, 0))
    assert filled(EDGES, None, [Classed((EAST,), "local")], cmap, rules, ds.spec_of(rules.map)) == [None] * 4


def test_every_lowest_class_city_but_the_unadopted_one_ranks_its_corners(corpus) -> None:
    code = {
        layer_id
        for layer_id, layer in corpus.layers.items()
        for zone in layer.zones
        if (held := corpus.resolve(layer_id, zone).values.get("corner_access_street")) is not None
        and held.value == "lowest_class"
    }
    ranks = {k for k, r in ds.load_rules().items() if r.corner_rank is not None}
    assert code - ranks == {SHERWOOD}
    assert ranks <= code


@pytest.mark.parametrize("layer", sorted(k for k, r in ds.load_rules().items() if r.corner_rank is not None))
def test_the_quoted_line_sends_the_drive_to_the_lower_class(layer) -> None:
    text = " ".join(ProvenanceStore().quote(ds.rules_for(layer).corner_rank.quote).lower().split())
    assert any(w in text for w in ("lowest", "lower", "lesser", "local street", "local road")), text


def test_the_lot_hands_on_every_frontages_class() -> None:
    from flats.geom.durham_apron import StreetNetwork

    classed: list[Classed] = []
    network = StreetNetwork.build([FRONT_ST, SIDE_ST], ["FRONT ST", "SIDE ST"])
    edges = json.dumps([[*SOUTH, "F"], [*CHORD, "F"], [*EAST, "F"], [X0 + 106, Y0 + 90, X0, Y0 + 90, "R"]])
    ds.read_lot(edges, [0.0, 90.0], network, _map(HILLSBORO, (3, 0)), ds.rules_for(HILLSBORO), classed=classed)
    assert {c.cls for c in classed} >= {"local"}
    assert not any(c.private or c.industrial for c in classed)


def test_the_bridge_writes_the_ranks(tmp_path, monkeypatch) -> None:
    from flats.ingest import quadfit

    cmap = _map(HILLSBORO, (3, 0))
    monkeypatch.setattr(ds, "load_maps", lambda sources, rules=None: {"street_class_hillsboro": cmap})

    def fake(*a, classed=None, **k):
        if classed is not None:
            classed += [Classed((SOUTH, CHORD), "arterial"), Classed((EAST,), "local")]
        return ds.CLEAR, "stub"

    monkeypatch.setattr(ds, "read_lot", fake)
    row = {"TLID": "A", "jurisdiction": "hillsboro", "COUNTY": "W", "zone": "R-7", "edges_json": json.dumps(EDGES), "front_bearings_json": "[0.0, 90.0]"}
    monkeypatch.setattr(quadfit, "_layer_id", lambda r: HILLSBORO)
    assert quadfit.with_driveway_spacing([row], tmp_path, tmp_path / "none.parquet") == 1
    assert json.loads(row["street_ranks_json"]) == [3, 3, 0, None]


def test_the_entry_must_not_lose_the_sentence() -> None:
    rules = ds.rules_for(HILLSBORO)
    bare = replace(rules, corner_rank=None)
    cmap = _map(HILLSBORO, (3, 0))
    assert filled(EDGES, None, [Classed((EAST,), "local")], cmap, bare, ds.spec_of(rules.map)) == [None] * 4


def _far(layer, offset, ranks, types=(1500, 1500)):
    """FRONT ST running ``offset`` ft south of the lot, SIDE ST as ever."""
    front = LineString(((X0 - 600, Y0 - offset), (X0 + 700, Y0 - offset)))
    drawn = [(g, r) for g, r in zip((front, SIDE_ST), ranks) if r != "none"]
    return build(
        [layer], [g for g, _ in drawn], ["other"] * len(drawn), [""] * len(drawn),
        [front, SIDE_ST], ["FRONT ST", "SIDE ST"], list(types), [r for _, r in drawn], key="street_class_test",
    )


@pytest.mark.parametrize(
    ("offset", "ranks", "types", "want"),
    [
        # Past the reach a street is read "beside" a line, an arterial the map draws, or one Metro alone calls busy.
        (75, (3, 0), (1300, 1500), None),
        (75, ("none", 0), (1300, 1500), None),
        # Too far to be the street the line faces, or a street of the class itself.
        (130, (3, 0), (1300, 1500), 0),
        (75, (0, 0), (1500, 1500), 0),
    ],
)
def test_a_line_along_a_wide_busy_street_does_not_take_the_next_streets_class(offset, ranks, types, want) -> None:
    """1S2E14CB -10400: SE 123rd's frontage runs on round to SE 122nd, an
    arterial whose centreline is 65 ft off; the city's class for 123rd is not
    122nd's."""
    cmap = _far(HILLSBORO, offset, ranks, types)
    got = _fill(HILLSBORO, cmap, [Classed((SOUTH, CHORD, EAST), "local")])
    assert got == [want, 0, 0, None]


def test_a_line_whose_own_street_reads_another_class_is_not_filled() -> None:
    """1N2E30CC -03300: NE Broadway's line in NE 41st Pl's frontage."""
    half = LineString(((X0 - 600, Y0 - 25), (X0 + 50, Y0 - 25)))
    cmap = build(
        [HILLSBORO], [half, SIDE_ST], ["other"] * 2, [""] * 2, [FRONT_ST, SIDE_ST], ["FRONT ST", "SIDE ST"],
        [1450, 1500], [2, 0], key="street_class_test",
    )
    assert _fill(HILLSBORO, cmap, [Classed((SOUTH, CHORD, EAST), "local")]) == [None, 0, 0, None]


@pytest.mark.parametrize(("kind", "want"), [(1500, 0), (2000, None)])
def test_a_line_on_an_unimproved_street_alone_is_not_filled(kind, want) -> None:
    """1N2E20BD -09200: NE 70th is a Local Service street on Portland's map
    and gardens on the ground."""
    half = LineString(((X0 - 600, Y0 - 25), (X0 + 50, Y0 - 25)))
    cmap = build(
        [HILLSBORO], [half, SIDE_ST], ["other"] * 2, [""] * 2, [half, SIDE_ST], ["FRONT ST", "SIDE ST"],
        [kind, 1500], [0, 0], key="street_class_test",
    )
    assert _fill(HILLSBORO, cmap, [Classed((SOUTH, CHORD, EAST), "local")]) == [want, 0, 0, None]


@pytest.mark.parametrize("names", [False, True])
def test_a_freeway_ramp_never_carries_a_class(names) -> None:
    """Beaverton's 2010 TSP draws the Sunset Highway's ramps "Local"."""
    ramp = _map(HILLSBORO, (0, 3), (1121, 1300))
    if names:
        ramp = replace(ramp, by_name=True)
    assert edge_rank(SOUTH, ramp) is None
    assert edge_rank(EAST, ramp) == 3
    assert _fill(HILLSBORO, ramp, [Classed((SOUTH, CHORD), "local"), Classed((EAST,), "arterial")]) == [None, 0, 3, None]
