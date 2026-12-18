"""The lot facing the top of a T outside Portland (lane ttops-outside-pdx,
coordinator 2026-12-11).

Steph's Portland ruling 2026-12-09-pdx-t-across-let-through ("Let them
through": the lot facing the top of a T has no corner of its own there) is
carried by analogy only to codes that measure from a point on the lot's own
side of the street: Hillsboro's Point A (DCS Figure 230.6), Oregon City's
street corner "on the same side of the road" (OCMC 16.12.035 A.3) and
Beaverton's plex zones, "from property lines" (BDC Table 60.05.60.2 S12).
Codes that measure from the side street itself (Gresham's curb return,
Beaverton's EDM face of curb, West Linn's and Gladstone's right-of-way line,
Fairview's street intersections) were asked of Steph, who answered
2026-12-11 "Yes, let them through". Codes that count accesses on both sides
of the road (Clackamas County, Sherwood) keep the junction.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from shapely.geometry import LineString

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import build
from flats.provenance.store import ProvenanceStore
from flats.tests.test_portland_driveway_corner import _edges
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

HILLSBORO = "or/washington/hillsboro"
OREGON_CITY = "or/clackamas/oregon-city"
BEAVERTON = "or/washington/beaverton"
PORTLAND = "or/multnomah/portland"

CARRIED = {
    HILLSBORO: "2026-12-11-hillsboro-t-across-let-through",
    OREGON_CITY: "2026-12-11-oregon-city-t-across-let-through",
}
BEAVERTON_PLEX = "2026-12-11-beaverton-plex-t-across-let-through"
GRESHAM = "or/multnomah/gresham"
RULED = {
    BEAVERTON: "2026-12-11-beaverton-t-across-let-through",
    GRESHAM: "2026-12-11-gresham-t-across-let-through",
    "or/clackamas/west-linn": "2026-12-11-west-linn-t-across-let-through",
    "or/clackamas/gladstone": "2026-12-11-gladstone-t-across-let-through",
    "or/multnomah/fairview": "2026-12-11-fairview-t-across-let-through",
}
HELD = ("or/clackamas/_unincorporated", "or/washington/sherwood")


def _rules(layer: str, zone: str | None = None) -> ds.SpacingRules:
    rules = ds.rules_for(layer)
    assert rules is not None
    return rules.for_zone(zone)


def _t_lot(layer: str, zone: str | None, *, release: bool, stem_north: bool = False) -> tuple[str, str]:
    """A 100 ft lot fronting a local through street 20 ft south of it, a
    local stem meeting that street from the south at the frontage's middle
    (as test_portland_driveway_corner._t_lot), read by ``layer``'s rules."""
    rules = _rules(layer, zone)
    if not release:
        rules = replace(rules, across_t=None)
    spec = ds.spec_of(rules.map)
    assert spec is not None
    local = min(spec.rank, key=lambda c: spec.rank[c])
    front = LineString(((X0 - 600, Y0 - 20), (X0 + 700, Y0 - 20)))
    stem = LineString(((X0 + 50, Y0 - 20), (X0 + 50, Y0 - 400)))
    lines = [front, stem]
    if stem_north:  # the side street runs on north: a crossing, not a T
        lines.append(LineString(((X0 + 50, Y0 - 20), (X0 + 50, Y0 + 400))))
    names = ["MAIN ST", "30TH AVE", "30TH AVE"][: len(lines)]
    network = StreetNetwork.build(lines, names)
    cmap = build(
        [layer], lines, [""] * len(lines), names, lines, names, [1500] * len(lines),
        [spec.rank[local]] * len(lines), key=rules.map or "",
    )
    county = None
    if rules.county_roads is not None:
        # A city reading county roads too (Gladstone since FOLLOWUPS 263 D9):
        # the county's map, drawing no road near the lot.
        county_rules = ds.rules_for(rules.county_roads.rules_of)
        far = LineString(((X0 + 5000, Y0), (X0 + 5100, Y0)))
        county = build(
            [rules.county_roads.rules_of], [far], [""], ["FAR RD"], lines, names, [1500] * len(lines), [0],
            key=county_rules.map or "", access=False,
        )
    return ds.read_lot(_edges(100.0), [0.0], network, cmap, rules, county_map=county)


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


def test_only_codes_measuring_from_the_lots_own_side_carry_the_release() -> None:
    rules = ds.load_rules()
    have = {k: r.across_t.ruling for k, r in rules.items() if r.across_t is not None}
    assert have == {**CARRIED, **RULED, PORTLAND: "2026-12-09-pdx-t-across-let-through"}
    assert not set(HELD) & set(have)
    relief = {k: r.zone_relief.across_t.ruling for k, r in rules.items()
              if r.zone_relief is not None and r.zone_relief.across_t is not None}
    assert relief == {BEAVERTON: BEAVERTON_PLEX}


@pytest.mark.parametrize("layer", sorted(CARRIED))
def test_each_release_quotes_the_words_that_put_the_point_on_the_lots_side(layer: str) -> None:
    across = _rules(layer).across_t
    assert across is not None
    assert across.words in _text(across.quote)
    assert "coordinator call" in across.cite and "2026-12-09" in across.cite


