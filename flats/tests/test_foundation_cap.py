"""The six-step cap inside the screen pass (FD8; Steph 2026-11-20).

:func:`flats.ingest.foundation_cap.checked` runs last, once, in ``screen_lot``
(:func:`flats.ingest.quadfit.foundation_checked`), after every search: RED only when every method open to the lot fails the cap,
YELLOW where the best is within 2 in over, where the ground class is unread
and B is over, or where the ground could not be read; a note within 2 in
under. Never makes a lot GREEN. Room for the steps: test_stair_room.
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from flats.foundation import cap as caps
from flats.ingest import foundation_cap as fc
from flats.score import flags as flag_plan

pytestmark = pytest.mark.unit

STREET = ((7649990.0, 680000.0, 7650070.0, 680000.0),)


class _Plane:
    """A fake elevation model: ground rising ``rise`` ft per ft north."""

    def __init__(self, rise: float, *, blank: bool = False) -> None:
        self.rise, self.blank = rise, blank

    def z_reader(self, ring, *, coarse: bool = False):
        if self.blank:
            return None, None, None
        return (lambda pts: 100.0 + self.rise * (np.asarray(pts, dtype=float).reshape(-1, 2)[:, 1] - 680000.0)), "dem_1m", 1.0


_dem_of = fc.dem_of  # the real one: the fixture below stands in for it


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    fc._CACHE.clear()
    monkeypatch.setattr(fc, "dem_of", lambda terrain: terrain)
    yield
    fc._CACHE.clear()


@pytest.fixture(scope="module")
def green():
    from flats.score.screen import Triage
    from flats.tests.test_historic_lists import _screened

    s = _screened("1S3E10BC  -99999", zone="R-5", jurisdiction="gresham")
    clean = dataclasses.replace(s.signed, triage=Triage.green, binds=(), flags=(), reasons=())
    return dataclasses.replace(s, signed=clean, screening=clean)


def _checked(s, terrain, classes=("B", None)):
    import shapely

    return fc.checked(s, terrain=terrain, streets=lambda: STREET, lot_geom=shapely.box(7649950, 679950, 7650100, 680100),
                      classes=classes, tlid="1S3E10BC  -99999")


def test_no_elevation_model_leaves_the_lot_alone(green) -> None:
    out = fc.checked(green, terrain=None, streets=lambda: STREET, lot_geom=None, classes=None)
    assert out is green


def test_everything_the_screen_hands_the_cap_reaches_it(green) -> None:
    """The screen's own inputs (``quadfit.cap_inputs``) through ``checked`` and
    ``facts_of``: the rel20 merge once left an argument off ``facts_of``, and
    only a run that measures ground sees it."""
    from flats.ingest import quadfit

    inputs = quadfit.cap_inputs(green)
    assert {"strict_yards", "street_yards", "street_lines", "drive"} <= set(inputs)
    out = fc.checked(green, terrain=_Plane(0.0), **inputs)
    assert out.foundation["state"] in (caps.FITS, caps.CLOSE) and "hits" in out.foundation["stair_room"]
    assert fc.facts_of(green, terrain=_Plane(0.0), **inputs) == out.foundation


def test_flat_ground_fits_and_keeps_green(green) -> None:
    from flats.score.flags import Colour

    out = _checked(green, _Plane(0.0), classes=("FIRM", None))
    assert out.foundation["state"] == caps.FITS
    assert out.signed.colour is Colour.green and not out.signed.flags
    assert "piles" not in out.foundation
    assert out.foundation["door_face_rule"]
    # Every measured lot carries where its steps land (FOLLOWUPS 213).
    assert set(out.foundation["stair_room"]) >= {"hits", "need", "standoff_ft"}


def test_steep_ground_is_red_with_the_cap_reason_and_names_the_door(green) -> None:
    from flats.score.flags import Colour

    out = _checked(green, _Plane(0.3))
    assert out.foundation["state"] == caps.RED
    assert out.signed.colour is Colour.red and out.screening.colour is Colour.red
    assert fc.FOUNDATION_STEPS_CAP in out.signed.reasons
    bind = next(b for b in out.signed.binds if b.check == fc.CHECK)
    assert bind.source.startswith("foundation: a door needs more than six steps on every method")
    assert "door" in bind.source and "2026-11-20" in bind.source
    assert bind.threshold == 51.5 and bind.shortfall > 2.0
    again = fc.checked(out, terrain=_Plane(0.3), streets=lambda: STREET, lot_geom=None, classes=("B", None))
    assert again.signed.binds == out.signed.binds and again.signed.reasons == out.signed.reasons


def test_unread_ground_is_yellow_never_green(green) -> None:
    from flats.score.flags import Colour

    out = _checked(green, _Plane(0.0, blank=True))
    assert out.foundation["state"] == fc.UNMEASURED
    assert out.signed.colour is Colour.yellow
    assert [f.code for f in out.signed.flags] == [fc.UNMEASURED_FLAG]


def test_a_plan_on_a_tight_fit_is_read_like_any_other(green) -> None:
    """1N2E21AD  -13100 (FOLLOWUPS 530): drawn on the half foot a tight fit is
    allowed, it was GREEN with no door measured, 51.8 in where the cap is 51.5."""
    tight = dataclasses.replace(green, fit=dataclasses.replace(green.fit, fits=False), drawing={**green.drawing, "fits": True})

    assert _checked(tight, _Plane(0.0)).foundation == _checked(green, _Plane(0.0)).foundation
    assert _checked(tight, _Plane(0.3)).signed.colour is flag_plan.Colour.red


def test_ground_that_names_no_model_never_answers_for_another() -> None:
    """Python gives a dead object's ``id`` to the next: keyed by it, flat
    ground's answer was found for the steep ground asked after it."""
    kept = {}
    for i in range(200):
        assert kept.setdefault(fc._terrain_key(_Plane(float(i))), i) == i


