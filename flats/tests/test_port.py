"""The quadfit port and the backlog it feeds.

Two contracts. The port must lose nothing — a field quadfit encoded that FLATS
silently drops is the same class of failure as an unencoded zone, just quieter.
And nothing may arrive trusted: quadfit verified against one citation per row,
which does not carry over.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pytest
import yaml

from flats.encode.port_quadfit import (
    BACKPORTED,
    COUNTY,
    FIELD_MAP,
    FLATS_FIRST,
    HELD_AS_VARIANT,
    ZERO_ALSO_HELD_ON,
    layer_id_for,
    load_quadfit,
    port,
    port_zone,
)
from flats.rules.conditions import DRAWN_CONDITIONS
from flats.rules.fields import FIELDS
from flats.rules.loader import load_rules
from flats.rules.model import Status
from flats.rules.resolver import RuleSet, Verdict

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / "flats" / "config" / "jurisdictions"
#: Portland's alley sentence ("No side, rear, or garage entrance setback is
#: required from a lot line abutting an alley"), 33.110.220.B.9 and
#: 33.120.220.B.3.g, at their section-file addresses -- and at L710 (L746 before
#: the 11/1/26 reprint, FOLLOWUPS 165) of the
#: county pockets' own copy of 33.110 as fetched.
ALLEY_LINES = ("33.110.220.txt#L88", "33.120.220.txt#L57", "33.110.txt#L710")
#: ... and the multi-dwelling garage entrance sentence, 33.120.220 (proof copy
#: 33.120.txt L1228 until the cut).
GARAGE_ALLEY_LINES = ("33.120.220.txt#L179-L180",)


@pytest.fixture(scope="module")
def dry() -> dict:
    return port(write=False)


@lru_cache(maxsize=1)
def _ruleset() -> RuleSet:
    return RuleSet(load_rules())


@lru_cache(maxsize=1)
def _quadfit_jurisdictions() -> dict[str, dict]:
    return load_quadfit()["jurisdictions"]


@lru_cache(maxsize=1)
def _rules_loose() -> dict:
    return load_rules(strict=False)


# --- the port ---------------------------------------------------------


def test_nothing_is_dropped(dry: dict) -> None:
    # Every quadfit column either maps to a registered field or is deliberately
    # skipped. An unported field is data loss, and it is silent, so it is a test.
    assert dry["unported"] == []


def test_a_skipped_key_has_to_already_be_here() -> None:
    """The one way a column may be dropped without being data loss.

    `unported` is the port's whole safety net, and `BACKPORTED` is a hole in it.
    A key earns its place there by travelling the other way -- the corpus read
    it off the page and rules.yaml derives from it -- so the test is not that
    the key is on a list, it is that the information is ALREADY HERE. If a
    step-back is declared in the pipeline and the corpus does not hold it, the
    port is losing a plane and calling it a backport.
    """
    ruleset = _ruleset()
    checked = 0
    for jname, spec in _quadfit_jurisdictions().items():
        layer = ruleset.layers.get(layer_id_for(jname))
        for row in spec.get("zones") or []:
            for key in (BACKPORTED - {"lot_size_bands"} - set(HELD_AS_VARIANT)) & set(row):
                field = "setback_" + key.removeprefix("step_back_") + "_ft"
                zone = layer.zones.get(row["zone"]) if layer else None
                held = zone.values.get(field) if zone else None
                assert held is not None and held.step_back_at_ft is not None, (
                    f"{jname}/{row['zone']} declares {key} and the corpus holds "
                    f"no step-back on {field} -- that is a dropped plane, not a "
                    f"backport"
                )
                assert float(held.step_back_at_ft) == float(row[key]["height_ft"])
                # And rules.yaml holds the PRINTED figure, not the stepped one.
                # Storing the sum and the plane together doubles the step-back,
                # which is how the ported Gresham VLDR-SW row arrived wrong.
                assert float(held.before_step_back) == float(row[field])
                checked += 1
    assert checked == 8, f"expected 8 declared planes, walked {checked}"


def test_the_alley_setback_has_to_already_be_here() -> None:
    """The same proof, for the third key on that list, in both of its shapes.

    `setback_alley_ft: 0` in rules.yaml is PCC 33.110.220.D.9 / 33.120.220.B.3.g
    made into a number s5 can cut with. The corpus read the sentence first and
    holds it -- on `setback_garage_entrance_ft`, as an exemption switched by
    `abuts_alley`, with the quote -- so every quadfit zone that states the
    zero has to be a zone where that variant already stands. Fifteen zones:
    Portland's six R (RF since 2026-09-30) and four RM, and the county's five
    Portland-administered R zones, whose copy of 33.110 prints the same sentence at the same lines.

    Since 2026-09-13 the zero also has to be the REAR half of the sentence:
    an `alley_at_rear` exemption on `setback_rear_ft` on every one of those
    zones -- keyed to the line, not the lot, because a rear waiver switched by
    `abuts_alley` would open the rear yard of a lot whose alley is beside it.
    And since 2026-09-15 the SIDE half: a plain exemption on
    `setback_alley_side_ft`, the field that IS the alley-side line, with
    nothing keyed to `alley_at_side` on `setback_side_ft`, which is one
    number for both side lines and would waive the far yard too.

    `setback_alley_ft: 8` (5, 6) is Gresham's "Rear With Alley" column, which
    the corpus holds as an `alley_at_rear` variant on `setback_rear_ft` with
    the number and the table's lines. So every quadfit zone that states a
    number has to be a zone where a variant switched by `alley_at_rear` ALONE
    carries that same number -- alone, because the corridor and
    MDR-12/MDR-24/OFR variants are keyed `[unit_lots, alley_at_rear]`, the
    townhouse row, and quadfit draws the one-lot plat. And the other way
    round: every Gresham
    zone quadfit carries whose corpus entry holds such a variant has to state
    the number, or the mirror is short a column the corpus already read. A
    zone stating either shape without the variant is a number the corpus
    never read, which is the thing BACKPORTED must not hide.
    """
    ruleset = _ruleset()
    held_as = HELD_AS_VARIANT["setback_alley_ft"]
    zeros: set[tuple[str, str]] = set()
    numbers: dict[tuple[str, str], float] = {}
    for jname, spec in _quadfit_jurisdictions().items():
        layer = ruleset.layers.get(layer_id_for(jname))
        for row in spec.get("zones") or []:
            if "setback_alley_ft" not in row:
                continue
            stated = float(row["setback_alley_ft"])
            field, condition = held_as["zero" if stated == 0 else "number"]
            zone = layer.zones.get(row["zone"]) if layer else None
            held = zone.values.get(field) if zone else None
            assert held is not None, f"{jname}/{row['zone']} holds no {field}"
            if stated == 0:
                alley = [v for v in held.variants if condition in (v.when or ())]
                assert alley and all(v.exempt for v in alley), (
                    f"{jname}/{row['zone']} states setback_alley_ft and the corpus "
                    f"holds no {condition} exemption on {field} -- a number nobody read"
                )
                # Portland's alley sentence: 33.110.220.B.9 and 33.120.220.B.3.g,
                # proof copy 33.110.txt L746 and 33.120.txt L1053/L1228 until
                # Portland was cut into sections (FOLLOWUPS 73, batch 6).
                assert all("abutting an" in v.prov.quote
                           or any(tag in v.prov.quote for tag in ALLEY_LINES + GARAGE_ALLEY_LINES)
                           for v in alley), (jname, row["zone"])
                # ... and the rear half, on the line that names the line.
                rear = zone.values.get("setback_rear_ft")
                assert rear is not None, f"{jname}/{row['zone']} holds no setback_rear_ft"
                # A variant that also names a drawn plan district fact is that
                # district's own figure, which the base zone's alley sentence
                # does not relax (Glendoveer, PCC 33.530.040.A, 2026-11-03);
                # the base zone's alley exemption must still stand on its own.
                rear_alley = [v for v in rear.variants if "alley_at_rear" in (v.when or ())
                              and not set(v.when or ()) & set(DRAWN_CONDITIONS)]
                assert rear_alley and all(v.exempt for v in rear_alley), (
                    f"{jname}/{row['zone']} states setback_alley_ft and the corpus "
                    f"holds no alley_at_rear exemption on setback_rear_ft"
                )
                assert all(any(tag in v.prov.quote for tag in ALLEY_LINES)
                           for v in rear_alley), (jname, row["zone"])
                assert not any("abuts_alley" in (v.when or ()) for v in rear.variants), (
                    f"{jname}/{row['zone']}: a rear waiver keyed to the lot, not the line"
                )
                # ... and the side half, on the field that is the line.
                side_line = zone.values.get(ZERO_ALSO_HELD_ON["setback_alley_ft"])
                assert side_line is not None and side_line.exempt, (
                    f"{jname}/{row['zone']} states setback_alley_ft and the corpus "
                    f"holds no setback_alley_side_ft exemption -- the side half unread"
                )
                assert any(tag in side_line.prov.quote for tag in ALLEY_LINES), (
                    jname, row["zone"],
                )
                side = zone.values["setback_side_ft"]
                assert not any("alley_at_side" in (v.when or ()) for v in side.variants), (
                    f"{jname}/{row['zone']}: a side waiver on the number both side lines share"
                )
                zeros.add((jname, row["zone"]))
                continue
            alone = [v for v in held.variants if tuple(v.when or ()) == (condition,)]
            assert alone, (
                f"{jname}/{row['zone']} states setback_alley_ft {stated:g} and the "
                f"corpus holds no {condition}-only variant on {field} -- a number "
                f"nobody read, or the townhouse row"
            )
            # The loader derives the rear roof plane over the variant the way it
            # does over the base (`before_step_back` keeps the printed number),
            # and quadfit's `effective_setback_alley_ft` now does the same, so
            # the PRINTED numbers must match and the plane must be the base's.
            printed = {float(v.before_step_back if v.before_step_back is not None
                             else v.value) for v in alone}
            assert printed == {stated}, (jname, row["zone"], stated, printed)
            plane = float(held.value) - float(held.before_step_back
                                              if held.before_step_back is not None
                                              else held.value)
            assert {float(v.value) for v in alone} == {stated + plane}, (jname, row["zone"])
            assert stated < float(held.before_step_back or held.value), (jname, row["zone"])
            numbers[(jname, row["zone"])] = stated
    # RF in both since 2026-09-30: opened by the state middle housing law,
    # and 33.110.220.D.9 is a single-dwelling-zone sentence that covers it.
    assert zeros == {("portland", z) for z in ("RF", "R20", "R10", "R7", "R5", "R2.5",
                                                "RM1", "RM2", "RM3", "RM4")} | {
        ("multnomah_unincorporated", z) for z in ("RF", "R20", "R10", "R7", "R5")}
    assert numbers == {("gresham", z): 8.0 for z in ("LDR-5", "LDR-7", "TLDR", "TR",
                                                     "LDR-PV", "MDR-PV", "LDR-SW",
                                                     "VLDR-SW")} | {
        ("gresham", "HDR-PV"): 5.0, ("gresham", "DRL-1"): 6.0, ("gresham", "DRL-2"): 6.0,
            ("gresham", "DCC"): 6.0, ("gresham", "DTM"): 6.0,
        # 2026-10-28 (FOLLOWUPS 109 chunk 4): the Downtown townhouse row's alley rear.
        ("gresham", "DMU"): 3.0, ("gresham", "DEM"): 3.0, ("gresham", "DCL"): 3.0}
    # and nothing the corpus holds in that shape is missing from the mirror
    field, condition = held_as["number"]
    gresham = ruleset.layers[layer_id_for("gresham")]
    carried = {row["zone"] for row in _quadfit_jurisdictions()["gresham"]["zones"]}
    corpus_alone = {
        zname for zname, zone in gresham.zones.items()
        if (held := zone.values.get(field)) is not None
        and any(tuple(v.when or ()) == (condition,) for v in held.variants)
    }
    assert corpus_alone & carried == {z for (_, z) in numbers}
    # DCC and DTM stood here until they were ported (FOLLOWUPS 52c); now nothing is missing.
    assert corpus_alone - carried == set()


def test_the_cul_de_sac_frontage_has_to_already_be_here() -> None:
    """The same proof for the fourth key, `min_frontage_cul_de_sac_ft`.

    rules.yaml states it on Happy Valley's eight zones and Wilsonville's
    PDR3, PDR4 and RN so that s7 can hold a lot s4 measured on a bulb to the
    cul-de-sac row instead of the interior one. The corpus read those rows
    first -- and refused them, in a comment beside each interior number,
    until the fact was measured -- so every quadfit zone that states the
    column has to be a zone where a `fronts_cul_de_sac` variant on
    `min_frontage_ft` already carries that same number, switched by the fact
    ALONE (the `[unit_lots, fronts_cul_de_sac]` pair beside it is the
    townhome row, and quadfit draws the one-lot plat), and lower than the
    base it replaces. And the other way round: every carried zone whose
    corpus entry holds such a variant has to state the column, or the mirror
    is short a row the corpus already read.
    """
    ruleset = _ruleset()
    field, condition = HELD_AS_VARIANT["min_frontage_cul_de_sac_ft"]["number"]

    def holding(layer, zname):
        # The value block that states the field, following `like:` (Happy
        # Valley R20CC adopts R-20's table by reference) within the layer.
        zone = layer.zones.get(zname) if layer else None
        while zone is not None and field not in zone.values and zone.like is not None:
            zone = layer.zones.get(zone.like.zone)
        return zone.values.get(field) if zone else None

    stated: dict[tuple[str, str], float] = {}
    for jname, spec in _quadfit_jurisdictions().items():
        layer = ruleset.layers.get(layer_id_for(jname))
        for row in spec.get("zones") or []:
            if "min_frontage_cul_de_sac_ft" not in row:
                continue
            number = float(row["min_frontage_cul_de_sac_ft"])
            held = holding(layer, row["zone"])
            assert held is not None, f"{jname}/{row['zone']} holds no {field}"
            alone = [v for v in held.variants if tuple(v.when or ()) == (condition,)]
            assert alone, (
                f"{jname}/{row['zone']} states min_frontage_cul_de_sac_ft {number:g} "
                f"and the corpus holds no {condition}-only variant on {field} -- a "
                f"number nobody read"
            )
            assert {float(v.value) for v in alone} == {number}, (jname, row["zone"], number)
            assert number < float(held.value), (jname, row["zone"])
            assert all("cul-de-sac" in v.prov.quote or v.prov.quote.endswith(
                ("16.22.020.txt#L181", "16.22.030.txt#L176", "16.22.040.txt#L155", "4.124.txt#L122", "4.127.txt#L506-L507")) for v in alone), (jname, row["zone"])
            # and quadfit's own pair reads the same way: the bulb row below the interior one
            assert number < float(row["min_frontage_ft"]), (jname, row["zone"])
            stated[(jname, row["zone"])] = number
    assert stated == {("happy_valley", z): n for z, n in (
        ("R40", 70.0), ("R20", 50.0), ("R15", 50.0), ("R10", 35.0), ("R8.5", 35.0),
        ("R7", 35.0), ("R5", 35.0), ("R20CC", 50.0))} | {
        ("wilsonville", z): 24.0 for z in ("PDR3", "PDR4", "RN")}
    # and nothing the corpus holds in that shape is missing from the mirror
    for jname in ("happy_valley", "wilsonville"):
        layer = ruleset.layers[layer_id_for(jname)]
        carried = {row["zone"] for row in _quadfit_jurisdictions()[jname]["zones"]}
        corpus_alone = {
            zname for zname in layer.zones
            if (held := holding(layer, zname)) is not None
            and any(tuple(v.when or ()) == (condition,) for v in held.variants)
        }
        assert corpus_alone & carried == {z for (j, z) in stated if j == jname}, jname
        assert corpus_alone <= carried, (jname, corpus_alone - carried)


def test_the_cul_de_sac_width_has_to_already_be_here() -> None:
    """The same proof for the fifth key, `min_lot_width_cul_de_sac_ft`.

    Tualatin's Tables 40.220 and 41.220 say of the quadplex row's 50 ft of
    lot WIDTH "May be reduced to 30 feet if on a cul-de-sac." rules.yaml
    states the column on RL so that s7 can hold a lot s4 measured on a bulb
    to 30 across the centre of the lot instead of 50. The corpus read the
    row first -- and refused the relief in a comment until the fact was
    measured -- so every quadfit zone that states the column has to be a
    zone where a `fronts_cul_de_sac` variant on `min_lot_width_ft` carries
    that same number, switched by the fact ALONE, and lower than the base.

    The other way round has one named exception. RML's corpus entry holds
    the same relief on its filed 50, and rules.yaml carries NO width for RML
    at all: the row is an AVERAGE width, a form the quadfit measurement does
    not take, on a district with no mapped lots. A bulb row cannot stand
    under an interior row that is not there, so RML is held in the corpus
    and not the mirror -- and this test says so by name, so a second such
    zone cannot arrive quietly.
    """
    ruleset = _ruleset()
    field, condition = HELD_AS_VARIANT["min_lot_width_cul_de_sac_ft"]["number"]
    assert field == "min_lot_width_ft"      # a width, not the street edge

    stated: dict[tuple[str, str], float] = {}
    for jname, spec in _quadfit_jurisdictions().items():
        layer = ruleset.layers.get(layer_id_for(jname))
        for row in spec.get("zones") or []:
            if "min_lot_width_cul_de_sac_ft" not in row:
                continue
            number = float(row["min_lot_width_cul_de_sac_ft"])
            zone = layer.zones.get(row["zone"]) if layer else None
            held = zone.values.get(field) if zone else None
            assert held is not None, f"{jname}/{row['zone']} holds no {field}"
            alone = [v for v in held.variants if tuple(v.when or ()) == (condition,)]
            assert alone, (
                f"{jname}/{row['zone']} states min_lot_width_cul_de_sac_ft {number:g} "
                f"and the corpus holds no {condition}-only variant on {field} -- a "
                f"number nobody read"
            )
            assert {float(v.value) for v in alone} == {number}, (jname, row["zone"], number)
            assert number < float(held.value), (jname, row["zone"])
            assert all(v.prov.quote.endswith(("40.300.txt#L58", "41.300.txt#L59-L60")) for v in alone), (
                jname, row["zone"])
            # quadfit's own pair reads the same way, and on the WIDTH row: the
            # bulb figure under the interior one, with no frontage in sight
            assert number < float(row["min_lot_width_ft"]), (jname, row["zone"])
            assert "min_frontage_ft" not in row, (jname, row["zone"])
            stated[(jname, row["zone"])] = number
    assert stated == {("tualatin", "RL"): 30.0}

    # and the other way round: everything the corpus holds in that shape is
    # either in the mirror or the one average-width row the mirror leaves blank
    layer = ruleset.layers[layer_id_for("tualatin")]
    rows = {row["zone"]: row for row in _quadfit_jurisdictions()["tualatin"]["zones"]}
    corpus_alone = {
        zname for zname, zone in layer.zones.items()
        if (held := zone.values.get(field)) is not None
        and any(tuple(v.when or ()) == (condition,) for v in held.variants)
    }
    assert corpus_alone == {"RL", "RML"}
    blank = {z for z in corpus_alone if "min_lot_width_cul_de_sac_ft" not in rows[z]}
    assert blank == {"RML"}, blank
    assert "min_lot_width_ft" not in rows["RML"], (
        "RML now carries a width in rules.yaml; its cul-de-sac row can stand under it"
    )
    # ... and no other layer holds the relief on the width field
    for lid, other in ruleset.layers.items():
        if lid == layer_id_for("tualatin"):
            continue
        for zname, zone in other.zones.items():
            held = zone.values.get(field)
            assert held is None or not any(
                condition in (v.when or ()) for v in held.variants
            ), (lid, zname)


def _band_is_held(held, threshold: float, value: float) -> bool:
    """Whether the corpus carries `value` for lots at or above `threshold`."""
    for variant in held.variants:
        band = variant.band
        if variant.value is None or band is None or band.measure != "lot_sqft":
            continue
        low = band.more_than if band.more_than is not None else band.at_least
        if low is not None and float(low) == float(threshold):
            if float(variant.value) == float(value):
                return True
    return held.value is not None and float(held.value) == float(value)


def test_a_backported_band_has_to_already_be_here() -> None:
    """The same proof, for the second key on that list.

    `lot_size_bands` is quadfit's flat mirror of a banded table -- one row per
    threshold, `{field: [[10000, 20]]}` -- and the corpus holds the same table
    as `variants` carrying a `band:`, each with the quote it was read from. So
    every row of the mirror has to be findable here: either a variant banded at
    that threshold, or the BASE value, which is how the corpus writes the band
    with no upper bound. Wilsonville's coverage bands stop at 19,999 sq ft and
    the figure above them is the zone's plain number.

    The bounds are checked at their lower edge only. Quadfit's threshold is
    inclusive and the corpus follows the code, which says "over 10,000" and
    "not exceeding 10,000"; at exactly the threshold quadfit therefore takes
    the larger-lot column and this does not. That is a conservative rounding,
    deliberate, and recorded on `BACKPORTED`.
    """
    ruleset = _ruleset()
    checked = 0
    for jname, spec in _quadfit_jurisdictions().items():
        layer = ruleset.layers.get(layer_id_for(jname))
        for row in spec.get("zones") or []:
            zone = layer.zones.get(row["zone"]) if layer else None
            for field, bands in (row.get("lot_size_bands") or {}).items():
                held = zone.values.get(field) if zone else None
                assert held is not None, (
                    f"{jname}/{row['zone']} bands {field} by lot size and the "
                    f"corpus holds no {field} at all -- that is a dropped "
                    f"table, not a backport"
                )
                for threshold, value in bands:
                    assert _band_is_held(held, threshold, value), (
                        f"{jname}/{row['zone']} bands {field} at {threshold} "
                        f"sq ft to {value} and the corpus holds neither a "
                        f"variant banded there nor that base value"
                    )
                    checked += 1
    # 27 -> 25 on 2026-11-01: Wilsonville OTR takes the Old Town Design Book
    # yards in place of the 4.113 bands (4.138(.04)A), one figure per lot.
    # 25 -> 32 on 2026-11-29 (flats rel14-b, FOLLOWUPS 232): Wilsonville R and
    # PDR1-6 band setback_street_side_ft at 10,000 sq ft, the front on both
    # streets of a corner lot (4.169(.01)).
    # 32 -> 25 on 2026-12-09 (rulings-1209): Steph took 4.113's corner side
    # yard over 4.169's front, so R and PDR1-6 no longer band the street side
    # at 10,000 sq ft (needs the quadfit re-port, coordinator).
    assert checked == 25, f"expected 25 banded rows, walked {checked}"


def test_every_quadfit_zone_arrives(dry: dict) -> None:
    # 198 as of 2026-10-14: Clackamas HDR, SHD, RCHDR and the six commercial
    # districts that borrow their standards (RTL, CC, C3, OC, RCC, RCO),
    # ported corpus to rules.yaml once 1005.02(L)'s bearing was measured
    # (FOLLOWUPS 61).
    # 189 as of 2026-10-08: the zone gaps (FOLLOWUPS 52) -- Gresham DCC/DTM, Tualatin CC/RMH/RH/RH-HR/MUC,
    # Fairview TCC/VC, Gladstone C2/MR, Milwaukie GMU/DMU and West Linn MU.
    # 175 as of 2026-10-07: Estacada's fifteen zones (FOLLOWUPS 53), the three it
    # admits and the twelve it refuses.
    # 160 as of 2026-10-07: Sandy's eleven zones (FOLLOWUPS 53), the three it admits and
    # the eight it refuses.
    # 149 as of 2026-10-07: Canby's nine zones (FOLLOWUPS 53), the three it
    # admits and the six it refuses, each one a zone the screen must know.
    # 140 as of 2026-10-01: Multnomah unincorporated LR10 and Happy Valley FU10,
    # opened by the same state path, measured once their dimensions were read.
    # 138 as of 2026-09-30: Multnomah unincorporated LR5, opened by the state
    # middle housing law (FOLLOWUPS 21(b)) so quadfit measures its lots.
    #
    # 137 as of 2026-09-23: the nine AHEAD_OF_QUADFIT zones ported the other
    # way, corpus to rules.yaml -- Clackamas MR1/MR2/PMD/VA and Oregon City
    # C/MUC-1/MUC-2/MUD/WFDD (0504ef84).
    #
    # 128 as of 2026-09-08: Oregon City R-2, which rules.yaml had excluded on
    # the note "NOT the multi-family zone" until the city's own definitions
    # (17.04.989 quadplex = four attached units; 17.04.780 multi-family = five
    # or more) showed the premise was wrong.
    #
    # 127 as of 2026-09-02. Was 98 until the zone-coverage gap was measured:
    # 29 zones the corpus said permit a quadplex and rules.yaml had never heard
    # of, worth 76,752 lots that were dropped before anything was measured.
    # Lake Oswego's six are NOT among them -- that jurisdiction is `eligible:
    # false` by owner decision, so its rows are reference rather than debt.
    #
    # Washington County's six (2026-09-30), and Tigard and Cornelius (2026-10-07),
    # are in COUNTY but not ported: their
    # rows were written FROM the corpus, and porting them back would overwrite
    # it with its own summary.
    #
    # 207 on 2026-10-19 (FOLLOWUPS 85): the ORS 197A.400 lane admits nine zones
    # (Canby, Gladstone C3, Milwaukie NMU, Estacada, Cornelius ...).
    #
    # 214 on 2026-10-28 (districts chunk 4): Gresham's seven townhouse-only
    # districts opened as unit lots -- CNTH, CNTM, CNRM, DMU, DEM, DCL, RTC.
    #
    # 215 on 2026-10-30 (districts chunk 6): Tualatin CO, ported so its
    # Block 1 townhouse lots are measured rather than left "not measured".
    #
    # 216 on 2026-11-08 (FOLLOWUPS 155): Portland CI1, measured on RM1's
    # standards since RICAP 11 (2026-11-01). Written corpus to rules.yaml from
    # the zone's `amended: ricap11` block, so the back-port is a dry-run count only.
    # Since 2026-11-09 (pdx-drift, FOLLOWUPS 165) that block is the reprinted
    # 33.150's own (`like: RM1`); the count does not change.
    #
    # 217 on 2026-11-09 (rel6, combining flats/ci1-quadfit with FOLLOWUPS 52,
    # flats/dropped-lots-fairview): Clackamas SCMU, the last zone FLATS opens that
    # quadfit did not hold (34 lots dropped zone_not_in_rules).
    # 226 on 2026-12-09 (molalla-encode): Molalla's nine zones. Forest Grove is FLATS-first
    # (a Washington layer), so it adds no back-ported zone.
    assert dry["stats"]["zones"] == 226
    assert dry["stats"]["layers"] == 22  # 22 on 2026-12-09: + Molalla
    # 30 on 2026-12-09 (molalla-encode): Molalla, the last Clackamas city.
    # 2026-12-09 +1: Forest Grove encoded (forest-grove-encode).
    # 31 on 2026-12-11 (rel19 pack): Molalla and Forest Grove each +1 on 29.
    assert len(COUNTY) == 31
    assert {j for j, c in COUNTY.items() if c in FLATS_FIRST} == {
        "washington_unincorporated", "hillsboro", "beaverton", "sherwood", "king_city", "durham",
        "tigard", "cornelius", "forest_grove",
    }


def test_field_map_targets_are_registered() -> None:
    unknown = sorted(set(FIELD_MAP.values()) - set(FIELDS))
    assert unknown == [], f"FIELD_MAP points at unregistered fields: {unknown}"


def test_quadfit_verification_does_not_carry_over() -> None:
    # 73 of 96 rows were `verified` in quadfit against a coarser standard.
    values = [
        v
        for layer in _ruleset().layers.values()
        for zone in layer.zones.values()
        for v in zone.values.values()
    ]
    assert values, "no values loaded — the port did not write"
    assert {v.status for v in values} == {Status.draft}


def test_quadfit_confidence_survives_for_queue_ordering() -> None:
    # The port drops the trust but keeps the signal: rows quadfit called
    # verified are quick confirmations, the rest is real work.
    text = (CONFIG / "or" / "multnomah" / "portland.yaml").read_text(encoding="utf-8")
    assert "quadfit confidence:" in text


@pytest.mark.parametrize(
    "jurisdiction,expected",
    [
        ("portland", "or/multnomah/portland"),
        ("wood_village", "or/multnomah/wood-village"),
        ("multnomah_unincorporated", "or/multnomah/_unincorporated"),
        ("clackamas_unincorporated", "or/clackamas/_unincorporated"),
        ("oregon_city", "or/clackamas/oregon-city"),
    ],
)
def test_layer_id_mapping(jurisdiction: str, expected: str) -> None:
    assert layer_id_for(jurisdiction) == expected


def test_unmapped_jurisdiction_fails_loudly() -> None:
    with pytest.raises(KeyError):
        layer_id_for("banks")


def test_zone_citation_becomes_cite_default() -> None:
    row = {
        "zone": "R5",
        "source": "PCC 33.110.220",
        "source_url": "https://example.gov/33110",
        "confidence": "verified",
        "setback_front_ft": 10,
    }

    block, unported = port_zone(row, "2026-07-24")

    assert block["cite_default"]["cite"] == "PCC 33.110.220"
    assert block["setback_front_ft"] == 10
    assert unported == []


def test_unmapped_column_is_reported_not_swallowed() -> None:
    row = {"zone": "R5", "confidence": "verified", "some_new_standard": 42}

    block, unported = port_zone(row, "2026-07-24")

    assert unported == ["some_new_standard=42"]
    assert "UNPORTED" in block["notes"]


# --- what the port produced ------------------------------------------


def test_written_config_loads_through_the_real_loader() -> None:
    # The port writes YAML by hand; the loader is the only judge of whether it
    # is valid. Round-tripping is the whole point of doing this as a port.
    rules = _ruleset()

    # 31 on 2026-12-09 (molalla-encode): Molalla.
    # 2026-12-09 +1: Forest Grove encoded (forest-grove-encode).
    # 32 on 2026-12-11 (rel19 pack): Molalla and Forest Grove each +1 on 30.
    assert len(rules.layers) == 32  # 31 jurisdictions + the state layer
    # 521 as of 2026-11-30: unincorporated Multnomah GGC and GSO, the Gorge
    # districts Troutdale's NSA pocket lots sit in (FOLLOWUPS 8(b)); both refuse the pod.
    # 519 as of 2026-10-14: Clackamas uninc SHD, RCHDR, RTL, CC, C3, OC, RCC and RCO,
    # encoded on 1005.02(L)'s bearing and RED BY RULING for design review (FOLLOWUPS 61).
    # 511 as of 2026-10-09: Clackamas uninc HDR, RED BY RULING for design review (Steph).
    #
    # 510 as of 2026-10-08: the zone gaps (FOLLOWUPS 52), the ported zones plus the RED BY RULING ones.
    # 491 as of 2026-10-07: Canby's nine zones, Sandy's eleven and Estacada's fifteen (FOLLOWUPS 53).
    #
    # 456 as of 2026-10-02: Tualatin CC, the zone_ruling that became a block
    # when Steph supplied Map 10-3 and its Residential Sub-District was traced.
    #
    # 455 as of 2026-10-01: Washington County's map (run 51) put lots under
    # ten Tualatin codes and two Wilsonville codes nobody had ruled. Eight are
    # refusal blocks -- Tualatin IN, CN, CR, MP, MBP and BCE, Wilsonville
    # PDI-RSIA and PFC, each off its own use list. The other four (Tualatin
    # RH, RH/HR, MUC, CC) permit the pod only on unit lots or mapped blocks
    # and are `to_read` rulings, not blocks, so they do not count here.
    #
    # 434 as of 2026-10-01: Cornelius, the seventh Washington County layer,
    # drafted in a worktree. Its 12 zones are the live districts of CMC
    # 18.05.030 and the use chapters behind them: R-7, R-10, A-2 and CR
    # admit the pod on one lot; MHP, C-2, CC, CMU, GMU, LI, M-1 and the NRO
    # overlay refuse. FP has no use list and C-1, CE, MSC and MSDO are
    # repealed. Metro's hyphenless spellings and three county codes are
    # zone_rulings, not zones.
    #
    # 447 as of 2026-10-01: Tigard, the eighth Washington County layer, a
    # draft from a cloud session. Its 13 zones are the 13 codes Metro's
    # zoning map prints inside the city, which are the code's own zone
    # names: RES-A to RES-E, MUR, MUC, MU-CBD and TMU admit the pod as a
    # rowhouse development on one lot (MUR, MUC and MU-CBD refused inside
    # subdistricts or subareas no map held draws), and COM, MUE, IND and PR
    # refuse.
    #
    # 422 as of 2026-09-29, later again: Durham, the sixth Washington County
    # layer, from the same cloud session. Its 8 zones are the districts of
    # Durham Development Code Chapter 2: SDR admits the pod on one lot; MDR,
    # its design overlay MDDO, IP, OP, the BPO overlay, NR and the NRO
    # overlay refuse. Metro's map carries SDR, MDR, IP, OP and NR; the three
    # overlays are held because the code names them districts.
    #
    # 414 as of 2026-09-29, later again: King City, the fifth Washington
    # County layer, from the same cloud session. Its 14 zones are the
    # districts of KCMC 16.80.020: the four Kingston Terrace neighbourhood
    # zones admit the pod on one lot, and the six older residential
    # districts (whose housing-type table has no triplex or fourplex row),
    # NMU, LC, CF and ROS refuse. The maps' other spellings, five county
    # codes on annexed land and one unmatched Kingston Terrace name are
    # ruled in the layer.
    #
    # 400 as of 2026-09-29, later again: Sherwood, the fourth Washington
    # County layer, from the same cloud session. Its 21 zones are the codes
    # the city's zoning map prints for districts the code sets standards
    # for: the five residential zones and their five PUD overlays admit the
    # pod on one lot (the PUDs qualified on the approved plan), and the four
    # commercial zones, OC, RC and LI under a PUD, the three industrial
    # zones and IP refuse. Old Town, OS, UGA and eleven codes on unannexed
    # land are ruled in the layer.
    #
    # 379 as of 2026-09-29, later again: Beaverton, the third Washington
    # County layer, from the same cloud session. Its 28 zones are the 28
    # districts BDC 10.25 classifies (SC-E for its "SC-E1 & 3"): 22 admit
    # the pod on one lot, and OI, OI-NC, IND, SC-E and the two Washington
    # Square districts OI-WS and C-WS refuse. "WAcnty", county zoning the
    # city keeps on land it annexed, and "ROW" are ruled in the layer.
    #
    # 351 as of 2026-09-29, later the same day: Hillsboro, the second
    # Washington County layer, from the same cloud session. Its 37 zones are
    # every zone the Community Development Code prints a Housing Types
    # Permitted table for: 22 admit the pod on one lot, MU-C only off an
    # arterial, UC-AC, UC-NC and UC-OR only outside the Retail Focus
    # Frontage Area, and 11 commercial, industrial and institutional zones
    # refuse. ANX, CO and the map's two alias spellings are ruled in the
    # layer instead.
    #
    # 314 as of 2026-09-29: unincorporated Washington County, drafted in a
    # cloud session, the first layer of the third county. Its 42 zones are
    # the 42 codes on the county's own zoning layer (field LUD), every one
    # encoded: 15 admit the pod on one lot, three more only split onto unit
    # lots, CBD only through a Planned Development, and 23 refuse -- the
    # farm, forest, rural, holding, commercial and industrial districts
    # among them. TO:R80-120, which the code names and no lot
    # carries, is ruled in the district ledger instead.
    #
    # 272 as of 2026-09-20: the September county map put 5,329 lots in 100
    # zone codes no layer held, and every one was ruled once. Fifty-two are
    # zone blocks carrying only `quadplex_allowed: value: false` with the
    # quote that says so -- farm, forest, industrial, commercial, open space,
    # holding and public-facility zones across twelve layers, Wilsonville's
    # eight the largest block (627 lots) and Clackamas County's ten next. The
    # other 48 are not zones: aliases, pockets of another layer's map, tables
    # nothing can encode and chapters still to read sit in each layer's
    # `zone_rulings` ledger, which this count does not see. So this moves by
    # 52 and the count of codes the gate warns on moves from 100 to 0.
    #
    # 220 as of 2026-09-08, later than the last of the day: the commercial half
    # of the same county. ZDO Section 510 covers eleven urban commercial and
    # mixed-use districts and marks the Quadplexes row P in nine of them, so
    # this moves by three rather than eleven -- NC and C-2 read X, and OA reads
    # L[15], a permission for a quadplex inside somebody else's building. The
    # eight the table permits are blocked on two residential districts nobody
    # has encoded: notes 12 and 14 send a freestanding quadplex to the RCHDR
    # and HDR Districts for its dimensional standards, which is 896 lots of
    # commercial land waiting on a setback drawn as an angle from the top of
    # the building.
    #
    # 217 as of 2026-09-08, last of the day: the rural half of unincorporated
    # Clackamas -- RRFF-5, FU-10, RA-2, RA-1 and FF-10, 3,676 lots, the
    # largest block of unencoded land in either county and the only slice so
    # far where every district in the reading refuses. ZDO 316's use table
    # carries no dwelling row past the duplex and 316.03(A)(1) turns that
    # silence into a prohibition. RR is the sixth district Section 316
    # governs and carries no lots, so it is ruled in the district ledger
    # instead of encoded, which is why this moves by five and not six.
    #
    # 212 as of 2026-09-08, later still: Oregon City's whole non-residential
    # side, eleven districts at once. Six of them refuse the pod and are
    # encoded anyway -- a refusal is a reading, and an unencoded zone is not
    # a refusal, it is a hole. Five carry dimensional standards, and they are
    # the first zones in this corpus where the front setback is zero and the
    # binding number is what the *neighbour* is zoned.
    #
    # 201 as of 2026-09-08, later the same day: unincorporated Clackamas
    # gained R-2.5, PMD, MR-1, MR-2 and VA -- the first districts taken off
    # the top of the rebuilt two-county coverage ledger, and the largest
    # single unencoded zone in either county among them.
    #
    # 196 as of 2026-09-08: Oregon City R-2, the district the blind chapter
    # reading found and the city's own glossary let us encode without a ruling.
    #
    # 195 as of 2026-09-01: Lake Oswego gained the six residential zones its
    # use table permits a quadplex in and the port had never carried (2026-08-21),
    # then Wilsonville gained V and TC, the two zones its chapter states and no
    # ledger could see were absent.
    # 530 on 2026-12-09 (molalla-encode): Molalla's nine zone blocks.
    # 534 on 2026-12-09 (forest-grove-encode): Forest Grove's thirteen zone
    # blocks, six that admit the pod and seven refusals.
    # 543 on 2026-12-11 (rel19 pack): 521 + Molalla 9 + Forest Grove 13.
    assert sum(len(l.zones) for l in rules.layers.values()) == 543


def test_state_parking_preemption_reaches_a_city_zone() -> None:
    """The state cap reaches a city that has not spoken for itself.

    Asked of whichever city that is, rather than of a named one. This opened on
    Fairview R-6 until 2026-08-26, when FMC 19.164.030(A) was read -- "There is
    no minimum off-street parking requirements for new developments" -- and
    Fairview stopped being a city with no rule of its own. A test that names its
    example goes red the day somebody does the reading, and what it is about is
    that the cap reaches down at all.
    """
    rules = _ruleset()
    reached = [
        (layer_id, zone)
        for layer_id, layer in rules.layers.items()
        if layer.kind == "city"
        for zone in layer.zones
        if (
            (v := rules.resolve(layer_id, zone).values.get("parking_min_per_unit"))
            is not None
            and v.layer == "or"
        )
    ]

    assert reached, "no city zone inherits the state parking cap any more"
    for layer_id, zone in reached:
        parking = rules.resolve(layer_id, zone).values["parking_min_per_unit"]
        assert parking.value == 1.0, (layer_id, zone)


def test_a_city_below_the_state_cap_keeps_its_own_number() -> None:
    """OAR 660-046-0220 bars a city from asking for MORE than one stall per
    unit. It does not oblige one to ask for any, and Portland asks for none.
    Reading the cap as a substitute would hand every Portland lot four stalls
    the city does not require -- about 1,300 sq ft of a site that has to fit
    the pod, its parking and its access."""
    res = _ruleset().resolve("or/multnomah/portland", "R5")

    # Portland states no minimum at all, so the field is exempted rather than
    # set to zero -- and the state ceiling does not fill the hole, because a
    # cap on what a city may require is not itself a requirement.
    assert "parking_min_per_unit" in res.exempted
    assert "parking_min_per_unit" not in res.values


def test_ported_zones_are_unverified_not_trusted() -> None:
    res = _ruleset().resolve("or/multnomah/portland", "R5")

    assert res.verdict is Verdict.unverified
    assert res.chain == ("or/multnomah/portland", "or")


def test_unencoded_zone_is_surfaced_not_dropped() -> None:
    # RM1 was the 14,426-lot hole this rebuild exists to close, and Chapter
    # 33.120 closed it. What the test is for outlives the example: a zone the
    # GIS reports and the rules do not carry must come back saying so, rather
    # than resolving off the state layer and reading like a thin encoding.
    res = _ruleset().resolve("or/multnomah/portland", "RM1")
    assert res.verdict is not Verdict.zone_not_encoded, "33.120 is encoded"

    # Five examples have been used here and every one of them got encoded out
    # from under the test -- Portland's CM2 by Chapter 33.130 and CI2 by
    # 33.150, Gresham's MDR-PV by the Pleasant Valley chapter, and Multnomah
    # County's MUA20 by the resource-district slice of MCC Chapter 39. Churn
    # in this line is the encoding queue working.
    #
    # Troutdale's NSA should outlast the rest, because it is not a hole in the
    # queue at all. NSA is the city's label for land inside its urban planning
    # area that Multnomah County still administers: the standards live in
    # another jurisdiction's chapters, so the Troutdale layer will never carry
    # a zone block for it however far the encoding runs. 74 lots, and the
    # honest answer for every one of them is that this layer does not decide.
    res = _ruleset().resolve("or/multnomah/troutdale", "NSA")

    assert res.verdict is Verdict.zone_not_encoded


def test_ineligible_jurisdictions_kept_their_flag() -> None:
    off = {
        p.stem
        for p in CONFIG.rglob("*.yaml")
        if yaml.safe_load(p.read_text(encoding="utf-8")).get("eligible") is False
    }
    assert off == {"johnson-city", "lake-oswego", "rivergrove", "maywood-park"}


def test_ingest_metadata_survives_for_the_gis_stage() -> None:
    layer = yaml.safe_load((CONFIG / "or" / "multnomah" / "portland.yaml").read_text(encoding="utf-8"))

    assert layer["ingest"]["zoning_layer"]
    assert layer["ingest"]["zone_field"]


# --- corrections to what the port produced ----------------------------


def test_metro_label_zones_adopt_a_base_zone_rather_than_copying_it() -> None:
    """`RM/TOZ` and `R/SFLD` are labels in Metro's regional layer, not zones
    Fairview wrote. The port hand-copied a base zone's numbers under each of
    them with no citation on any of them. Copies stop tracking their source the
    first time the table is amended, silently, and nobody reading the derived
    zone has any way to notice — so the reference is the encoding."""
    rules = _ruleset()

    for zone, base in (("RM/TOZ", "RM"), ("R/SFLD", "R-10")):
        res = rules.resolve("or/multnomah/fairview", zone)
        assert res.borrowed_from == (base,)
        front = res.values["setback_front_ft"]
        assert front.via == base
        assert front.prov.quote, f"{zone} front setback must cite the {base} row"


def test_wilsonville_rn_carries_no_maximum_front_setback() -> None:
    """Section 4.127 covers two unrelated things: the Frog Pond West
    residential sub-districts and the Commercial Main Street area. The port
    read RN's maximum front setback off Table 23A, the commercial one. Table
    8A, the residential table, states none — and a maximum front setback is
    not a harmless extra, it pushes every building to within twenty feet of
    the street and fails detached-house lots that comply perfectly well."""
    res = _ruleset().resolve("or/clackamas/wilsonville", "RN")

    assert "setback_front_max_ft" not in res.values
    assert res.values["max_coverage_pct"].value != 90, "the 90 is the commercial block"


def test_wilsonville_rn_takes_the_binding_frog_pond_sub_district() -> None:
    """RN's numbers come from Table 8A, which is three rows — R-10 Large Lot,
    R-7 Medium Lot, R-5 Small Lot — and 4.127(.05)A.1 makes Figure 6 of the
    Frog Pond West Master Plan the official map of which row a lot is in.
    Figure 6 is a PDF: the city's Zoning layer serves a flat RN with only
    ZONE_CODE on it, the Comprehensive Plan layer a flat "Residential
    Neighborhood", and SA_FrogPondWest one attribute-free polygon. So the row
    that cannot turn a lot green by mistake governs, and R-10 is that row on
    every column the three disagree on.

    These are the four the spread is widest on. If somebody digitises Figure 6
    and carries the sub-district through, this test is what they change."""
    res = _ruleset().resolve("or/clackamas/wilsonville", "RN")

    strictest = {
        "max_coverage_pct": 40,  # against 45 and 60
        "min_lot_sqft": 8000,  # against 6,000 and 4,000
        "setback_front_ft": 20,  # against 15 and 12
        "min_lot_width_ft": 40,  # against 35 and 35
    }
    for name, value in strictest.items():
        got = res.values[name]
        assert got.value == value, f"{name} is not the binding sub-district row"
        assert got.prov.quote, f"{name} must quote Table 8A"

    # 4.113(.02), the citywide setback section, applies "unless otherwise
    # provided for by the Code or a legislative master plan". Table 8A is that
    # provision, so its townhouse zero does not reach into this zone: an RN pod
    # owes a side yard on the wall it shares.
    attached = _ruleset().resolve(
        "or/clackamas/wilsonville", "RN", conditions=("attached_wall",), lot={"lot_sqft": 6000}
    )
    assert attached.values["setback_side_ft"].value == 5


def test_lr7_yards_all_come_from_the_row_the_zone_already_quoted() -> None:
    """MCC 39.4862(H) prints `20 5 10 15` under `Front Side Street Side Rear`.
    The port quoted that line for side and street side and overrode front and
    rear to 10 apiece, unquoted, from the state Model Code — a document that is
    not stored, in the direction that manufactures a false GREEN. OAR
    660-046-0220(2)(c) does not license the override either: it bars setbacks
    GREATER than the detached-single-family ones in the same zone, and this row
    IS that zone's single-family row."""
    res = _ruleset().resolve("or/multnomah/_unincorporated", "LR7")
    yards = {
        "setback_front_ft": 20,
        "setback_side_ft": 5,
        "setback_street_side_ft": 10,
        "setback_rear_ft": 15,
    }

    for name, expected in yards.items():
        got = res.values[name]
        assert got.value == expected, f"{name} is not the {expected} the row prints"
        assert got.prov.quote and got.prov.quote.endswith("39.4862.txt#L12-L14"), (
            f"{name} must quote the header and the row together — four bare "
            f"numbers under four headers is how two of them got invented"
        )


