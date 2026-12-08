"""The remaining Portland plan districts on the plan-district hold
(FACT-PDX-PLAN-DISTRICT-UNMEASURED; pdx-plan-measures-3, 2026-12-05).

West Portland, Powell Boulevard, Columbia South Shore, Kenton and Glendoveer
are read (:mod:`flats.geom.pdx_plan_rules`); Central City, Central City and
South Auditorium, South Auditorium and Macadam keep the hold with a reason.
What is guarded: which lots keep the hold and why, each measured rule's miss
on a drawn plan, the zone-file variants the new drawn areas carry, and the
stored layers' provenance.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("shapely")

from shapely.geometry import LineString, box  # noqa: E402

from flats.geom import pdx_plan_parking as pp  # noqa: E402
from flats.geom import pdx_plan_rules as pr  # noqa: E402
from flats.ingest import quadfit  # noqa: E402
from flats.rules.loader import AREAS_ROOT, load_rules  # noqa: E402

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"


# --- which districts are read, which held ----------------------------------------


def test_the_central_city_and_south_auditorium_districts_keep_the_hold_with_a_reason() -> None:
    for district, word in (
        (pr.CENTRAL_CITY, "Map 510-2"),
        (pr.CENTRAL_SOUTH_AUDITORIUM, "tree"),
        (pr.SOUTH_AUDITORIUM, "tree"),
        (pr.MACADAM, "light rail"),
    ):
        assert district not in pr.READ
        ok, why = pr.answers(district, box(0, 0, 50, 100), "CM2")
        assert not ok and word in why
    for district in (pr.WEST_PORTLAND, pr.POWELL, pr.SOUTH_SHORE, pr.KENTON, pr.GLENDOVEER):
        assert district in pr.READ and district in pr.NAMES and district in pr.QUOTES


def test_powell_and_glendoveer_answer_every_lot() -> None:
    assert pr.answers(pr.POWELL, box(0, 0, 50, 100), "CM2") == (True, "")
    assert pr.answers(pr.GLENDOVEER, box(0, 0, 50, 100), "R7") == (True, "")


def test_west_portland_holds_lots_near_i5_in_subdistricts_a_and_b_or_on_cm2_and_cm3(monkeypatch) -> None:
    monkeypatch.setattr(pr, "wp_i5", lambda: LineString([(0, 0), (0, 5000)]))
    monkeypatch.setattr(pr, "wp_ab", lambda: box(0, 0, 3000, 5000))
    near_ab = box(600, 100, 660, 200)
    ok, why = pr.answers(pr.WEST_PORTLAND, near_ab, "RM2")
    assert not ok and "Employment Focus Area" in why and "33.595.txt#L89" in why
    assert pr.answers(pr.WEST_PORTLAND, box(800, 100, 860, 200), "CM2") == (True, "")
    monkeypatch.setattr(pr, "wp_ab", lambda: box(4000, 0, 5000, 100))
    # Outside A and B: a CM2 lot near I-5 is held (the Barbur Transit Center), an RM1 lot is not.
    assert not pr.answers(pr.WEST_PORTLAND, near_ab, "CM2")[0]
    assert pr.answers(pr.WEST_PORTLAND, near_ab, "RM1") == (True, "")


def test_south_shore_holds_lots_near_a_mapped_feature(monkeypatch) -> None:
    monkeypatch.setattr(
        pr,
        "south_shore_held",
        lambda: (("archaeology", box(0, 0, 100, 100)), ("trail", LineString([(0, 1000), (1000, 1000)]))),
    )
    ok, why = pr.answers(pr.SOUTH_SHORE, box(100.5, 0, 160, 100), "CE")
    assert not ok and "archaeology" in why
    ok, why = pr.answers(pr.SOUTH_SHORE, box(300, 900, 360, 980), "CE")
    assert not ok and "trail" in why
    assert pr.answers(pr.SOUTH_SHORE, box(300, 500, 360, 600), "CE") == (True, "")


def test_kenton_holds_lots_near_a_building_line(monkeypatch) -> None:
    monkeypatch.setattr(pr, "kenton_lines", lambda: box(0, 0, 100, 20))
    ok, why = pr.answers(pr.KENTON, box(0, 25, 60, 125), "CM2")
    assert not ok and "538-4" in why
    assert pr.answers(pr.KENTON, box(0, 40, 60, 140), "CM2") == (True, "")


def test_a_district_with_no_plan_rule_is_answered_and_not_returned(monkeypatch) -> None:
    monkeypatch.setattr(pp, "outlines", lambda file=pp.DISTRICTS: {})
    monkeypatch.setattr(pr, "outlines", lambda file=pr.DISTRICTS: {pr.GLENDOVEER: box(0, 0, 1000, 1000)})
    observed = {pr.FACT: True}
    assert quadfit._plan_parking(pr.SERVES, observed, box(100, 100, 160, 200), "R7") == ""
    assert observed[pr.FACT] is False


# --- measured on the plan ---------------------------------------------------------

FRONT = (0.0, 0.0, 60.0, 0.0)
SIDE = (60.0, 0.0, 60.0, 200.0)
LOT = box(0, 0, 60, 200)


def test_west_portland_commercial_corridor_share(monkeypatch) -> None:
    import flats.fit.frontage as frontage
    import flats.geom.pdx_overlays as overlays

    monkeypatch.setattr(pr, "wp_corridors", lambda c: LineString([(-500, -40), (500, -40)]) if c else LineString())
    # No plan to measure: held.
    got = pr.wp_misses("CM2", LOT, [], [FRONT], None, None)
    assert got and "not measured" in got[0]
    # Not a CM2 or CM3 site: 250.C does not reach it.
    assert pr.wp_misses("RM2", LOT, [], [FRONT], None, None) == []
    chain = (SimpleNamespace(x1=0.0, y1=0.0, x2=60.0, y2=0.0),)
    monkeypatch.setattr(frontage, "street_chains", lambda edges: (chain,))
    monkeypatch.setattr(overlays, "vehicle_share", lambda lot, edges, drawing, only: (40.0, 24.0))
    got = pr.wp_misses("CM3", LOT, [], [FRONT], object(), {})
    assert got and "40 percent" in got[0]
    monkeypatch.setattr(overlays, "vehicle_share", lambda lot, edges, drawing, only: (30.0, 18.0))
    assert pr.wp_misses("CM3", LOT, [], [FRONT], object(), {}) == []


def test_west_portland_residential_corridor_access(monkeypatch) -> None:
    monkeypatch.setattr(pr, "wp_corridors", lambda c: LineString() if c else LineString([(-500, -40), (500, -40)]))
    drive = box(40, 0, 52, 110)
    got = pr.wp_misses("RM1", LOT, [("drive", drive)], [FRONT], None, None)
    assert len(got) == 1 and "33.595.260.D" in got[0]
    got = pr.wp_misses("RM1", LOT, [("drive", drive), ("drive", box(2, 0, 14, 110))], [FRONT], None, None)
    assert any("33.595.260.C" in g for g in got)
    # Access off an alley only: nothing comes in from a street.
    assert pr.wp_misses("RM1", LOT, [("court", box(0, 150, 60, 200))], [FRONT], None, None) == []


POWELL = LineString([(-1000, 1000), (1000, 1000)])
SOUTH_LOT = box(0, 860, 60, 960)
ON_POWELL = (0.0, 960.0, 60.0, 960.0)
REAR = (0.0, 860.0, 60.0, 860.0)


def test_powell_wall_lines(monkeypatch) -> None:
    monkeypatch.setattr(pr, "powell_blvd", lambda: POWELL)
    building = box(5, 885, 55, 955)
    # A court on the rear line an R zone abuts: walled.
    got = pr.powell_misses(SOUTH_LOT, building, [("court", box(0, 860, 60, 880))], [ON_POWELL], [REAR])
    assert got and "walls its whole length" in got[0]
    # The rear line abuts no R zone: no wall.
    assert pr.powell_misses(SOUTH_LOT, building, [("court", box(0, 860, 60, 880))], [ON_POWELL], []) == []
    # A through lot: the street south of the lot takes the wall and its 5 ft strip.
    got = pr.powell_misses(SOUTH_LOT, box(5, 864, 55, 955), [], [ON_POWELL, REAR], [])
    assert any("5 ft landscaped strip" in g for g in got)
    # Only the walled street: nothing reaches the street.
    got = pr.powell_misses(box(0, 700, 60, 800), box(5, 720, 55, 790), [], [(0.0, 700.0, 60.0, 700.0)], [])
    assert any("every street line" in g for g in got)
    # North of Powell the street lines take no wall.
    assert pr.powell_misses(box(0, 1100, 60, 1200), box(5, 1110, 55, 1190), [], [(0.0, 1200.0, 60.0, 1200.0)], []) == []


def test_kenton_restricted_frontage(monkeypatch) -> None:
    monkeypatch.setattr(pr, "kenton_frontages", lambda: (LineString([(0, -5), (87, -5)]),))
    got = pr.kenton_misses([("drive", box(40, 0, 52, 110))], [FRONT, SIDE])
    assert got and "33.538.250" in got[0]
    assert pr.kenton_misses([("drive", box(48, 150, 60, 162))], [FRONT, SIDE]) == []


def test_misses_dispatches_the_new_districts(monkeypatch) -> None:
    monkeypatch.setattr(pr, "wp_misses", lambda *a: ["wp"])
    monkeypatch.setattr(pr, "powell_misses", lambda *a: ["pb"])
    monkeypatch.setattr(pr, "kenton_misses", lambda *a: ["kn"])
    for district, want in ((pr.WEST_PORTLAND, ["wp"]), (pr.POWELL, ["pb"]), (pr.KENTON, ["kn"])):
        assert pr.misses(district, LOT, box(5, 20, 55, 100), [], [FRONT]) == want


# --- the stored layers and the zone file ---------------------------------------------

NEW_AREAS = (
    "columbia-south-shore",
    "columbia-south-shore-held",
    "west-portland-min-far",
    "west-portland-subdistrict-c",
    "west-portland-max-far-half",
    "west-portland-corridors",
    "west-portland-i5",
    "kenton-min-far",
    "kenton-access-restricted-frontages",
)


@pytest.mark.parametrize("name", NEW_AREAS)
def test_every_new_area_says_where_it_came_from(name) -> None:
    got = json.loads((AREAS_ROOT / PORTLAND / f"{name}.geojson").read_text(encoding="utf-8"))
    assert got.get("source") and got["features"]


def test_the_stored_layers_load() -> None:
    held = dict(pr.south_shore_held())
    assert {"archaeology", "confirmation_testing", "streetscape", "trail", "environmental_p", "environmental_c"} <= set(held)
    assert not pr.wp_corridors(True).is_empty and not pr.wp_corridors(False).is_empty
    assert pr.wp_i5().distance(pr.outlines()[pr.WEST_PORTLAND]) < 1000
    assert len(pr.kenton_frontages()) == 14
    assert pr.powell_blvd().distance(pr.outlines()[pr.POWELL]) < 100
    assert not pr.kenton_lines().is_empty


@pytest.fixture(scope="module")
def portland():
    return load_rules()[PORTLAND]


def _variants(zone, field):
    return {tuple(v.when): v for v in zone.values[field].variants}


def test_the_zone_file_carries_the_new_variants(portland) -> None:
    for name in ("CM2", "CM3", "RM2"):
        v = _variants(portland.zones[name], "min_far")[("pdx_wp_min_far",)]
        # rel18 round 4 (2026-12-08): note-links re-pointed the quote to the cut section
        # file; the same sentence (33.595/33.595.210.txt#L12-L13).
        assert float(v.value) == 1.5 and v.prov.quote in (
            "or/multnomah/portland/33.595.txt#L171-L174",
            "or/multnomah/portland/33.595/33.595.210.txt#L12-L13",
        )
    assert "pdx_wp_min_far" not in {c for w in _variants(portland.zones["RM1"], "min_far") for c in w}
    kn = _variants(portland.zones["CM2"], "min_far")[("pdx_kenton_min_far",)]
    assert float(kn.value) == 1.0 and kn.prov.drawn
    for name in ("RM1", "RM2"):
        half = _variants(portland.zones[name], "max_far")[("pdx_wp_max_far_half",)]
        assert float(half.value) == 0.5 and half.prov.drawn
    for name in ("RM1", "RM2", "RM3"):
        rear = _variants(portland.zones[name], "setback_rear_ft")
        assert ("pdx_wp_subdistrict_c",) in rear and ("pdx_wp_subdistrict_c", "corner_lot") in rear
        park = portland.zones[name].values["parking_rear_yard_max_pct"]
        assert "pdx_wp_subdistrict_c" in park.only_when
    walk = portland.zones["CE"].values["driveway_walkway_ft"]
    assert float(walk.value) == 6 and walk.only_when == ("pdx_south_shore",)
