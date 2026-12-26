"""Steph's ruling of 2026-10-15: "'Townhomes' will have separate lots. If we
build a 4 unit apartment building, they would not."

The pod is screened in either form, whichever the zone allows. As an
apartment building it sits on the one lot, as before. As townhouses the lot
is divided into four unit lots: a use the code grants only to attached
single-unit dwellings / townhouses on their own lots is then no blocker, but
each unit lot has to meet the zone's townhouse standards -- four of them side
by side along the street. The lot takes the better colour, and where only
the townhouse form clears it, it carries LAND-DIVISION ("needs a land
division into 4 unit lots"), severity 2, below the yellow line.

And, Steph the same day: "I need to know which of the two works on every lot
(or if both/neither)." Both forms are screened on every lot and recorded
beside the colour (``Screened.forms``): each form's colour, what holds a form
that is not GREEN, and which works -- ``both``, ``apartment``, ``townhomes``
or ``neither``.
"""

from __future__ import annotations

import dataclasses
import json
import math
from dataclasses import replace

import pytest

pytest.importorskip("shapely")

import shapely  # noqa: E402
from shapely.geometry import Polygon, box  # noqa: E402

from flats.designs.model import Plat  # noqa: E402
from flats.ingest import quadfit  # noqa: E402
from flats.ingest.quadfit import (  # noqa: E402
    LAND_DIVISION,
    _screen_plat,
    _townhouse_row_angles,
    envelope_for,
    lot_from_row,
    screen_lot,
    townhouse,
)
from flats.fit.rectangle import Fitter  # noqa: E402
from flats.rules.loader import load_rules  # noqa: E402
from flats.rules.net_area import MEASURED  # noqa: E402
from flats.rules.resolver import RuleSet  # noqa: E402
from flats.score import relief, slack  # noqa: E402
from flats.score.configure import configure  # noqa: E402
from flats.score.flags import Colour, load_registry  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.score.paper import lot_standard, townhouse_only  # noqa: E402
from flats.score.screen import LotFacts, fit_for, screen  # noqa: E402
from flats.score.slack import Verdict  # noqa: E402
from flats.tests.test_fire import X0, Y0, bridge_row, pod  # noqa: E402
from flats.tests.test_round2_rulings import fit, run  # noqa: E402
from flats.tests.test_round2_rulings import rules as _rules  # noqa: E402

pytestmark = pytest.mark.unit

#: Every overlay the net-area denominator subtracts, measured and empty, so a
#: density standard on net acres is settled rather than flagged unmeasured.
NO_OVERLAYS = {c: 0.0 for cols in MEASURED.values() for c in cols}


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules())


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


def row(jurisdiction: str, zone: str, *, width: float = 80.0, depth: float = 120.0) -> dict:
    """A plain interior lot, ``width`` along the street and ``depth`` back,
    inside the UGB with every net-area overlay measured empty."""
    edges = [
        [X0, Y0, X0 + width, Y0, "F"],
        [X0 + width, Y0, X0 + width, Y0 + depth, "S"],
        [X0 + width, Y0 + depth, X0, Y0 + depth, "R"],
        [X0, Y0 + depth, X0, Y0, "S"],
    ]
    return bridge_row(
        jurisdiction=jurisdiction,
        zone=zone,
        inside_ugb=True,
        area_sqft=width * depth,
        frontage_ft=width,
        lot_width_ft=width,
        lot_depth_ft=depth,
        # 2026-12-01 (rel16 round 3): width-line (fd78632ee) reads Fairview's
        # width rows at the front property line too (FMC 19.30.030.A row 5),
        # unmeasured where s4 gave no such line. The lot's front line is
        # measured here as s4 does for a real lot; these tests are not about it.
        lot_widths_json=json.dumps({"front_line": width}),
        edges_json=json.dumps(edges),
        wkb=shapely.to_wkb(box(X0 + 5, Y0 + 10, X0 + width - 5, Y0 + depth - 5)),
        lot_wkb=shapely.to_wkb(box(X0, Y0, X0 + width, Y0 + depth)),
        # 2026-11-13 (drive-spacing, FOLLOWUPS 178): this city now holds a
        # driveway-spacing rule; the lot's frontage is read clear, as it would be
        # mid-block on a local street. These tests are not about spacing.
        driveway_spacing="clear",
        **NO_OVERLAYS,
    )


def slanted_row(
    jurisdiction: str,
    zone: str,
    *,
    normal_width: float = 105.0,
    side_bearing: float = 70.0,
    side_bearings: tuple[float, float] | None = None,
    frontage_ft: float | None = None,
    side_length_ft: float = 220.0,
) -> dict:
    """A lot with a slanted side-line bearing."""
    if side_bearings is None:
        side_bearings = (side_bearing, side_bearing)
    bearings = tuple(math.radians(bearing) for bearing in side_bearings)
    vectors = [
        (side_length_ft * math.cos(bearing), side_length_ft * math.sin(bearing))
        for bearing in bearings
    ]
    frontage = (
        frontage_ft
        if frontage_ft is not None
        else normal_width / math.sin(bearings[0])
    )
    points = [
        (X0, Y0),
        (X0 + frontage, Y0),
        (X0 + frontage + vectors[0][0], Y0 + vectors[0][1]),
        (X0 + vectors[1][0], Y0 + vectors[1][1]),
    ]
    lot = Polygon(points)
    edges = [
        [*points[0], *points[1], "F"],
        [*points[1], *points[2], "S"],
        [*points[2], *points[3], "R"],
        [*points[3], *points[0], "S"],
    ]
    return bridge_row(
        jurisdiction=jurisdiction,
        zone=zone,
        inside_ugb=True,
        area_sqft=lot.area,
        frontage_ft=frontage,
        lot_width_ft=frontage,
        lot_depth_ft=max(y for _, y in points) - Y0,
        # 2026-12-01 (rel16 round 3): width-line (fd78632ee) reads Fairview's
        # width rows at the front property line too (FMC 19.30.030.A row 5),
        # unmeasured where s4 gave no such line. The lot's front line is
        # measured here as s4 does for a real lot; these tests are not about it.
        lot_widths_json=json.dumps({"front_line": frontage}),
        edges_json=json.dumps(edges),
        front_bearings_json="[0.0]",
        wkb=shapely.to_wkb(lot),
        lot_wkb=shapely.to_wkb(lot),
        **NO_OVERLAYS,
    )


def with_side_bearings(lot, bearings, lengths=None, *, front_bearing=None):
    assert lot.edges is not None
    edges = list(lot.edges.edges)
    side_indexes = [i for i, edge in enumerate(edges) if edge.cls is quadfit.EdgeClass.side]
    assert len(side_indexes) == len(bearings)
    if lengths is not None:
        assert len(lengths) == len(bearings)
    for offset, index in enumerate(side_indexes):
        changes = {"bearing_deg": bearings[offset]}
        if lengths is not None:
            changes["length_ft"] = lengths[offset]
        edges[index] = replace(edges[index], **changes)
    if front_bearing is not None:
        for index, edge in enumerate(edges):
            if edge.cls is quadfit.EdgeClass.front:
                edges[index] = replace(edge, bearing_deg=front_bearing)
    return replace(lot, edges=replace(lot.edges, edges=tuple(edges)))


def wide():
    """The 80 x 25 pod: four homes 20 ft wide."""
    from flats.designs.model import load_catalog

    return load_catalog().latest("pod80x25")


def pitched(design):
    """The same pod under a pitched roof.

    Fairview's village zones refuse a flat roof (FDC 19.145.040, 19.150.050;
    design-districts chunk 3), and the pod's roof is flat, so every Fairview
    village lot is RED on the roof. These tests are about the plat, not the
    roof, so they screen a pod that clears it."""
    return design.model_copy(update={"roof_pitch_in_12": 6})


def both(corpus, policies, r: dict, design=None):
    """The apartment form alone, and what the bridge answers."""
    design = pod() if design is None else design
    lot = lot_from_row(r, corpus.layers)
    (one,) = _screen_plat(
        lot, [design], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )
    (got,) = screen_lot(
        lot, [design], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )
    return one, got