def test_lake_oswego_coverage_is_a_height_band_not_a_number() -> None:
    """Both Lake Oswego coverage tables step down as the building gets taller,
    and both zones encoded the first row — the tallest allowance, written for
    the shortest building — as though it were the zone's one figure. The base
    has to be the row that holds at any height; the loose row is what a known
    pod height earns."""
    rules = _ruleset()

    for zone, strict, loose in (("R-5", 35, 45), ("R-7.5", 25, 35)):
        plain = rules.resolve("or/clackamas/lake-oswego", zone)
        assert plain.values["max_coverage_pct"].value == strict

        low = rules.resolve("or/clackamas/lake-oswego", zone, conditions=["low_rise"])
        assert low.values["max_coverage_pct"].value == loose


def test_happy_valley_r20cc_adopts_r20_rather_than_copying_it() -> None:
    """R20CC is a zoning-layer code with no chapter behind it: LDC 16.22 names
    R-40, R-20 and R-15 and nothing else. Six hand-copied numbers under it were
    every Happy Valley row in the gap ledger."""
    rules = _ruleset()
    res = rules.resolve("or/clackamas/happy-valley", "R20CC")

    assert res.borrowed_from == ("R20",)
    lot = res.values["min_lot_sqft"]
    assert lot.value == 20000 and lot.via == "R20"
    assert lot.prov.quote, "the borrowed value still cites the R-20 cell"


