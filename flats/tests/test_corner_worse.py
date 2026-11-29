"""`front_lot_line_corner: worse` -- both streets tried, the WORSE kept.

FOLLOWUPS 232 (2026-11-29). Where the code names the front by what the
screen does not hold, each street is tried as the front and the worse
answer kept -- never better than any one reading, where an owner's choice
keeps the better. Tualatin (31.060 against Table 40.300) and Canby
(16.04.320) read `worse` until Steph ruled both `shortest` on 2026-11-29
(rulings.yaml 2026-11-29-tualatin-corner-front-shortest and
-canby-corner-front-shortest); Canby's R-1.5 rules still serve the
worse-front lot below, with the rule patched.
"""

from __future__ import annotations

import json

import pytest
import shapely

from flats.encode.load import load_trusted
from flats.geom.corner import WORSE, front_bearings
from flats.ingest import quadfit as qf
from flats.ingest.quadfit import _front_rank, lot_from_row, screen_lot
from flats.provenance.store import ProvenanceStore
from flats.rules.fields import FIELDS
from flats.score import relief, slack
from flats.tests.test_corner import corner_lot
from flats.tests.test_quadfit_bridge import X0, Y0, pod, row

pytestmark = pytest.mark.unit

CANBY = "or/clackamas/canby"
TUALATIN = "or/clackamas/tualatin"


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


def test_worse_offers_both_streets_even_where_one_is_shorter() -> None:
    assert front_bearings(corner_lot(), "shortest") == (0.0,)
    assert set(front_bearings(corner_lot(), WORSE)) == {0.0, 90.0}
    assert WORSE in FIELDS["front_lot_line_corner"].choices


def test_canby_and_tualatin_read_shortest_on_steph_ruling(corpus) -> None:
    canby = corpus.layers[CANBY].defaults["front_lot_line_corner"]
    assert canby.value == "shortest"
    assert "2026-11-29-canby-corner-front-shortest" in canby.prov.cite
    text = _text(canby.prov.quote)
    assert "If no such use or structure exists" in text
    assert "the street side having the shorter length" in text
    tualatin = corpus.layers[TUALATIN].defaults["front_lot_line_corner"]
    assert tualatin.value == "shortest"
    assert "2026-11-29-tualatin-corner-front-shortest" in tualatin.prov.cite
    assert "the shortest of the lot lines is the front lot line" in _text(tualatin.prov.quote)


def _canby_corner(width: float, depth: float) -> dict[str, object]:
    edges = [
        [X0, Y0, X0 + width, Y0, "F"],
        [X0 + width, Y0, X0 + width, Y0 + depth, "R"],
        [X0 + width, Y0 + depth, X0, Y0 + depth, "R"],
        [X0, Y0 + depth, X0, Y0, "F"],
    ]
    lot = shapely.to_wkb(shapely.box(X0, Y0, X0 + width, Y0 + depth))
    return row(
        jurisdiction="canby", zone="R-1.5", tier="B", edges_json=json.dumps(edges),
        front_bearings_json="[90.0, 0.0]", frontage_ft=width + depth, area_sqft=width * depth,
        lot_width_ft=width, lot_depth_ft=depth, lot_wkb=lot, wkb=lot,
    )


def test_a_canby_corner_lot_keeps_the_worse_front(corpus, policies, monkeypatch) -> None:
    """A 100 x 180 R-1.5 corner lot: fronting the 100 ft south street it
    fits; fronting the 180 ft west street it does not. Under `worse` the
    worse is kept where the owner's choice kept the better."""

    def screened():
        lot = lot_from_row(_canby_corner(100.0, 180.0), corpus.layers)
        (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
        return s

    monkeypatch.setattr(qf, "front_lot_line_rule", lambda got: WORSE)
    worse = screened()
    monkeypatch.setattr(qf, "front_lot_line_rule", lambda got: "owner")
    better = screened()
    assert {worse.front_deg, better.front_deg} == {0.0, 90.0}
    assert _front_rank(worse) > _front_rank(better)
    assert worse.signed.colour.value == "red"
    assert better.signed.colour.value != "red"
