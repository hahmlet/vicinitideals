"""Greens the rel20 full re-screen took away, given back (lost-green-fix,
2026-12-17; the move read ``rel20-lost-green.read.md``).

* **F1, the planted strip's half foot.** A kept plan whose court, lane or
  drive stood inside the planted strip by half a foot or less was held
  YELLOW, 12 of 24 printing "short by 0.0 ft". Steph's rulings.yaml
  ``2026-09-25-tight-fit-green`` (within 6 in either way is GREEN with a
  flag) and ``2026-12-14-steps-inch-not-a-failure``: the colour stays, the
  note PARKING-STRIP-TIGHT rides below the yellow line, and the half foot is
  shared with whatever else leans on it (the fit's own miss, a step landing
  on the same paving).
* **F2, the strip at another spot.** A plan RED on the strip where it was
  drawn, on a lot with other placements that keep it. A coordinator call,
  not a ruling of Steph's: any legal position on the lot counts, so the
  fit's other placements are tried before the RED
  (:func:`flats.ingest.quadfit.strip_drive_placed`). The planted negative:
  a lot whose only way in is a neck too narrow for the drive and both
  strips is RED wherever the building stands.
* **F3, the L court.** An L court refused only on its steps' room read as
  refused on every L, and the rectangle's court miss stood. The next L is
  now tried (:func:`flats.ingest.quadfit._l_placement_refused`).
* **U1, steps on the drive to the street.** Such a plan was never stood
  elsewhere; it is now searched (:func:`flats.ingest.passing_plan.
  red_on_doors`), each spot's doors read against the drive drawn from it.
* **U3, Hillsboro's assigned stalls.** The assigned-stalls plan was tried
  only where the strip plan bound something. A strip plan merely YELLOW hid
  a GREEN assigned plan; it is now tried, and kept only where GREEN
  (:func:`flats.ingest.quadfit.stalls_assigned`).
* **A hole closed on the way.** A lot GREEN on the map with a triage that is
  not green (its only reason a fact flag at severity 0) was never measured
  against the strip.
"""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

import pytest
import shapely

from flats.designs.model import load_catalog
from flats.foundation import model
from flats.foundation import settings as foundation_settings
from flats.foundation.frame import frame
from flats.ingest import foundation_cap as fc
from flats.ingest import passing_plan as pp
from flats.ingest import quadfit as q
from flats.ingest.quadfit import (
    DRIVE_STRIP_FLAG,
    DRIVE_STRIP_TIGHT_FLAG,
    STRIP_PRINT_FT,
    STRIP_SHORT_KEY,
    StripDrawn,
    lot_from_row,
    screen_lot,
    strip_drawn_reading,
    strip_drive_checked,
)
from flats.score import flags as flag_plan
from flats.score.flags import Colour
from flats.score.screen import CLOSER_LOOK_DRIVE_STRIP, DRIVE_STRIP_CHECK, DRIVE_STRIP_TIGHT, Triage
from flats.tests.test_drive_strip_firsttry import _washco
from flats.tests.test_fire import X0, Y0, bridge_row
from flats.tests.test_passing_plan import _red_on, green  # noqa: F401  (fixture)
from flats.tests.test_quadfit_bridge import corpus, policies  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


# --- F1: the planted strip's half foot ----------------------------------------------


def test_a_strip_miss_inside_the_half_foot_keeps_its_green_with_a_note(corpus, policies) -> None:  # noqa: F811
    """A gap a raster cell short of 17 ft beside the building: 12 ft of drive
    and a strip short by a few inches. GREEN stays GREEN; the note says so."""
    lot, s = _washco(corpus, policies, width=100.0, building_x0=16.7)
    got = strip_drawn_reading(s, lot, s.rules, tol_ft=0.5)
    assert STRIP_PRINT_FT <= got.short_ft <= 0.5 + 1e-6
    out = strip_drive_checked(s, lot, policies[0])
    for x in (out.screening, out.signed):
        assert x.triage is Triage.green and x.colour is Colour.green
        assert x.reasons == () and x.binds == ()
        (note,) = x.flags
        assert note.code == DRIVE_STRIP_TIGHT_FLAG and note.by == DRIVE_STRIP_TIGHT
        assert "2026-09-25-tight-fit-green" in note.source
    # The note is below the yellow line: the colour does not move.
    reg = flag_plan.registry()
    assert flag_plan.severity_of(out.signed.flags[0], reg) < flag_plan.colour_rules().yellow_at_severity
    # The miss rides on the drawing, for the steps' room to share.
    assert out.drawing[STRIP_SHORT_KEY] == pytest.approx(got.short_ft, abs=0.01)
    assert fc.paved_miss_of(out) == pytest.approx(got.short_ft, abs=0.01)
    # ...and the routed drive it was measured on, for the row to draw
    # (rel21b move read, finding 4); the plan itself is unchanged.
    assert {k: v for k, v in out.drawing.items() if k not in (STRIP_SHORT_KEY, "strip_route")} == s.drawing
    # Asked again, nothing is added twice.
    again = strip_drive_checked(out, lot, policies[0])
    assert [f.code for f in again.signed.flags] == [DRIVE_STRIP_TIGHT_FLAG]