def test_no_green_stands_on_doors_nobody_read(green) -> None:
    for drawing in (None, {"fits": True}, {**green.drawing, "building": None}):
        out = _checked(dataclasses.replace(green, drawing=drawing), _Plane(0.0))
        assert out.foundation["state"] == fc.UNMEASURED and out.signed.colour is flag_plan.Colour.yellow
        assert [f.code for f in out.signed.flags] == [fc.UNMEASURED_FLAG]
        # What is not GREEN keeps its own reasons, and is given none here.
        assert _checked(dataclasses.replace(out, drawing=drawing, foundation=None), _Plane(0.0)).foundation is None


def _facts(state: str, **more):
    return {"state": state, "words": f"foundation: {state}", "height_in": 53.0, "cap_in": 51.5,
            "over_by_in": 1.5, **more}


@pytest.mark.parametrize(
    ("state", "flag", "reason"),
    [
        (caps.NEAR, fc.NEAR_FLAG, fc.NEAR_REASON),
        (caps.CLASS_UNREAD, fc.CLASS_UNREAD_FLAG, fc.CLASS_UNREAD_REASON),
        (fc.UNMEASURED, fc.UNMEASURED_FLAG, fc.UNMEASURED_REASON),
    ],
)
def test_held_states_turn_green_yellow_at_or_over_the_line(green, state, flag, reason) -> None:
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour

    out = fc._apply(green.signed, _facts(state))
    assert out.colour is Colour.yellow and reason in out.reasons
    assert [f.code for f in out.flags] == [flag]
    line = flag_plan.colour_rules().yellow_at_severity
    assert flag_plan.severity_of(out.flags[0], flag_plan.registry()) >= line
    assert fc._apply(out, _facts(state)) == out  # idempotent


@pytest.mark.parametrize("facts", [
    _facts(caps.CLOSE),
    _facts(caps.FITS, piles={"group": "piles under the wall", "words": "foundation: piles"}),
    _facts(caps.FITS, piles={"group": "not sorted", "words": "foundation: piles maybe"}),
])
def test_notes_do_not_move_the_colour(green, facts) -> None:
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour

    out = fc._apply(green.signed, facts)
    assert out.colour is Colour.green and out.flags
    line = flag_plan.colour_rules().yellow_at_severity
    assert all(flag_plan.severity_of(f, flag_plan.registry()) < line for f in out.flags)