@pytest.mark.parametrize("layer", sorted(RULED))
def test_each_steph_release_quotes_the_side_street_measure_it_overrides(layer: str) -> None:
    across = _rules(layer).across_t
    assert across is not None and across.ruling == RULED[layer]
    assert across.words in _text(across.quote)
    assert "Steph 2026-12-11" in across.cite


def test_hillsboro_and_oregon_city_print_what_the_release_rests_on() -> None:
    hb = _text(f"{HILLSBORO}/dcs.230.6.driveways.txt#L28-L34")
    assert "from the point of intersection (Point A) of right-of-way lines at intersection with Local Road" in hb
    oc = _text(f"{OREGON_CITY}/16.12/16.12.035.txt#L21")
    # The stored text keeps the PDF's soft hyphen inside "intersection".
    assert "measured along the right-of-way from the edge of the in" in oc
    assert "(on the same side of the road" in oc


def test_beavertons_release_is_its_plex_zones_only() -> None:
    plex = _rules(BEAVERTON, "RMC").across_t
    assert plex is not None and plex.ruling == BEAVERTON_PLEX
    assert plex.words in _text(plex.quote)
    for zone in ("RMA", "RMB", "RMC", "CM-RM"):
        assert _rules(BEAVERTON, zone).across_t == plex
    # Beaverton's other zones: Steph 2026-12-11, on the EDM's own words.
    assert _rules(BEAVERTON, "SC-HDR").across_t.ruling == RULED[BEAVERTON]  # type: ignore[union-attr]
    assert _rules(BEAVERTON).across_t.ruling == RULED[BEAVERTON]  # type: ignore[union-attr]
    # The quote the release rests on is listed with the entry's.
    assert plex.quote in {q for q, _, _ in ds.rules_for(BEAVERTON).quotes()}


@pytest.mark.parametrize(
    ("layer", "zone", "ruling"),
    [
        (HILLSBORO, "R-7", CARRIED[HILLSBORO]),
        (OREGON_CITY, "R-8", CARRIED[OREGON_CITY]),
        (BEAVERTON, "RMC", BEAVERTON_PLEX),
        (BEAVERTON, "SC-HDR", RULED[BEAVERTON]),
        (GRESHAM, "LDR-7", RULED[GRESHAM]),
        ("or/clackamas/west-linn", "R-10", RULED["or/clackamas/west-linn"]),
        ("or/clackamas/gladstone", "R7.2", RULED["or/clackamas/gladstone"]),
        ("or/multnomah/fairview", "R-6", RULED["or/multnomah/fairview"]),
    ],
)
def test_a_lot_facing_the_top_of_a_t_is_not_spaced_from_the_stem(layer: str, zone: str, ruling: str) -> None:
    before, _ = _t_lot(layer, zone, release=False)
    assert before != ds.CLEAR
    answer, why = _t_lot(layer, zone, release=True)
    assert answer == ds.CLEAR, why
    assert "meeting from across" in why and ruling in why


@pytest.mark.parametrize(
    ("layer", "zone"),
    [(HILLSBORO, "R-7"), (OREGON_CITY, "R-8"), (BEAVERTON, "RMC"), (GRESHAM, "LDR-7"), (BEAVERTON, "SC-HDR")],
)
def test_a_crossing_is_still_a_corner(layer: str, zone: str) -> None:
    assert _t_lot(layer, zone, release=True, stem_north=True)[0] != ds.CLEAR


@pytest.mark.parametrize("layer", HELD)
def test_codes_counting_both_sides_of_the_road_keep_the_junction(layer: str) -> None:
    """Clackamas County and Sherwood count accesses on both sides of the
    road in their own words: not carried, and not asked of Steph."""
    rules = ds.rules_for(layer)
    assert rules is not None and rules.across_t is None


def test_the_register_holds_the_calls_as_coordinator_calls() -> None:
    path = Path(__file__).resolve().parents[1] / "config" / "rulings.yaml"
    entries = {e["id"]: e for e in yaml.safe_load(path.read_text(encoding="utf-8"))}
    for rid in [*CARRIED.values(), BEAVERTON_PLEX,
                "2026-12-11-clackamas-county-t-across-held", "2026-12-11-sherwood-t-across-held"]:
        e = entries[rid]
        assert str(e["date"]) == "2026-12-11"
        assert e["ruling"].startswith("COORDINATOR CALL, not a Steph ruling")
        assert e["source"].startswith("coordinator call 2026-12-11")
    for layer, rid in RULED.items():
        e = entries[rid]
        assert str(e["date"]) == "2026-12-11"
        assert e["source"] == "Steph 2026-12-11 (question tool)"
        assert "Yes, let them through" in e["ruling"] and "COORDINATOR CALL" not in e["ruling"]
        assert e["scope"]["city"] == layer.rsplit("/", 1)[1]
    assert entries[BEAVERTON_PLEX]["scope"]["zones"] == ["RMA", "RMB", "RMC", "CM-RM"]
    # The two held by their own words quote them.
    assert "both sides of the roadway" in _text("or/clackamas/_unincorporated/roadway.220.txt#L27-L29")
    assert "on both sides of the road" in _text("or/washington/sherwood/16.106/16.106.040.txt#L67")
