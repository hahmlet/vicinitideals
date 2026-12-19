"""Canby equal corners carry CORNER-FRONT-PLANNER (coordinator call 2026-12-18).

Canby 16.04.320: "If the sides are of approximately equal length, the City
Planner may designate the lot front" (16.04/16.04.320.txt#L5). The screen
keeps the owner's-choice reading (each street tried, the one that fits kept)
and, under Steph's 2026-10-15 judgement-only rule, notes the planner's pick
without moving the colour (rulings.yaml 2026-12-18-canby-equal-corner-planner-flag).
"""

from __future__ import annotations

import pytest
import yaml

from flats.encode.load import load_trusted
from flats.ingest import quadfit as qf
from flats.ingest.quadfit import lot_from_row, screen_lot
from flats.provenance.store import ProvenanceStore
from flats.score import relief, slack
from flats.tests.test_corner_worse import _canby_corner
from flats.tests.test_quadfit_bridge import pod
from flats.tests.test_rulings_register import REGISTER

pytestmark = pytest.mark.unit

NOTE = "CORNER-FRONT-PLANNER"
WORDS = (
    "Canby: on an equal corner the City Planner may designate the front (16.04.320); "
    "the screen took the front that fits"
)


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


def _screen(corpus, policies, width: float, depth: float):
    lot = lot_from_row(_canby_corner(width, depth), corpus.layers)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return s


def _codes(x) -> set[str]:
    return {f.code for f in x.flags}


def test_the_code_line_and_the_call_are_held() -> None:
    text = " ".join(ProvenanceStore().quote("or/clackamas/canby/16.04/16.04.320.txt#L5").split())
    assert "the City Planner may designate the lot front" in text
    (entry,) = [
        e for e in yaml.safe_load(REGISTER.read_text(encoding="utf-8"))
        if e["id"] == "2026-12-18-canby-equal-corner-planner-flag"
    ]
    assert entry["scope"] == {"county": "clackamas", "city": "canby"}
    assert "COORDINATOR CALL" in entry["ruling"] and WORDS in entry["ruling"]
    assert "or/clackamas/canby" in qf.PLANNER_TIE_PLACES
    assert len(qf.PLANNER_TIE_PLACES) == 1, "Canby only: Multnomah's silence is left as it is"


def test_flag_type_and_plain_words_name_the_planner() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS
    from flats.score.flags import load_registry

    assert load_registry()[NOTE].description.startswith(WORDS)
    assert _REASON_WORDS["CORNER_TIE_PLANNER"].startswith(WORDS)


def test_an_equal_canby_corner_is_noted_and_keeps_its_colour(corpus, policies, monkeypatch) -> None:
    """180 x 180 R-1.5 corner: two equal street sides, the owner's choice
    tried, the note added; with the note switched off the colours match."""
    noted = _screen(corpus, policies, 180.0, 180.0)
    monkeypatch.setattr(qf, "PLANNER_TIE_PLACES", frozenset())
    plain = _screen(corpus, policies, 180.0, 180.0)
    assert (noted.signed.colour, noted.screening.colour) == (plain.signed.colour, plain.screening.colour)
    for x in (noted.signed, noted.screening):
        if x.colour.value != "red":
            assert NOTE in _codes(x)
            assert "CORNER_TIE_PLANNER" not in x.reasons
    assert NOTE not in _codes(plain.signed) | _codes(plain.screening)
    assert noted.signed.colour.value != "red", "the lot exercises the note"


def test_an_unequal_canby_corner_is_not_noted(corpus, policies) -> None:
    s = _screen(corpus, policies, 100.0, 180.0)
    assert NOTE not in _codes(s.signed) | _codes(s.screening)


def test_a_tie_elsewhere_is_not_noted(corpus, policies, monkeypatch) -> None:
    """The same equal corner read under another place's rules: no note."""
    monkeypatch.setattr(qf, "PLANNER_TIE_PLACES", frozenset({"or/clackamas/tualatin"}))
    s = _screen(corpus, policies, 180.0, 180.0)
    assert NOTE not in _codes(s.signed) | _codes(s.screening)
