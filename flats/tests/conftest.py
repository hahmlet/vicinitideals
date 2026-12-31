"""Shared set-up for the FLATS suite.

**The car is not asked about a court outside ``test_turns.py``.** Since
2026-10-02 a lane-fed rear court is given the room a car needs to use every
stall (:func:`flats.score.turns.fixes`: on the design's own court an aisle
4 ft deeper, or the 13 ft dead end). The suite's other tests pin their own
mechanism -- open space, the paving cap, the outdoor square, the floor of
stalls -- on lots drawn to the foot around the court as it stood before, and a shape only a test's stub
rules produce is one the ledger does not hold, which would leave every such
court unchecked. So here every court needs no room; ``test_turns.py``
charges the real room, from the real ledger.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Iterator

import pytest

from flats.encode.qualified import Qualified, qualified
from flats.ingest import street_width
from flats.provenance.store import STORE_ROOT, frozen
from flats.score import paper
from flats.score.turns import AS_DRAWN
from flats.tests import corpus_memo

corpus_memo.install()
corpus_memo.install_batches()

_CONFIG = Path(__file__).resolve().parents[1] / "config"


def pytest_configure(config: pytest.Config) -> None:
    corpus_memo.open_shared(config)


@pytest.fixture(scope="session", autouse=True)
def _census_remembered() -> Iterator[None]:
    with corpus_memo.census_remembered():
        yield


@pytest.fixture(autouse=True)
def _no_standing_lot_times(monkeypatch: pytest.MonkeyPatch) -> None:
    # A machine whose shell names the standing lot times (FOLLOWUPS 286) must not
    # have a test's fake lots folded into the real table.
    monkeypatch.delenv("FLATS_LOT_TIMES", raising=False)


@pytest.fixture(autouse=True)
def _courts_as_drawn(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.module.__name__.endswith("test_turns"):
        return
    monkeypatch.setattr(paper, "fixes", lambda shape: (AS_DRAWN,))


@pytest.fixture(autouse=True)
def _streets_not_asked(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """The assign step stops on a GREEN lot in a run that names no street map, as the suite's
    small runs do: only that check's own tests ask how wide a street is."""
    if not request.module.__name__.endswith("test_street_width"):
        monkeypatch.setattr(street_width, "load_rules", lambda: SimpleNamespace(hold=False))


@pytest.fixture(scope="session")
def qualified_rows(_census_remembered: None) -> Callable[[], tuple[Qualified, ...]]:
    """The corpus-wide footnote census, taken once per test run.

    Asked for again after any file it reads has changed (the store, the rulings, the rule
    files, how documents are cut): its key is the state of all of them on disk at the call.
    """

    def census() -> tuple[Qualified, ...]:
        with frozen():
            return tuple(qualified())

    def read() -> tuple[Qualified, ...]:
        inputs = corpus_memo.tree(STORE_ROOT, _CONFIG)
        return corpus_memo.shared("qualified", (inputs,), census)

    return read