def test_happy_valley_side_yard_goes_to_zero_only_for_a_townhome() -> None:
    """Table 16.22.020-2 prints the interior side cell as `10/04` — ten, or
    nought, the trailing 4 being footnote 4 run up against the number. The port
    kept the ten and dropped the nought; reading the footnote put the nought
    back, and reading the glossary took it off this building again.

    Footnote 4 reads "Interior side yard setbacks *for townhomes* may be reduced
    to zero", and 16.12 defines a townhouse as "a dwelling, located on its own
    lot ... which shares one or more common or abutting walls ... with one or
    more other dwellings on another lot". Own lot, another lot: the nought is
    what a code gives a party wall that runs along a *property line*, which is
    the only place a side yard could otherwise be measured from.

    Four units sharing three walls on one lot is not a townhome here, it is a
    quadplex — "a building containing four dwelling units on a single lot" —
    and it has no interior lot lines for the zero to apply to. It is held to
    the ten. That is the current catalog pod, so this correction costs GREEN
    lots in Happy Valley, and it costs them correctly: the relief was read
    across from a building type the code names separately.
    """
    rules = _ruleset()

    plain = rules.resolve("or/clackamas/happy-valley", "R20")
    assert plain.values["setback_side_ft"].value == 10, "the base is the wider half"

    attached = rules.resolve(
        "or/clackamas/happy-valley", "R20", conditions=["attached_wall"]
    )
    assert attached.values["setback_side_ft"].value == 10, "a party wall is not enough"

    townhome = rules.resolve(
        "or/clackamas/happy-valley", "R20", conditions=["attached_wall", "unit_lots"]
    )
    assert townhome.values["setback_side_ft"].value == 0


