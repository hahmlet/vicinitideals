"""The zone across each lot line, read into the three neighbour-zoning facts
(flats/geom/neighbour.py), the `neighbours:` block that says which codes
are which (loader), and the two guards that keep the reading honest:

* a layer may declare a condition only where no footnote caps a value on
  it -- an observed fact lifts a cap, and the base number would certify
  with the footnote's other number never written down; and
* Portland's OS on the true_for side is wrong for a CI home lot (33.150
  gives it ten feet against a park), which is safe only while both CI zones
  are capped and never certify -- or, from RICAP 11 (2026-11-01), while no
  CI value the screen resolves relaxes on the list at all.

The reading meets the lot on the conservative side: ANY line settles the
tightening answer, and the relaxing answer needs EVERY line fully read.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.geom.neighbour import EVERY_LINE, NEIGHBOUR_FACTS, Line, lines_from_quadfit, observed_neighbours
from flats.provenance.store import ProvenanceStore
from flats.rules.caps import caps_for
from flats.rules.conditions import CONDITIONS, NEIGHBOUR_ZONE_CONDITIONS
from flats.rules.loader import RuleLoadError, load_rules
from flats.rules.model import NeighbourRule
from flats.rules.resolver import RuleSet
from flats.tests.test_rules import PORTLAND, portland

pytestmark = pytest.mark.unit


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return tmp_path / "jurisdictions"


def rule(condition: str, true_for: tuple[str, ...], false_for: tuple[str, ...]) -> NeighbourRule:
    return NeighbourRule(
        condition=condition,
        true_for=true_for,
        false_for=false_for,
        quote="or/multnomah/portland/33.130.txt#L829-L835",
        note="a test list, long enough to pass for a ruling's argument",
    )


NONRES = {"abuts_nonresidential_zone": rule("abuts_nonresidential_zone", ("CM2", "OS"), ("R5", "RM1"))}
RES = {"abuts_residential_zone": rule("abuts_residential_zone", ("R5", "RM1"), ("CM2", "OS"))}


def line(*codes: str, unresolved: int = 0, city: str = "portland") -> Line:
    return Line(zones=tuple((city, c) for c in codes), unresolved=unresolved)


# --- the registry ---------------------------------------------------------------


def test_the_three_facts_are_registered_measured_site_facts() -> None:
    assert NEIGHBOUR_FACTS == NEIGHBOUR_ZONE_CONDITIONS
    for name in NEIGHBOUR_FACTS:
        assert CONDITIONS[name].kind == "site_fact", name
        assert CONDITIONS[name].assume is None, f"{name} is observed now, not assumed"
    assert EVERY_LINE == {"abuts_nonresidential_zone"}


# --- the every-line condition (Portland's relaxation) ---------------------------


def test_every_line_true_needs_every_line_read_and_nothing_residential() -> None:
    got = observed_neighbours([line("CM2"), line("OS"), line("CM2", "OS")], NONRES, "portland")
    assert got == {"abuts_nonresidential_zone": True}


def test_one_residential_point_settles_the_relaxation_false() -> None:
    # Two lines fully commercial, the third partly R5: the ten feet stand.
    got = observed_neighbours([line("CM2"), line("CM2"), line("CM2", "R5")], NONRES, "portland")
    assert got == {"abuts_nonresidential_zone": False}
    # Even where every other line is unread -- false is the cheap answer.
    got = observed_neighbours([line(unresolved=5), line("R5")], NONRES, "portland")
    assert got == {"abuts_nonresidential_zone": False}


def test_an_unread_line_leaves_the_relaxation_unstated() -> None:
    # A park drawn as right-of-way behind the lot: the rear line is nobody's
    # zone, and no relaxation is certified on it.
    got = observed_neighbours([line("CM2"), line(unresolved=5)], NONRES, "portland")
    assert got == {}
    # A split-zone neighbour is two points unresolved on an otherwise
    # commercial line, and that is enough to withhold the answer.
    got = observed_neighbours([line("CM2"), line("CM2", unresolved=2)], NONRES, "portland")
    assert got == {}
    # A code the lists do not place (Portland's CI in the E chapter's row).
    got = observed_neighbours([line("CM2"), line("CI2")], NONRES, "portland")
    assert got == {}


def test_a_neighbour_across_the_city_line_is_not_read_by_this_citys_list() -> None:
    # Gresham's LDR-7 is residential in Gresham's code; Portland's list says
    # nothing about it, so the line is unresolved and the fact unstated.
    got = observed_neighbours([line("CM2"), line("LDR-7", city="gresham")], NONRES, "portland")
    assert got == {}
    # Even a code that is spelled the same as one on the list: another
    # city's R5 is not Portland's R5.
    got = observed_neighbours([line("CM2"), line("R5", city="gresham")], NONRES, "portland")
    assert got == {}


# --- the any-line conditions (Oregon City's and the footnotes' tightening) -----


def test_any_line_true_is_settled_by_a_single_residential_point() -> None:
    got = observed_neighbours([line(unresolved=5), line("CM2", "R5")], RES, "portland")
    assert got == {"abuts_residential_zone": True}


def test_any_line_false_needs_every_line_read_and_nothing_residential() -> None:
    got = observed_neighbours([line("CM2"), line("OS", "CM2")], RES, "portland")
    assert got == {"abuts_residential_zone": False}
    got = observed_neighbours([line("CM2"), line(unresolved=1)], RES, "portland")
    assert got == {}
    got = observed_neighbours([line("CM2"), line("MUC-1")], RES, "portland")
    assert got == {}, "a code on neither list is a line nobody read"


# --- what is never answered -----------------------------------------------------


def test_a_lot_with_no_non_street_line_answers_nothing() -> None:
    assert observed_neighbours([], {**NONRES, **RES}, "portland") == {}


def test_a_whole_block_answers_both_directions_the_way_their_words_do() -> None:
    """Traced, and every edge a street: "every lot line that is not a
    street lot line abuts ..." holds of a lot with none, and "abuts a
    residential zone" does not. Only the declared conditions are answered."""
    got = observed_neighbours([], {**NONRES, **RES}, "portland", all_street=True)
    assert got == {"abuts_nonresidential_zone": True, "abuts_residential_zone": False}
    assert observed_neighbours([], NONRES, "portland", all_street=True) == {
        "abuts_nonresidential_zone": True
    }
    # A line to read wins over the flag: the flag is only for no lines.
    assert observed_neighbours([line("R5")], NONRES, "portland", all_street=True) == {
        "abuts_nonresidential_zone": False
    }


