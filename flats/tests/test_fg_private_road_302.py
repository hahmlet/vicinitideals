"""The passing-plan search caps each drive reading before the worse is kept
(fg-private-road-302).

rel23 move read: 32E04DC01100 (Oregon City, R-3.5) went RED to GREEN. Its
plan at the south spot fails the six-step cap (back door 1 at 55.4 in against
51.5 in). The lot has a doubtful private drive (Ira Ln, ``drive_off_lot``),
so it is screened with that line and without it, the worse kept
(:func:`flats.ingest.quadfit.drive_reading`; Steph 2026-11-28, rulings.yaml
2026-11-28-private-drive-is-the-street-for-doors: "that doubt holds it out of
GREEN"). Inside the passing search the two readings were compared before the
cap: the first, moved north on a drive over Ira Ln, GREEN; the second,
still at the south spot, GREEN only because its doors were not yet read. The
first was kept and capped, the second never met the cap, and the lot read
GREEN. Now each reading is capped on its own before the worse is kept, so
the south spot's RED stands, whatever is ruled on reading a private road as
a local street (coordinator call C6).
"""

from __future__ import annotations

import dataclasses

import pytest

from flats.foundation import cap as caps
from flats.ingest import foundation_cap as fc
from flats.ingest import passing_plan as pp
from flats.score.flags import Colour
from flats.tests.test_passing_plan import HERE, THERE, _held, _red_on

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def green():
    """test_passing_plan's GREEN plan, on an envelope s5o cut: a reading
    fitted on quadfit's own envelope is no reading at all to
    :func:`flats.ingest.quadfit._worse`, which would hold every answer here."""
    from flats.score.screen import Triage
    from flats.tests.test_historic_lists import _screened

    s = _screened("1S3E10BC  -99999", zone="R-5", jurisdiction="gresham")
    clean = dataclasses.replace(s.signed, triage=Triage.green, binds=(), flags=(), reasons=())
    return dataclasses.replace(
        s, signed=clean, screening=clean, drawing=HERE, foundation={"state": caps.FITS},
        envelope=dataclasses.replace(s.envelope, source="s5o"),
    )


def _capped_by_spot(s):
    """The six-step cap as the lot reads it: the first (south) spot over the
    cap, the moved (north) spot clear."""
    if s.drawing == HERE:
        return _red_on(s, fc.CHECK, fc.FOUNDATION_STEPS_CAP)
    return s


def _both(first_reading, second_reading):
    def again(design):
        pp._PASS.get().moved += 1
        return first_reading, second_reading
    return again


@pytest.fixture
def red_search(monkeypatch):
    monkeypatch.setattr(pp, "SEARCH_RED", True)


def test_32E04DC01100_the_unmoved_reading_meets_the_cap(red_search, green) -> None:
    """The moved reading (over the private drive) is GREEN, the reading
    without the drive stays at the first spot and fails the cap there: the
    lot stays RED, as in rel22."""
    from flats.ingest.quadfit import _worse

    first = _red_on(green, fc.CHECK, fc.FOUNDATION_STEPS_CAP)
    moved = dataclasses.replace(green, drawing=THERE)
    stayed = dataclasses.replace(green, drawing=HERE)  # GREEN before the cap
    out = pp.passing_spot(first, again=_both(moved, stayed), cap=_capped_by_spot, worse=_worse)
    assert out is first
    assert out.signed.colour is Colour.red
    # Either order of the readings.
    out = pp.passing_spot(first, again=_both(stayed, moved), cap=_capped_by_spot, worse=_worse)
    assert out is first


def test_the_old_comparison_before_the_cap_would_have_read_green(red_search, green) -> None:
    """What the search did before: one answer, the worse of two readings
    GREEN before the cap, kept as the moved one and capped alone."""
    first = _red_on(green, fc.CHECK, fc.FOUNDATION_STEPS_CAP)
    moved = dataclasses.replace(green, drawing=THERE)

    def kept_before_cap(design):
        pp._PASS.get().moved += 1
        return moved

    out = pp.passing_spot(first, again=kept_before_cap, cap=_capped_by_spot)
    assert out.signed.colour is Colour.green


def test_both_readings_passing_still_win(red_search, green) -> None:
    """Where each reading passes every check after its cap, the moved plan
    is taken as before, and the facts say two readings were read."""
    from flats.ingest.quadfit import _worse

    first = _red_on(green, fc.CHECK, fc.FOUNDATION_STEPS_CAP)
    moved = dataclasses.replace(green, drawing=THERE)
    out = pp.passing_spot(first, again=_both(moved, moved), cap=_capped_by_spot, worse=_worse)
    assert out.signed.colour is Colour.green and out.drawing == THERE
    assert out.foundation[pp.KEY]["readings"] == 2


