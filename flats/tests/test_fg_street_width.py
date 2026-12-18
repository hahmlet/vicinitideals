"""Forest Grove's right-of-way width on a street the City owns (lane
fg-street-width, 2026-12-14).

FGDC 17.8.610 I widens an existing right-of-way to the standard width at
development, and the standard is Table 8-7's by the class the TSP sets. The
screen cannot read the TSP figure's classes, so a line on any drawn street
takes the widest, 96 ft (48 ft off the centre line), and was held besides
(MEASURE-ROW-WIDTH-UNREAD). The contracts:

* the code and TSP print no width above 96 ft for a street the City owns:
  only the five-lane TV Highway (an ODOT road, 100-112 ft) and the 19th /
  Pacific couplet (a Metro Boulevard with features beyond the arterial
  section) exceed or may exceed it;
* Washington County's road-owner layers read a line as the City's only where
  it is a built public street off the couplet;
* a Forest Grove GREEN whose unread lines the owner map reads as the City's
  is untouched; a county, state, private, unverified or undrawn line, or a
  private road, is still held; nothing else moves (coordinator call
  2026-12-14-fg-city-street-widest-width).
"""

from __future__ import annotations

import json
from collections import Counter

import pytest
import yaml

pytest.importorskip("shapely")

from shapely.geometry import LineString  # noqa: E402

from flats.geom import dedication  # noqa: E402
from flats.geom.street_class import CLASS_MAPS, build, edge_rank  # noqa: E402
from flats.ingest.quadfit import row_width_unread_checked  # noqa: E402
from flats.provenance.store import ProvenanceStore  # noqa: E402
from flats.rules.loader import AREAS_ROOT, CONFIG_ROOT  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_row_width_unread import _lines, _screened, held  # noqa: E402

pytestmark = pytest.mark.unit

FG = "or/washington/forest-grove"
FG_ROW = "street_row_forest_grove"
OWNER = "street_owner_forest_grove"
CITY = "Forest Grove street"
COUPLET = "Forest Grove couplet (19th Avenue / Pacific Avenue)"
BUILT = {"Urban Local", "Urban Collector", "Urban Arterial", "Neighborhood Route", "Rural Local"}
DOCS = "or/washington/forest-grove"


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


def _owners() -> dict:
    spec = CLASS_MAPS[OWNER]
    return json.loads((AREAS_ROOT / spec.traced).read_text(encoding="utf-8"))


# --- the stored text ------------------------------------------------------------


def test_the_widest_figures_are_the_stored_ones() -> None:
    assert _text(f"{DOCS}/17.8/17.8.610.txt#L65").startswith("Principal Arterial 90-96 feet")
    assert "Unless otherwise indicated on an approved street plan" in _text(f"{DOCS}/17.8/17.8.610.txt#L38")
    assert "desired right-of-way width" in _text(f"{DOCS}/17.8/17.8.610.txt#L41")
    assert "less than standard width" in _text(f"{DOCS}/17.8/17.8.610.txt#L129-L130")
    x = f"{DOCS}/tsp.2014.cross-sections.txt"
    assert "Boulevard" in _text(f"{x}#L11-L12")
    assert "beyond the typical arterial cross-section" in _text(f"{x}#L11-L12")
    five = _text(f"{x}#L14-L16")
    assert "100'" in five and "112'" in five
    assert "70'" in _text(f"{x}#L17")
    assert "60'" in _text(f"{x}#L29") and "70'" in _text(f"{x}#L29")
    assert "54'" in _text(f"{x}#L47")
    assert "50'" in _text(f"{x}#L56") and "50'" in _text(f"{x}#L63")
    assert "60'" in _text(f"{x}#L85") and "60'" in _text(f"{x}#L87")
    assert "development review process" in _text(f"{x}#L93-L96")
    owners = _text(f"{DOCS}/tsp.2014.jurisdiction.txt#L2-L6")
    assert "under ODOT jurisdiction" in owners
    assert "The remaining roadways are under the jurisdiction of Washington County or the City of Forest Grove" in owners


def test_the_screen_cuts_an_unread_line_at_the_widest() -> None:
    from flats.rules.loader import load_rules
    from flats.rules.resolver import RuleSet

    rules = RuleSet(load_rules())
    for zone in ("SR", "R-7", "R-5", "RM", "RH", "CC"):
        rule = dedication.rule_of(rules.resolve(FG, zone))
        assert rule is not None and rule.deepest() == 48.0, zone
        assert rule.floor_for({FG_ROW: None, OWNER: "city"}) == 48.0, zone


# --- the owner map ----------------------------------------------------------------


def test_the_owner_map_reads_only_a_built_city_street_off_the_couplet() -> None:
    got = _owners()
    feats = got["features"]
    assert got["source"]["drawn"] is False
    assert dict(Counter(f["properties"]["owner_read"] for f in feats)) == got["source"]["counts"]
    for f in feats:
        p = f["properties"]
        name = (p.get("FullStreetName") or "").upper()
        couplet = name in ("PACIFIC AVE", "19TH AVE")
        city = p.get("RdOwner") == "Forest Grove" and p.get("RdClassification") in BUILT
        if p["owner_read"] == CITY:
            assert city and not couplet, p
        elif city and couplet:
            assert p["owner_read"] == COUPLET, p
        else:
            assert not city, p
    owners = {f["properties"]["RdOwner"] for f in feats if f["properties"]["owner_read"] != CITY}
    assert {"ODOT", "Washington County", "private"} <= owners