def land_division(s) -> list:
    return [f for f in s.signed.flags if f.code == LAND_DIVISION]


# --- the ruling, on the lots that asked it ------------------------------------


@pytest.mark.parametrize("zone", ["VMU", "VA"])
def test_a_fairview_village_lot_passes_as_townhouses_with_the_flag(corpus, policies, zone) -> None:
    """FMC 19.135.010 row c (VMU, attached single-unit dwellings) and
    19.125.030(A) (VA, townhouses): the four homes only on their own lots. As
    one apartment building the lot is red on the use table; as four unit lots
    it clears, GREEN, and says it needs the land division."""
    one, got = both(corpus, policies, row("fairview", zone), design=pitched(pod()))

    assert one.signed.colour is Colour.red
    assert any(b.check == "use" for b in one.signed.binds)

    assert got.design.plat is Plat.unit_lots
    assert got.design.key == pod().key  # the pod's own row, not a new design
    (flag,) = land_division(got)
    assert "land division into 4 unit lots" in flag.source
    forms = got.forms
    assert forms["kept"] == "townhomes"
    if zone == "VMU":
        # VMU's shallow front yard let the building stand inside Fairview's 15
        # ft driveway clear-vision triangle (FDC 19.162.020(O)) under the
        # middle-way curb ruling: held YELLOW on that (FOLLOWUPS 161) until the
        # search stood it 15 ft back, clear of it (FOLLOWUPS 373).
        assert got.drawing["building"] and min(y for _, y in got.drawing["building"]) >= Y0 + 15.0 - 0.01
    assert got.signed.colour is Colour.green
    assert forms["works_as"] == "townhomes"
    assert forms["townhomes"] == {"colour": "green"}
    assert forms["apartment"]["colour"] == "red"
    assert [b["check"] for b in forms["apartment"]["binds"]] == ["use"]


@pytest.mark.parametrize("zone", ["VMU", "VA"])
def test_the_flat_roofed_pod_is_red_on_a_fairview_village_lot(corpus, policies, zone) -> None:
    """The catalogued pod's roof is flat, and FDC 19.145.040 (VA) and
    19.150.050 (VMU) refuse a flat roof: RED in either form, on the roof."""
    _, got = both(corpus, policies, row("fairview", zone))
    assert got.signed.colour is Colour.red
    assert any(b.check == "roof_pitch" for b in got.signed.binds)


def test_a_village_townhouse_lot_passes_and_a_narrow_one_stays_red(corpus, policies) -> None:
    """FMC 19.120.020(B): townhouses are permitted outright in VTH and a
    quadplex is not listed. 19.120.040(A)-(B) ask 2,000 sq ft and 20 ft of
    width of every lot. The 80 ft pod's homes are 20 ft wide, so its middle
    lots meet the width and, 120 ft deep, the area: a 100 x 120 lot clears
    with the flag. A 60 ft lot is red on the width."""
    one, got = both(corpus, policies, row("fairview", "VTH", width=100.0), design=pitched(wide()))
    assert one.signed.colour is Colour.red
    assert got.design.plat is Plat.unit_lots
    assert got.signed.colour is Colour.green
    assert land_division(got)

    one, got = both(corpus, policies, row("fairview", "VTH", width=60.0), design=pitched(wide()))
    assert got.signed.colour is Colour.red
    assert got.design.plat is Plat.one_lot
    assert not land_division(got)
    # Neither form works, and the record says why each fails: the use table
    # for the apartment building, the unit-lot width for the townhouses.
    assert got.forms["works_as"] == "neither"
    townhomes = {b["check"] for b in got.forms["townhomes"]["binds"]}
    assert "min_lot_width_ft" in townhomes
    assert "use" not in townhomes
    assert "use" in {b["check"] for b in got.forms["apartment"]["binds"]}


def test_a_home_lot_is_one_home_wide_however_big_the_parcel(corpus, policies) -> None:
    """The bound of b1bd20ff: the 56 ft pod GREEN as townhouses on big lots in
    zones whose townhouse lots must be wider than its 14 ft homes. A middle
    home lot runs between two party walls; a bigger parcel does not widen it.
    Fairview VTH's 20 ft (19.120.040(B)) refuses it on a 200 x 200 lot, and
    its 2,000 sq ft area too (14 ft x 120 ft is 1,680)."""
    _, got = both(corpus, policies, row("fairview", "VTH", width=200.0, depth=120.0))
    assert got.signed.colour is Colour.red
    assert got.forms["works_as"] == "neither"
    binds = {b["check"]: b for b in got.forms["townhomes"]["binds"]}
    assert binds["home_lot_width_ft"]["observed"] == 14.0
    assert binds["home_lot_width_ft"]["threshold"] == 20.0
    assert binds["home_lot_area_sqft"]["observed"] == 14.0 * 120.0


def test_the_flag_sits_below_the_yellow_line_and_says_why() -> None:
    entry = load_registry()[LAND_DIVISION]
    assert entry.severity < 3
    assert entry.description.startswith("Needs a land division into 4 unit lots")
    assert "TOWNHOUSE_PLAT" in entry.raised_from


def test_a_lot_that_misses_a_unit_lot_standard_keeps_its_townhomes_red(corpus, policies) -> None:
    """Milwaukie GMU takes the building by right only as rowhouses (Table
    19.303.2), and Table 19.303.3 asks 25 ft of street frontage of every lot
    (A.2): four unit lots need 100 ft, and this deep lot has 80, so the
    townhomes are red and no land division is offered. The one-lot quadplex
    is a conditional use there, which ORS 197A.400 reduces to the clear and
    objective standards (rulings.yaml 2026-10-15-clear-objective-green-flag;
    rel19-fix): the apartment answer stands, flagged, and never green on this
    sketch's unobserved facts."""
    one, got = both(corpus, policies, row("milwaukie", "GMU", depth=220.0))

    assert one.signed.colour is Colour.yellow
    assert "CLEAR-OBJECTIVE" in {f.code for f in one.signed.flags}
    assert got.signed.colour is Colour.yellow
    assert got.design.plat is Plat.one_lot
    assert not land_division(got)
    assert got.forms["kept"] == "apartment"
    assert got.forms["townhomes"]["colour"] == "red"

    lot = lot_from_row(row("milwaukie", "GMU", depth=220.0), corpus.layers)
    (twin,) = _screen_plat(
        lot, [townhouse(pod())], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )
    frontage = next(c for c in twin.screening.checks if c.check == "min_frontage_ft")
    assert (frontage.threshold, frontage.verdict) == (100.0, Verdict.fails)
    assert not any(b.check == "use" for b in twin.signed.binds)


def test_a_zone_that_says_nothing_of_unit_lots_is_not_asked_twice(
    corpus, policies, monkeypatch
) -> None:
    """Fairview VO refuses four homes in every form (19.130) and states no
    townhouse row: the twin would be the same screen twice, so it is not run,
    and the apartment answer is the answer -- for both forms, which the
    record says."""
    calls = []
    real = quadfit._screen_plat

    def counted(lot, designs, **kw):
        calls.append(tuple(d.plat for d in designs))
        return real(lot, designs, **kw)

    monkeypatch.setattr(quadfit, "_screen_plat", counted)
    lot = lot_from_row(row("fairview", "VO"), corpus.layers)
    (got,) = screen_lot(
        lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )

    assert calls == [(Plat.one_lot,)]
    assert got.signed.colour is Colour.red
    assert got.design.plat is Plat.one_lot
    assert not land_division(got)
    assert got.forms["works_as"] == "neither"
    assert got.forms["townhomes"]["screened"] is False
    assert got.forms["townhomes"]["colour"] == "red"


