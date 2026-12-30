"""A planted strip held off the lot lines never makes a placement RED
(rel19-fix; Beaverton's 6 ft curb, rulings.yaml
2026-12-10-beaverton-parking-curb-owed: "never RED").

The rel19 bound found 184 Beaverton lots RED on the steps' room, the six-step
cap or the drive's gap to a lot line, and 29 more whose building the strip
moved off a spot that passed (1N131CB01500: the same lot screened with no
strip stands exactly where live did). :func:`strip_waived` reads the plan
again only on a miss the fit's sums make; :func:`strip_held_checked` reads
the whole screen again on any placement-decided RED.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from flats.ingest import foundation_cap
from flats.ingest import quadfit as qf
from flats.score import flags as fp
from flats.score.screen import DRIVEWAY_LOT_LINE, Triage

pytestmark = pytest.mark.unit


@dataclasses.dataclass(frozen=True)
class _Facts:
    strip_waived: bool = False
    strip_drawn: bool = False
    stalls_assigned: bool = False


@dataclasses.dataclass(frozen=True)
class _Lot:
    facts: _Facts = _Facts()


class _Rules(dict):
    def get(self, name, default=None):  # noqa: D401 - a dict's get
        return super().get(name, default)


def _view(*binds: fp.Bind, red: bool = True) -> SimpleNamespace:
    return SimpleNamespace(
        binds=binds, checks=(), colour=fp.Colour.red if red else fp.Colour.yellow,
        triage=Triage.red if red else Triage.yellow, flags=(),
    )


def _s(*checks: str, strip: float = 6.0, binds_set: bool | None = None, short: float = 0.5) -> SimpleNamespace:
    rules = _Rules(parking_lot_line_buffer_ft=strip)
    if binds_set is not None:
        rules["parking_lot_line_buffer_binds"] = binds_set
    binds = tuple(fp.Bind(c, 0.0, short, short) for c in checks)
    return SimpleNamespace(rules=rules, screening=_view(*binds), signed=_view(*binds))


def test_a_placement_red_in_a_held_strip_zone_is_read_again() -> None:
    lot = _Lot()
    for check in (foundation_cap.STAIR_CHECK, foundation_cap.CHECK, DRIVEWAY_LOT_LINE, "fit_ft"):
        assert qf._strip_held_red(_s(check), lot), check


def test_cars_that_cannot_turn_beside_the_strip_are_read_again_without_it() -> None:
    """1S124AD04300 and 154 more in Beaverton: RED for want of room to turn, never
    looked at without the strip that took it (FOLLOWUPS 601)."""
    lot = _Lot()
    turns = qf.STRIP_TURNS
    assert qf._strip_held_red(_s("court_turns"), lot, placed=turns)
    assert qf._strip_held_red(_s("court_turns", DRIVEWAY_LOT_LINE), lot, placed=turns)
    assert not qf._strip_held_red(_s("court_turns", "min_lot_area_sqft"), lot, placed=turns)
    assert not qf._strip_held_red(_s("court_turns", binds_set=True), lot, placed=turns)
    # Not in the middle of the search: there it drew GREEN lots another plan (1S127CD02900).
    assert not qf._strip_held_red(_s("court_turns"), lot)


def test_the_look_for_turning_room_is_asked_of_a_finished_red_and_keeps_what_turns(monkeypatch) -> None:
    lot, red = _Lot(), _s("court_turns")
    asked: list[bool] = []

    def screen(answer):
        def again(marked, design, rules):
            asked.append(marked.facts.strip_drawn)
            return answer
        return again

    turns = SimpleNamespace(signed=_view(red=False), screening=_view(red=False), rules=_Rules())
    ask = lambda s, answer: qf.strip_turns_checked(s, lot, "d", rules=object(), again=screen(answer))  # noqa: E731
    monkeypatch.setattr(qf, "strip_drawn_clear", lambda a, lot, rules: True)
    assert ask(red, turns) is turns and asked == [True]
    # The cars still cannot turn on the court it draws: the RED stands.
    asked.clear()
    assert ask(red, _s("court_turns")) is red and asked == [True, False]
    # Not RED, or RED on something else: never asked.
    asked.clear()
    assert ask(turns, red) is turns
    other = _s(DRIVEWAY_LOT_LINE)
    assert ask(other, turns) is other and asked == []


def test_what_the_strip_cannot_move_stays_red() -> None:
    lot = _Lot()
    # A height, a lot size, the use: the strip's whatever it does.
    assert not qf._strip_held_red(_s("max_height_ft"), lot)
    assert not qf._strip_held_red(_s(foundation_cap.STAIR_CHECK, "min_lot_area_sqft"), lot)
    # A fit short by far more than the strip could give back.
    assert qf._strip_held_red(_s("fit_ft", short=6.0 * qf.STRIP_HELD_REACH - 1), lot)
    assert not qf._strip_held_red(_s("fit_ft", short=6.0 * qf.STRIP_HELD_REACH + 1), lot)  # 1S127BD04600, 32.5 ft
    # No strip, a strip ruled designed in, or a plan already read without it.
    assert not qf._strip_held_red(_s(foundation_cap.STAIR_CHECK, strip=0.0), lot)
    assert not qf._strip_held_red(_s(foundation_cap.STAIR_CHECK, binds_set=True), lot)
    assert not qf._strip_held_red(_s(foundation_cap.STAIR_CHECK), _Lot(_Facts(strip_waived=True)))
    assert not qf._strip_held_red(_s(foundation_cap.STAIR_CHECK), _Lot(_Facts(strip_drawn=True)))
    # Not RED: nothing to read again.
    s = _s(foundation_cap.STAIR_CHECK)
    s.screening = s.signed = _view(red=False)
    assert not qf._strip_held_red(s, lot)


def test_the_plan_read_without_the_strip_is_kept_as_drawn_else_yellow_never_red(monkeypatch) -> None:
    """Plan 0 is not strip-held and is left alone. Plan 1's strip-free plan
    stands clear of the strip as drawn: kept (the 29 roomy lots). Plan 2's
    does not: the waived reading, YELLOW (the 184). Plan 3 is RED either way:
    the RED stands."""
    got = [SimpleNamespace(name=f"red{i}", held=i > 0, red=True, rules={}) for i in range(4)]
    designs = ["d0", "d1", "d2", "d3"]
    monkeypatch.setattr(qf, "_strip_held_red", lambda s, lot, *_: s.held)
    monkeypatch.setattr(qf, "_red", lambda s: s.red)
    monkeypatch.setattr(qf, "strip_drawn_clear", lambda a, lot, rules: a.clear)
    seen: list[tuple[str, list[str]]] = []

    def again(marked, some):
        how = "drawn" if marked.facts.strip_drawn else "waived"
        assert marked.facts.strip_drawn != marked.facts.strip_waived
        seen.append((how, list(some)))
        out = []
        for d in some:
            i = int(d[1])
            if how == "drawn":
                out.append(SimpleNamespace(name=f"drawn{i}", red=i == 3, clear=i == 1))
            else:
                out.append(SimpleNamespace(name=f"waived{i}", red=i == 3, clear=False))
        return out

    out = qf.strip_held_checked(_Lot(), designs, got, again=again, stated=lambda s: 6.0)
    assert [s.name for s in out] == ["red0", "drawn1", "waived2", "red3"]
    assert seen == [("drawn", ["d1", "d2", "d3"]), ("waived", ["d2", "d3"])]


def _read_waived(*checks: str) -> SimpleNamespace:
    """An answer :func:`flats.ingest.quadfit.strip_waived` read without the
    strip: its own rules state none."""
    s = _s(*checks, strip=0.0)
    s.facts = _Facts(strip_waived=True)
    return s


def test_a_red_already_read_without_the_strip_is_read_the_whole_way(monkeypatch) -> None:
    """1S102CC02700 and 323 more (rel19-fix move read, finding 2): the curb
    was waived, then the steps found no room. Its rules say 0 ft, so the
    width comes off the zone's; only the reading without the strip is asked,
    never the drawn one -- measured against 0 ft any plan is clear, and it
    would come out GREEN."""
    stuck = _read_waived(foundation_cap.STAIR_CHECK)
    lot = _Lot()
    assert not qf._strip_held_red(stuck, lot)
    assert qf._strip_held_red(stuck, lot, 6.0)
    assert not qf._strip_held_red(stuck, lot, 0.0)  # the zone keeps no strip
    monkeypatch.setattr(qf, "strip_drawn_clear", lambda *a: pytest.fail("measured against a strip of 0 ft"))
    asked = []

    def again(marked, some):
        asked.append((marked.facts.strip_drawn, marked.facts.strip_waived, list(some)))
        return [_s("fit_ft") if d == "still red" else SimpleNamespace(**vars(yellow)) for d in some]

    yellow = _s()
    yellow.screening = yellow.signed = _view(red=False)
    out = qf.strip_held_checked(lot, ["d", "still red"], [stuck, stuck], again=again, stated=lambda s: 6.0)
    assert asked == [(False, True, ["d", "still red"])]
    assert out[0].signed.colour is fp.Colour.yellow and out[1] is stuck


def test_nothing_strip_held_is_never_read_again(monkeypatch) -> None:
    monkeypatch.setattr(qf, "_strip_held_red", lambda s, lot, *_: False)
    monkeypatch.setattr(qf, "_red", lambda s: True)

    def again(marked, some):
        raise AssertionError("read again")

    got = [SimpleNamespace(name="x")]
    assert qf.strip_held_checked(_Lot(), ["d0"], got, again=again, stated=lambda s: 6.0) is got


def _yellow(*codes: str, strip: float = 6.0, binds_set: bool | None = None) -> SimpleNamespace:
    s = _s(strip=strip, binds_set=binds_set)
    flags = tuple(fp.Flag(c, fp.LOT, "X") for c in codes)
    s.screening, s.signed = (SimpleNamespace(**{**vars(_view(red=False)), "flags": flags}) for _ in "ab")
    return s


NEAR, DOOR = "FOUNDATION-NEAR-CAP", "ENTRANCE-SIDE-DOOR"


def test_a_plan_too_near_the_cap_to_call_is_read_again_as_a_red_one_is() -> None:
    lot = _Lot()
    assert qf._strip_held_near_cap(_yellow(NEAR), lot) and qf._strip_held_near_cap(_yellow(NEAR, DOOR), lot)
    # A note below the yellow line is not what holds it; any other hold is.
    assert qf._strip_held_near_cap(_yellow(NEAR, "EDGE-SAG"), lot)
    assert not qf._strip_held_near_cap(_yellow(NEAR, "RESOURCE-PERMIT"), lot)
    assert not qf._strip_held_near_cap(_yellow(DOOR), lot)
    assert not qf._strip_held_near_cap(_yellow(NEAR, strip=0.0), lot)
    assert not qf._strip_held_near_cap(_yellow(NEAR, binds_set=True), lot)
    for facts in (_Facts(strip_waived=True), _Facts(strip_drawn=True), _Facts(stalls_assigned=True)):
        assert not qf._strip_held_near_cap(_yellow(NEAR), _Lot(facts))


def test_only_a_green_plan_that_keeps_the_strip_takes_its_place(monkeypatch) -> None:
    """1N1E33BA  -06300, 2026-12-23: its first plan went from RED to YELLOW, and
    the second look that had found its GREEN plan was not taken any more."""
    got = [_yellow(NEAR, DOOR) for _ in range(3)]
    for s in got:
        s.facts = _Facts()
    answers = [_yellow(), _yellow(), _yellow(DOOR)]
    for a, colour in zip(answers, (fp.Colour.green, fp.Colour.green, fp.Colour.yellow)):
        a.signed.colour = colour
    monkeypatch.setattr(qf, "strip_drawn_clear", lambda a, lot, rules: a is not answers[1])
    seen = []

    def again(marked, some):
        seen.append((marked.facts.strip_drawn, marked.facts.strip_waived, list(some)))
        return answers

    out = qf.strip_held_checked(_Lot(), ["d0", "d1", "d2"], got, again=again, stated=lambda s: 6.0)
    assert out[0] is answers[0] and out[1] is got[1] and out[2] is got[2]
    assert seen == [(True, False, ["d0", "d1", "d2"])]
