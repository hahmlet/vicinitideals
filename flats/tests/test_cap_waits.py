"""A lot held or RED on the parking's share of a street is screened once more
with that check waiting, and only a better colour is taken
(:mod:`flats.ingest.cap_waits`, FOLLOWUPS 577)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace
from typing import Any

import pytest

from flats.fit.searches import Searches
from flats.ingest import cap_waits
from flats.score.flags import Colour

pytestmark = pytest.mark.unit

SHARE, STEPS = "parking_frontage_share", "foundation_steps_cap"


@dataclasses.dataclass(frozen=True)
class Lot:
    searches: Searches = dataclasses.field(default_factory=Searches)
    second: Any = None


def said(colour: str, *checks: str, flags: tuple[str, ...] = (), forms: dict[str, tuple[str, ...]] | None = None) -> Any:
    return SimpleNamespace(
        design=SimpleNamespace(key="quad"),
        signed=SimpleNamespace(
            colour=Colour(colour), binds=[SimpleNamespace(check=c) for c in checks],
            flags=[SimpleNamespace(code=f) for f in flags],
        ),
        forms={k: {"binds": [{"check": c} for c in v]} for k, v in (forms or {}).items()} | {"works_as": "neither"},
    )


@pytest.mark.parametrize(
    ("answer", "streets", "asked"),
    [
        # A GREEN is never screened again, whatever it carries.
        (said("green"), 2, False),
        (said("green", flags=("PARKING-FRONTAGE-LANE",)), 2, False),
        # RED on the cap, on one street or more.
        (said("red", SHARE), 1, True),
        (said("red", "parking_frontage_width"), 2, True),
        # On the steps of the plan tried after the cap refused the first.
        (said("red", STEPS), 2, True),
        (said("red", STEPS), 1, False),
        # A zone with no such cap.
        (said("red", STEPS), 0, False),
        (said("red", STEPS, "fit_ft"), 2, False),
        # Something no layout answers, in the form shown or in both.
        (said("red", SHARE, "min_lot_area_sqft"), 2, False),
        (said("red", "fit_ft"), 2, False),
        (said("red", "use", SHARE, forms={"apartment": ("use", SHARE), "townhomes": (SHARE,)}), 1, True),
        (said("red", "use", SHARE, forms={"apartment": ("use", SHARE), "townhomes": ("max_lot_depth_ratio",)}), 2, False),
        # Held on a layout left untried, or on the lane of its drive.
        (said("yellow", flags=("MEASURE-PARKING-LAYOUT",)), 1, True),
        (said("yellow", flags=("PARKING-FRONTAGE-LANE",)), 1, True),
        (said("yellow", flags=("FIRE-NO-DATA",)), 2, False),
    ],
)
def test_only_a_lot_another_layout_may_better_is_asked(answer, streets, asked) -> None:
    assert cap_waits.worth_trying(answer, streets) is asked


@pytest.mark.parametrize(
    ("first", "then", "taken"),
    [("red", "yellow", True), ("red", "green", True), ("yellow", "green", True), ("yellow", "yellow", False),
     ("yellow", "red", False), ("red", "red", False), ("red", None, False)],
)
def test_the_second_screen_is_taken_only_where_better(first, then, taken) -> None:
    flags = ("MEASURE-PARKING-LAYOUT",) if first == "yellow" else ()
    was, found = said(first, SHARE, flags=flags), None if then is None else said(then)
    lot, seen = Lot(second=Lot()), []

    def again(here: Any, design: Any) -> Any:
        seen.append((here, design, cap_waits.on()))
        return found

    got = cap_waits.checked(lot, [was.design], [was], again=again, streets=lambda s: 1)
    assert got == [found if taken else was]
    ((here, design, on),) = seen
    assert on and design is was.design
    # On searches of its own, in each reading of the lot.
    assert here.searches is not lot.searches and here.second.searches is not lot.second.searches
    # And over with, whatever it found.
    assert not cap_waits.on()


def test_a_lot_the_drive_brought_in_line_left_yellow_is_still_asked() -> None:
    """RED on the share, YELLOW with its drive nearer its parking (FOLLOWUPS
    575): another layout may be GREEN, and is looked for as if it were RED."""
    was, now, found = said("red", SHARE), said("yellow", flags=("FIRE-NO-DATA",)), said("green")

    def asked(first: list[Any], now: Any = now, found: Any = found) -> Any:
        return cap_waits.checked(
            Lot(), [was.design], [now], first=first, again=lambda *_: found, streets=lambda s: 1,
        )[0]

    assert asked([was]) is found
    assert asked([was], found=said("yellow")) is now
    assert asked([]) is now and asked([said("red", "fit_ft")]) is now and asked([said("yellow")]) is now
    kept = said("green")
    assert asked([was], now=kept) is kept


def test_a_green_is_handed_back_as_it_is() -> None:
    def never(*_: Any) -> Any:
        raise AssertionError("a GREEN was screened again")

    was = said("green")
    assert cap_waits.checked(Lot(), [was.design], [was], again=never, streets=lambda s: 3)[0] is was
