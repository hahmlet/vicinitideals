"""A distance stated as feet past a required setback line (clack-gaps-1204,
2026-12-04).

MMC 19.505.3.D.5.c counts the building share only for "buildings that are
located no further than 10 ft from the required setback line"
(or/clackamas/milwaukie/19.505/19.505.3.txt#L172). The page prints 10 and
never the 30 a 20 ft front setback comes to, so the YAML stores the 10 and the
setback it is measured past (`offset_from`, `plus_ft`) and the loader adds them
(Steph 2026-10-22, store as printed). A lot with more than one street takes the
shallower of the front and street side yards (``share_band``).
"""

from __future__ import annotations

from typing import Any

import pytest

from flats.encode import readiness
from flats.rules.loader import _parse_values, load_rules
from flats.rules.resolver import RuleSet

pytestmark = pytest.mark.unit

MIL = "or/clackamas/milwaukie"
BAND = "building_frontage_band_ft"
PROV = {"cite": "test", "url": "https://example.test", "retrieved": "2026-12-04"}


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules())


def _parse(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    problems: list[str] = []
    out = _parse_values(raw, PROV, "t", problems)
    return out, problems


# --- the corpus ---------------------------------------------------------------


@pytest.mark.parametrize("zone", ["R-MD", "R-HD"])
def test_milwaukie_band_is_the_front_setback_plus_the_printed_ten(corpus: RuleSet, zone: str) -> None:
    value = corpus.layers[MIL].zones[zone].values[BAND]
    assert (value.offset_from, value.plus_ft, value.value) == ("setback_front_ft", 10.0, 30.0)
    assert corpus.layers[MIL].zones[zone].values["setback_front_ft"].value == 20
    got = corpus.resolve(MIL, zone, ())
    assert got.get(BAND) == 30
    assert got.values[BAND].offset_from == "setback_front_ft"
    assert got.values[BAND].plus_ft == 10


@pytest.mark.parametrize("zone", ["R-MD", "R-HD"])
def test_the_band_follows_the_share_off_the_unit_lots(corpus: RuleSet, zone: str) -> None:
    assert corpus.resolve(MIL, zone, ("unit_lots",)).get(BAND) is None


def test_the_citation_check_reads_the_printed_ten_not_the_sum(corpus: RuleSet) -> None:
    value = corpus.layers[MIL].zones["R-MD"].values[BAND]
    assert readiness._printed(value) == 10
    path, spans = value.prov.quote.split("#")
    from pathlib import Path

    store = Path(__file__).resolve().parents[2] / "flats" / "provenance" / "docs"
    lines = (store / path).read_text(encoding="utf-8").splitlines()
    assert "no further than 10 ft from the required setback line" in lines[171]
    assert "30" not in lines[171]


def test_only_milwaukies_two_bands_are_stated_past_a_line(corpus: RuleSet) -> None:
    """No other value in the corpus takes the new form: nothing else moved."""
    found = set()
    for layer_id, layer in corpus.layers.items():
        blocks = [("defaults", layer.defaults)] + [(z, zr.values) for z, zr in layer.zones.items()]
        for where, values in blocks:
            for name, value in values.items():
                if value.offset_from is not None or value.plus_ft is not None:
                    found.add((layer_id, where, name))
    assert found == {(MIL, "R-MD", BAND), (MIL, "R-HD", BAND)}


# --- the loader ---------------------------------------------------------------


def test_the_loader_adds_the_feet_to_the_setback_in_the_same_block() -> None:
    out, problems = _parse(
        {BAND: {"offset_from": "setback_front_ft", "plus_ft": 10, "quote": "x#L1"},
         "setback_front_ft": {"value": 15, "quote": "x#L2"}}
    )
    assert problems == []
    assert out[BAND].value == 25
    assert readiness._printed(out[BAND]) == 10


@pytest.mark.parametrize(
    "raw",
    [
        {BAND: {"offset_from": "setback_front_ft", "quote": "x#L1"}},
        {BAND: {"plus_ft": 10, "quote": "x#L1"}},
        {BAND: {"offset_from": "setback_front_ft", "plus_ft": 10, "value": 30, "quote": "x#L1"}},
        {BAND: {"offset_from": "setback_front_ft", "plus_ft": 0, "quote": "x#L1"}},
        # The line it is measured past is not in this block.
        {BAND: {"offset_from": "setback_front_ft", "plus_ft": 10, "quote": "x#L1"}},
        # The line it is measured past has variants: no one sum.
        {
            BAND: {"offset_from": "setback_front_ft", "plus_ft": 10, "quote": "x#L1"},
            "setback_front_ft": {
                "value": 20,
                "quote": "x#L2",
                "variants": [{"value": 10, "when": ["corner_lot"], "quote": "x#L3"}],
            },
        },
        # A variant would be a sum nobody printed.
        {
            BAND: {
                "offset_from": "setback_front_ft",
                "plus_ft": 10,
                "quote": "x#L1",
                "variants": [{"value": 5, "when": ["corner_lot"], "quote": "x#L3"}],
            },
            "setback_front_ft": {"value": 20, "quote": "x#L2"},
        },
    ],
)
def test_the_loader_refuses_a_half_stated_offset(raw: dict[str, Any]) -> None:
    out, problems = _parse(raw)
    assert BAND not in out
    assert problems


def test_the_model_refuses_an_offset_from_anything_but_a_setback() -> None:
    out, problems = _parse(
        {BAND: {"offset_from": "min_lot_width_ft", "plus_ft": 10, "quote": "x#L1"},
         "min_lot_width_ft": {"value": 50, "quote": "x#L2"}}
    )
    assert BAND not in out
    assert problems


# --- the band drawn on a lot --------------------------------------------------


def _edges(corner: bool):
    from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg

    def edge(x1, y1, x2, y2, cls):
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        return Edge(x1, y1, x2, y2, length, bearing_deg(x1, y1, x2, y2), cls)

    east = EdgeClass.front if corner else EdgeClass.side
    ring = (
        edge(0, 0, 100, 0, EdgeClass.front),
        edge(100, 0, 100, 100, east),
        edge(100, 100, 0, 100, EdgeClass.rear),
        edge(0, 100, 0, 0, EdgeClass.side),
    )
    return LotEdges(Tier.corner if corner else Tier.clean, ring, (90.0, 0.0) if corner else (90.0,), 100.0, 1.0)


def test_one_street_is_measured_past_the_front_setback(corpus: RuleSet) -> None:
    pytest.importorskip("shapely")
    from flats.ingest.quadfit import share_band

    for zone in ("R-MD", "R-HD"):
        got = corpus.resolve(MIL, zone, ())
        assert share_band(got, _edges(corner=False)) == 30
        assert share_band(got) == 30


def test_a_corner_is_measured_past_the_shallower_street_yard(corpus: RuleSet) -> None:
    pytest.importorskip("shapely")
    from flats.ingest.quadfit import share_band

    # R-HD street side yard 15: 15 + 10 = 25 on both streets.
    assert share_band(corpus.resolve(MIL, "R-HD", ()), _edges(corner=True)) == 25
    # R-MD street side yard 15 on a 5,000 sq ft lot, 20 at 7,000 and over.
    small = corpus.resolve(MIL, "R-MD", (), lot={"lot_sqft": 5000.0})
    big = corpus.resolve(MIL, "R-MD", (), lot={"lot_sqft": 9000.0})
    assert share_band(small, _edges(corner=True)) == 25
    assert share_band(big, _edges(corner=True)) == 30


def test_a_band_stated_as_a_number_ignores_the_street_count(corpus: RuleSet) -> None:
    """South Hillsboro's own 10 or 15 ft and Canby's band are untouched."""
    pytest.importorskip("shapely")
    from flats.ingest.quadfit import share_band

    seen = 0
    for layer_id, layer in corpus.layers.items():
        for zone, zr in layer.zones.items():
            if BAND not in zr.values or layer_id == MIL:
                continue
            got = corpus.resolve(layer_id, zone, ())
            assert share_band(got, _edges(corner=True)) == share_band(got, _edges(corner=False))
            assert share_band(got, _edges(corner=True)) == share_band(got)
            seen += 1
    assert seen


# --- the screen ---------------------------------------------------------------


def _screen(corpus: RuleSet, drawn: tuple[float, ...] | None):
    from flats.designs.model import load_catalog
    from flats.fit.rectangle import Fit
    from flats.score.screen import LotFacts, screen
    from flats.score.slack import SlackPolicy

    design = load_catalog().latest("pod56x36")
    return screen(
        corpus.resolve(MIL, "R-MD", ()),
        LotFacts(
            lot_sqft=12000,
            frontage_ft=100.0,
            lot_width_ft=100.0,
            street_lines_ft=(100.0,),
            building_frontage_pct=drawn,
        ),
        design,
        Fit(fits=True, width_ft=56.0, depth_ft=36.0, best_depth_ft=80.0, slack_ft=44.0, across_ft=80.0),
        policy=SlackPolicy(tolerance={"fit_ft": 0.5}),
    )


def test_a_drawn_share_over_half_passes_the_one_lot_plan(corpus: RuleSet) -> None:
    from flats.score.screen import BUILDING_SHARE

    result = _screen(corpus, (62.0,))
    assert BUILDING_SHARE not in result.unchecked
    check = next(c for c in result.checks if c.check == BUILDING_SHARE)
    assert check.verdict.value == "pass"


def test_a_drawn_share_under_half_is_held_never_red(corpus: RuleSet) -> None:
    from flats.score.screen import BUILDING_SHARE

    result = _screen(corpus, (40.0,))
    assert BUILDING_SHARE in result.unchecked
    assert all(c.check != BUILDING_SHARE for c in result.checks)
