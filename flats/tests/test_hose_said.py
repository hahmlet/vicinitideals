"""The reason printed on a lot only the fire hose keeps RED (rel33 reading L,
cause 4)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from flats.ingest import quadfit
from flats.score import flags as flag_plan
from flats.score.screen import Triage
from flats.tests.test_known_plan import _red, green  # noqa: F401

pytestmark = pytest.mark.unit


def _missing(s, *checks):
    """``s`` RED on ``checks``."""
    red = _red(s)
    binds = tuple(dataclasses.replace(red.signed.binds[0], check=c) for c in checks)

    def of(x):
        return dataclasses.replace(x, binds=binds)

    return dataclasses.replace(red, screening=of(red.screening), signed=of(red.signed))


def test_a_lot_whose_parallel_stalls_fit_and_only_the_hose_stops_names_the_hose(green, monkeypatch) -> None:  # noqa: F811
    """1N2E20BD  -04700: "does not fit", where the court with parallel stalls fits 295 ft of hose off."""
    monkeypatch.setattr(quadfit, "parallel_court_drawn", lambda s: True)
    no_room, hose = _missing(green, "fit_ft"), _missing(green, "fire_access_ft")
    kept = quadfit.parallel_court_kept(no_room, hose)
    assert kept.signed is no_room.signed and kept.hose_alone is hose  # the search goes on as it did
    said = quadfit.hose_said(kept)
    assert said is hose and said.signed.colour is flag_plan.Colour.red

    # A plan that misses something besides the hose says nothing of it, nor is one kept beside an answer not RED.
    both = _missing(green, "fire_access_ft", "coverage_pct")
    assert quadfit.parallel_court_kept(no_room, both) is no_room
    assert quadfit.parallel_court_kept(green, hose) is green


def test_a_miss_both_plans_share_does_not_hide_the_hose(green, monkeypatch) -> None:  # noqa: F811
    """1S3E07BA  -05400: both miss the side yard's share too, the hose is what the standing plan adds."""
    monkeypatch.setattr(quadfit, "parallel_court_drawn", lambda s: True)
    no_room, hose = _missing(green, "fit_ft", "coverage_pct"), _missing(green, "coverage_pct", "fire_access_ft")
    assert quadfit.hose_said(quadfit.parallel_court_kept(no_room, hose)) is hose


def test_the_hose_is_said_where_the_plain_view_is_yellow_on_both(green) -> None:  # noqa: F811
    """1N2E20BD  -04700: RED as signed, YELLOW on the plain view, as most RED lots are. One better there is not said."""
    no_room, hose = _missing(green, "fit_ft"), _missing(green, "fire_access_ft")
    yellow = dataclasses.replace(green.screening, triage=Triage.yellow)
    assert yellow.colour is flag_plan.Colour.yellow
    said = dataclasses.replace(hose, screening=yellow)
    plan = dataclasses.replace(no_room, screening=yellow, hose_alone=said)
    assert quadfit.hose_said(plan) is said
    plan = dataclasses.replace(no_room, hose_alone=said)
    assert quadfit.hose_said(plan) is plan


def test_the_hose_is_never_said_of_a_lot_that_is_not_red_for_room(green) -> None:  # noqa: F811
    hose = _missing(green, "fire_access_ft")
    for s in (dataclasses.replace(green, hose_alone=hose), dataclasses.replace(_missing(green, "coverage_pct"), hose_alone=hose)):
        assert quadfit.hose_said(s) is s
    # And what is said is RED, whatever it is given.
    s = dataclasses.replace(_missing(green, "fit_ft"), hose_alone=green)
    assert quadfit.hose_said(s) is s


def test_a_note_on_density_is_not_the_reason_of_a_red_lot() -> None:
    def plan(*binding, counted):
        checks = tuple(SimpleNamespace(check=c) for c in binding)
        return SimpleNamespace(
            screening=SimpleNamespace(head=binding[0] if binding else None, binding=checks),
            signed=SimpleNamespace(binds=tuple(SimpleNamespace(check=c) for c in counted)),
        )

    assert quadfit._head(plan("min_density_du_per_acre", "fire_access_ft", counted=["fire_access_ft"])) == "fire_access_ft"
    assert quadfit._head(plan("fit_ft", "fire_access_ft", counted=["fire_access_ft", "fit_ft"])) == "fit_ft"
    assert quadfit._head(plan("fit_ft", counted=["fire_access_ft"])) == "fire_access_ft"  # 1S2E20DC  -00300
    assert quadfit._head(plan("min_density_du_per_acre", counted=[])) == "min_density_du_per_acre"
    assert quadfit._head(plan(counted=[])) is None