def test_a_condition_the_layer_did_not_declare_is_never_answered() -> None:
    lines = [line("CM2"), line("CM2")]
    assert observed_neighbours(lines, NONRES, "portland") == {"abuts_nonresidential_zone": True}
    assert "abuts_residential_zone" not in observed_neighbours(lines, NONRES, "portland")
    assert observed_neighbours(lines, {}, "portland") == {}


def test_both_conditions_answer_from_the_same_lines() -> None:
    lines = [line("CM2"), line("R5")]
    got = observed_neighbours(lines, {**NONRES, **RES}, "portland")
    assert got == {"abuts_nonresidential_zone": False, "abuts_residential_zone": True}


# --- decoding s4's record --------------------------------------------------------


def test_lines_from_quadfit_skips_street_edges_and_counts_what_it_cannot_spell() -> None:
    across = [
        None,  # the street edge
        {"z": [["portland", "R5a"], ["portland", "R5"]], "split": 0, "none": 0},
        {"z": [["portland", "CM2"], ["gresham", "LDR-7"]], "split": 1, "none": 2},
        {"z": [], "split": 0, "none": 5},
    ]

    def normalise(city: str, raw: str) -> str | None:
        if city != "portland":
            return None
        return raw.rstrip("abcdefghijklmnopqrstuvwxyz")

    lines = lines_from_quadfit(across, normalise)
    assert lines == (
        Line(zones=(("portland", "R5"),), unresolved=0),  # R5a and R5 are one code
        Line(zones=(("portland", "CM2"),), unresolved=4),  # 1 split + 2 none + Gresham
        Line(zones=(), unresolved=5),
    )