def test_wilsonville_r_coverage_bands_on_lot_area() -> None:
    """4.122(.06)F is five rows on lot area, 50 percent at the small end
    falling to 20 at 20,000 sq ft, and the port held the loosest row as the
    zone's one figure. Lot area is a measurement the screen always has, so
    unlike a height band this one can be encoded exactly."""
    rules = _ruleset()
    steps = {6000: 50, 7000: 50, 7500: 45, 10000: 40, 15000: 25, 19999: 25, 20000: 20, 40000: 20}

    for area, expected in steps.items():
        res = rules.resolve("or/clackamas/wilsonville", "R", lot={"lot_sqft": area})
        assert res.values["max_coverage_pct"].value == expected, f"{area} sq ft"

    # An unmeasured lot must not quietly take the loosest row. The base is the
    # table's last column, and the standard comes back ambiguous besides.
    blind = _ruleset().resolve("or/clackamas/wilsonville", "R")
    assert blind.values["max_coverage_pct"].value == 20
    assert blind.values["max_coverage_pct"].ambiguous


def test_wilsonville_townhouses_owe_no_setback_where_they_are_attached() -> None:
    """4.113(.02) says it twice, once in each lot-size block: "No setback is
    required along property lines where townhouses are attached." That
    sentence is what lets four units share three walls. Written as one
    band-less variant it collides with the 10 ft band on a large lot — two
    variants match, neither narrows the other, and the standard resolves
    ambiguous back to the base."""
    rules = _ruleset()

    for area in (6000, 15000):
        plain = rules.resolve("or/clackamas/wilsonville", "R", lot={"lot_sqft": area})
        assert plain.values["setback_side_ft"].value > 0, "the base keeps the yard"

        attached = rules.resolve(
            "or/clackamas/wilsonville", "R", conditions=["attached_wall"],
            lot={"lot_sqft": area},
        )
        side = attached.values["setback_side_ft"]
        assert side.value == 0 and not side.ambiguous, f"{area} sq ft"