def test_a_lot_green_as_an_apartment_building_carries_no_flag(
    corpus, policies, monkeypatch
) -> None:
    """Portland RM1 takes the pod on one lot: GREEN, no land division asked.
    The townhouse form is screened all the same -- the zone states its own
    numbers for unit lots -- and works too, so the lot works both ways and
    keeps the apartment answer."""
    calls = []
    real = quadfit._screen_plat

    def counted(lot, designs, **kw):
        calls.append(tuple(d.plat for d in designs))
        return real(lot, designs, **kw)

    monkeypatch.setattr(quadfit, "_screen_plat", counted)
    lot = lot_from_row(row("portland", "RM1"), corpus.layers)
    (got,) = screen_lot(
        lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )

    assert got.signed.colour is Colour.green
    assert got.design.plat is Plat.one_lot
    assert not land_division(got)
    assert calls == [(Plat.one_lot,), (Plat.unit_lots,)]
    assert got.forms == {
        "works_as": "both",
        "kept": "apartment",
        "apartment": {"colour": "green"},
        "townhomes": {"colour": "green"},
    }


def test_the_record_rides_into_the_bridge_row(corpus, policies) -> None:
    """``row_for`` writes the record as JSON, the loader reads it into
    ``lot_results.checks["forms"]`` -- no new column."""
    from flats.ingest.assign import ROW_COLUMNS
    from scripts.flats_load_bridge import result_checks

    # VA, not VMU: a VMU lot is held YELLOW on the driveway clear-vision area
    # since sight-triangles (FOLLOWUPS 161; rel7 assembly, 2026-11-10).
    _, got = both(corpus, policies, row("fairview", "VA"), design=pitched(pod()))
    written = quadfit.row_for(got)
    assert "forms" in ROW_COLUMNS  # a synthetic row carries the column too
    assert json.loads(written["forms"])["works_as"] == "townhomes"
    assert result_checks(written)["forms"]["works_as"] == "townhomes"


def _turned(s, colour: Colour):
    """``s`` as a last step that turns it ``colour`` would leave it."""
    from flats.score import flags as flag_plan
    from flats.score.screen import CLOSER_LOOK_RESOURCE

    if colour is Colour.green:
        return s
    if colour is Colour.yellow:
        flag = flag_plan.make(
            "RESOURCE-PERMIT", CLOSER_LOOK_RESOURCE, {"lot": flag_plan.LOT, "fact": "a_late_step"}, source="mapped"
        )
        change = {"flags": (*s.signed.flags, flag)}
    else:
        bind = flag_plan.Bind(check="foundation_steps_cap", observed=55.2, threshold=51.5, shortfall=3.7, source="late")
        change = {"binds": (bind,)}
    return replace(s, screening=replace(s.screening, **change), signed=replace(s.signed, **change))


@pytest.mark.parametrize("last", ["stream_checked", "each_reading", "after"])
@pytest.mark.parametrize("colour", [Colour.yellow, Colour.red])
def test_the_row_says_of_the_forms_what_the_last_step_left(corpus, policies, monkeypatch, last, colour) -> None:
    """FOLLOWUPS 364: 569 live lots a late check turned RED or YELLOW still
    read as working. The lot is GREEN both ways until its last step; whichever
    step that is -- one after everything the screen does today included -- the
    row's record follows the row's colour."""
    monkeypatch.setitem(quadfit._WORKER, "rules", corpus)
    for name, value in {
        "designs": [pod()], "policy": policies[0], "relief": policies[1], "step_deg": 30.0, "corridors": (),
        "roads": None, "terrain": None,
    }.items():
        monkeypatch.setitem(quadfit._WORKER, name, value)
    (before,) = quadfit._work_chunk([row("portland", "RM1")])
    assert (before["colour"], json.loads(before["forms"])["works_as"]) == ("green", "both")

    if last == "stream_checked":
        monkeypatch.setattr(quadfit, "stream_checked", lambda s, lot: _turned(s, colour))
    elif last == "each_reading":
        monkeypatch.setattr(quadfit.each_reading, "checked", lambda lot, designs, got, ask: [_turned(s, colour) for s in got])
    else:
        real = quadfit.screen_lot
        monkeypatch.setattr(quadfit, "screen_lot", lambda *a, **kw: [_turned(s, colour) for s in real(*a, **kw)])
    (after,) = quadfit._work_chunk([row("portland", "RM1")])

    forms = json.loads(after["forms"])
    assert after["colour"] == colour.value
    assert forms["works_as"] == "neither"
    worn = forms[forms["kept"]]
    assert worn["colour"] == colour.value
    assert [b["check"] for b in worn["binds"]] == [b["check"] for b in json.loads(after["binds"] or "[]")]
    assert {f["code"] for f in worn["flags"]} == {f["code"] for f in json.loads(after["flags"] or "[]")} - {"LAND-DIVISION"}
    if last == "after":
        assert forms["townhomes"] == {"colour": "unknown", "unfinished": True}
    else:  # a step of the screen is asked of the townhouses too (FOLLOWUPS 369)
        assert forms["townhomes"]["colour"] == colour.value


def _late(monkeypatch, colours: dict) -> list:
    """The screen's last steps turn each form (by its plat) that colour;
    the forms put through them, in order."""
    asked = []

    def checked(lot, designs, got, ask):
        asked.extend(s.design.plat for s in got)
        return [_turned(s, colours[s.design.plat]) for s in got]

    monkeypatch.setattr(quadfit.each_reading, "checked", checked)
    return asked


def _portland(corpus, policies):
    (got,) = screen_lot(
        lot_from_row(row("portland", "RM1"), corpus.layers), [pod()], rules=corpus, policy=policies[0],
        relief=policies[1], step_deg=30.0,
    )
    return got


@pytest.mark.parametrize("late", [Colour.yellow, Colour.red])
def test_townhouses_that_pass_to_the_end_carry_a_lot_a_late_check_failed(corpus, policies, monkeypatch, late) -> None:
    """FOLLOWUPS 369 (1S1E06CB  -02800): the forms tie, the apartment plan is
    kept, and a check after that fails it alone."""
    asked = _late(monkeypatch, {Plat.one_lot: late, Plat.unit_lots: Colour.green})
    got = _portland(corpus, policies)

    assert asked == [Plat.one_lot, Plat.unit_lots]
    assert got.signed.colour is Colour.green and got.design.plat is Plat.unit_lots
    assert len(land_division(got)) == 1
    forms = json.loads(quadfit.row_for(got)["forms"])
    assert (forms["works_as"], forms["kept"]) == ("townhomes", "townhomes")
    assert forms["apartment"]["colour"] == late.value and forms["townhomes"]["colour"] == "green"


@pytest.mark.parametrize(
    ("apartment", "townhomes"),
    [(Colour.yellow, Colour.yellow), (Colour.yellow, Colour.red), (Colour.red, Colour.red)],
)
def test_townhouses_the_last_checks_fail_open_nothing(corpus, policies, monkeypatch, apartment, townhomes) -> None:
    """No GREEN, and no other colour, on a part-way answer: the last checks
    are asked of the townhouses as of any lot, and the record says how both
    forms ended."""
    _late(monkeypatch, {Plat.one_lot: apartment, Plat.unit_lots: townhomes})
    got = _portland(corpus, policies)

    assert got.signed.colour is apartment and got.design.plat is Plat.one_lot and not land_division(got)
    forms = json.loads(quadfit.row_for(got)["forms"])
    assert (forms["works_as"], forms["kept"]) == ("neither", "apartment")
    assert forms["townhomes"]["colour"] == townhomes.value


def test_townhouses_less_red_than_the_lot_are_taken_yellow(corpus, policies, monkeypatch) -> None:
    _late(monkeypatch, {Plat.one_lot: Colour.red, Plat.unit_lots: Colour.yellow})
    got = _portland(corpus, policies)
    assert got.signed.colour is Colour.yellow and len(land_division(got)) == 1


def test_a_green_lot_is_never_asked_again(corpus, policies, monkeypatch) -> None:
    """Its colour cannot fall for what the other form does, and costs no time."""
    asked = _late(monkeypatch, {Plat.one_lot: Colour.green, Plat.unit_lots: Colour.red})
    got = _portland(corpus, policies)
    assert got.signed.colour is Colour.green and asked == [Plat.one_lot]


