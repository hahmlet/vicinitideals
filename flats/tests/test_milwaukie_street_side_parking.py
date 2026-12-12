"""Milwaukie's cap on parking in a corner lot's street side yard (oldcards-clack,
2026-12-04).

MMC 19.607.1.D.2: "Uncovered parking spaces and maneuvering areas cannot exceed
30% of the required street side yard area"
(or/clackamas/milwaukie/19.607/19.607.1.txt#L69). The subsection reaches
quadplexes (#L4); D's own exclusion sends townhouses to 19.505.5 (#L61), so
the four unit lots are not asked. The screen measures it as it does Portland's
20 percent (``side_street_yard_vehicle_share``): the new-cards lane flagged it
as a possible false GREEN on corner lots.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

pytestmark = pytest.mark.unit

MIL = "or/clackamas/milwaukie"
FIELD = "parking_side_street_yard_max_pct"
STORE = Path(__file__).resolve().parents[2] / "flats" / "provenance" / "docs"


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules())


@pytest.mark.parametrize("zone", ["R-MD", "R-HD"])
def test_the_one_lot_quadplex_is_held_to_30_percent(corpus: RuleSet, zone: str) -> None:
    assert corpus.resolve(MIL, zone, ()).get(FIELD) == 30


@pytest.mark.parametrize("zone", ["R-MD", "R-HD", "DMU"])
def test_townhouses_on_unit_lots_are_not_asked(corpus: RuleSet, zone: str) -> None:
    assert corpus.resolve(MIL, zone, ("unit_lots",)).get(FIELD) is None


def test_the_quote_is_the_printed_cap_its_reach_and_its_exclusion(corpus: RuleSet) -> None:
    value = corpus.layers[MIL].defaults[FIELD]
    path, spans = value.prov.quote.split("#")
    lines = (STORE / path).read_text(encoding="utf-8").splitlines()
    said = {int(s.lstrip("L")): lines[int(s.lstrip("L")) - 1] for s in spans.split(",")}
    assert "quadplexes" in said[4]
    assert "nor to townhouses" in said[61]
    assert "cannot exceed 30% of the required street side yard area" in said[69]


# --- 19.505.3.D.5.c-d: half the frontage filled by building ----------------
#
# "at least 50% of a site's street frontage, excluding driveways, shall be
# occupied by buildings that are located no further than 10 ft from the
# required setback line" (19.505/19.505.3.txt#L172; 20 ft on an arterial,
# #L173). The share is held as printed, and since clack-gaps-1204 the band too:
# 10 ft past the zone's front setback (`offset_from`), which the loader adds up.
# The tests of the band itself are in test_offset_from.py.


@pytest.mark.parametrize("zone", ["R-MD", "R-HD"])
def test_the_one_lot_quadplex_owes_half_its_frontage_less_the_drive(corpus: RuleSet, zone: str) -> None:
    got = corpus.resolve(MIL, zone, ())
    assert got.get("building_frontage_min_pct") == 50
    assert got.get("building_frontage_less_drive") is True
    assert got.get("building_frontage_band_ft") == 30
    assert got.get("setback_front_max_ft") is None


@pytest.mark.parametrize("zone", ["R-MD", "R-HD"])
def test_rowhouses_on_their_own_lots_are_exempt_from_the_share(corpus: RuleSet, zone: str) -> None:
    got = corpus.resolve(MIL, zone, ("unit_lots",))
    assert got.get("building_frontage_min_pct") is None


def test_with_no_drawn_share_the_share_is_held_never_passed(corpus: RuleSet) -> None:
    from flats.designs.model import load_catalog
    from flats.fit.rectangle import Fit
    from flats.score.screen import BUILDING_SHARE, LotFacts, screen
    from flats.score.slack import SlackPolicy

    design = load_catalog().latest("pod56x36")
    zone = corpus.resolve(MIL, "R-MD", ())
    result = screen(
        zone,
        LotFacts(lot_sqft=12000, frontage_ft=100.0, lot_width_ft=100.0, street_lines_ft=(100.0,)),
        design,
        Fit(fits=True, width_ft=56.0, depth_ft=36.0, best_depth_ft=80.0, slack_ft=44.0, across_ft=80.0),
        policy=SlackPolicy(tolerance={"fit_ft": 0.5}),
    )
    assert BUILDING_SHARE in result.unchecked
    assert all(c.check != BUILDING_SHARE for c in result.checks)


def test_the_share_quote_is_the_printed_sentence(corpus: RuleSet) -> None:
    value = corpus.layers[MIL].defaults["building_frontage_min_pct"]
    path, _ = value.prov.quote.split("#")
    lines = (STORE / path).read_text(encoding="utf-8").splitlines()
    assert "at least 50% of a site's street frontage, excluding driveways" in lines[171]
    assert "no further than 20 ft from the required setback line" in lines[172]
    assert "3 or more dwelling units on a single lot" in lines[39]
    assert "rowhouses on their own lots" in lines[40]