def test_clackamas_vr_rows_are_read_by_counting_their_values() -> None:
    """Table 315-3 merges cells across three zone columns, and the port read
    that as "no column can be attributed by position" and left six values
    unquoted. How many values a row prints settles it: three values under
    three headers is positional, and two identical values give the same answer
    whichever column the merge covers."""
    rules = _ruleset()

    for zone in ("VR45", "VR57"):
        res = rules.resolve("or/clackamas/_unincorporated", zone)
        for name in (
            "setback_front_ft",
            "setback_front_max_ft",
            "setback_side_ft",
            "setback_rear_ft",
            "max_coverage_pct",
        ):
            assert res.values[name].prov.quote, f"{zone}.{name} is unquoted"

    # The one genuinely two-different-values row is still unreadable by
    # position, and Table 315-3 is still not where either zone's minimum lot
    # size comes from. Section 845.01 states one figure for a quadplex in
    # every district -- 7,000 square feet -- so the field is filled from there
    # and the merged cell above is simply not the evidence.
    for zone in ("VR45", "VR57"):
        res = rules.resolve("or/clackamas/_unincorporated", zone)
        held = res.values["min_lot_sqft"]
        assert held.value == 7000
        assert held.prov.quote.startswith("or/clackamas/_unincorporated/845/845.01.txt")