def test_nothing_becomes_green_and_red_stays_unattributed(green) -> None:
    from flats.score.screen import Triage

    yellow = dataclasses.replace(green.signed, triage=Triage.yellow)
    assert fc._apply(yellow, _facts(caps.FITS)).triage is Triage.yellow
    red = dataclasses.replace(green.signed, triage=Triage.red)
    assert fc._apply(red, _facts(caps.RED)) is red


def test_every_flag_is_in_the_register() -> None:
    from flats.score import flags as flag_plan

    reg = flag_plan.registry()
    for code in (*fc.YELLOW_FLAGS, *fc.NOTE_FLAGS, *fc.RED_FLAGS):
        assert code in reg, code


def test_the_row_carries_the_cap_facts(green) -> None:
    import json

    from flats.ingest.quadfit import row_for

    out = _checked(green, _Plane(0.3))
    got = json.loads(row_for(out)[fc.ROW_COLUMN])
    assert got["state"] == caps.RED and got["door"]


def test_classes_are_matched_whole_with_spaces(tmp_path) -> None:
    import pandas as pd

    p = tmp_path / "status.parquet"
    pd.DataFrame({"tlid": ["1S3E10BC  -99999", "1S3E10BC"], "ground_class": ["B", "D"],
                  "alt_ground_class": [None, "C"]}).to_parquet(p)
    rows = [{"TLID": "1S3E10BC  -99999"}, {"TLID": "1S3E10BC -99999"}]
    assert fc.with_classes(rows, p) == 1
    assert fc.classes_of(rows[0]) == ("B", None) and fc.classes_of(rows[1]) is None


def test_pile_ground_is_judged_as_ordinary_and_noted_green(green) -> None:
    """Steph 2026-12-04 (rulings.yaml 2026-12-04-pile-ground-green-with-flag):
    needing piles is a foundation cost, not a screen failure. On ground where
    A fits but B+P (doors ~25 in higher) is over the cap, soft ground reads as
    firm ground does -- the same cap and the same steps' room -- GREEN with
    the FOUNDATION-PILES note giving the pile floor."""
    from flats.score import flags as flag_plan
    from flats.score.flags import Colour

    firm = _checked(green, _Plane(0.035), classes=("FIRM", None))
    soft = _checked(green, _Plane(0.035), classes=("SOFT", None))
    assert firm.foundation["state"] in (caps.FITS, caps.CLOSE)
    assert soft.foundation["state"] == firm.foundation["state"]
    assert soft.foundation["best"] == firm.foundation["best"] != "B+P"
    assert soft.foundation["group"] == "piles under the wall"
    assert soft.foundation["stair_room"]["hits"] == firm.foundation["stair_room"]["hits"]
    piles = soft.foundation["piles"]
    assert piles["over_cap"] and piles["judged_as"] == "ordinary footing" and piles["rise_in"] > 15
    assert soft.signed.colour is Colour.green and soft.screening.colour is Colour.green
    assert fc.PILES_FLAG in [f.code for f in soft.signed.flags]
    assert fc.PILES_REASON not in soft.signed.reasons
    note = next(f for f in soft.signed.flags if f.code == fc.PILES_FLAG)
    assert "screw piles" in note.source and "2026-12-04" in note.source
    line = flag_plan.colour_rules().yellow_at_severity
    assert flag_plan.severity_of(note, flag_plan.registry()) < line


def test_swelling_ground_red_only_where_a_and_b_fail(green) -> None:
    """The B+P floor alone never makes a lot red: steep ground over the cap on
    A and B is red on swelling ground as on firm."""
    from flats.score.flags import Colour

    out = _checked(green, _Plane(0.3), classes=("SWELL", None))
    assert out.foundation["state"] == caps.RED and out.foundation["best"] in ("A dry", "B")
    assert out.signed.colour is Colour.red


