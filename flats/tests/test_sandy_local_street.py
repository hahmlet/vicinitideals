"""Sandy's ``local_street`` fact, off the traced TSP Figure 13 (FOLLOWUPS 53(f)).

SDC 17.80.20 puts "a minimum setback of 20 ft from the property line on a
collector or arterial street" (or/clackamas/sandy/17.80/17.80.20.txt#L4-L5);
the R-1, R-2 and R-3 tables print 10 ft front and street-side yards. Until
2026-12-13 nothing answered which streets those are, so 20 ft was charged on
every street. The fact now reads the same traced figure the 17.82 transit-street
rule reads, and True -- the looser yard -- needs two sources: the figure draws
no collector, arterial, partly coloured stroke or bus route near any street
line of the lot, AND Metro and OpenStreetMap both call each street local (the
standing quiet-street rule, 2026-10-09). False -- every street line a drawn
collector or arterial -- needs the figure alone and keeps the base 20 ft.
"""

from __future__ import annotations

import json

import pytest
from shapely.geometry import LineString, box

from flats.geom import pdx_transit
from flats.geom.street_class import LOCAL_STREET, build
from flats.ingest import quadfit
from flats.ingest.quadfit import TRACED_LOCAL_QUIET_MAP, observed_facts, traced_local_street, with_local_street

SANDY = "or/clackamas/sandy"

# Main St (local) runs east along y=0; Oak Ave (a collector on the figure)
# runs north along x=1000; Elm St (a bus route, held MAYBE) east along y=1000.
# A frame line far off keeps every lot inside the map's extent.
MAIN = LineString([(-500, 0), (1500, 0)])
OAK = LineString([(1000, -500), (1000, 1500)])
ELM = LineString([(-500, 1000), (800, 1000)])
FRAME = LineString([(-3000, -3000), (-2990, 3000), (3000, 3000)])


@pytest.fixture
def figure(monkeypatch: pytest.MonkeyPatch) -> None:
    tm = pdx_transit.TransitMap.build(
        [(OAK, "OAK AVE", "C"), (FRAME, "FAR RD", "MA")],
        [ELM],
        pdx_transit.SANDY_CLASS_WORDS,
    )
    monkeypatch.setattr(pdx_transit, "load", lambda *files: tm)


def quiet(main_osm: str = "residential", key: str = TRACED_LOCAL_QUIET_MAP):
    """The county inventory read for the dedication: draws none of these
    streets, so each ranks Local only where Metro AND OpenStreetMap agree."""
    return build(
        # The registry's places stay the county's (pipeline.yaml
        # street_class_clackamas): read by key, as the dedication reads it.
        ["or/clackamas/_unincorporated"],
        [],
        [],
        [],
        [MAIN, OAK, ELM],
        ["MAIN ST", "OAK AVE", "ELM ST"],
        [1500, 1400, 1500],
        unlisted=0,
        osm=[MAIN, OAK, ELM],
        osm_classes=[main_osm, "secondary", "residential"],
        key=key,
        access=False,
    )


def lot(x0: float, y0: float, x1: float, y1: float, street: str) -> tuple[list[list[object]], object]:
    """A rectangle's four lines, ``street`` naming the one on a street
    (``s``outh, ``e``ast, ``n``orth), the rest side and rear lines."""
    lines = {
        "s": [x0, y0, x1, y0],
        "e": [x1, y0, x1, y1],
        "n": [x1, y1, x0, y1],
        "w": [x0, y1, x0, y0],
    }
    return [[*v, "F" if k in street else "S"] for k, v in lines.items()], box(x0, y0, x1, y1)


ON_MAIN = lot(100, 20, 200, 120, "s")
ON_OAK = lot(880, 300, 980, 400, "e")
CORNER = lot(880, 20, 980, 120, "se")
ON_ELM = lot(100, 880, 200, 980, "n")


def test_a_lot_on_a_street_the_figure_leaves_out_and_both_call_local(figure) -> None:
    edges, geom = ON_MAIN
    assert traced_local_street(edges, SANDY, geom, [quiet()]) is True


def test_a_lot_on_a_drawn_collector_keeps_the_twenty_feet(figure) -> None:
    edges, geom = ON_OAK
    assert traced_local_street(edges, SANDY, geom, [quiet()]) is False


def test_a_corner_of_a_local_and_a_collector_is_unasked(figure) -> None:
    edges, geom = CORNER
    assert traced_local_street(edges, SANDY, geom, [quiet()]) is None


def test_a_bus_route_is_never_read_local(figure) -> None:
    edges, geom = ON_ELM
    assert traced_local_street(edges, SANDY, geom, [quiet()]) is None


def test_local_needs_openstreetmap_to_agree(figure) -> None:
    edges, geom = ON_MAIN
    assert traced_local_street(edges, SANDY, geom, [quiet(main_osm="tertiary")]) is None
    # Without the quiet-street map nothing can say local at all.
    assert traced_local_street(edges, SANDY, geom, [quiet(key="other")]) is None
    assert traced_local_street(edges, SANDY, geom, []) is None


def test_a_line_nothing_calls_a_street_with_a_drawn_line_beside_it(figure) -> None:
    # The east line runs beside Oak Ave but s4 did not call it a street.
    edges, geom = lot(880, 20, 980, 120, "s")
    assert traced_local_street(edges, SANDY, geom, [quiet()]) is None


def test_only_where_the_place_reads_a_traced_map(figure) -> None:
    edges, geom = ON_MAIN
    assert traced_local_street(edges, "or/clackamas/canby", geom, [quiet()]) is None
    assert traced_local_street(edges, SANDY, None, [quiet()]) is None
    far_edges, far_geom = lot(5000, 5000, 5100, 5100, "s")
    assert traced_local_street(far_edges, SANDY, far_geom, [quiet()]) is None


def test_the_bridge_carries_sandys_answer_into_the_facts(figure, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(quadfit, "load_class_maps", lambda sources: (quiet(),))
    rows = []
    for tlid, (edges, geom) in {"main": ON_MAIN, "oak": ON_OAK, "corner": CORNER}.items():
        rows.append(
            {"TLID": tlid, "jurisdiction": "sandy", "edges_json": json.dumps(edges), "lot_wkb": geom.wkb}
        )
    assert with_local_street(rows, tmp_path) == 2
    got = {r["TLID"]: r for r in rows}
    assert observed_facts(got["main"])[LOCAL_STREET] is True
    assert observed_facts(got["oak"])[LOCAL_STREET] is False
    assert LOCAL_STREET not in observed_facts(got["corner"])


def test_sandys_zones_take_the_ten_feet_only_on_a_local_street() -> None:
    from flats.rules.loader import load_rules
    from flats.rules.resolver import RuleSet

    rule_set = RuleSet(load_rules())
    for zone in ("R-1", "R-2", "R-3"):
        base = rule_set.resolve(SANDY, zone)
        local = rule_set.resolve(SANDY, zone, conditions=("local_street",))
        for key in ("setback_front_ft", "setback_street_side_ft"):
            assert base.get(key) == 20, (zone, key)
            assert local.get(key) == 10, (zone, key)