def _townhouses_kept(monkeypatch) -> None:
    """Part way through the screen the townhouses are the form kept, the pod
    on its one lot having read as well (:func:`quadfit.townhouse_checked`'s
    tie, FOLLOWUPS 363)."""
    real = quadfit.townhouse_checked

    def kept(lot, got, **kw):
        out = real(lot, got, **kw)
        if any(s.forms is None for s in out):  # one form alone was asked for
            return out
        twins = quadfit._screen_plat(lot, [townhouse(s.design) for s in got], **kw)
        return [
            replace(quadfit.land_division_flagged(twin), forms={**s.forms, "kept": "townhomes"})
            for s, twin in zip(out, twins)
        ]

    monkeypatch.setattr(quadfit, "townhouse_checked", kept)


@pytest.mark.parametrize("ends", [Colour.green, Colour.yellow])
def test_a_pod_on_one_lot_is_not_lost_to_townhouses_a_late_check_failed(corpus, policies, monkeypatch, ends) -> None:
    """FOLLOWUPS 369 the other way round (1S1E19BC  -05200): the townhouses
    are kept, the steps fail them, and the pod on its one lot had read as well."""
    _townhouses_kept(monkeypatch)
    asked = _late(monkeypatch, {Plat.one_lot: ends, Plat.unit_lots: Colour.red})
    got = _portland(corpus, policies)

    assert asked == [Plat.unit_lots, Plat.one_lot]
    assert got.signed.colour is ends and got.design.plat is Plat.one_lot and not land_division(got)
    forms = json.loads(quadfit.row_for(got)["forms"])
    assert forms["kept"] == "apartment" and forms["apartment"]["colour"] == ends.value
    assert forms["townhomes"]["colour"] == "red"


@pytest.mark.parametrize("late", [Colour.yellow, Colour.red])
def test_a_pod_on_one_lot_that_ends_no_better_leaves_the_townhouses(corpus, policies, monkeypatch, late) -> None:
    """No colour on a part-way answer: both forms' records say how they ended."""
    _townhouses_kept(monkeypatch)
    _late(monkeypatch, {Plat.one_lot: Colour.red, Plat.unit_lots: late})
    got = _portland(corpus, policies)

    assert got.signed.colour is late and got.design.plat is Plat.unit_lots and len(land_division(got)) == 1
    forms = json.loads(quadfit.row_for(got)["forms"])
    assert forms["kept"] == "townhomes" and forms["townhomes"]["colour"] == late.value
    assert forms["apartment"]["colour"] == "red"  # not "unknown": it was put to the end


def test_green_townhouses_are_kept_without_asking_the_pod_on_one_lot(corpus, policies, monkeypatch) -> None:
    _townhouses_kept(monkeypatch)
    asked = _late(monkeypatch, {Plat.one_lot: Colour.red, Plat.unit_lots: Colour.green})
    got = _portland(corpus, policies)
    assert got.signed.colour is Colour.green and asked == [Plat.unit_lots]


def _written(corpus, policies, monkeypatch, *, part_way: bool = False) -> dict:
    """The Portland RM1 lot's row as the batch writes it; ``part_way``, with
    a GREEN lot's other form left at its part-way answer."""
    monkeypatch.setitem(quadfit._WORKER, "rules", corpus)
    for name, value in {
        "designs": [pod()], "policy": policies[0], "relief": policies[1], "step_deg": 30.0, "corridors": (),
        "roads": None, "terrain": None,
    }.items():
        monkeypatch.setitem(quadfit._WORKER, name, value)
    if part_way:
        with quadfit.other_form_part_way():
            (got,) = quadfit._work_chunk([row("portland", "RM1")])
    else:
        (got,) = quadfit._work_chunk([row("portland", "RM1")])
    return got


def _all_but_forms(written: dict) -> dict:
    return {k: v for k, v in written.items() if k != "forms"}


def test_a_green_lot_whose_townhouses_fail_a_last_check_works_as_an_apartment(corpus, policies, monkeypatch) -> None:
    """FOLLOWUPS 369 leftover (1N1E36BC  -03600): GREEN both ways part way,
    the townhouses YELLOW to the end. The lot's row is what it was, field by
    field; only the record says the townhouses do not work."""
    asked = _late(monkeypatch, {Plat.one_lot: Colour.green, Plat.unit_lots: Colour.yellow})
    before = _written(corpus, policies, monkeypatch, part_way=True)
    assert asked == [Plat.one_lot]
    assert json.loads(before["forms"])["works_as"] == "both"  # today's record, switched off
    asked.clear()

    after = _written(corpus, policies, monkeypatch)
    assert asked == [Plat.one_lot, Plat.unit_lots]
    assert after["colour"] == "green"
    assert _all_but_forms(after) == _all_but_forms(before)
    forms = json.loads(after["forms"])
    assert (forms["works_as"], forms["kept"]) == ("apartment", "apartment")
    assert forms["apartment"] == {"colour": "green"}
    assert forms["townhomes"]["colour"] == "yellow"
    assert {f["code"] for f in forms["townhomes"]["flags"]} >= {"RESOURCE-PERMIT"}

    from scripts.flats_load_bridge import result_checks

    assert result_checks(after)["forms"] == forms  # the loader's re-finish keeps it


def test_a_green_lot_whose_townhouses_pass_to_the_end_works_both_ways(corpus, policies, monkeypatch) -> None:
    """The townhouses are put through every last check, and pass them."""
    asked = _late(monkeypatch, {Plat.one_lot: Colour.green, Plat.unit_lots: Colour.green})
    before = _written(corpus, policies, monkeypatch, part_way=True)
    asked.clear()
    after = _written(corpus, policies, monkeypatch)
    assert asked == [Plat.one_lot, Plat.unit_lots]
    assert after == before
    assert json.loads(after["forms"]) == {
        "works_as": "both", "kept": "apartment", "apartment": {"colour": "green"}, "townhomes": {"colour": "green"},
    }


def test_a_green_lot_whose_zone_says_nothing_of_unit_lots_is_not_screened_again(corpus, policies, monkeypatch) -> None:
    monkeypatch.setattr(quadfit, "_plat_matters", lambda *a, **k: False)
    asked = _late(monkeypatch, {Plat.one_lot: Colour.green, Plat.unit_lots: Colour.yellow})
    after = _written(corpus, policies, monkeypatch)
    assert asked == [Plat.one_lot]
    forms = json.loads(after["forms"])
    assert forms["works_as"] == "both" and forms["townhomes"] == {"colour": "green", "screened": False}


@pytest.mark.parametrize(
    ("apartment", "townhomes"),
    [(Colour.yellow, Colour.green), (Colour.yellow, Colour.yellow), (Colour.red, Colour.red)],
)
def test_a_lot_short_of_green_is_asked_as_before(corpus, policies, monkeypatch, apartment, townhomes) -> None:
    asked = _late(monkeypatch, {Plat.one_lot: apartment, Plat.unit_lots: townhomes})
    before = _written(corpus, policies, monkeypatch, part_way=True)
    was = list(asked)
    asked.clear()
    assert _written(corpus, policies, monkeypatch) == before and asked == was


@pytest.mark.parametrize("twin", [{"colour": "red"}, {"colour": "green", "screened": False}])
def test_townhouses_that_could_not_do_better_are_not_asked(corpus, policies, twin) -> None:
    """RED part way, or asked nothing the apartment form is not."""
    got = _portland(corpus, policies)
    late = _turned(replace(got, forms={**got.forms, "townhomes": twin}), Colour.red)
    asked = []
    assert quadfit.townhouse_end_checked([pod()], [late], again=asked.append) == [late] and not asked