# --- the block in a layer file ----------------------------------------------------

BLOCK = (
    "neighbours:\n"
    "  abuts_nonresidential_zone:\n"
    "    true_for: [OS, CM2]\n"
    "    false_for: [R5, RM1]\n"
    '    quote: "or/multnomah/portland/33.130.txt#L829-L835"\n'
    "    cite: PCC 33.130.215.B.2\n"
    "    note: >-\n"
    "      The commercial chapter's two rows, none against OS and the C zones,\n"
    "      ten against the R zones.\n"
)


def test_the_block_loads_as_the_layers_lists(root: Path) -> None:
    portland(root, "  CM2:\n    quadplex_allowed: true\n", extra=BLOCK)
    layer = load_rules(root)[PORTLAND]
    got = layer.neighbours["abuts_nonresidential_zone"]
    assert got.true_for == ("OS", "CM2") and got.false_for == ("R5", "RM1")
    assert got.cite == "PCC 33.130.215.B.2"
    assert got.note.startswith("The commercial chapter's two rows")


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (("abuts_nonresidential_zone", "abuts_a_school"), "not a neighbour-zoning condition"),
        (("    false_for: [R5, RM1]\n", ""), "false_for: a non-empty list"),
        (("    false_for: [R5, RM1]\n", "    false_for: []\n"), "false_for: a non-empty list"),
        (("    false_for: [R5, RM1]\n", "    false_for: [R5, CM2]\n"), "on both sides of the line: CM2"),
        (('    quote: "or/multnomah/portland/33.130.txt#L829-L835"\n', ""), "a quote of the sentence"),
        (
            (
                "      The commercial chapter's two rows, none against OS and the C zones,\n"
                "      ten against the R zones.\n",
                "      Two rows.\n",
            ),
            "at least",
        ),
        (("    cite: PCC 33.130.215.B.2\n", "    cite: PCC 33.130.215.B.2\n    when: [corner_lot]\n"), "unexpected when"),
        # `yes:`/`no:` are booleans to YAML; the loader names the keys it wants.
        (("    true_for: [OS, CM2]\n", "    yes: [OS, CM2]\n"), "unexpected True"),
    ],
)
def test_a_malformed_block_is_refused(root: Path, edit: tuple[str, str], message: str) -> None:
    portland(root, "  CM2:\n    quadplex_allowed: true\n", extra=BLOCK.replace(*edit))
    with pytest.raises(RuleLoadError, match=message):
        load_rules(root)


def test_a_layer_without_the_block_declares_nothing(root: Path) -> None:
    portland(root, "  CM2:\n    quadplex_allowed: true\n")
    assert load_rules(root)[PORTLAND].neighbours == {}


# --- the corpus ---------------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus() -> dict:
    return load_rules()


def declared(layers: dict) -> list[tuple[str, str, NeighbourRule]]:
    return [(lid, name, r) for lid, layer in layers.items() for name, r in layer.neighbours.items()]


