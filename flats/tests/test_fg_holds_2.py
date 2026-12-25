"""Forest Grove's driveway spacing read off its ranked TSP figure (lane
fg-holds-2, 2026-12-14).

FGDC 17.8.130 C holds a curb cut back from an intersecting street's
right-of-way line by the class of the street it is on, and D spaces curb cuts
on arterial and collector streets 85 to 275 ft apart (17.8/17.8.130.txt
#L14-L28). The traced TSP Figure 8-1 used to rank nothing, so every frontage
on a busy street read "driveway spacing not read". Ranked for this check
alone (as Canby's traced Figure 18 is), an arterial or collector frontage is
barred (BLOCKED: YELLOW with the flag, ruling 2026-11-09); a neighborhood
route, which 17.8.130 never names, stays unread; the dedication keeps
reading the trace unranked. Nothing here can turn a lot GREEN: no drawn line
ranks as local.
"""

from __future__ import annotations

import json
from collections import Counter
from functools import cache

import pytest
from shapely.geometry import LineString

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import CLASS_MAPS, build
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT
from flats.tests.test_driveway_spacing import _midblock, _roads

pytestmark = pytest.mark.unit

FG = "or/washington/forest-grove"
KEY = "street_class_forest_grove"
#: The trace's classes that rank nothing: unread.
HELD = {
    "Partly drawn",
    "Named in Table 3-6",
    "County Collector",
    "County Neighborhood Route",
    "County Principal Arterial",
    "County Proposed Collector",
    "County Arterial",
    "County Proposed Neighborhood Route",
    "County Proposed Arterial",
}


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


@cache
def _traced() -> dict:
    spec = ds.spec_of(KEY)
    assert spec is not None and spec.traced
    return json.loads((AREAS_ROOT / spec.traced).read_text(encoding="utf-8"))


# --- the map ------------------------------------------------------------------


def test_the_ranked_map_feeds_only_the_spacing_and_the_dedication_stays_unranked() -> None:
    spec = ds.spec_of(KEY)
    assert KEY in ds.SPACING_MAPS and KEY not in CLASS_MAPS
    assert spec.serves == (FG,) and spec.access is False
    row = CLASS_MAPS["street_row_forest_grove"]
    # One trace, read two ways.
    assert spec.traced == row.traced
    assert row.rank == {}
    entry = ds.rules_for(FG)
    assert entry.map == KEY and entry.map_ruling == "2026-10-09-quiet-street-both-agree"


def test_no_drawn_line_ranks_as_a_local_street() -> None:
    spec = ds.spec_of(KEY)
    assert spec.unlisted == 0
    assert all(rank > spec.unlisted for rank in spec.rank.values())
    classes = Counter(f["properties"]["tsp_class"] for f in _traced()["features"])
    assert set(classes) <= {*spec.rank, *HELD}
    assert not set(spec.rank) & HELD
    assert dict(classes) == _traced()["source"]["counts"]


def test_only_arterials_and_collectors_take_a_word_a_neighborhood_route_none() -> None:
    entry = ds.rules_for(FG)
    spec = ds.spec_of(KEY)
    assert entry.classes == {"Collector": "collector", "Arterial": "arterial", "Principal Arterial": "arterial"}
    assert entry.class_of_rank(spec.rank["Neighborhood Route"], spec) is None
    assert entry.class_of_rank(spec.rank["Collector"], spec) == "collector"
    assert entry.class_of_rank(spec.rank["Principal Arterial"], spec) == "arterial"
    assert entry.class_of_rank(0, spec) == "local"


def test_the_rules_are_the_stored_text() -> None:
    entry = ds.rules_for(FG)
    assert set(entry.frontage) == {"collector", "arterial"}
    for cls in ("collector", "arterial"):
        rule = entry.frontage[cls]
        assert rule.figure_ft == 275
        text = _text(rule.quote)
        assert "On arterial and collector streets" in text
        assert "Eighty-five feet where the speed limit is 20 mph or less" in text
        assert "Two hundred seventy-five feet where the speed limit is 50 mph or greater" in text
    rule, collector = entry.intersections
    # A collector's own figure, read for house drives (FOLLOWUPS 513).
    assert (collector.figure_ft, collector.basis, set(collector.on)) == (50, "right_of_way_line", {"collector"})
    assert "Fifty feet on a collector street" in _text(collector.quote)
    assert (rule.figure_ft, rule.basis, set(rule.on)) == (20, "right_of_way_line", {"local"})
    # C.4 measures from EVERY intersecting street, whatever its class.
    assert set(rule.cross) == {"local", "collector", "arterial"}
    assert "Twenty feet on a local street" in _text(rule.quote)
    # The Director's relief the flag names (17.8.135 D) is stored as printed.
    relief = _text("or/washington/forest-grove/17.8/17.8.135.txt#L17-L19")
    assert "access separation as specified in § 17.8.130 cannot be maintained" in relief
    # Neighborhood routes: only Table 8-7's right-of-way row names them.
    assert "Neighborhood Route" in _text("or/washington/forest-grove/17.8/17.8.610.txt#L73")
    assert "neighborhood route" not in _text("or/washington/forest-grove/17.8/17.8.130.txt#L1-L31").lower()