def _hold(name: str, written: dict) -> dict:
    from flats.ingest import cemetery, holds, lot_map

    if name == "cemetery":
        return holds.hold(written, cemetery.FLAG, cemetery.CEMETERY_ON_LOT, "a cemetery is mapped here, per s")
    return lot_map.hold(written, {"said": "the outline moved"}, "2026-12-01")


@pytest.mark.parametrize("name", ["cemetery", "lot_map"])
def test_a_hold_put_on_after_the_screen_reaches_the_stored_record(corpus, policies, name) -> None:
    """The county map holds a finished row; the loader stores the row last."""
    from scripts.flats_load_bridge import result_checks

    _, got = both(corpus, policies, row("portland", "RM1"))
    written = quadfit.row_for(got)
    assert result_checks(written)["forms"]["works_as"] == "both"
    checks = result_checks(_hold(name, written))
    assert checks["colour"] == "yellow" and checks["forms"]["works_as"] == "neither"
    worn = checks["forms"][checks["forms"]["kept"]]
    assert {f["code"] for f in worn["flags"]} == {f["code"] for f in checks["flags"]}


def test_a_form_recorded_no_better_than_the_lot_keeps_its_own_reasons(corpus, policies) -> None:
    """The other form's own miss is its own: only a colour the finished lot
    does not reach is taken back."""
    (got,) = screen_lot(
        lot_from_row(row("portland", "RM1"), corpus.layers), [pod()], rules=corpus, policy=policies[0],
        relief=policies[1], step_deg=30.0,
    )
    red = {"colour": "red", "binds": [{"check": "min_lot_width_ft"}], "flags": []}
    late = _turned(replace(got, forms={**got.forms, "townhomes": red}), Colour.yellow)
    forms = quadfit.finished_forms(late)
    assert forms["townhomes"] == red and forms["apartment"]["colour"] == "yellow"
    assert late.forms["apartment"]["colour"] == "green"  # nothing but the record is written


@pytest.mark.parametrize(
    ("apartment", "townhomes", "word"),
    [(True, True, "both"), (True, False, "apartment"), (False, True, "townhomes"), (False, False, "neither")],
)
def test_works_as_names_the_forms_that_come_out_green(apartment, townhomes, word) -> None:
    assert quadfit.works_as(apartment, townhomes) == word


# --- reading a unit lot -----------------------------------------------------------


def rules(townhouses_only: bool = False, **per_lot):
    """The round-2 test zone with ``per_lot`` standards stated for unit lots
    (``when: [unit_lots]``) and, with ``townhouses_only``, the use opened only
    on unit lots."""
    got = _rules(**per_lot)
    for name in per_lot:
        got.values[name] = replace(got.values[name], when=("unit_lots",))
    if townhouses_only:
        got.values["quadplex_allowed"] = replace(got.values["quadplex_allowed"], when=("unit_lots",))
    return got


SPLIT = townhouse(pod())


def screened(rule_set, lot: LotFacts, design=SPLIT):
    from flats.score.screen import screen

    return screen(rule_set, lot, design, fit(), policy=slack.SlackPolicy(tolerance={"fit_ft": 0.5}))


def check(result, name):
    return next(c for c in result.checks if c.check == name)


def test_a_lot_narrower_than_four_unit_lots_is_red() -> None:
    """A 25 ft townhouse lot width is 100 ft of parent for four of them; an
    80 ft lot misses it however the pod sits, and the miss is RED."""
    lot = LotFacts(lot_sqft=16_000, frontage_ft=80, lot_width_ft=80, lot_depth_ft=200)

    got = screened(rules(min_lot_width_ft=25), lot)

    width = check(got, "min_lot_width_ft")
    assert (width.threshold, width.verdict) == (100.0, Verdict.fails)
    assert got.colour is Colour.red
    # The same lot as one apartment building reads the 25 as written.
    assert check(screened(rules(min_lot_width_ft=25), lot, pod()), "min_lot_width_ft").threshold == 25


def test_frontage_and_area_are_four_lots_side_by_side_and_depth_is_one() -> None:
    lot = LotFacts(lot_sqft=16_000, frontage_ft=80, lot_width_ft=80, lot_depth_ft=200)

    got = screened(
        rules(min_frontage_ft=20, min_lot_sqft=1_500, min_lot_depth_ft=90), lot
    )

    assert check(got, "min_frontage_ft").threshold == 80.0
    assert check(got, "min_lot_area_sqft").threshold == 6_000.0
    assert check(got, "min_lot_depth_ft").threshold == 90.0


def test_a_depth_ratio_is_four_times_as_tight_on_a_quarter_of_the_width() -> None:
    got = rules(max_lot_depth_ratio=3)
    assert lot_standard(got, "max_lot_depth_ratio", per_unit=True, lots=4) == (0.75, True)


def test_a_townhouse_only_zone_reads_its_own_lot_standard_per_unit_lot() -> None:
    """Where the zone takes the pod only as townhouses, ORS 92.031's
    parent-lot reading is not the path: a lot standard the zone prints
    without a townhouse row is every unit lot's (Milwaukie GMU's 25 ft
    frontage). Elsewhere the statute's reading stands."""
    plain = _rules(land_division_parent_standards=True, min_frontage_ft=25)
    assert not townhouse_only(plain)
    assert lot_standard(plain, "min_frontage_ft", per_unit=True, lots=4) == (25.0, True)

    only = rules(townhouses_only=True)
    only.values["min_frontage_ft"] = replace(plain.values["min_frontage_ft"])
    only.values["land_division_parent_standards"] = plain.values["land_division_parent_standards"]
    assert townhouse_only(only)
    assert lot_standard(only, "min_frontage_ft", per_unit=True, lots=4) == (100.0, True)


def test_a_relief_path_that_names_unit_lots_is_townhouse_only() -> None:
    got = _rules(quadplex_allowed=False)
    got.values["quadplex_allowed"] = replace(
        got.values["quadplex_allowed"],
        relief=((("unit_lots", "conditional_use"), True, "FMC 19.135.010 row c"),),
    )
    assert townhouse_only(got)


def test_the_corpus_doors_are_townhouse_only(corpus) -> None:
    """The zones whose use table opens to the pod only on unit lots."""
    for layer, zone in [
        ("or/multnomah/fairview", "VMU"),
        ("or/multnomah/fairview", "VA"),
        ("or/clackamas/tualatin", "RH"),
        ("or/clackamas/milwaukie", "GMU"),
        # Opened by the 2026-10-15 ruling itself: townhouses permitted
        # outright, a quadplex not.
        ("or/multnomah/fairview", "VTH"),
        ("or/clackamas/_unincorporated", "R2.5"),
        ("or/multnomah/troutdale", "HDR"),
        ("or/multnomah/troutdale", "MU-1"),
    ]:
        got = corpus.resolve(layer, zone, ("multi_story", "unit_lots"))
        assert townhouse_only(got), (layer, zone)
    assert not townhouse_only(corpus.resolve("or/multnomah/portland", "RM1", ("multi_story", "unit_lots")))


# --- the round-1 bound's three causes (b1bd20ff) --------------------------------


def test_the_townhouse_form_faces_the_street_where_its_lots_are_townhouse_lots(corpus) -> None:
    """Every townhouse lot fronts a street, so the row of homes keeps its
    long side to it: turned end-on, three of the four homes would sit on
    lots with no street line. That holds where the zone states its own
    townhouse-lot standards (Tualatin RMH) or takes the building only as
    townhouses (Fairview VMU) -- and not on the apartment form, nor where
    the four lots would be a middle housing land division's, which reach
    the street by easement (ORS 92.031(3)(c)(B)): Beaverton R5 states nothing
    of townhouse lots. Wilsonville PDR-4 was that example until 2026-11-29,
    when rel14-b (9f4543a5) encoded 4.124 footnote E, "For townhouses the
    minimum lot width at building line ... is 20 feet in all PDR zones"
    (4.124.txt#L121): a townhouse-lot standard measured along the street, so
    PDR-4's row of homes faces the street now."""
    from flats.score.paper import faces_the_street, townhouse_lots

    for layer, zone in [
        ("or/clackamas/tualatin", "RMH"),
        ("or/multnomah/fairview", "VMU"),
        ("or/multnomah/troutdale", "LDR-1"),
        ("or/clackamas/oregon-city", "R-10"),
        ("or/clackamas/wilsonville", "PDR4"),
    ]:
        got = corpus.resolve(layer, zone, ("multi_story", "unit_lots"))
        assert townhouse_lots(got), (layer, zone)
        assert faces_the_street(got, SPLIT), (layer, zone)
        assert not faces_the_street(corpus.resolve(layer, zone, ("multi_story",)), pod())
    division = corpus.resolve("or/washington/beaverton", "R5", ("multi_story", "unit_lots"))
    assert not townhouse_lots(division)
    assert not faces_the_street(division, SPLIT)