def test_the_layers_that_read_their_lot_lines(corpus: dict) -> None:
    got = {(lid, name) for lid, name, _ in declared(corpus)}
    assert got == {
        # 2026-10-28: Downtown Table 4.1130 note 11 (FOLLOWUPS 109 chunk 4).
        ("or/multnomah/gresham", "abuts_lower_density_zone"),
        ("or/multnomah/portland", "abuts_nonresidential_zone"),
        ("or/multnomah/portland", "faces_residential_zone_across_street"),
        ("or/multnomah/troutdale", "abuts_nonresidential_zone"),
        ("or/multnomah/fairview", "abuts_nonresidential_zone"),
        ("or/clackamas/oregon-city", "abuts_residential_zone"),
        # 2026-11-08: R-2 Table 17.12.040 note 1 (FOLLOWUPS 2(a)).
        ("or/clackamas/oregon-city", "abuts_lower_density_zone"),
        ("or/clackamas/_unincorporated", "abuts_lower_density_zone"),
        ("or/clackamas/canby", "abuts_lower_density_zone"),
        # 2026-11-29: C-R's ten feet adjoining a residential zone, 16.24.030 (C)(2)
        # (FOLLOWUPS 232, rel14-c).
        ("or/clackamas/canby", "abuts_residential_zone"),
        ("or/clackamas/milwaukie", "abuts_residential_zone"),
        ("or/multnomah/wood-village", "abuts_residential_zone"),
        ("or/multnomah/wood-village", "abuts_lower_density_zone"),
        # 2026-11-05: parking meets the stricter neighbour district's setback,
        # SDC 17.98.50 A and TDC 9.095 A (FOLLOWUPS 150).
        ("or/clackamas/sandy", "abuts_lower_density_zone"),
        ("or/multnomah/troutdale", "abuts_lower_density_zone"),
        # 2026-11-09: BDC 10.25 Residential Districts; Downtown 70.15.10 (FOLLOWUPS 2(c)).
        ("or/washington/beaverton", "abuts_residential_zone"),
        ("or/washington/beaverton", "abuts_nonresidential_zone"),
        # 2026-11-13: KCMC 16.124.110 C, the buffer against a lesser zone
        # (FOLLOWUPS 146, kc-buffer).
        ("or/washington/king-city", "abuts_lower_density_zone"),
        ("or/washington/king-city", "abuts_residential_zone"),
        # 2026-11-14: C.3's commercial neighbour split from C.2's
        # single-family one (FOLLOWUPS 192, rulings-1114).
        ("or/washington/king-city", "abuts_commercial_zone"),
        # 2026-12-08: NMU and CCMU interior yards, CDC 392-8 note (3) with the
        # 411-5 buffer matrix (flats/washco-mixed-use).
        ("or/washington/_unincorporated", "abuts_residential_zone"),
        ("or/washington/_unincorporated", "abuts_lower_density_zone"),
        ("or/washington/_unincorporated", "abuts_nonresidential_zone"),
        # 2026-12-09: TO:R24-40, TO:R40-80 and TO:BUS side and rear yards, read
        # per 411-5 column (flats/washco-transit-431).
        ("or/washington/_unincorporated", "washington_411_beside_r5_r6"),
        ("or/washington/_unincorporated", "washington_411_beside_residential"),
        ("or/washington/_unincorporated", "washington_411_beside_column_4"),
        ("or/washington/_unincorporated", "washington_411_beside_column_5"),
        ("or/washington/_unincorporated", "washington_411_beside_column_6"),
        # 2026-12-09 (clackamas-small-cards; carried into rel19): Estacada C-1's 10 ft side
        # and rear yard beside a residential district.
        ("or/clackamas/estacada", "abuts_residential_zone"),
        # 2026-12-09: FGDC 17.8.425 Table 8-2, buffer D beside a commercial or
        # institutional zone and E beside an industrial one (forest-grove-encode).
        ("or/washington/forest-grove", "abuts_commercial_zone"),
        ("or/washington/forest-grove", "abuts_industrial_zone"),
    }


