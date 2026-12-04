"""`front_lot_line_corner: entrance` -- the front is the street the building
faces, so a plan's doors face the street it took as the front.

FOLLOWUPS 233 (2026-11-29). Where the code makes a corner lot's front the
street the building faces -- Fairview 19.13 (the main building entrance),
Milwaukie 19.201.3 ("the street on which the existing or contemplated
development will face") -- the screen tried each street as the front but let
the doors face ANY street the lot touches, so a plan could be judged on
street A's yards with its doors on street B, which those codes then make
the front. Each plan now binds the door face to the street it took as the
front (:func:`flats.geom.corner.entrance_doors`). Where the owner designates
the front free of the doors (Beaverton, Gladstone, Happy Valley, Sandy,
Troutdale) nothing changes.

Canby 16.04.320 ("which the principal use or structure is facing") read
`entrance` until Steph ruled it `shortest` on 2026-11-29 (a new fourplex is a
lot where "no such use or structure exists"). Its R-1.5 lot still serves the
screen tests below, with its corner rule set back to `entrance` for the
module (:func:`canby_reads_entrance`), so the door tie is proved on the same
yards it was built against.
"""

from __future__ import annotations

import copy

import pytest

from flats.designs.model import Orientation, load_catalog
from flats.encode.load import load_trusted
from flats.fit.angles import normalize
from flats.geom.corner import ENTRANCE, WORSE, entrance_doors
from flats.geom.edges import bearing_delta
from flats.ingest import quadfit as qf
from flats.ingest.quadfit import _front_rank, lot_from_row, screen_lot
from flats.provenance.store import ProvenanceStore
from flats.rules.fields import FIELDS
from flats.score import relief, slack
from flats.tests.test_corner_worse import _canby_corner
from flats.tests.test_quadfit_bridge import pod

pytestmark = pytest.mark.unit

POD = load_catalog().latest("pod80x25")
SIDE_DOOR = "ENTRANCE-SIDE-DOOR"


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


def _door_dir(s) -> float:
    """The direction the drawn door face (the pod's 80 ft side) runs."""
    turn = 0.0 if s.fit.orientation is Orientation.width_facing else 90.0
    return normalize(s.fit.angle_deg + turn)


def _codes(s) -> set[str]:
    return {f.code for f in s.signed.flags}


# --- the binding --------------------------------------------------------------


def test_only_entrance_with_a_named_front_binds_the_doors() -> None:
    for rule in ("owner", "shortest", "both", "depth", WORSE, None):
        assert entrance_doors(rule, 0.0, (0.0, 90.0), (0.0, 90.0), None) is None
    assert entrance_doors(ENTRANCE, None, (0.0, 90.0), (0.0, 90.0), None) is None
    assert ENTRANCE in FIELDS["front_lot_line_corner"].choices


def test_the_doors_face_only_the_front_street() -> None:
    # The front street's own lines (within 20 degrees), never the other's.
    bearings, tol = entrance_doors(ENTRANCE, 0.0, (0.0, 90.0, 12.0), (0.0, 90.0), 0.0)
    assert bearings == (0.0, 12.0)
    assert tol == 0.0
    bearings, _ = entrance_doors(ENTRANCE, 90.0, (0.0, 90.0), (0.0, 90.0), 0.0)
    assert bearings == (90.0,)


def test_the_code_angle_binds_where_an_entrance_standard_does() -> None:
    assert entrance_doors(ENTRANCE, 0.0, (0.0, 90.0), (0.0, 90.0), 45.0)[1] == 45.0


def test_with_no_entrance_standard_the_face_nearer_the_front_faces_it() -> None:
    # Square corner: 45 degrees; a 60 degree corner: 30.
    assert entrance_doors(ENTRANCE, 0.0, (0.0, 90.0), (0.0, 90.0), None)[1] == 45.0
    assert entrance_doors(ENTRANCE, 0.0, (0.0, 60.0), (0.0, 60.0), None)[1] == pytest.approx(30.0)


def test_a_front_with_no_door_line_binds_the_face_to_nothing() -> None:
    assert entrance_doors(ENTRANCE, 0.0, (90.0,), (0.0, 90.0), 0.0)[0] == ()


# --- each city's own words ------------------------------------------------------

TIED = {
    "or/clackamas/milwaukie": "the street on which the existing or contemplated development will face",
    "or/multnomah/fairview": "is determined by the location of the main building entrance",
}
FREE = {
    "or/washington/beaverton": "as determined by the applicant at the time of initial construction",
    "or/clackamas/gladstone": "may be designated by the property owner as the front lot line",
    "or/clackamas/happy-valley": "the applicant or property owner can choose which lot line is to be the front lot line",
    "or/clackamas/sandy": "the applicant or property owner can choose which lot line is to be the front",
    "or/multnomah/troutdale": "Front lot lines on corner lots may face either street",
}


@pytest.mark.parametrize("layer,words", sorted(TIED.items()))
def test_a_front_the_building_faces_reads_entrance(corpus, layer: str, words: str) -> None:
    got = corpus.layers[layer].defaults["front_lot_line_corner"]
    assert got.value == ENTRANCE
    assert words in _text(got.prov.quote)