def test_a_turned_row_of_townhouses_is_not_screened(corpus, policies) -> None:
    """The bound found Tualatin RMH lots GREEN as townhouses only with the
    56 ft pod end-on. On a 45 x 200 lot it fits only that way, so as
    townhouses it does not fit at all: the twin is searched at the street's
    bearing alone."""
    lot = lot_from_row(row("tualatin", "RMH", width=45.0, depth=200.0), corpus.layers)
    (twin,) = _screen_plat(
        lot, [SPLIT], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )
    assert twin.signed.colour is Colour.red
    assert any(b.check == "fit_ft" for b in twin.signed.binds)
    assert twin.fit.orientation is None or twin.fit.orientation.value == "width_facing"


def test_a_townhouse_row_can_square_to_slanted_side_lines(corpus, policies) -> None:
    """The side-square row fits this lot and every home lot still fronts it."""
    design = townhouse(pitched(wide()))
    lot = lot_from_row(slanted_row("fairview", "VTH", normal_width=95.0), corpus.layers)
    config = configure(lot.facts, design, observed=lot.observed)
    got = corpus.resolve(lot.layer_id, lot.zone, config.conditions, lot=config.measures)
    env = envelope_for(lot, got)
    straight = fit_for(
        Fitter(env.geom, (0.0,), ground=env.ground),
        design,
        got,
        placement=False,
        carved_rear_ft=env.rear_cut_ft,
        alley=lot.facts.alley,
        corner=lot.facts.corner,
        frontage_ft=lot.facts.cap_frontage_ft,
        street_deg=(0.0,),
    )
    (twin,) = _screen_plat(
        lot, [design], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )
    trusted = rules(min_frontage_ft=20, min_lot_width_ft=20, min_lot_sqft=2_000)
    # 2026-11-12 (rel8: flats/no-bearing x flats/pod-80x25): the bridge fills
    # street_bearings from the lot's front bearings before it screens; the raw
    # facts lack them, and the door-stating pod80x25@3 turned at 160 deg is now
    # held MEASURE-STREET-DIRECTION on a lot with no measured street direction.
    facts = replace(lot.facts, street_bearings=tuple(lot.front_bearings))
    straight_screen = screen(
        trusted, facts, design, straight, policy=policies[0], relief=policies[1]
    )
    tilted_screen = screen(
        trusted, facts, design, twin.fit, policy=policies[0], relief=policies[1]
    )

    assert not straight.fits
    assert twin.fit.fits
    assert twin.fit.angle_deg == pytest.approx(160.0)
    home_frontage = design.unit_width_ft / math.cos(math.radians(20.0))
    assert lot.facts.frontage_ft >= design.units * home_frontage
    assert straight_screen.colour is Colour.red
    assert tilted_screen.colour is Colour.green
    home_checks = {
        check.check: check
        for check in tilted_screen.checks
        if check.check in {"home_lot_frontage_ft", "home_lot_width_ft", "home_lot_area_sqft"}
    }
    assert set(home_checks) == {
        "home_lot_frontage_ft",
        "home_lot_width_ft",
        "home_lot_area_sqft",
    }
    assert all(check.verdict is Verdict.passes for check in home_checks.values())


def test_a_townhouse_row_can_square_to_side_lines_032_degrees_apart(
    corpus, policies
) -> None:
    design = townhouse(pitched(wide()))
    frontage = 102.3
    lot = lot_from_row(
        slanted_row(
            "fairview",
            "VTH",
            side_bearings=(63.0, 63.32),
            frontage_ft=frontage,
            side_length_ft=300.0,
        ),
        corpus.layers,
    )
    config = configure(lot.facts, design, observed=lot.observed)
    got = corpus.resolve(lot.layer_id, lot.zone, config.conditions, lot=config.measures)
    env = envelope_for(lot, got)
    straight = fit_for(
        Fitter(env.geom, (0.0,), ground=env.ground),
        design,
        got,
        placement=False,
        carved_rear_ft=env.rear_cut_ft,
        alley=lot.facts.alley,
        corner=lot.facts.corner,
        frontage_ft=lot.facts.cap_frontage_ft,
        street_deg=(0.0,),
    )
    (twin,) = _screen_plat(
        lot, [design], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )
    trusted = rules(min_frontage_ft=20, min_lot_width_ft=20, min_lot_sqft=2_000)
    straight_screen = screen(
        trusted, lot.facts, design, straight, policy=policies[0], relief=policies[1]
    )
    tilted_screen = screen(
        trusted, lot.facts, design, twin.fit, policy=policies[0], relief=policies[1]
    )

    assert lot.facts.frontage_ft == pytest.approx(frontage)
    assert not straight.fits
    assert twin.fit.fits
    assert twin.fit.angle_deg == pytest.approx(153.16)
    assert straight_screen.colour is Colour.red
    assert tilted_screen.colour in {Colour.yellow, Colour.green}
    home_checks = {
        check.check: check
        for check in tilted_screen.checks
        if check.check in {"home_lot_frontage_ft", "home_lot_width_ft", "home_lot_area_sqft"}
    }
    assert set(home_checks) == {
        "home_lot_frontage_ft",
        "home_lot_width_ft",
        "home_lot_area_sqft",
    }
    assert all(check.verdict is Verdict.passes for check in home_checks.values())


def test_side_lines_more_than_one_degree_apart_do_not_tilt_townhouse_row(
    corpus,
) -> None:
    design = townhouse(pitched(wide()))
    lot = lot_from_row(slanted_row("fairview", "VTH"), corpus.layers)
    lot = with_side_bearings(lot, (70.0, 73.0))
    config = configure(lot.facts, design, observed=lot.observed)
    got = corpus.resolve(lot.layer_id, lot.zone, config.conditions, lot=config.measures)

    assert _townhouse_row_angles(lot, design, got, 0.0, (0.0,)) == (0.0,)


def test_townhouse_side_bearing_mean_wraps_and_uses_line_lengths(corpus) -> None:
    design = townhouse(pitched(wide()))
    lot = lot_from_row(slanted_row("fairview", "VTH"), corpus.layers)
    lot = with_side_bearings(
        lot, (179.7, 0.2), (100.0, 200.0), front_bearing=90.0
    )
    config = configure(lot.facts, design, observed=lot.observed)
    got = corpus.resolve(lot.layer_id, lot.zone, config.conditions, lot=config.measures)

    angles = _townhouse_row_angles(lot, design, got, 90.0, (90.0,))

    assert angles == pytest.approx((90.0, 90.0333), abs=0.001)


def test_a_side_square_row_without_frontage_for_all_home_lots_stays_red(corpus, policies) -> None:
    """The tilted row is withheld when the street line cannot front all four lots."""
    design = townhouse(pitched(wide()))
    lot = lot_from_row(slanted_row("fairview", "VTH", normal_width=75.0), corpus.layers)
    config = configure(lot.facts, design, observed=lot.observed)
    got = corpus.resolve(lot.layer_id, lot.zone, config.conditions, lot=config.measures)
    angles = _townhouse_row_angles(lot, design, got, 0.0, (0.0,))
    (twin,) = _screen_plat(
        lot, [design], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )

    assert lot.facts.frontage_ft < design.footprint.width_ft / math.cos(math.radians(20.0))
    assert angles == (0.0,)
    assert not twin.fit.fits
    assert twin.signed.colour is Colour.red


