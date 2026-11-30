"""s1's condominium verdict and s3's structural filter: condo records by the
roll's property code, and pockets measured under the layer whose zone they
carry.

FOLLOWUPS 1 (2026-09-28): s1's only condo test was the stack dedupe, so ~2,000
Multnomah unit records drawn as lots of their own (PROP_CODE 102/132/202/122,
1,000-2,000 sq ft) were measured every run and dropped again by FLATS's assign
stage. s1 now runs FLATS's own `check_condo` and s3 drops the `excluded` ones by
name, with the reason.

FOLLOWUPS 8(a): nine pocket lots in permitted zones (Clackamas R-MD, Multnomah
UPA R-10, Happy Valley VR57) stayed NOT_MEASURED because s3 dropped a code the
home jurisdiction's rules do not hold. s3 now reads FLATS's pocket rulings and
measures them under the other jurisdiction's rules.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import shapely

from common import load_rules
from s1_normalize import condo_columns
from s3_filter import lot_zone_rewrites, map_pocket_rewrites, pocket_rewrites, structural_filter
from s5o_overlays import overlay_reach


@pytest.fixture(scope="module")
def rules():
    return load_rules()


@pytest.fixture(scope="module")
def layers():
    from flats.rules.loader import load_rules as load_layers

    return load_layers()


# -- s1: the condominium verdict ---------------------------------------------


def test_a_multnomah_condominium_code_on_a_small_parcel_is_not_land() -> None:
    for code in ("102", "122", "132", "202", 102):
        got = condo_columns({"area_sqft": 1450.0, "BLDGSQFT": 1100, "PROP_CODE": code, "COUNTY": "M"})
        assert got == {"condo_verdict": "excluded", "condo_reason": "CONDO_AIR_PARCEL"}, code


def test_the_code_is_county_specific_and_the_common_land_is_kept() -> None:
    # Clackamas codes its roll differently: 102 there says nothing.
    assert condo_columns({"area_sqft": 1450.0, "PROP_CODE": "102", "COUNTY": "C"})["condo_verdict"] == "land"
    # The condominium's own ground -- big, condo-coded -- is real land, flagged.
    big = condo_columns({"area_sqft": 40_000.0, "PROP_CODE": "102", "COUNTY": "M"})
    assert big == {"condo_verdict": "suspect", "condo_reason": "SUSPECT_CONDO_COMMON_AREA"}
    # An ordinary house lot.
    assert condo_columns({"area_sqft": 5000.0, "BLDGSQFT": 1400, "PROP_CODE": "101", "COUNTY": "M"}) == {
        "condo_verdict": "land", "condo_reason": None,
    }


def test_s1_and_flats_normalize_read_one_implementation() -> None:
    """No mirror to drift: s1 calls the function the FLATS lot table calls."""
    import s1_normalize

    from flats.ingest import normalize
    from flats.normalize import condo

    assert s1_normalize.check_condo is condo.check_condo is normalize.check_condo


# -- s3: the structural filter ---------------------------------------------


def _lot(tlid: str, juris: str | None, zone_raw: str | None, *, side: float = 100.0, **over) -> dict:
    geom = shapely.box(7_650_000.0, 680_000.0, 7_650_000.0 + side, 680_000.0 + side)
    row = {
        "TLID": tlid, "jurisdiction": juris, "zone_raw": zone_raw, "geom": geom,
        "area_sqft": geom.area, "inside_ugb": True, "stacked": False, "stack_count": 1,
        "condo_verdict": "land", "condo_reason": None, "COUNTY": "M",
    }
    row.update(over)
    return row


def _run(rows: list[dict], rules, layers):
    kept, funnel, gone = structural_filter(pd.DataFrame(rows), rules, layers, say=lambda _m: None)
    return kept.set_index("TLID"), {r["step"]: r for r in funnel}, gone.set_index("TLID")


def test_a_condominium_record_is_dropped_by_name_with_its_reason(rules, layers) -> None:
    rows = [
        _lot("UNIT", "portland", "RM2", condo_verdict="excluded", condo_reason="CONDO_AIR_PARCEL"),
        _lot("COMMON", "portland", "R5", condo_verdict="suspect", condo_reason="SUSPECT_CONDO_COMMON_AREA"),
        _lot("STACK", "portland", "R5", stacked=True, stack_count=3),
        _lot("HOUSE", "portland", "R5"),
    ]
    kept, funnel, gone = _run(rows, rules, layers)
    assert set(kept.index) == {"COMMON", "HOUSE"}, "a suspect is kept for review, never dropped"
    assert gone.loc["UNIT", "step"] == "condo_excluded"
    assert gone.loc["UNIT", "reason"] == "CONDO_AIR_PARCEL"
    assert gone.loc["STACK", "step"] == "condo_stack" and gone.loc["STACK", "reason"] == ""
    assert funnel["condo_excluded"]["dropped"] == 1
    # The condo test runs before the stack test, as FLATS's normalize runs them.
    steps = [s for s in funnel if s != "all_taxlots"]
    assert steps.index("condo_excluded") < steps.index("condo_stack")


def test_a_stage_file_from_before_the_verdict_drops_no_condo_and_says_so(rules, layers) -> None:
    said: list[str] = []
    rows = [_lot("UNIT", "portland", "R5")]
    frame = pd.DataFrame(rows).drop(columns=["condo_verdict", "condo_reason"])
    kept, funnel, _gone = structural_filter(frame, rules, layers, say=said.append)
    assert list(kept["TLID"]) == ["UNIT"]
    assert "condo_excluded" not in {r["step"] for r in funnel}
    assert any("WARNING" in m and "condo_verdict" in m for m in said)


#: The three pockets FOLLOWUPS 8(a) named: a zone FLATS rules is another
#: layer's, that quadfit holds -- and permits the building in -- over there.
NAMED_POCKETS = {
    ("clackamas_unincorporated", "R-MD"): ("milwaukie", "R-MD", "or/clackamas/milwaukie"),
    ("happy_valley", "VR57"): ("clackamas_unincorporated", "VR57", "or/clackamas/_unincorporated"),
    ("multnomah_unincorporated", "UPAR-10"): ("troutdale", "LDR-1", "or/multnomah/troutdale"),
}


def test_the_named_pockets_are_measured_under_the_layer_whose_zone_they_carry(rules, layers) -> None:
    got = pocket_rewrites(list(NAMED_POCKETS), rules, layers)
    assert got == NAMED_POCKETS
    for (_home, _code), (slug, zone, _lid) in got.items():
        assert rules.jurisdictions[slug].rule_for(zone).quadplex_allowed


def test_every_pocket_ruling_is_followed_exactly_where_quadfit_can_measure_it(rules, layers) -> None:
    """The mechanism, over the whole corpus: a pocket ruling rewrites its code
    iff it names a block (not `zone: map`) and quadfit holds that block in
    the `of` jurisdiction; nothing that is not a pocket is ever rewritten."""
    from flats.encode.port_quadfit import layer_id_for

    slug_of = {}
    for slug in rules.jurisdictions:
        try:
            slug_of[layer_id_for(slug)] = slug
        except KeyError:
            pass
    pairs, expected = [], {}
    for lid, layer in layers.items():
        home = slug_of.get(lid)
        if home is None:
            continue
        for code, ruling in layer.zone_rulings.items():
            pairs.append((home, code))
            if ruling.outcome != "pocket" or ruling.pocket_code(code) is None:
                continue
            of = slug_of.get(ruling.of or "")
            held = layers[ruling.of].holds(ruling.pocket_code(code)) if ruling.of in layers else None
            if of and held and rules.jurisdictions[of].rule_for(held) is not None \
                    and rules.jurisdictions[home].rule_for(code) is None:
                expected[(home, code)] = (of, held, ruling.of)
    # And a zone every layer holds is left alone.
    pairs += [("portland", "R5"), ("milwaukie", "R-MD")]
    assert pocket_rewrites(pairs, rules, layers) == expected
    assert set(NAMED_POCKETS) <= set(expected)


def test_a_pocket_lot_survives_s3_under_the_other_jurisdiction_and_keeps_its_own(rules, layers) -> None:
    rows = [
        _lot("POCKET", "clackamas_unincorporated", "R-MD", COUNTY="C"),
        _lot("UPA", "multnomah_unincorporated", "UPAR-10"),
        _lot("NEVER", "portland", "NOT-A-ZONE"),
        _lot("HOUSE", "portland", "R5"),
    ]
    kept, _funnel, gone = _run(rows, rules, layers)
    assert set(kept.index) == {"POCKET", "UPA", "HOUSE"}
    assert gone.loc["NEVER", "step"] == "zone_not_in_rules"
    p = kept.loc["POCKET"]
    assert (p["jurisdiction"], p["zone_raw"], p["zone"]) == ("milwaukie", "R-MD", "R-MD")
    assert (p["home_jurisdiction"], p["home_zone_raw"], p["pocket_of"]) == (
        "clackamas_unincorporated", "R-MD", "or/clackamas/milwaukie",
    )
    u = kept.loc["UPA"]
    assert (u["jurisdiction"], u["zone_raw"], u["home_zone_raw"]) == ("troutdale", "LDR-1", "UPAR-10")
    h = kept.loc["HOUSE"]
    assert (h["jurisdiction"], h["home_jurisdiction"], h["pocket_of"]) == ("portland", "portland", None)


def test_a_pocket_is_gated_by_the_other_jurisdictions_growth_boundary(rules, layers) -> None:
    """The gates after the rewrite are the rules layer's: FLATS gates a pocket
    lot under the other layer the same way."""
    # Happy Valley asks no boundary test of its own lots; the county does.
    assert not rules.jurisdictions["happy_valley"].require_inside_ugb
    assert rules.jurisdictions["clackamas_unincorporated"].require_inside_ugb
    rows = [
        _lot("OUTSIDE", "happy_valley", "VR57", inside_ugb=False, COUNTY="C"),
        _lot("INSIDE", "happy_valley", "VR57", COUNTY="C"),
    ]
    kept, _funnel, gone = _run(rows, rules, layers)
    assert list(kept.index) == ["INSIDE"]
    assert gone.loc["OUTSIDE", "step"] == "outside_ugb"


def test_a_pocket_lot_is_carved_by_both_jurisdictions_overlays() -> None:
    lots = pd.DataFrame({
        "jurisdiction": ["milwaukie", "portland"],
        "home_jurisdiction": ["clackamas_unincorporated", "portland"],
    })
    assert overlay_reach(lots) == [("milwaukie", "clackamas_unincorporated"), ("portland",)]
    # A stage file from before the column reads the lot's own only.
    assert overlay_reach(lots.drop(columns=["home_jurisdiction"])) == [("milwaukie",), ("portland",)]


# -- s3: tax lots a FLATS layer assigns by hand ----------------------------


def test_the_hand_assigned_cornelius_lot_is_measured_under_its_own_zone(rules, layers) -> None:
    """FOLLOWUPS 51: 1N335CD01200 prints 0.00003% of itself as the county
    district AF-5 on Metro's layer; the city's map (and FLATS's lot_zones) say
    R-10. s3 used to drop it `zone_not_in_rules`; it must keep it as R-10 and
    still record the printed code. A neighbour carrying AF-5 stays dropped."""
    assert lot_zone_rewrites(rules, layers) == {("cornelius", "1N335CD01200"): "R-10"}
    rows = [
        _lot("1N335CD01200", "cornelius", "AF-5", COUNTY="W"),
        _lot("OTHER-AF5", "cornelius", "AF-5", COUNTY="W"),
    ]
    kept, _funnel, gone = _run(rows, rules, layers)
    assert set(kept.index) == {"1N335CD01200"}
    assert gone.loc["OTHER-AF5", "step"] == "zone_not_in_rules"
    k = kept.loc["1N335CD01200"]
    assert (k["jurisdiction"], k["zone_raw"], k["zone"], k["home_zone_raw"]) == ("cornelius", "R-10", "R-10", "AF-5")


# -- s3: map spellings FLATS rules an alias --------------------------------


def test_every_alias_ruling_resolves_where_quadfit_holds_its_target(rules, layers) -> None:
    """FOLLOWUPS 84 / 10(a): a FLATS ``alias`` ruling (a map code that IS one
    of the layer's zones under another spelling) must resolve in quadfit
    wherever quadfit holds the zone it names, or s3 drops every lot so mapped
    ``zone_not_in_rules`` and FLATS can only say LOT-NOT-MEASURED. The ported
    blocks get ``zone_aliases`` from port_from_flats; a hand block has to
    carry them itself. Fairview's FLX was the one miss."""
    from flats.encode.port_quadfit import layer_id_for

    missing = []
    for slug, home in rules.jurisdictions.items():
        try:
            layer = layers.get(layer_id_for(slug))
        except KeyError:
            continue
        if layer is None:
            continue
        for code, ruling in layer.zone_rulings.items():
            if ruling.outcome != "alias" or ruling.of is None:
                continue
            target = home.rule_for(ruling.of)
            if target is not None and home.rule_for(code) is not target:
                missing.append((slug, code, ruling.of))
    assert missing == []


def test_the_fairview_flex_lot_is_measured_under_vc_and_keeps_its_code(rules, layers) -> None:
    """1N3E33AB  -00500 (1700 NE Market Dr) is the only lot Metro maps FLX,
    the "VC flex" area of FMC 19.135.030(A)(1)(e). s3 must keep it under VC's
    row and leave ``zone_raw`` as printed: FLATS feeds the lot
    ``inside_mapped_use_area`` off the FLX spelling (fairview.yaml
    zone_rulings FLX ``observes``)."""
    tlid = "1N3E33AB  -00500"
    rows = [_lot(tlid, "fairview", "FLX", side=200.0)]
    kept, _funnel, gone = _run(rows, rules, layers)
    assert tlid not in gone.index
    k = kept.loc[tlid]
    assert (k["jurisdiction"], k["zone_raw"], k["zone"]) == ("fairview", "FLX", "VC")
    assert rules.jurisdictions["fairview"].rule_for("FLX").quadplex_allowed


# -- zone: map pockets (2026-11-30, pockets-measure) --------------------------
#
# A pocket whose label names no district (Beaverton's WAcnty, Oregon City's
# County, Troutdale's NSA, Hillsboro's CO) used to stop at zone_not_in_rules:
# s3 rewrote only pockets whose ruling names a block. It now reads the other
# jurisdiction's own map lot by lot, the way FLATS's normalize step 5b does.


def _map_rulings(layers) -> list[tuple[str, str, object]]:
    from flats.rules.model import POCKET_ZONE_FROM_MAP

    return [
        (lid, code, r)
        for lid, layer in sorted(layers.items())
        for code, r in sorted(layer.zone_rulings.items())
        if r.outcome == "pocket" and r.zone == POCKET_ZONE_FROM_MAP
    ]


def _map_of(*polygons: tuple[str, object]):
    """A zoning reader that holds ``polygons`` under whatever layer is asked."""
    asked: list[str] = []

    def read(layer: str):
        asked.append(layer)
        return [g for _z, g in polygons], [z for z, _g in polygons]

    read.asked = asked  # type: ignore[attr-defined]
    return read


def _run_with(rows: list[dict], rules, layers, zoning):
    kept, funnel, gone = structural_filter(pd.DataFrame(rows), rules, layers, say=lambda _m: None, zoning=zoning)
    return kept.set_index("TLID"), {r["step"]: r for r in funnel}, gone.set_index("TLID")


def test_quadfit_reads_each_map_pocket_off_the_map_flats_reads() -> None:
    """The map a map pocket is read off is the of layer's in both tools: quadfit's
    zoning_layer for the of jurisdiction is the snapshot file FLATS's registry
    routes that layer to, read by the same field. Were they different maps,
    the lot quadfit measures could carry another zone than the one FLATS
    screens it under."""
    import importlib.util

    from flats.encode.port_quadfit import layer_id_for
    from flats.ingest.sources import Provides, load_pipeline
    from flats.rules.loader import load_rules as load_layers

    from common import load_rules as load_q

    spec = importlib.util.spec_from_file_location(
        "stage_raw", Path(__file__).resolve().parents[3] / "scripts" / "flats_stage_quadfit_raw.py")
    stage_raw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stage_raw)
    rules, layers, pipeline = load_q(), load_layers(), load_pipeline()
    slug_of = {}
    for slug in rules.jurisdictions:
        try:
            slug_of[layer_id_for(slug)] = slug
        except KeyError:
            pass
    seen = 0
    for _lid, _code, ruling in _map_rulings(layers):
        of_slug = slug_of[ruling.of]
        ds = pipeline.for_layer(ruling.of, Provides.zoning)[0]
        q = rules.jurisdictions[of_slug]
        assert (q.zoning_layer, q.zone_field) == (stage_raw.quadfit_key(ds.key), ds.zone_field), ruling.of
        seen += 1
    assert seen >= 4


def test_a_map_pocket_is_measured_under_the_district_the_other_map_prints(rules, layers) -> None:
    lot = _lot("WAC", "beaverton", "WAcnty", COUNTY="W")
    zoning = _map_of(("TO:BUS", lot["geom"].buffer(5)))
    kept, _funnel, _gone = _run_with([lot], rules, layers, zoning)
    w = kept.loc["WAC"]
    assert (w["jurisdiction"], w["zone_raw"], w["zone"]) == ("washington_unincorporated", "TO:BUS", "TO:BUS")
    assert (w["home_jurisdiction"], w["home_zone_raw"], w["pocket_of"]) == (
        "beaverton", "WAcnty", "or/washington/_unincorporated",
    )
    assert zoning.asked == [rules.jurisdictions["washington_unincorporated"].zoning_layer]


def test_under_half_the_lot_is_no_reading_and_the_by_hand_reading_answers(rules, layers) -> None:
    """A code covering under half the lot is a neighbour's polygon reaching
    across a misaligned line (normalize's POCKET_MAP_SHARE): the ruling's
    by-hand reading answers, and a lot with neither stays unmeasured."""
    ruling = layers["or/washington/beaverton"].zone_rulings["WAcnty"]
    by_hand = sorted(t for t, z in ruling.lots.items() if z == "TO:BUS")[0]
    hand = _lot(by_hand, "beaverton", "WAcnty", COUNTY="W")
    none = _lot("NO-READING", "beaverton", "WAcnty", COUNTY="W")
    g = hand["geom"]
    sliver = shapely.box(g.bounds[0], g.bounds[1], g.bounds[0] + 40.0, g.bounds[3])  # 40% of the lot
    kept, _funnel, gone = _run_with([hand, none], rules, layers, _map_of(("R-5", sliver)))
    assert kept.loc[by_hand, "zone_raw"] == "TO:BUS"
    assert gone.loc["NO-READING", "step"] == "zone_not_in_rules"


def test_a_map_pocket_quadfit_holds_no_rule_for_stays_unmeasured(rules, layers) -> None:
    """Oregon City's County lots the county map prints FU10: quadfit holds no
    FU10, so they stop where they always did and FLATS's use gate answers."""
    assert rules.jurisdictions["clackamas_unincorporated"].rule_for("FU10") is None
    lot = _lot("FU", "oregon_city", "County", COUNTY="C")
    kept, _funnel, gone = _run_with([lot], rules, layers, _map_of(("FU10", lot["geom"].buffer(5))))
    assert "FU" not in kept.index
    assert gone.loc["FU", "step"] == "zone_not_in_rules"


def test_only_map_pockets_are_read_off_another_map(rules, layers) -> None:
    """A held zone, a named-block pocket and a code nobody ruled never reach
    the map reader; with no map pocket in the fabric no map is read at all."""
    rows = [
        _lot("HOUSE", "portland", "R5"),
        _lot("POCKET", "clackamas_unincorporated", "R-MD", COUNTY="C"),
        _lot("NEVER", "portland", "NOT-A-ZONE"),
    ]
    zoning = _map_of()
    got = map_pocket_rewrites(pd.DataFrame(rows), rules, layers, zoning, say=lambda _m: None)
    assert got == [None, None, None]
    assert zoning.asked == []


def test_every_map_pocket_by_hand_reading_quadfit_holds_is_measured(rules, layers) -> None:
    """Over the corpus: each ruling's by-hand reading is measured under the of
    jurisdiction exactly where quadfit's rules hold that district."""
    from flats.encode.port_quadfit import layer_id_for

    slug_of = {}
    for slug in rules.jurisdictions:
        try:
            slug_of[layer_id_for(slug)] = slug
        except KeyError:
            pass
    rows, expected = [], []
    for lid, code, ruling in _map_rulings(layers):
        of_slug = slug_of[ruling.of]
        for tlid, district in sorted((ruling.lots or {}).items()):
            rows.append(_lot(tlid, slug_of[lid], code))
            held = layers[ruling.of].holds(district)
            ok = held is not None and rules.jurisdictions[of_slug].rule_for(held) is not None
            expected.append((of_slug, held, ruling.of) if ok else None)
    assert rows
    got = map_pocket_rewrites(pd.DataFrame(rows), rules, layers, _map_of(), say=lambda _m: None)
    assert got == expected
    assert any(expected) and not all(expected)