def test_unread_ground_carries_the_may_need_piles_note(green) -> None:
    from flats.score.flags import Colour

    out = _checked(green, _Plane(0.0), classes=None)
    assert out.foundation["group"] == "not sorted" and out.foundation["state"] == caps.FITS
    assert out.signed.colour is Colour.green
    assert [f.code for f in out.signed.flags] == [fc.PILES_UNREAD_FLAG]
    assert "may need piles" in out.signed.flags[0].source


def test_unread_ground_with_b_over_the_cap_is_green_with_the_note(green) -> None:
    """Coordinator call 2026-12-04 under Steph's pile ruling (rulings.yaml
    2026-12-04-unread-soil-green-with-flag): unread soil was held yellow
    (A under the cap, B over) only because piles might fail the cap, and
    piles no longer fail a lot. It reads as firm ground does, with the note."""
    from flats.score.flags import Colour

    firm = _checked(green, _Plane(0.035), classes=("FIRM", None))
    assert firm.foundation["clear"] == ["A dry"]  # B over the cap here
    for classes in (None, ("B", None), ("NO-DATA", None)):
        fc._CACHE.clear()
        out = _checked(green, _Plane(0.035), classes=classes)
        assert out.foundation["group"] == "not sorted"
        assert out.foundation["state"] == firm.foundation["state"] != caps.CLASS_UNREAD
        assert out.foundation["stair_room"]["hits"] == firm.foundation["stair_room"]["hits"]
        assert out.signed.colour is Colour.green and out.screening.colour is Colour.green
        assert fc.CLASS_UNREAD_REASON not in out.signed.reasons
        # Front door 4's steps land 0.15 ft onto the court: inside the half
        # foot (Steph 2026-12-14), noted, not moved.
        assert [f.code for f in out.signed.flags] == [fc.STAIR_TIGHT_FLAG, fc.PILES_UNREAD_FLAG]
        assert "2026-12-04" in out.signed.flags[1].source
        # The write gate takes every flag the cap adds (rel19-fix: the tight
        # note was registered with a two-part key and failed every lot).
        flag_plan.validate(out.signed.flags)


def test_a_door_an_inch_over_the_cap_is_held_not_red() -> None:
    """Steph 2026-12-14 ("missing by about an inch is not a failure") leaves
    the vertical band where 2026-11-20-foundation-near-cap-yellow put it: a
    door over the six-step cap by the ground model's error (near_cap_in, 2 in)
    or less is YELLOW with its flag, not RED; past it, RED. No wider band."""
    from types import SimpleNamespace

    from flats.foundation import cap as fcap
    from flats.foundation import settings as foundation_settings
    from flats.foundation import support

    s = foundation_settings.load()
    assert s.near_cap_in == 2

    def door(over_in):
        d = SimpleNamespace(cap_height_in=s.cap_in + over_in, height_in=s.cap_in + over_in, face="front",
                            x_ft=10.0, units=7)
        return SimpleNamespace(over_cap=True, worst_door=lambda: d, doors=[d])

    for over, state in ((1.0, fcap.NEAR), (2.0, fcap.NEAR), (2.5, fcap.RED)):
        methods = {name: door(over) for name in fcap.CAP_OPEN[support.ORDINARY]}
        assert fcap.cap_of(methods, support.ORDINARY, s).state == state, over


def test_the_next_terrain_is_never_read_on_the_last_one_s_ground() -> None:
    """The reader is kept by the terrain's id, which Python hands on once the
    terrain is let go: the terrain is kept with it (rel21 2026-12-16, a lot
    read on another test's ground on the Linux runner)."""
    import gc
    import weakref

    class Ground:
        tiles, coarse, _fwd = (), None, None

    first = Ground()
    first.tiles = ("a",)
    assert _dem_of(first).tiles == ["a"]
    held = weakref.ref(first)
    del first
    gc.collect()
    assert held() is not None