def test_a_square_townhouse_lot_keeps_its_street_parallel_row(corpus, policies) -> None:
    design = townhouse(pitched(wide()))
    lot = lot_from_row(row("fairview", "VTH", width=100.0), corpus.layers)
    config = configure(lot.facts, design, observed=lot.observed)
    got = corpus.resolve(lot.layer_id, lot.zone, config.conditions, lot=config.measures)

    assert _townhouse_row_angles(lot, design, got, 0.0, (0.0,)) == (0.0,)
    (twin,) = _screen_plat(
        lot, [design], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )
    assert twin.fit.angle_deg == pytest.approx(0.0)
    # Passes all but Fairview's 15 ft at the drive's mouth: the building is
    # drawn 10.5 ft back, and this is one pass, with no search for a clear spot
    # (FOLLOWUPS 373; the lane stops at the building, so it was not asked).
    assert twin.signed.colour is Colour.yellow
    assert set(twin.signed.reasons) == {"SIGHT_DRIVEWAY"}


def test_the_end_lots_carry_the_side_yards() -> None:
    """Four home lots abreast: two middle lots one home wide, two end lots a
    home and its side yard each, or the standard where that is wider. With a
    20 ft townhouse-lot width and a 5 ft side yard, the 80 ft pod's 20 ft
    homes ask 2 x 20 + 2 x 25 = 90 ft of the parcel, not 4 x 20 = 80."""
    from flats.score.screen import _row_of_home_lots

    got = rules(min_lot_width_ft=20)
    got.values["setback_side_ft"] = _rules(setback_side_ft=5).values["setback_side_ft"]
    parent, _ = lot_standard(got, "min_lot_width_ft", per_unit=True, lots=4)
    assert parent == 80
    assert _row_of_home_lots(got, SPLIT, "min_lot_width_ft", parent) == 80  # never under 4 x 20
    assert _row_of_home_lots(got, townhouse(wide()), "min_lot_width_ft", parent) == 90
    # The apartment form's lot standards are untouched.
    assert _row_of_home_lots(got, pod(), "min_lot_width_ft", 20.0) == 20.0


def test_a_whole_project_figure_is_divided_back_to_one_home_lot() -> None:
    """Gladstone's "1,500 sf" townhouse average arrives multiplied out to the
    building (``whole_project``): one home lot holds a quarter of it."""
    from flats.score.paper import home_lot_standard

    got = rules(min_lot_sqft=6000)
    got.values["min_lot_sqft"] = replace(got.values["min_lot_sqft"], whole_project=True)
    assert home_lot_standard(got, "min_lot_sqft", lots=4) == 1500
    assert lot_standard(got, "min_lot_sqft", per_unit=True, lots=4) == (6000.0, True)


def test_a_parent_lot_reading_asks_nothing_of_one_home_lot() -> None:
    """ORS 92.031(2)(b): a middle housing land division's children inherit no
    standards, so nothing is asked of one of them."""
    from flats.score.paper import home_lot_standard

    plain = _rules(land_division_parent_standards=True, min_frontage_ft=25)
    assert home_lot_standard(plain, "min_frontage_ft", lots=4) is None
    lot = LotFacts(lot_sqft=16_000, frontage_ft=80, lot_width_ft=80, lot_depth_ft=200)
    assert not any(c.check.startswith("home_lot_") for c in screened(plain, lot).checks)


def test_troutdale_townhouses_get_four_times_the_detached_density(corpus, policies) -> None:
    """TDC 3.140.B.3.a: in LDR-1 and LDR-2 "townhouse projects are allowed four
    (4) times the allowed density for detached single-family dwellings" --
    one house per 10,000 sq ft in LDR-1 (3.130.A), so four townhouses need
    10,000 sq ft of net area. B.3.b gives MDR three times its 5,000. The pod
    on one lot stays exempt (B.4)."""
    for zone, rate in (("LDR-1", 17.424), ("LDR-2", 24.892), ("MDR", 26.136)):
        split = corpus.resolve("or/multnomah/troutdale", zone, ("multi_story", "unit_lots"))
        whole = corpus.resolve("or/multnomah/troutdale", zone, ("multi_story",))
        assert split.get("max_density_du_per_acre") == rate, zone
        assert whole.get("max_density_du_per_acre") is None, zone

    lot = lot_from_row(row("troutdale", "LDR-1", width=100.0, depth=88.0), corpus.layers)
    (twin,) = _screen_plat(
        lot, [townhouse(wide())], rules=corpus, policy=policies[0], relief=policies[1],
        step_deg=30.0,
    )
    density = next(c for c in twin.screening.checks if c.check == "density_du_per_acre")
    assert density.verdict is Verdict.fails


def test_wilsonville_townhouses_are_held_to_four_times_table_1_or_25(corpus) -> None:
    """WC 4.124(.05) Table 1 note c: "the less of: (1) four times the maximum
    net density listed in Table 1; or (2) net density of 25 units per acre".
    The R zone's row turns on a plan map nothing reads, so its lowest row's
    is carried."""
    want = {"R": 12.0, "PDR1": 4.0, "PDR2": 12.0, "PDR3": 20.0, "PDR4": 25, "PDR5": 25, "PDR6": 25}
    for zone, rate in want.items():
        got = corpus.resolve("or/clackamas/wilsonville", zone, ("multi_story", "unit_lots"))
        assert got.get("max_density_du_per_acre") == rate, zone
        whole = corpus.resolve("or/clackamas/wilsonville", zone, ("multi_story",))
        assert whole.get("max_density_du_per_acre") is None, zone


def test_oregon_city_townhouse_lots_are_20_ft_wide(corpus) -> None:
    """OCMC Table 17.08.040, "Except townhouse 20 feet": wider than the 56 ft
    pod's 14 ft homes, as wide as the 80 ft pod's."""
    from flats.score.paper import home_lot_standard

    assert pod().unit_width_ft == 14 and wide().unit_width_ft == 20
    for zone in ("R-10", "R-8", "R-6"):
        got = corpus.resolve("or/clackamas/oregon-city", zone, ("multi_story", "unit_lots"))
        assert home_lot_standard(got, "min_lot_width_ft", lots=4) == 20, zone


def test_washington_county_townhouse_review_is_the_conditions_tier(corpus) -> None:
    """CDC 375-4.2: the TO townhouse row is Type II, "Approval may be further
    conditioned by the Review Authority pursuant to Section 207-5" -- the
    yellow tier of 2026-10-14, held by ORS 197A.400 to its clear standards
    inside a UGB (CLEAR-OBJECTIVE)."""
    for zone in ("TO:BUS", "TO:R24-40", "TO:R40-80"):
        got = corpus.resolve("or/washington/_unincorporated", zone, ("multi_story", "unit_lots"))
        assert got.get("review_discretion") == "conditions", zone


# --- each townhouse's own front door (FOLLOWUPS 519) ---------------------------
#
# The pod is one 80 ft row of four homes, every front door on one long wall. As
# an apartment building one entrance facing the street is enough; as townhouses
# a zone like Beaverton's asks it of each home (BDC 60.05.60.3 S2, "At least
# one entry to each townhouse"). 1S120DD00600 (RMC) was labelled "both" with
# about 28 ft of its 80 ft door wall before Arago Pl: one home's door faces the
# street, three look at the neighbour. The label drops; no colour moves.

from types import SimpleNamespace  # noqa: E402

from flats.geom.edges import EdgeClass, bearing_deg  # noqa: E402
from flats.ingest import finished_forms as _ff  # noqa: E402
from flats.score import flags as _flag_plan  # noqa: E402