def test_clackamas_charges_ten_feet_of_side_yard_against_a_low_density_neighbour(corpus: dict) -> None:
    """ZDO Table 315-4 note 14, the first `abuts_lower_density_zone` list in
    the corpus (2026-09-22). The ten districts 315.01 names are the true side;
    an MR-1 or MR-2 lot beside one owes ten feet of side yard, seven beside
    anything else the county zones, and stays UNKNOWN on the fact where a
    line could not be read -- the same three answers the cap gave before,
    less the cap."""
    lid = "or/clackamas/_unincorporated"
    r = corpus[lid].neighbours["abuts_lower_density_zone"]
    assert set(r.true_for) == {"R2.5", "R5", "R7", "R8.5", "R10", "R15", "R20", "R30", "VR57", "VR45"}
    assert {"MR1", "MR2", "HDR", "RRFF5", "EFU", "C2"} <= set(r.false_for)
    # The pockets and the rural codes this layer never reaches sit on neither
    # side, so a line against one is unresolved rather than relaxed.
    for code in ("R-10", "R-15", "R-MD", "RR", "HR"):
        assert code not in r.true_for and code not in r.false_for, code

    rules = RuleSet(corpus)
    for zone in ("MR1", "MR2"):
        side = rules.resolve(lid, zone).values["setback_side_ft"]
        assert side.value == 7 and "abuts_lower_density_zone" in side.levers
        assert rules.resolve(lid, zone, {"abuts_lower_density_zone"}).values["setback_side_ft"].value == 10
        # The cap that held these lots UNKNOWN is gone with the encoding.
        assert "abuts_lower_density_zone" not in caps_for(lid, zone).get("setback_side_ft", ())

    juris = "clackamas"
    lines_r7 = [Line(zones=((juris, "R7"),), unresolved=0), Line(zones=((juris, "MR1"),), unresolved=0)]
    lines_mr = [Line(zones=((juris, "MR1"),), unresolved=0), Line(zones=((juris, "C2"),), unresolved=0)]
    lines_ugb = [Line(zones=((juris, "MR1"),), unresolved=0), Line(zones=((juris, "RR"),), unresolved=0)]
    assert observed_neighbours(lines_r7, corpus[lid].neighbours, juris) == {"abuts_lower_density_zone": True}
    assert observed_neighbours(lines_mr, corpus[lid].neighbours, juris) == {"abuts_lower_density_zone": False}
    assert observed_neighbours(lines_ugb, corpus[lid].neighbours, juris) == {}


def test_oregon_city_r2_keeps_ten_feet_clear_against_a_single_family_neighbour(corpus: dict) -> None:
    """OCMC Table 17.12.040 note 1 (FOLLOWUPS 2(a), 2026-11-08): an R-2 lot
    abutting R-10, R-8 or R-6 owes a ten-foot landscaped yard on that side,
    so ten feet of side yard for the building and a ten-foot strip no court
    may pave, on both plats. It was a cap on every R-2 value; it is the two
    variants now, and nothing in R-2 leans on the fact through a cap."""
    lid = "or/clackamas/oregon-city"
    r = corpus[lid].neighbours["abuts_lower_density_zone"]
    assert set(r.true_for) == {"R-10", "R-8", "R-6"}
    assert {"R-5", "R-3.5", "R-2", "MUC-1"} <= set(r.false_for)

    rules = RuleSet(corpus)
    for field, r_ in rules.resolve(lid, "R-2").values.items():
        assert "abuts_lower_density_zone" not in caps_for(r_.layer, r_.via or "R-2").get(field, ()), field

    def got(*held: str) -> tuple[float, float]:
        v = rules.resolve(lid, "R-2", set(held)).values
        strip = v.get("parking_lot_line_buffer_ft")
        return v["setback_side_ft"].value, None if strip is None else strip.value

    assert got() == (5, 5)
    assert got("abuts_lower_density_zone") == (10, 10)
    assert got("unit_lots") == (5, None)  # 17.52.010: no townhouse strip
    assert got("unit_lots", "abuts_lower_density_zone") == (10, 10)
    assert "abuts_lower_density_zone" in rules.resolve(lid, "R-2").values["setback_side_ft"].levers

    juris = "oregon_city"
    beside_r8 = [Line(zones=((juris, "R-8"),), unresolved=0), Line(zones=((juris, "R-2"),), unresolved=0)]
    beside_r5 = [Line(zones=((juris, "R-5"),), unresolved=0), Line(zones=((juris, "C"),), unresolved=0)]
    one_unread = [Line(zones=((juris, "R-5"),), unresolved=0), Line(zones=(), unresolved=1)]
    assert observed_neighbours(beside_r8, corpus[lid].neighbours, juris)["abuts_lower_density_zone"] is True
    assert observed_neighbours(beside_r5, corpus[lid].neighbours, juris)["abuts_lower_density_zone"] is False
    assert "abuts_lower_density_zone" not in observed_neighbours(one_unread, corpus[lid].neighbours, juris)