def test_a_yellow_whose_other_reading_holds_at_the_first_spot_stays(green) -> None:
    """The yellow case too: the other reading near the cap at the first
    spot keeps the first answer."""
    from flats.ingest.quadfit import _worse

    first = _held(green, fc.NEAR_FLAG)

    def cap(s):
        return _held(s, fc.NEAR_FLAG) if s.drawing == HERE else s

    moved = dataclasses.replace(green, drawing=THERE)
    stayed = dataclasses.replace(green, drawing=HERE)
    assert pp.passing_spot(first, again=_both(moved, stayed), cap=cap, worse=_worse) is first


def test_a_reading_alone_never_makes_the_search_greener(red_search, green) -> None:
    """1N128CD08400: each reading alone passed (a reading screened alone may
    take another form than the two together), the whole screen held YELLOW
    on the street's unread class. The whole screen's answer stays in the
    comparison, so the YELLOW stands."""
    from flats.ingest.quadfit import _worse

    first = _red_on(green, fc.CHECK, fc.FOUNDATION_STEPS_CAP)
    moved = dataclasses.replace(green, drawing=THERE)
    whole = _held(moved, "ACCESS-STREET-RANK-UNKNOWN", reason="STREET_RANK_UNKNOWN")

    def again(design):
        pp._PASS.get().moved += 1
        return whole, moved, moved

    out = pp.passing_spot(first, again=again, cap=_capped_by_spot, worse=_worse)
    assert out.signed.colour is not Colour.green


def test_two_readings_with_no_way_to_keep_the_worse_take_nothing(red_search, green) -> None:
    first = _red_on(green, fc.CHECK, fc.FOUNDATION_STEPS_CAP)
    moved = dataclasses.replace(green, drawing=THERE)
    assert pp.passing_spot(first, again=_both(moved, moved), cap=lambda x: x) is first


def test_foundation_checked_screens_each_reading_on_its_own(green, monkeypatch) -> None:
    """:func:`flats.ingest.quadfit.foundation_checked`'s search screens a lot
    with a doubtful drive whole and once per reading (the lot without its
    second reading, then the second reading), caps each, and keeps the worst:
    the reading left at the first spot holds the lot YELLOW there."""
    from flats.ingest import quadfit

    without = dataclasses.replace(green.lot, tlid="second reading", second=None)
    lot = dataclasses.replace(green.lot, second=without)
    seen = []

    def plain(here, designs, **kw):
        searched = pp._PASS.get()
        seen.append((here.tlid, here.second is None, searched is not None))
        if searched is not None and here.tlid != "second reading":
            searched.moved += 1
            return [dataclasses.replace(green, drawing=THERE, design=designs[0])]
        return [dataclasses.replace(green, design=designs[0])]

    def cap(s, **kw):
        near = s.drawing == HERE
        facts = {"state": caps.NEAR if near else caps.FITS, "words": "w", "stair_room": {"hits": [], "need": {}}}
        return dataclasses.replace(s, foundation=facts, screening=fc._apply(s.screening, facts),
                                   signed=fc._apply(s.signed, facts))

    monkeypatch.setattr(quadfit, "_screen_lot_plain", plain)
    monkeypatch.setattr(fc, "checked", cap)
    kw = dict(rules=None, policy=None, relief=None, step_deg=30.0, roads=None, terrain=object())
    start = dataclasses.replace(green, lot=lot)
    (out,) = quadfit.foundation_checked(lot, [green.design], [start], **kw)
    assert seen == [(green.lot.tlid, False, True), (green.lot.tlid, True, True), ("second reading", True, True)]
    assert out.signed.colour is Colour.yellow and out.drawing == HERE
    assert pp.KEY not in (out.foundation or {})

    # An applicant's choice between the readings (second_better) is screened
    # whole, as before: the better is kept, and the cap on it answers.
    seen.clear()
    chosen = dataclasses.replace(lot, second_better=True)
    (out,) = quadfit.foundation_checked(chosen, [green.design], [dataclasses.replace(green, lot=chosen)], **kw)
    assert seen == [(green.lot.tlid, False, True)]
    assert out.signed.colour is Colour.green and out.drawing == THERE