def _reads(monkeypatch, *, court: float, drive: float | None = None):
    """The strip reading fixed at ``court`` (and ``drive``) feet off the line."""
    monkeypatch.setattr(
        q, "strip_drawn_reading", lambda s, lot, rules, **k: StripDrawn(5.0, court, None, drive)
    )


def test_paving_that_prints_at_the_strip_meets_it(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """"Short by 0.0 ft" is no miss: paving drawn 4.96 ft off the line prints
    as 5.0 ft and meets a 5 ft strip. Nothing is noted."""
    lot, s = _washco(corpus, policies, width=110.0, building_x0=19.0)
    _reads(monkeypatch, court=4.96, drive=5.0)
    assert strip_drive_checked(s, lot, policies[0]) is s


def _fit_short(s, by: float):
    """``s`` with its fit already short by ``by`` ft (inside its tolerance)."""

    def one(x):
        checks = tuple(dataclasses.replace(c, slack=-by) if c.check == "fit_ft" else c for c in x.checks)
        assert any(c.check == "fit_ft" for c in checks)
        return dataclasses.replace(x, checks=checks)

    return dataclasses.replace(s, screening=one(s.screening), signed=one(s.signed))


def test_the_half_foot_is_shared_with_the_fits_own_miss(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """The read's three right yellows (1S113BA00900, 1S125CD00600,
    1S205CA02000): the fit already misses by part of the half foot, and the
    strip's miss beside it takes the two past it. YELLOW, as before."""
    lot, s = _washco(corpus, policies, width=110.0, building_x0=19.0)
    _reads(monkeypatch, court=4.7)
    out = strip_drive_checked(_fit_short(s, 0.3), lot, policies[0])
    for x in (out.screening, out.signed):
        assert x.triage is Triage.yellow and CLOSER_LOOK_DRIVE_STRIP in x.reasons
        assert [f.code for f in x.flags] == [DRIVE_STRIP_FLAG]
        assert "share" in x.flags[0].source
    assert STRIP_SHORT_KEY not in out.drawing
    # Together inside the half foot: the note.
    lot, s = _washco(corpus, policies, width=110.0, building_x0=19.0)
    out = strip_drive_checked(_fit_short(s, 0.2), lot, policies[0])
    assert out.signed.triage is Triage.green
    assert [f.code for f in out.signed.flags] == [DRIVE_STRIP_TIGHT_FLAG]


def _steps_tight(s, kind: str, by: float):
    """``s`` with a door's steps already ``by`` ft onto ``kind`` inside their half foot."""
    hit = {"door": "back door 1", "risers": 2, "run_ft": 4.42, "hits": kind, "by_ft": by}
    return dataclasses.replace(s, foundation={"stair_room": {"hits": [], "tight": [hit]}})


def test_the_half_foot_is_shared_with_steps_already_on_the_paving(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """The steps are read before the strip is. A door's steps 0.3 ft onto the
    court pass on their half foot; the same court 0.3 ft inside its planted
    strip is squeezed from both sides, 0.6 ft in all: YELLOW, never a GREEN
    resting on the half foot twice. Steps tight against the lot line are on
    other ground and take nothing from the strip's."""
    lot, s = _washco(corpus, policies, width=110.0, building_x0=19.0)
    _reads(monkeypatch, court=4.7)
    out = strip_drive_checked(_steps_tight(s, fc.COURT, 0.3), lot, policies[0])
    for x in (out.screening, out.signed):
        assert x.triage is Triage.yellow and CLOSER_LOOK_DRIVE_STRIP in x.reasons
        assert [f.code for f in x.flags] == [DRIVE_STRIP_FLAG]
        assert "steps already stand 0.3 ft" in x.flags[0].source
    assert STRIP_SHORT_KEY not in out.drawing
    for kind, by in ((fc.COURT, 0.2), (fc.DRIVE, 0.2), (fc.LOT_LINE, 0.4)):
        out = strip_drive_checked(_steps_tight(s, kind, by), lot, policies[0])
        assert out.signed.triage is Triage.green, kind
        assert [f.code for f in out.signed.flags] == [DRIVE_STRIP_TIGHT_FLAG]
    out = strip_drive_checked(_steps_tight(s, fc.DRIVE, 0.3), lot, policies[0])
    assert out.signed.triage is Triage.yellow


def test_a_miss_past_the_half_foot_is_still_red(corpus, policies, monkeypatch) -> None:  # noqa: F811
    lot, s = _washco(corpus, policies, width=110.0, building_x0=19.0)
    _reads(monkeypatch, court=4.4)
    out = strip_drive_checked(s, lot, policies[0])
    assert out.signed.triage is Triage.red
    assert [b.check for b in out.signed.binds] == [DRIVE_STRIP_CHECK]


#: An 80 x 25 building, its door face along the south and the court behind.
RING = [[0.0, 0.0], [80.0, 0.0], [80.0, 25.0], [0.0, 25.0], [0.0, 0.0]]
COURT = [[0.0, 25.0], [92.0, 25.0], [92.0, 72.0], [0.0, 72.0], [0.0, 25.0]]


def _room(*, standoff: float, paved_miss: float):
    st = foundation_settings.load()
    door = model.DoorResult("back", 20.0, 30.0, 3, 0.0, False, False, 0.0, units=2)
    return fc.stair_room_of(
        frame(RING, ((-50.0, -20.0, 150.0, -20.0),)), SimpleNamespace(doors=[door]), st,
        lot=shapely.box(-10, -15, 100, 90), court=COURT, lane=None, standoff_ft=standoff, beside=False,
        paved_miss_ft=paved_miss,
    )


def test_steps_on_the_paving_share_the_half_foot_with_the_strip() -> None:
    """A back door's steps a few inches onto the court pass on their own half
    foot. Where the court already stands a few inches inside its planted
    strip, the same paving is squeezed from both sides: together past the
    half foot, the steps have no room (and are held, not RED, as where the
    fit's own miss is what takes them past it)."""
    st = foundation_settings.load()
    run = model.unit_run_in(2, st) / 12.0
    alone = _room(standoff=run - 0.3, paved_miss=0.0)
    assert alone["hits"] == [] and [h["hits"] for h in alone["tight"]] == [fc.COURT]
    inside = _room(standoff=run - 0.3, paved_miss=0.15)
    assert inside["hits"] == []
    both = _room(standoff=run - 0.3, paved_miss=0.4)
    assert [h["hits"] for h in both["hits"]] == [fc.COURT]
    assert both["shared_ft"] == pytest.approx(0.4)


def test_the_strips_miss_is_read_off_the_drawing_only_inside_the_half_foot() -> None:
    assert fc.paved_miss_of(SimpleNamespace(drawing={STRIP_SHORT_KEY: 0.31})) == 0.31
    for drawn in (None, {}, {STRIP_SHORT_KEY: 0.0}, {STRIP_SHORT_KEY: 0.8}, {STRIP_SHORT_KEY: True}):
        assert fc.paved_miss_of(SimpleNamespace(drawing=drawn)) == 0.0


def test_the_note_is_said_in_words_and_cited() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS
    from flats.score import cites

    assert "planted strip" in _REASON_WORDS[DRIVE_STRIP_TIGHT] and "half a foot" in _REASON_WORDS[DRIVE_STRIP_TIGHT]
    cite = cites.register().flags[DRIVE_STRIP_TIGHT_FLAG]
    assert "2026-09-25-tight-fit-green" in cite.ruling
    entry = flag_plan.registry()[DRIVE_STRIP_TIGHT_FLAG]
    assert entry.severity < flag_plan.colour_rules().yellow_at_severity


# --- a GREEN on the map whose triage is not green -------------------------------------


def test_a_map_green_held_only_on_a_lowered_fact_is_measured(corpus, policies) -> None:  # noqa: F811
    """A flag lot's assumed fact at severity 0: the map shows GREEN, the
    triage reads yellow. Its drive, a foot short of the strip, is RED; the
    check used to ask the triage and never measured it."""
    lot, s = _washco(corpus, policies, width=100.0, building_x0=15.9)
    fact = flag_plan.Flag("FACT-FLAG-LOT", flag_plan.LOT, "FACT_ASSUMED", source="assumed", severity=0)

    def lowered(x):
        return dataclasses.replace(x, triage=Triage.yellow, reasons=("FACT_ASSUMED",), flags=(fact,))

    held = dataclasses.replace(s, screening=lowered(s.screening), signed=lowered(s.signed))
    assert held.signed.colour is Colour.green and held.signed.triage is Triage.yellow
    out = strip_drive_checked(held, lot, policies[0])
    for x in (out.screening, out.signed):
        assert x.colour is Colour.red and [b.check for b in x.binds] == [DRIVE_STRIP_CHECK]
    # A plan really held (its flag at the yellow line) is still left alone.
    real = flag_plan.Flag(DRIVE_STRIP_FLAG, flag_plan.LOT, CLOSER_LOOK_DRIVE_STRIP, source="x")

    def yellow(x):
        return dataclasses.replace(x, triage=Triage.yellow, reasons=(CLOSER_LOOK_DRIVE_STRIP,), flags=(real,))

    left = dataclasses.replace(s, screening=yellow(s.screening), signed=yellow(s.signed))
    assert left.signed.colour is Colour.yellow
    assert strip_drive_checked(left, lot, policies[0]) is left


# --- F2: the strip at another spot ----------------------------------------------------


def _screened(corpus, policies, pts, labels):  # noqa: F811
    """A Washington County R-5 lot of this outline (feet off the corner
    ``X0, Y0``; ``labels`` class each line F, S or R), screened whole."""
    pts = [(X0 + x, Y0 + y) for x, y in pts]
    poly = shapely.Polygon(pts)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    row = bridge_row(
        TLID="1S199AA99999",
        jurisdiction="washington_unincorporated",
        zone="R-5",
        area_sqft=poly.area,
        lot_depth_ft=max(ys) - min(ys),
        frontage_ft=max(xs) - min(xs),
        lot_width_ft=max(xs) - min(xs),
        edges_json=json.dumps([[*pts[i], *pts[(i + 1) % len(pts)], labels[i]] for i in range(len(pts))]),
        wkb=shapely.to_wkb(poly),
        lot_wkb=shapely.to_wkb(poly),
        driveway_spacing="clear",
        street_end_ft=5000.0,
        street_end_runs_long=False,
    )
    lot = lot_from_row(row, corpus.layers)
    (s,) = screen_lot(
        lot, load_catalog().active(), rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )
    return lot, s


def _bounds(ring) -> tuple[float, float, float, float]:
    xs, ys = [p[0] - X0 for p in ring], [p[1] - Y0 for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


#: 100 ft of street, the lot 18 ft wider from 60 ft back: where the fit first
#: stands the building (5.5 ft off the west line, hard against the wide
#: part's east side) the drive to the street has 3 ft of strip.
WIDER_BEHIND = [(0, 0), (100, 0), (100, 60), (118, 60), (118, 260), (0, 260)]
#: The same depth behind a 20 ft neck: 12 ft of drive leaves 4 ft a side.
NECK = [(50, 0), (70, 0), (70, 15), (120, 15), (120, 220), (0, 220), (0, 15), (50, 15)]


def test_a_plan_red_on_the_strip_where_it_stood_is_stood_where_it_keeps_it(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """The read's F2 (7 lots, 1S111CB00200 and the like): RED on the strip
    where the building was first drawn, with other placements keeping it."""
    monkeypatch.setattr(q, "strip_drive_placed", lambda s, *a, **k: s)
    lot, before = _screened(corpus, policies, WIDER_BEHIND, "FSSSRS")
    assert before.signed.colour is Colour.red
    assert [b.check for b in before.signed.binds] == [DRIVE_STRIP_CHECK]
    was = strip_drawn_reading(before, lot, before.rules, tol_ft=0.5)
    assert was.short_ft > 1.0

    monkeypatch.undo()
    lot, after = _screened(corpus, policies, WIDER_BEHIND, "FSSSRS")
    assert after.signed.colour is Colour.green and after.signed.binds == ()
    assert DRIVE_STRIP_CHECK not in after.signed.reasons
    # The position used is the one drawn, and it is another one.
    assert _bounds(after.drawing["building"]) != _bounds(before.drawing["building"])
    x0, y0, x1, y1 = _bounds(after.drawing["building"])
    assert x0 >= 12.0 + 5.0 - 0.01 and x1 <= 100.0 + 0.01, "a 12 ft drive and its strip pass west of the building"
    # ...and it is that drawing that keeps the strip: court, lane and drive.
    now = strip_drawn_reading(after, lot, after.rules, tol_ft=0.5)
    assert now.short_ft < STRIP_PRINT_FT
    for v in (now.court_ft, now.lane_ft, now.drive_ft):
        assert v is not None and v >= 5.0 - STRIP_PRINT_FT
    assert DRIVE_STRIP_TIGHT_FLAG not in [f.code for f in after.signed.flags]


def test_a_neck_too_narrow_for_the_drive_and_its_strips_is_red_wherever_the_building_stands(corpus, policies) -> None:  # noqa: F811
    """The planted negative: every drive has to come up the 20 ft neck, 12 ft
    of paving with 4 ft a side where the strip is 5. No placement of the
    building changes that; the search finds none and the lot stays RED."""
    lot, s = _screened(corpus, policies, NECK, "FSSSRSSS")
    for x in (s.screening, s.signed):
        assert x.colour is Colour.red
        assert [b.check for b in x.binds] == [DRIVE_STRIP_CHECK]
    (bind,) = s.signed.binds
    assert bind.threshold == 5.0 and bind.observed == pytest.approx(4.0, abs=0.3)


def test_the_search_is_asked_only_of_a_green_short_past_the_tolerance(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """Not of a plan that keeps the strip, one inside the half foot (F1's
    note), a held plan, or a place with no strip designed in."""
    from flats.ingest import wall_openings

    def boom(*a, **k):
        raise AssertionError("searched")

    monkeypatch.setattr(wall_openings, "stood_elsewhere", boom)
    how = dict(rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0, roads=None)
    fitter = object()
    for x0, width in ((19.0, 110.0), (16.7, 100.0)):
        lot, s = _washco(corpus, policies, width=width, building_x0=x0)
        assert q.strip_drive_placed(s, lot, fitter, None, **how) is s
    lot, s = _washco(corpus, policies, width=100.0, building_x0=15.9)
    real = flag_plan.Flag(DRIVE_STRIP_FLAG, flag_plan.LOT, CLOSER_LOOK_DRIVE_STRIP, source="x")
    held = dataclasses.replace(
        s,
        screening=dataclasses.replace(s.screening, triage=Triage.yellow, flags=(real,)),
        signed=dataclasses.replace(s.signed, triage=Triage.yellow, flags=(real,)),
    )
    assert q.strip_drive_placed(held, lot, fitter, None, **how) is held
    assert q.strip_drive_placed(s, lot, None, None, **how) is s
    # Short past the tolerance, GREEN, a fitter in hand: asked.
    with pytest.raises(AssertionError, match="searched"):
        q.strip_drive_placed(s, lot, fitter, None, **how)


def test_the_quick_reading_measures_only_what_is_drawn_exactly(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """The search sorts placements by a reading with no route in it: a drive
    with no straight run reads as keeping no strip, never as keeping it."""
    from flats.fit import front_drive

    lot, s = _washco(corpus, policies, width=110.0, building_x0=19.0)
    whole = strip_drawn_reading(s, lot, s.rules, tol_ft=0.5)
    assert whole.drive_routed and whole.short_ft < STRIP_PRINT_FT

    def boom(*a, **k):
        raise AssertionError("routed")

    monkeypatch.setattr(front_drive, "routed", boom)
    monkeypatch.setattr(q, "_front_drives", boom)
    quick = strip_drawn_reading(s, lot, s.rules, tol_ft=0.5, routes=False)
    assert quick.drive_ft == 0.0 and quick.short_ft == 5.0 and quick.court_ft == whole.court_ft


# --- F3: an L court refused only on its steps' room -----------------------------------


def _ell(green, *, binds=(), fails=(), triage=Triage.red):  # noqa: F811
    """``green`` RED on ``binds`` (or of another ``triage``), failing the
    checks named and no other."""
    def one(x):
        checks = tuple(
            dataclasses.replace(c, verdict=q.CheckVerdict.fails if c.check in fails else q.CheckVerdict.passes)
            for c in x.checks
        )
        return dataclasses.replace(
            x, triage=triage, checks=checks,
            binds=tuple(flag_plan.Bind(b, 1.0, 0.0, 1.0, source="x") for b in binds),
        )

    return dataclasses.replace(green, screening=one(green.screening), signed=one(green.signed))


def test_an_l_refused_only_on_its_steps_room_is_refused_where_it_stands(green, monkeypatch) -> None:  # noqa: F811
    """2S126CA04100's L (rel20): it failed no check and was RED on a back
    door's steps 0.7 ft into a required yard. That is where that L stands:
    the next L is tried. An L bound on anything else is refused on every L."""
    monkeypatch.setattr(q, "l_court_drawn", lambda drawing: True)
    assert q._l_placement_refused(_ell(green, binds=(fc.STAIR_CHECK,)))
    assert not q._l_placement_refused(_ell(green, binds=(fc.STAIR_CHECK, fc.CHECK)))
    assert not q._l_placement_refused(_ell(green, binds=("min_lot_area_sqft",)))
    assert not q._l_placement_refused(_ell(green))  # nothing refused it
    # A failing check still decides first, as before.
    some = next(iter(q.L_NEXT_CHECKS))
    names = {c.check for c in green.signed.checks}
    if some in names:
        assert q._l_placement_refused(_ell(green, binds=(fc.STAIR_CHECK,), fails=(some,)))
    other = next((n for n in sorted(names) if n not in q.L_NEXT_CHECKS), None)
    if other is not None:
        assert not q._l_placement_refused(_ell(green, binds=(fc.STAIR_CHECK,), fails=(other,)))


def test_the_next_l_is_kept_only_on_its_own_answer(green, monkeypatch) -> None:  # noqa: F811
    """A looser gate makes no GREEN: the next L is a whole screen of its own,
    kept only where it is drawn and colours the lot better than the
    rectangle; one RED on its steps too leaves the rectangle's answer."""
    from flats.score import screen as screen_mod

    monkeypatch.setattr(q, "l_court_drawn", lambda drawing: True)
    monkeypatch.setattr(q, "court_short", lambda s: s.fit.court_across_ft is None)
    rect = dataclasses.replace(
        _ell(green, binds=("fit_ft",)), fit=dataclasses.replace(green.fit, court_across_ft=None)
    )
    first = dataclasses.replace(
        _ell(green, binds=(fc.STAIR_CHECK,)), fit=dataclasses.replace(green.fit, court_across_ft=40.0)
    )
    good = dataclasses.replace(
        _ell(green, triage=Triage.green), fit=dataclasses.replace(green.fit, court_across_ft=34.0)
    )
    assert good.signed.colour is Colour.green
    asked: list[frozenset] = []

    def again_with(answers):
        def again(designs):
            asked.append(screen_mod._L_WITHHELD.get())
            taken = screen_mod._L_TAKEN.get()
            taken.add((rect.design.id, len(asked), "next"))
            return [answers[min(len(asked), len(answers)) - 1]]

        return again

    out = q.l_court_next([rect.design], [rect], {rect.design.id: first}, set(), again=again_with([good]))
    assert out == [good] and len(asked) == 1
    asked.clear()
    out = q.l_court_next([rect.design], [rect], {rect.design.id: first}, set(), again=again_with([first]))
    assert out == [rect] and len(asked) == q.L_NEXT_TRIES


# --- U1: steps that land on the drive to the street -----------------------------------


def _landed(s, kind):
    room = {"hits": [{"door": "front door 4", "risers": 2, "run_ft": 4.4, "hits": kind, "by_ft": 4.4}]}
    return dataclasses.replace(s, foundation={**(s.foundation or {}), "stair_room": room})


def test_a_plan_red_on_steps_that_land_on_its_drive_is_searched(green) -> None:  # noqa: F811
    """The read's U1 (12 greens RED, sideways moves found on 8): searched
    though the red search is off, lane or no lane; a landing on anything else
    is not, and neither is a RED on more than its doors."""
    assert pp.SEARCH_RED is False
    red = _red_on(green, fc.STAIR_CHECK, fc.STAIR_ROOM)
    with_lane = dataclasses.replace(red, drawing={**red.drawing, "lane": [[0, 0], [9, 0], [9, 60], [0, 60], [0, 0]]})
    for plan in (red, with_lane):
        assert not pp.red_on_doors(plan)
        assert not pp.red_on_doors(_landed(plan, fc.LOT_LINE))
        assert pp.drive_landed(_landed(plan, fc.DRIVE)) and pp.red_on_doors(_landed(plan, fc.DRIVE))
    more = _landed(red, fc.DRIVE)
    both = dataclasses.replace(more.signed, binds=(*more.signed.binds, flag_plan.Bind("fit_ft", 1.0, 0.5, 0.5)))
    assert not pp.red_on_doors(dataclasses.replace(more, signed=both, screening=both))
    assert not pp.drive_landed(green)
    # Where the room search moved the plan off its drive and onto something
    # else, the first placement's landing still counts.
    first = [{"door": "front door 4", "risers": 2, "run_ft": 4.4, "hits": fc.DRIVE, "by_ft": 4.4}]
    moved = _landed(red, fc.LOT_LINE)
    moved = dataclasses.replace(
        moved, foundation={**moved.foundation, "stair_room": {**moved.foundation["stair_room"], "first_hits": first}}
    )
    assert pp.red_on_doors(moved)


def test_a_drive_landing_stays_red_where_no_spot_clears_it(green) -> None:  # noqa: F811
    """Searched is not passed: where the search moves nothing, or the plan
    it stood elsewhere still fails, the RED stands."""
    red = _landed(_red_on(green, fc.STAIR_CHECK, fc.STAIR_ROOM), fc.DRIVE)
    there = {**red.drawing, "building": [[0, 10], [80, 10], [80, 35], [0, 35], [0, 10]]}

    def unmoved(design):
        return dataclasses.replace(red, drawing=there)

    assert pp.passing_spot(red, again=unmoved, cap=lambda x: x) is red

    def moved_still_red(design):
        pp._PASS.get().moved += 1
        return dataclasses.replace(red, drawing=there)

    assert pp.passing_spot(red, again=moved_still_red, cap=lambda x: x) is red

    def moved_and_clear(design):
        pp._PASS.get().moved += 1
        return dataclasses.replace(green, drawing=there)

    got = pp.passing_spot(red, again=moved_and_clear, cap=lambda x: x)
    assert got.signed.colour is Colour.green and got.drawing == there
    assert got.foundation[pp.KEY]["first_building"] == red.drawing["building"]


# --- U3: Hillsboro's assigned stalls behind a YELLOW strip plan -----------------------

HB = {"juris": "hillsboro", "zone": "R-7"}


def _coloured(s, colour: Colour, *, binds=()):
    """``s`` with both readings set to ``colour``: clean GREEN, YELLOW on its
    drawn entrance (a flag at the yellow line), or RED on ``binds``."""
    held = flag_plan.Flag("ENTRANCE-DRAWN", flag_plan.LOT, "CLOSER_LOOK_ENTRANCE_DRAWN", source="x")

    def one(x):
        return dataclasses.replace(
            x,
            triage={Colour.green: Triage.green, Colour.yellow: Triage.yellow, Colour.red: Triage.red}[colour],
            reasons=() if colour is Colour.green else ("X",),
            flags=(held,) if colour is Colour.yellow else (),
            binds=tuple(flag_plan.Bind(b, 1.0, 0.0, 1.0, source="x") for b in binds),
        )

    out = dataclasses.replace(s, screening=one(s.screening), signed=one(s.signed))
    assert out.signed.colour is colour and out.screening.colour is colour
    return out


@pytest.fixture(scope="module")
def hillsboro(corpus):  # noqa: F811
    from flats.score import relief, slack
    from flats.tests.test_strip_question import row

    lot = lot_from_row(row(120, 170, **HB), corpus.layers)
    (s,) = screen_lot(
        lot, [load_catalog().latest("pod80x25")], rules=corpus,
        policy=slack.load_policy(), relief=relief.load_policy(), step_deg=30.0,
    )
    assert s.rules.get("parking_assigned_stalls_exempt") is True
    plain = dataclasses.replace(lot, facts=dataclasses.replace(lot.facts, stalls_assigned=False))
    return plain, s, slack.load_policy(), relief.load_policy()


def _assigned(monkeypatch, hillsboro, first, alt, *, adjacent=True):
    """:func:`stalls_assigned` asked of ``first``, the assigned plan's whole
    screen answering ``alt``; and how many times that screen was run."""
    lot, _, policy, rel = hillsboro
    asked = []

    def once(assigned, designs, **k):
        assert assigned.facts.stalls_assigned
        asked.append(1)
        return [alt]

    monkeypatch.setattr(q, "_screen_lot_once", once)
    monkeypatch.setattr(q, "assigned_adjacent", lambda s: adjacent)
    out = q.stalls_assigned(first, lot, rules=None, policy=policy, relief=rel, step_deg=30.0, roads=None, bound=True)
    return out, len(asked)


def test_a_green_assigned_plan_beats_a_yellow_strip_plan(hillsboro, monkeypatch) -> None:
    """1S203BD03100 and 1S205CB03000 (rel20, U3): the strip plan binds
    nothing and is YELLOW on its drawn entrance; the assigned-stalls plan is
    GREEN with every stall beside its unit. The GREEN plan is the answer
    (Steph, rulings.yaml 2026-11-03-green-plan-beats-yellow-preferred)."""
    _, s, _, _ = hillsboro
    first, alt = _coloured(s, Colour.yellow), _coloured(s, Colour.green)
    out, asked = _assigned(monkeypatch, hillsboro, first, alt)
    assert out is alt and asked == 1


def test_a_yellow_strip_plan_stands_unless_the_assigned_plan_is_green_and_drawn(hillsboro, monkeypatch) -> None:
    """Never a pass the drawing does not show, and never a swap that is not
    better: the first option stands where the assigned plan is YELLOW too,
    binds something, or does not draw each stall beside its own unit."""
    _, s, _, _ = hillsboro
    first = _coloured(s, Colour.yellow)
    for alt, adjacent in (
        (_coloured(s, Colour.yellow), True),
        (_coloured(s, Colour.red, binds=("fit_ft",)), True),
        (_coloured(s, Colour.green), False),
    ):
        out, asked = _assigned(monkeypatch, hillsboro, first, alt, adjacent=adjacent)
        assert out is first and asked == 1


def test_the_colour_that_counts_is_the_one_the_lots_row_carries(hillsboro, monkeypatch) -> None:
    """The signed reading's colour is the map's. An assigned plan GREEN only
    on the other reading is a YELLOW for a YELLOW: the first option stands."""
    _, s, _, _ = hillsboro
    first = _coloured(s, Colour.yellow)
    half = dataclasses.replace(_coloured(s, Colour.green), signed=first.signed)
    out, asked = _assigned(monkeypatch, hillsboro, first, half)
    assert out is first and asked == 1


def test_a_green_strip_plan_is_never_asked_again(hillsboro, monkeypatch) -> None:
    _, s, _, _ = hillsboro
    first = _coloured(s, Colour.green)
    out, asked = _assigned(monkeypatch, hillsboro, first, _coloured(s, Colour.green))
    assert out is first and asked == 0


def test_a_red_strip_plan_is_tried_as_before(hillsboro, monkeypatch) -> None:
    """Unchanged: a strip plan RED only on what the strip moves takes the
    assigned plan wherever that binds nothing, YELLOW or GREEN; RED on
    anything else it is not asked."""
    _, s, _, _ = hillsboro
    first = _coloured(s, Colour.red, binds=("fit_ft",))
    alt = _coloured(s, Colour.yellow)
    out, asked = _assigned(monkeypatch, hillsboro, first, alt)
    assert out is alt and asked == 1
    other = _coloured(s, Colour.red, binds=("fit_ft", "min_lot_area_sqft"))
    out, asked = _assigned(monkeypatch, hillsboro, other, alt)
    assert out is other and asked == 0