def test_beaverton_reads_its_lot_lines_against_the_10_25_classification(corpus: dict) -> None:
    """FOLLOWUPS 2(c), 2026-11-09: Beaverton's commercial, Cooper Mountain and
    Downtown yards turned on the two facts with no lists, so 1,754 lots leaned
    on an unknown. The six Residential Districts of BDC 10.25 are residential
    (20.22 note 9 says so in terms); the High Density Residential districts are
    Multiple Use Districts there, and on neither side of Downtown's relaxing
    list, which Chapter 70 does not define."""
    lid = "or/washington/beaverton"
    n = corpus[lid].neighbours
    res, nonres = n["abuts_residential_zone"], n["abuts_nonresidential_zone"]
    assert set(res.true_for) == {"MR", "CM-MR", "RMA", "RMB", "RMC", "CM-RM"}
    assert {"RC-DT", "SC-HDR", "TC-HDR", "CM-HDR", "CS", "GC"} <= set(res.false_for)
    # Downtown's 0 needs every line clear of residential AND of RC-DT.
    assert set(res.true_for) | {"RC-DT"} == set(nonres.false_for)
    for code in ("RC-DT", "SC-HDR", "TC-HDR", "CM-HDR", "ROW", "WAcnty"):
        assert code not in nonres.true_for, code
    for code in ("ROW", "WAcnty"):
        assert code not in res.true_for and code not in res.false_for, code

    rules = RuleSet(corpus)
    assert rules.resolve(lid, "NS", {"abuts_residential_zone"}).values["setback_rear_ft"].value == 15
    assert rules.resolve(lid, "RC-BC").values["setback_side_ft"].value == 10
    assert rules.resolve(lid, "RC-BC", {"abuts_nonresidential_zone"}).values["setback_side_ft"].value == 0

    j = "beaverton"
    beside_rmc = [Line(zones=((j, "RMC"),), unresolved=0), Line(zones=((j, "CS"),), unresolved=0)]
    beside_shops = [Line(zones=((j, "CS"),), unresolved=0), Line(zones=((j, "RC-OT"),), unresolved=0)]
    beside_dt = [Line(zones=((j, "RC-BC"),), unresolved=0), Line(zones=((j, "RC-DT"),), unresolved=0)]
    beside_hdr = [Line(zones=((j, "RC-BC"),), unresolved=0), Line(zones=((j, "SC-HDR"),), unresolved=0)]
    county = [Line(zones=((j, "CS"),), unresolved=0), Line(zones=(("washington_unincorporated", "R-5"),), unresolved=0)]
    assert observed_neighbours(beside_rmc, n, j) == {"abuts_residential_zone": True, "abuts_nonresidential_zone": False}
    assert observed_neighbours(beside_shops, n, j) == {"abuts_residential_zone": False, "abuts_nonresidential_zone": True}
    assert observed_neighbours(beside_dt, n, j) == {"abuts_residential_zone": False, "abuts_nonresidential_zone": False}
    assert observed_neighbours(beside_hdr, n, j) == {"abuts_residential_zone": False}
    assert observed_neighbours(county, n, j) == {}


