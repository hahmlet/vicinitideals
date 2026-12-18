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
from typing import Callable

import pytest

from flats.encode.qualified import Qualified, qualified
from flats.score import paper
from flats.score.turns import AS_DRAWN

_FLATS_ROOT = Path(__file__).resolve().parents[1]
_QUALIFIED_INPUT_ROOTS = (
    _FLATS_ROOT / "corpus",
    _FLATS_ROOT / "config" / "footnotes",
    _FLATS_ROOT / "config" / "jurisdictions",
)


def _qualified_inputs_signature() -> tuple[int, int, int]:
    latest_mtime_ns = 0
    files = 0
    total_size = 0
    for root in _QUALIFIED_INPUT_ROOTS:
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            stat = path.stat()
            latest_mtime_ns = max(latest_mtime_ns, stat.st_mtime_ns)
            files += 1
            total_size += stat.st_size
    return latest_mtime_ns, files, total_size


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


@pytest.fixture(scope="session")
def qualified_rows() -> Callable[[], tuple[Qualified, ...]]:
    """Cache census rows for this pytest session, and invalidate on corpus writes."""
    cache_signature: tuple[int, int, int] | None = None
    cache_rows: tuple[Qualified, ...] = ()

    def read() -> tuple[Qualified, ...]:
        nonlocal cache_signature, cache_rows
        signature = _qualified_inputs_signature()
        if signature != cache_signature:
            cache_rows = tuple(qualified())
            cache_signature = signature
        return cache_rows

    return read