def test_the_owner_map_ranks_the_city_and_nothing_else() -> None:
    spec = CLASS_MAPS[OWNER]
    assert spec.traced == f"{DOCS}/road-owner.geojson" and spec.field == "owner_read"
    assert dict(spec.rank) == {CITY: 0} and spec.unlisted is None and spec.access is False
    assert spec.serves == (FG,)
    assert dedication.BUCKETS[OWNER] == {0: "city"}
    assert dedication.READS[OWNER] == (FG,)
    assert dedication.owned_bound(FG) == (OWNER, "city")
    assert dedication.owned_bound(f"{FG}/x") == (OWNER, "city")
    for place in ("or/clackamas/wilsonville", "or/clackamas/gladstone", "or/clackamas/west-linn", None):
        assert dedication.owned_bound(place) is None
    # The dedication's own class map is unchanged: the owner does not class.
    assert dedication.CLASS_BY_MAP["forest_grove"] == FG_ROW


def _owner_map(kind: str | None):
    # A front street 20 ft south of a 50 ft lot; the owner line drawn on it.
    x0, y0 = 7_570_000.0, 680_000.0
    street = LineString(((x0 - 600, y0 - 20), (x0 + 650, y0 - 20)))
    spec = CLASS_MAPS[OWNER]
    lines = [street] if kind is not None else []
    edge = [x0, y0, x0 + 50, y0]
    cmap = build(
        [FG], lines, [kind] * len(lines), ["MAIN ST"] * len(lines), [street], ["MAIN ST"], [1500],
        [spec.rank.get(kind) for kind in [kind] * len(lines)], unlisted=spec.unlisted,
        osm=[street], osm_classes=["residential"], key=OWNER, access=False,
    )
    return edge, cmap


@pytest.mark.parametrize(
    "kind, rank",
    [
        (CITY, 0),
        (COUPLET, None),
        ("Washington County (Urban Collector)", None),
        ("ODOT (Urban Arterial)", None),
        ("private (Private Road)", None),
        ("Ownership verification needed (Urban Local)", None),
        # A street the owner layers do not draw: unread, even a quiet one.
        (None, None),
    ],
)
def test_a_lot_line_reads_the_city_only_off_a_city_line(kind, rank) -> None:
    edge, cmap = _owner_map(kind)
    assert edge_rank(edge, cmap) == rank


# --- the hold -----------------------------------------------------------------------


def test_a_forest_grove_green_on_a_city_street_is_no_longer_held(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, "forest_grove", "R-7")
    assert lot.layer_id == FG
    assert row_width_unread_checked(s, _lines(lot, road_classes=((FG_ROW, None), (OWNER, "city")))) is s
    # A quiet street read local is untouched as before.
    assert row_width_unread_checked(s, _lines(lot, road_classes=((FG_ROW, "local"),))) is s


@pytest.mark.parametrize(
    "classes",
    [
        ((FG_ROW, None),),
        ((FG_ROW, None), (OWNER, None)),
        ((FG_ROW, None), (OWNER, "")),
        (),
    ],
)
def test_a_forest_grove_green_off_a_city_street_is_held(corpus, policies, classes) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, "forest_grove", "R-7")
    got = row_width_unread_checked(s, _lines(lot, road_classes=classes))
    (flag,) = held(got)
    assert "17.8.610 I" in flag.source and "19th Avenue / Pacific Avenue" in flag.source
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow


def test_a_private_road_or_unread_lines_are_held_even_where_the_city_owns(corpus, policies) -> None:  # noqa: F811
    import dataclasses

    lot, s = _screened(corpus, policies, "forest_grove", "R-7")
    private = _lines(lot, road_classes=((FG_ROW, None), (OWNER, "city")), road_private=True)
    assert held(row_width_unread_checked(s, private))
    assert held(row_width_unread_checked(s, dataclasses.replace(lot, edges=None)))


def test_a_lot_already_held_keeps_its_colour(corpus, policies) -> None:  # noqa: F811
    for triage in (Triage.yellow, Triage.red):
        lot, s = _screened(corpus, policies, "forest_grove", "R-7", triage)
        got = row_width_unread_checked(s, _lines(lot, road_classes=((FG_ROW, None), (OWNER, "city"))))
        assert got.signed.triage is triage and got.screening.triage is triage


def test_the_owner_reading_reaches_no_other_place(corpus, policies) -> None:  # noqa: F811
    # Wilsonville's map reads its own classes; a Forest Grove owner reading on
    # its line (which measure() never writes there) does not release it.
    lot, s = _screened(corpus, policies, "wilsonville", "R")
    got = row_width_unread_checked(
        s, _lines(lot, road_classes=(("street_row_wilsonville", None), (OWNER, "city")))
    )
    assert held(got)


def test_the_call_is_on_the_register() -> None:
    register = yaml.safe_load((CONFIG_ROOT.parent / "rulings.yaml").read_text(encoding="utf-8"))
    (call,) = [r for r in register if r.get("id") == "2026-12-14-fg-city-street-widest-width"]
    assert call["scope"] == {"county": "washington", "city": "forest-grove"}
    assert "COORDINATOR CALL" in json.dumps(call, default=str)