def test_the_three_derived_numbers_now_come_from_documents() -> None:
    """Three values reached the ledger's `unsourced` bucket -- no stored
    document stated them and they named no chapter that would. Each was a
    number somebody worked out rather than read, and each was loose:

      LR-7's 7,000 was the OAR 660-046-0220 cap, from an unstored rule that
      governs "Large Cities" while this layer is unincorporated county. MCC
      39.4862(C) states 5,000 sq ft per multiplex unit -- 20,000 for the pod.

      Fairview VSF's 4.5 was the average of a four-foot side and a five-foot
      side. The field holds one number for both sides, so 4.5 puts a wall six
      inches inside the five-foot line.

      Gresham MDR-24's 7,200 was four units divided by the 24.2-per-acre
      maximum density. Table 4.0130 states an 11,000 sq ft minimum site size.

    All three were answerable from documents already in the store. The
    assertion that matters is not the number but the quote beside it."""
    rules = _ruleset()

    for layer, zone, field, value in (
        ("or/multnomah/_unincorporated", "LR7", "min_lot_sqft", 20000),
        ("or/multnomah/fairview", "VSF", "setback_side_ft", 5),
        ("or/multnomah/gresham", "MDR-24", "min_lot_sqft", 11000),
    ):
        got = rules.resolve(layer, zone).values[field]
        assert got.value == value, f"{zone}.{field}"
        assert got.prov.quote, f"{zone}.{field} is back to a bare number"