@pytest.mark.parametrize("layer,words", sorted(FREE.items()))
def test_a_front_the_owner_designates_stays_owner(corpus, layer: str, words: str) -> None:
    got = corpus.layers[layer].defaults["front_lot_line_corner"]
    assert got.value == "owner"
    assert words in _text(got.prov.quote)


# --- the screen -----------------------------------------------------------------


@pytest.fixture(autouse=True)
def canby_reads_entrance(corpus, monkeypatch):
    """The screen tests' Canby lot, read as `entrance` (its pre-ruling value)."""
    defaults = corpus.layers["or/clackamas/canby"].defaults
    got = copy.copy(defaults["front_lot_line_corner"])
    object.__setattr__(got, "value", ENTRANCE)
    monkeypatch.setitem(defaults, "front_lot_line_corner", got)


def _screened(corpus, policies, width: float, depth: float, design=POD):
    lot = lot_from_row(_canby_corner(width, depth), corpus.layers)
    (s,) = screen_lot(lot, [design], rules=corpus, policy=policies[0], relief=policies[1], step_deg=15.0)
    return s


def test_a_plan_on_the_south_streets_yards_no_longer_passes_with_west_doors(
    corpus, policies, monkeypatch
) -> None:
    """A 96 x 200 Canby R-1.5 corner lot, screened with the south street
    (bearing 0) as the front. The pod's 80 ft door face does not fit along
    the 96 ft south street between its yards, so before the tie the plan
    stood it along the WEST street and cleared the entrance standard -- the
    doors facing the street 16.04.320 then makes the front, the plan cut on
    the other's yards. With the tie the street-facing fit misses and only
    the side-door search answers it, held out of GREEN."""
    monkeypatch.setattr(qf, "corner_fronts", lambda *a, **k: (0.0,))
    tied = _screened(corpus, policies, 96.0, 200.0)
    assert tied.rules.get("front_lot_line_corner") == ENTRANCE
    assert tied.front_deg == 0.0
    assert SIDE_DOOR in _codes(tied)

    monkeypatch.setattr(qf, "front_doors", lambda *a, **k: None)
    loose = _screened(corpus, policies, 96.0, 200.0)
    assert loose.front_deg == 0.0
    assert loose.fit.fits and loose.signed.colour.value != "red"
    assert SIDE_DOOR not in _codes(loose)
    assert bearing_delta(_door_dir(loose), 90.0) < 1e-6  # the west street


def test_with_both_fronts_the_winner_faces_the_front_it_took(corpus, policies, monkeypatch) -> None:
    tied = _screened(corpus, policies, 96.0, 200.0)
    assert tied.fit.fits and SIDE_DOOR not in _codes(tied)
    assert bearing_delta(_door_dir(tied), tied.front_deg) < 1e-6
    monkeypatch.setattr(qf, "front_doors", lambda *a, **k: None)
    loose = _screened(corpus, policies, 96.0, 200.0)
    # 2026-12-04 (rel17 round 3, clack-gaps-1204): before Canby's 50 ft doors-to-car
    # check (16.10.070, ACCESS-VEHICLE-TO-DOORS) the untied winner took the south
    # street's yards with the doors on the west. That plan now carries the doors-to-car
    # hold, so even untied the winner is the west front its doors face.
    assert loose.front_deg == 90.0 and bearing_delta(_door_dir(loose), 90.0) < 1e-6


def test_a_lot_whose_doors_already_face_its_front_is_unchanged(corpus, policies, monkeypatch) -> None:
    tied = _screened(corpus, policies, 92.0, 200.0)
    monkeypatch.setattr(qf, "front_doors", lambda *a, **k: None)
    loose = _screened(corpus, policies, 92.0, 200.0)
    assert bearing_delta(_door_dir(loose), loose.front_deg) < 1e-6
    assert (tied.signed.colour, tied.front_deg, tied.fit.angle_deg, tied.fit.orientation) == (
        loose.signed.colour, loose.front_deg, loose.fit.angle_deg, loose.fit.orientation,
    )
    assert tied.signed.reasons == loose.signed.reasons


def test_a_design_with_no_stated_door_face_keeps_the_worse_front(corpus, policies, monkeypatch) -> None:
    """The door face cannot be bound where the design does not state it: the
    worse front is kept, as `worse` keeps it."""
    entrance = _screened(corpus, policies, 100.0, 180.0, design=pod())
    assert pod().door_face is None
    monkeypatch.setattr(qf, "front_lot_line_rule", lambda got: WORSE)
    worse = _screened(corpus, policies, 100.0, 180.0, design=pod())
    assert (entrance.signed.colour, entrance.front_deg) == (worse.signed.colour, worse.front_deg)
    monkeypatch.setattr(qf, "front_lot_line_rule", lambda got: "owner")
    better = _screened(corpus, policies, 100.0, 180.0, design=pod())
    assert _front_rank(entrance) > _front_rank(better)