def test_every_neighbour_quote_resolves_and_every_code_is_the_layers_own(corpus: dict) -> None:
    store = ProvenanceStore()
    for lid, name, r in declared(corpus):
        text = store.quote(r.quote)
        assert text.strip(), (lid, name, r.quote)
        layer = corpus[lid]
        for code in (*r.true_for, *r.false_for):
            assert layer.holds(code) is not None or code in layer.zone_rulings, (lid, name, code)


def test_no_declared_condition_caps_a_value_on_that_layer(corpus: dict) -> None:
    """The caps trap. An observed fact lifts a cap; the value under the cap
    then certifies at its base number with the footnote's other number never
    encoded. So a layer may declare a condition only if no zone it resolves
    carries a cap leaning on it -- through inheritance too, because caps ride
    with the layer that encoded the value."""
    rules = RuleSet(corpus)
    for lid, name, _ in declared(corpus):
        for zone in corpus[lid].zones:
            res = rules.resolve(lid, zone)
            for field, r in res.values.items():
                where = r.via or (zone if r.origin == "zone" else "(defaults)")
                assert name not in caps_for(r.layer, where).get(field, ()), (
                    f"{lid} declares {name} but {zone}.{field} is capped on it "
                    f"(encoded in {r.layer} {where}); encode the footnote as a variant first"
                )


def test_portlands_os_on_the_relaxing_side_is_safe_only_while_ci_never_certifies(corpus: dict) -> None:
    """33.150 Table 150-2 gives a CI lot ten feet against an OS lot where the
    commercial chapters give none. One layer-wide list cannot say both, so
    OS sits on the relaxing side and the CI zones must stay capped on
    site_specific_limitation until CI gets a list of its own. CI1 left the
    list when RICAP 11 put its homes on RM1's standards (33.150.200, codified
    2026-11-09): it states no setback of its own any more."""
    r = corpus["or/multnomah/portland"].neighbours["abuts_nonresidential_zone"]
    if "OS" not in r.true_for:
        return
    for zone in ("CI2",):
        capped = caps_for("or/multnomah/portland", zone)
        for field in ("setback_side_ft", "setback_rear_ft"):
            assert "site_specific_limitation" in capped.get(field, ()), (zone, field)


def test_no_ci_value_the_screen_resolves_turns_on_the_shared_list_uncapped(corpus: dict) -> None:
    """The guard above reads the caps ledger, keyed by the zone block; since
    2026-11-01 RICAP 11 puts CI1 on RM1's standards (33.150.200, like: RM1;
    an `amended:` entry until the 11/1/26 reprint) and Table 150-2's caps do not
    follow it (FOLLOWUPS 2(d), checked 2026-11-08). So resolve both CI zones
    the way the screen does, on the law in force on each side of that date,
    and require what the guard is for: no CI value may relax on
    `abuts_nonresidential_zone` unless the cap still holds it too.

    After RICAP 11 a CI1 home takes RM1's setbacks (10/5/5), which carry no
    neighbour lever at all -- Table 150-2's OS row no longer reaches it -- so
    the OS problem is CI2's alone."""
    from datetime import date

    from flats.rules.loader import law_in_force

    lid = "or/multnomah/portland"
    for on in (date(2026, 10, 31), date(2026, 11, 1), date.today()):
        rules = RuleSet(law_in_force(corpus, on))
        for zone in ("CI1", "CI2"):
            for field, r in rules.resolve(lid, zone).values.items():
                if "abuts_nonresidential_zone" in r.levers:
                    assert "site_specific_limitation" in r.levers, (on, zone, field)
    after = RuleSet(law_in_force(corpus, date(2026, 11, 1))).resolve(lid, "CI1").values
    assert after["quadplex_allowed"].value is True
    assert not any("abuts_nonresidential_zone" in r.levers for r in after.values())
    assert {f: after[f].value for f in ("setback_front_ft", "setback_side_ft", "setback_rear_ft")} == {
        "setback_front_ft": 10,
        "setback_side_ft": 5,
        "setback_rear_ft": 5,
    }