def test_troutdale_reads_the_quadplex_table_not_the_duplex_one() -> None:
    """3.130 is four tables -- duplex, triplex-and-quadplex, townhouse,
    cottage cluster -- printing nearly the same standards in nearly the same
    order. Three quotes pointed at the duplex table and agreed with the
    quadplex one by coincidence of layout. Six more values were bare, and the
    gap ledger read them as conditional because the driveway-access notes sit
    a few lines below the row. They are not: 3.130.B is six columns and both
    notes attach to the Town Center ones, which print "10 or 20" where these
    columns print a bare 10."""
    rules = _ruleset()

    for zone, depth in (("LDR-1", 100), ("LDR-2", 80), ("MDR", 70)):
        res = rules.resolve("or/multnomah/troutdale", zone)
        assert res.values["setback_front_ft"].value == 10
        assert res.values["setback_street_side_ft"].value == 10
        assert res.values["min_lot_depth_ft"].value == depth
        for name in ("setback_front_ft", "setback_side_ft", "setback_street_side_ft"):
            assert res.values[name].prov.quote, f"{zone}.{name} is a bare number"

        # 3.130.C, the townhouse table, is the one-lot-per-unit path: lot
        # size, width and depth go away and the rear yard zeroes on an alley.
        split = rules.resolve("or/multnomah/troutdale", zone, conditions=("unit_lots",))
        assert "min_lot_sqft" not in split.values
        assert "min_lot_depth_ft" not in split.values
        assert split.values["setback_side_ft"].value == 5

        alley = rules.resolve(
            "or/multnomah/troutdale", zone, conditions=("unit_lots", "alley_at_rear")
        )
        assert alley.values["setback_rear_ft"].value == 0