def test_named_streets_carry_the_figures_classes() -> None:
    def of(name: str) -> Counter:
        return Counter(
            f["properties"]["tsp_class"] for f in _traced()["features"] if f["properties"]["STREETNAME"] == name
        )

    assert of("HWY 47").most_common(1)[0][0] == "Principal Arterial"
    assert of("PACIFIC").most_common(1)[0][0] in {"Arterial", "Principal Arterial"}
    assert of("B").most_common(1)[0][0] == "Collector"


# --- the screen reads it --------------------------------------------------------


def _map(front: LineString, cross: LineString, front_class: str | None, cross_class: str | None, osm: str):
    spec = ds.spec_of(KEY)
    lines, names, ranks = [], [], []
    if front_class is not None:
        lines.append(front)
        names.append("MAIN ST")
        ranks.append(spec.rank.get(front_class))
    if cross_class is not None:
        lines.append(cross)
        names.append("OAK ST")
        ranks.append(spec.rank.get(cross_class))
    return build(
        [FG], lines, [""] * len(lines), names, [front, cross], ["MAIN ST", "OAK ST"], [1500, 1500], ranks,
        unlisted=spec.unlisted, osm=[front, cross], osm_classes=[osm, "residential"], key=KEY, access=False,
    )


def _read(width: float, front_class: str | None, cross_class: str | None = "Collector", osm: str = "residential"):
    front, cross = _roads(width)
    edges, bearings = _midblock(width)
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    return ds.read_lot(edges, bearings, network, _map(front, cross, front_class, cross_class, osm), ds.rules_for(FG))


@pytest.mark.parametrize("cls", ["Collector", "Arterial", "Principal Arterial"])
def test_a_busy_frontage_is_blocked_never_clear(cls: str) -> None:
    answer, why = _read(400.0, cls)
    assert answer == ds.BLOCKED, why
    assert "driveways spaced from other driveways" in why


@pytest.mark.parametrize("cls", ["Neighborhood Route", *sorted(HELD)])
def test_a_class_the_code_does_not_name_stays_unread(cls: str) -> None:
    answer, why = _read(400.0, cls)
    assert answer == ds.UNREAD, (cls, why)


def test_an_undrawn_street_is_local_only_where_metro_and_openstreetmap_agree() -> None:
    # 400 ft of local frontage, a collector across: C.4's 20 ft leaves room.
    assert _read(400.0, None)[0] == ds.CLEAR
    answer, why = _read(400.0, None, osm="secondary")
    assert answer == ds.UNREAD and "street class not read" in why


def test_a_ranked_cross_street_asks_the_same_twenty_feet_as_an_unread_one() -> None:
    fg = ds.rules_for(FG)
    for length in (40.0, 70.0, 80.0, 200.0):
        unread = ds.chain_answer(length, [(0.0, 30.0, None)], "local", fg)
        for cross in ("local", "collector", "arterial"):
            got = ds.chain_answer(length, [(0.0, 30.0, cross)], "local", fg)
            # A read cross street can add a fail, never a pass.
            assert got == unread or (unread == ds.UNREAD and got == ds.BLOCKED), (length, cross, got)
    # 20 ft past a 30 ft half right-of-way, then a 20 ft apron and the inset.
    assert ds.chain_answer(80.0, [(0.0, 30.0, "arterial")], "local", fg) == ds.CLEAR
    # Short of 20 ft from the cross street's centreline everywhere: a miss.
    assert ds.chain_answer(15.0, [(0.0, 30.0, "collector")], "local", fg) == ds.BLOCKED
    assert ds.chain_answer(15.0, [(0.0, 30.0, None)], "local", fg) == ds.UNREAD