_BEAVERTON = "or/washington/beaverton/bdc.60.05.design-review-standards.txt#L2397-L2402,L2446-L2469"
_PORTLAND = "or/multnomah/portland/33.110/33.110.230.txt#L15-L32"
#: An 80 ft wall along y = 100, the building north of it.
_ROW = [(0.0, 100.0), (80.0, 100.0), (80.0, 125.0), (0.0, 125.0), (0.0, 100.0)]
_SAID = "Only 1 of the 4 homes' front doors would face the street; this zone needs each townhouse's door to."


class _DoorRules:
    """A zone's resolution, as far as the door count reads it."""

    def __init__(self, quote: str = _BEAVERTON, entrance: str = "required") -> None:
        self._v = {
            "entrance_faces_street": entrance,
            "entrance_angle_max_deg": 45,
            "orientation_constraint": "axis_required",
        }
        self.values = {"entrance_faces_street": SimpleNamespace(prov=SimpleNamespace(quote=quote))}

    def get(self, name, default=None):
        return self._v.get(name, default)


def _box(x1, y1, x2, y2):
    return [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]


def _row_plan(lines, *, rules=None, court=None, forms=None):
    edges = tuple(
        SimpleNamespace(
            x1=x1, y1=y1, x2=x2, y2=y2, bearing_deg=bearing_deg(x1, y1, x2, y2),
            length_ft=math.dist((x1, y1), (x2, y2)), door_street=True, public_road=True, alley=False,
            cls=EdgeClass.front,
        )
        for x1, y1, x2, y2 in lines
    )
    lot = SimpleNamespace(
        edges=SimpleNamespace(edges=edges), front_bearings=(90.0,), facts=SimpleNamespace(entrance_side_fit=None),
        lot_geom=shapely.box(-50.0, -60.0, 200.0, 300.0), jurisdiction="beaverton",
    )
    return SimpleNamespace(
        design=SimpleNamespace(door_face="width", plat=Plat.unit_lots, footprint=SimpleNamespace(width_ft=80.0)),
        rules=rules or _DoorRules(), lot=lot, screened_on=None, front_deg=None,
        drawing={"fits": True, "building": _ROW, "court": court, "lane": None},
        signed=SimpleNamespace(colour=_flag_plan.Colour.green, binds=(), flags=()),
        forms=forms,
    )


def _both_green(kept="apartment"):
    return {
        "works_as": "both", "kept": kept,
        "apartment": {"colour": "green"}, "townhomes": {"colour": "green"},
    }


def _arago():
    """Street before the first 28 ft of the wall only."""
    return _row_plan([(-50.0, 0.0, 28.0, 0.0)], forms=_both_green())


def test_street_before_28_ft_of_the_wall_is_one_home_and_the_label_drops() -> None:
    s = _arago()
    assert quadfit.townhouse_doors(s) == 1
    got = quadfit.finished_forms(s)
    assert got["works_as"] == "apartment"
    assert got["apartment"] == {"colour": "green"}
    town = got["townhomes"]
    assert town["colour"] == "yellow" and town["door_homes"] == 1 and town["reason"] == _SAID
    assert s.signed.colour is _flag_plan.Colour.green


def test_street_before_the_whole_wall_leaves_both() -> None:
    s = _row_plan([(-50.0, 0.0, 200.0, 0.0)], forms=_both_green())
    assert quadfit.townhouse_doors(s) == 4
    got = quadfit.finished_forms(s)
    assert got["works_as"] == "both" and "door_homes" not in got


def test_two_streets_round_a_bend_cover_all_four_homes() -> None:
    turn = math.radians(25)
    bend = (40.0, 0.0, 40.0 + 120.0 * math.cos(turn), -120.0 * math.sin(turn))
    s = _row_plan([(-50.0, 0.0, 40.0, 0.0), bend], forms=_both_green())
    assert quadfit.townhouse_doors(s) == 4
    assert quadfit.finished_forms(s)["works_as"] == "both"


@pytest.mark.parametrize("quote,entrance", [(_PORTLAND, "required"), (_BEAVERTON, "not_required")])
def test_a_zone_asking_one_entry_or_none_is_left_alone(quote, entrance) -> None:
    s = _row_plan([(-50.0, 0.0, 28.0, 0.0)], rules=_DoorRules(quote, entrance), forms=_both_green())
    assert quadfit.townhouse_doors(s) is None
    assert quadfit.finished_forms(s)["works_as"] == "both"


def test_a_lot_green_only_as_townhouses_keeps_its_label_and_is_marked() -> None:
    forms = {
        "works_as": "townhomes", "kept": "townhomes",
        "apartment": {"colour": "yellow", "binds": [], "flags": []}, "townhomes": {"colour": "green"},
    }
    got = quadfit.finished_forms(_row_plan([(-50.0, 0.0, 28.0, 0.0)], forms=forms))
    assert got["works_as"] == "townhomes"
    assert got["townhomes"] == {"colour": "green"}
    assert got["doors_short"] == 3 and got["door_homes"] == 1


@dataclasses.dataclass(frozen=True)
class _View:
    triage: Triage = Triage.green
    flags: tuple = ()
    reasons: tuple = ()
    binds: tuple = ()

    @property
    def colour(self):
        return _flag_plan.Colour.green if self.triage is Triage.green else _flag_plan.Colour.yellow


def _shown(plan):
    """``plan`` with both its views, as the screen hands a finished one on."""
    made = dataclasses.make_dataclass("Plan", [*vars(plan), "screening"], frozen=True)
    return made(**{**vars(plan), "signed": _View(), "screening": _View()})


def _only_townhouses(edges):
    forms = {
        "works_as": "townhomes", "kept": "townhomes",
        "apartment": {"colour": "yellow", "binds": [], "flags": []}, "townhomes": {"colour": "green"},
    }
    return _shown(_row_plan(edges, forms=forms))


def test_a_lot_green_only_as_townhouses_with_a_door_off_the_street_is_held_yellow() -> None:
    held = quadfit.home_doors_checked(_only_townhouses([(-50.0, 0.0, 28.0, 0.0)]))
    for view in (held.screening, held.signed):
        assert view.triage is Triage.yellow and view.reasons == ("TOWNHOUSE_DOOR_OFF_STREET",)
    (flag,) = held.signed.flags
    assert flag.code == "TOWNHOUSE-DOOR-OFF-STREET" and "3 of the 4 homes" in flag.source and "#L" in flag.source
    # Every door on the street, or the building works as apartments too: untouched.
    for s in (_only_townhouses([(-50.0, 0.0, 200.0, 0.0)]), _shown(_arago())):
        assert quadfit.home_doors_checked(s) is s


def test_finishing_the_door_count_twice_gives_the_same_record() -> None:
    for kept in ("apartment", "townhomes"):
        s = _arago()
        s.forms = _both_green(kept)
        once = quadfit.finished_forms(s)
        # The loader re-finishes the stored record (scripts/flats_load_bridge.py).
        twice = _ff.finished(json.loads(json.dumps(once)), "green", [], [])
        assert twice == once and once["works_as"] == "apartment"
    assert _ff.finished(_both_green(), "green", [], [])["works_as"] == "both"


def test_the_street_seen_only_over_the_parking_court_does_not_count() -> None:
    whole = [(-50.0, 0.0, 200.0, 0.0)]
    assert quadfit.townhouse_doors(_row_plan(whole)) == 4
    # Cars before the last three homes and a quarter of the second.
    assert quadfit.townhouse_doors(_row_plan(whole, court=_box(25, 40, 80, 100))) == 1


def test_the_stored_codes_that_ask_each_townhouse_door(corpus) -> None:
    def each(layer, zone):
        return quadfit._each_entry(corpus.resolve(layer, zone, ("unit_lots",)))

    assert each("or/washington/beaverton", "RMC") and each("or/washington/beaverton", "RMA")
    assert not each("or/multnomah/portland", "R2.5")


def test_the_lot_page_says_the_doors_plainly() -> None:
    ui = pytest.importorskip("app.api.routers.ui_flats")
    got = ui._forms_words(quadfit.finished_forms(_arago()))
    assert got["works_as"] == "apartment" and _SAID in got["text"]