def test_wood_village_second_numbers_are_corner_lots_and_townhouses() -> None:
    """Five values stated two numbers each and one of them got written down.
    Neither number was wrong; the second was a different kind of lot. Table
    210-3 prints a Corner Lots block under the ordinary setbacks, and Table
    220-3's 75 percent coverage is the Townhouse column rather than the
    Duplex-Triplex-Quadplex one the pod is measured in."""
    rules = _ruleset()

    plain = rules.resolve("or/multnomah/wood-village", "LR 7.5")
    corner = rules.resolve("or/multnomah/wood-village", "LR 7.5", conditions=("corner_lot",))
    assert (plain.values["setback_side_ft"].value, plain.values["setback_rear_ft"].value) == (5, 15)
    assert (corner.values["setback_side_ft"].value, corner.values["setback_rear_ft"].value) == (
        10,
        20,
    )

    for zone in ("MR 2", "MR 4"):
        res = rules.resolve("or/multnomah/wood-village", zone)
        assert res.values["max_coverage_pct"].value == 45
        split = rules.resolve("or/multnomah/wood-village", zone, conditions=("unit_lots",))
        assert split.values["max_coverage_pct"].value == 75

    # Both tables state a lot depth and a garage setback that nothing carried.
    for zone, depth in (("LR 7.5", 100), ("LR 12", 120), ("MR 2", 80), ("MR 4", 80)):
        res = rules.resolve("or/multnomah/wood-village", zone)
        assert res.values["min_lot_depth_ft"].value == depth
        assert res.values["setback_garage_entrance_ft"].value == 22


def test_the_flag_that_ends_a_screen_is_quoted_everywhere_it_resolves() -> None:
    """`quadplex_allowed` false makes every lot in a zone RED before a single
    dimension is measured, and it was a bare boolean in ten layers — the one
    value with the most authority and the least provenance. Anything that
    resolves now carries a document behind it."""
    rules = _ruleset()

    bare = [
        f"{layer}/{zone}"
        for layer, layer_rules in rules.layers.items()
        for zone in layer_rules.zones
        if (value := rules.resolve(layer, zone).values.get("quadplex_allowed"))
        and not value.prov.quote
    ]
    assert bare == []


def test_two_zones_answer_differently_than_they_used_to() -> None:
    """Quoting the flag was supposed to be bookkeeping. Two zones read the
    other way once somebody opened the section."""
    rules = _ruleset()

    # Wilsonville RN carried `true` on the argument that ORS 197A.420 preempts
    # the city. 4.127(.02)B.1.a.ii: "triplexes are permitted only on corner
    # lots, and quadplexes are not permitted."
    rn = rules.resolve("or/clackamas/wilsonville", "RN")
    assert rn.values["quadplex_allowed"].value is False
    assert "4.127" in rn.values["quadplex_allowed"].prov.cite

    # The rest of Wilsonville permits it by naming Middle Housing, which
    # 4.096(181) defines as the class containing quadplexes.
    for zone in ("R", "OTR", "PDR1", "PDR6"):
        res = rules.resolve("or/clackamas/wilsonville", zone)
        assert res.values["quadplex_allowed"].value is True

    # Multnomah LR-7 is neither permitted nor prohibited: MCC 39.4856 is the
    # CONDITIONAL USES section and (C) is the multiplex. An LR-7 lot is not
    # RED, it is a lot whose pod needs a hearing — which the traffic light can
    # only say if base and relief stay apart.
    lr7 = rules.resolve("or/multnomah/_unincorporated", "LR7")
    assert lr7.values["quadplex_allowed"].value is False
    with_hearing = rules.resolve(
        "or/multnomah/_unincorporated", "LR7", conditions=("conditional_use",)
    )
    assert with_hearing.values["quadplex_allowed"].value is True


def test_what_the_loader_still_drops_is_named() -> None:
    """An unquoted value does not resolve. It is not a wrong answer, it is a
    value the engine cannot see, which reads as encoded and behaves as absent —
    so the ones left have to be listed rather than counted."""
    debt = {
        (layer_id, w.zone, w.field)
        for layer_id, layer in _rules_loose().items()
        for w in layer.wanted
    }
    # It reached empty once, and it took three different endings to get there.
    # Rivergrove's four were read: the RLDO is one stored document and 5.080
    # states all of them. Johnson City's was withdrawn — a prohibition inferred
    # from a statute that exempts the city rather than one printed anywhere, and
    # an uncited value is not a smaller debt than a missing one. Multnomah RR's
    # was quoted once the Rural Residential article was sliced out of the
    # chapter PDF the LR-7 slice already comes from.
    #
    # Then Portland's IR zone put two back, and they came off again a different
    # way from the other three. Nothing there was ever unread: Table 150-2
    # states the standard plainly, as "1 ft. for every 2 ft. of building height
    # but not less than 10 ft." It was the file that could not say it, because
    # a Value held a number and the answer was a function of the design -- 13
    # ft for a 26 ft pod, in no sentence anyone could cite. The fix was a form
    # for the ratio rather than a quote for the product, which is the same
    # bargain `acres` and `per_dwelling` strike; see test_height_ratio.py.
    #
    # So the list is empty, and empty is the only reading of it that means
    # anything. A value with no quote does not resolve, and a zone can pass
    # every other rung of the ladder while one of its standards is invisible.
    assert debt == set()


def test_a_schedule_and_an_enum_are_values_too() -> None:
    """Neither is a number, and both spent the port unquoted — invisible for
    the same reason the booleans were."""
    rules = _ruleset()

    # Portland writes coverage as a schedule: Table 110-5, RF through R2.5.
    for zone in ("R7", "R10", "R20"):
        curve = rules.resolve("or/multnomah/_unincorporated", zone).values["coverage_curve"]
        assert curve.value[0] == [0, 0, 50]
        assert curve.value[-1] == [20000, 4500, 7.5]
        assert "33.110.txt#L745-L751" in curve.prov.quote

    # Gresham's design districts require half the frontage built out in the
    # band between the minimum and maximum front setback, which is an axis.
    for zone in ("DRL-1", "DRL-2", "CMF"):
        axis = rules.resolve("or/multnomah/gresham", zone).values["orientation_constraint"]
        assert axis.value == "axis_required"
        # 7.0400.middle-housing-design.txt L410-L418 until the cut (FOLLOWUPS 73, batch 5).
        assert "7/7.0420.txt#L165-L170" in axis.prov.quote
