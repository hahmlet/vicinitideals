"""The Washington County rows are the corpus's, and only the corpus's.

`port_from_flats.py` writes them; these tests hold rules.yaml to what it would
write today, so a corpus edit that nobody re-ported fails here rather than
screening Washington lots against yesterday's reading, and pin the two rules
that keep the port on the safe side: the largest limb of every yard and
minimum, and a placeholder for a yard nobody has read, named in the row.
"""

from __future__ import annotations

from types import SimpleNamespace

import port_from_flats as pf
import pytest

from flats.rules.loader import load_rules


@pytest.fixture(scope="module")
def layers():
    return load_rules()


def test_rules_yaml_holds_exactly_what_the_corpus_ports_to(layers) -> None:
    text = pf.RULES.read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert pf.BEGIN in text and pf.END in text
    assert pf.splice(text, pf.render(layers)) == text, (
        "the corpus moved since the Washington rows were written: "
        'run python "Lot Analysis/quadfit/port_from_flats.py" --write'
    )


def test_a_re_port_keeps_the_keys_placed_by_hand_above_the_zones() -> None:
    """FOLLOWUPS 234's hand-kept width/depth keys (rel14-e, 2026-11-29) and the
    comments citing them survive a re-port; the ported keys are the port's."""
    old = "\n".join([
        pf.BEGIN, "", "  hill:", "    # target comment", "    eligible: true",
        "    orientation_constraint: entrance_only",
        "    # cite for width", "    lot_width_measure: building_line",
        "    front_lot_line_rule: narrowest", "    # a note on the zones",
        "    zones:", "      - zone: \"A\"", "        quadplex_allowed: false",
        "", pf.END, "",
    ])
    fresh = "\n".join([
        pf.BEGIN, "", "  hill:", "    # target comment", "    eligible: true",
        "    orientation_constraint: entrance_only", "    zone_aliases:",
        "      \"a\": \"A\"", "    zones:", "      - zone: \"A\"",
        "        quadplex_allowed: true", "", pf.END, "",
    ])
    assert pf.hand_kept(old) == {"hill": [
        "    # cite for width", "    lot_width_measure: building_line",
        "    front_lot_line_rule: narrowest", "    # a note on the zones"]}
    out = pf.splice(old, fresh)
    assert out.splitlines()[5:11] == [
        "    orientation_constraint: entrance_only", "    # cite for width",
        "    lot_width_measure: building_line", "    front_lot_line_rule: narrowest",
        "    # a note on the zones", "    zone_aliases:"]
    assert "        quadplex_allowed: true" in out and "quadplex_allowed: false" not in out
    assert pf.splice(out, fresh) == out


def _value(value, *variants, exempt=False):
    return SimpleNamespace(value=value, exempt=exempt, variants=tuple(variants))


def test_every_limb_counts_and_an_exempt_one_does_not() -> None:
    v = _value(10, _value(20), _value(None), _value(99, exempt=True))
    assert pf._limbs(v) == [10.0, 20.0]
    assert pf._limbs(_value(0, exempt=True)) == []
    assert pf._limbs(None) == []


def test_a_variant_that_allows_the_pod_opens_the_zone_to_measurement() -> None:
    assert pf._allowed(_value(True))
    assert pf._allowed(_value(False, _value(True)))
    assert not pf._allowed(_value(False, _value(False)))
    assert not pf._allowed(None)


def test_each_row_takes_the_strict_limb_and_names_its_placeholders(layers) -> None:
    checked = placeholders = 0
    for t in pf.TARGETS:
        layer = layers[t.layer_id]
        yards = pf.largest_yards(layer)
        for name in layer.zones:
            row = pf.zone_row(layer, name, t.layer_id, yards)
            assert row["confidence"] == "needs_verification"
            if not row["quadplex_allowed"]:
                continue
            get = pf._getter(layer, name)
            for mine, theirs in pf.MIRRORED.items():
                limbs = pf._limbs(get(theirs))
                if not limbs:
                    continue
                want = min(limbs) if mine in pf.SMALLER_BINDS else max(limbs)
                assert row[mine] == want, (t.slug, name, mine)
                checked += 1
            for yard in pf.YARDS:
                assert yard in row, (t.slug, name, yard)
                if not pf._limbs(get(yard)) and row[yard] != 0:
                    assert "PLACEHOLDER" in row["notes"] and yard in row["notes"], (t.slug, name, yard)
                    assert row[yard] == yards[yard]
                    placeholders += 1
    assert checked > 100, checked
    # 16 -> 25 on 2026-10-19: the rows the ORS 197A.400 lane admits (FOLLOWUPS 85)
    # carry their unread yards as placeholders the same way.
    # 25 -> 23 on 2026-11-08 (FOLLOWUPS 147, f4ac56b0): Washington County TO:R24-40
    # and TO:R40-80 read their front yard, Table B(2)'s printed "None" frontage
    # minimum (375-10.txt#L342), so it is exempt (0) rather than a placeholder.
    # 23 -> 20 on 2026-12-06 (rel17; 7eb12884c, flats(240)): Estacada R-2 holds its
    # front, rear and side yards as printed in EMC 16.20.040 (15/15/5), so its
    # three placeholders are read values now.
    # 20 -> 16 on 2026-12-08 (rel18 round 3, washco-mixed-use): Washington County NMU
    # and CCMU read their interior side and rear yards (CDC 392-8 note (3), 411-5/411-6).
    # 16 -> 3 on 2026-12-12 (rel19 pack): Washington County TO:R24-40, TO:R40-80 and
    # TO:BUS read through CDC 431 and the 411 buffer (washco-transit-431, carried by
    # rulings-1210), Estacada C-1 its yards (clackamas-small-cards) and Cornelius CMU
    # its yards (washington-cities-cards). Only CBD's three remain.
    # 3 -> 6 on 2026-12-16 (rel20 pack): the state middle-housing path
    # (steps-allowance-271) admits King City SF, whose front, side and rear yards
    # the code does not state; they stand as named placeholders.
    assert placeholders == 6, "Washington County CBD's and King City SF's unread yards"


#: Rows placed by hand outside the ported region that mirror an adopted
#: amendment rather than the codified block (rules.yaml ``corpus_amendment``).
#: Portland CI1 was one (RICAP 11, FOLLOWUPS 155) until the 11/1/26 Title 33
#: reprint printed the change and the corpus took the entry off (pdx-drift,
#: FOLLOWUPS 165, 2026-11-09); its row now mirrors the codified block.
#: Gladstone R7.2, R10 and C1 on Ord. 1545 (in force 2026-08-13, FOLLOWUPS
#: 156): R7.2's own amended table, R10 copying it, C1 through its like: R7.2.
AMENDED_ROWS = {
    ("gladstone", "R7.2"): ("or/clackamas/gladstone", "ord1545"),
    ("gladstone", "R10"): ("or/clackamas/gladstone", "ord1545"),
    ("gladstone", "C1"): ("or/clackamas/gladstone", "ord1545"),
}


def test_a_row_mirroring_an_amendment_is_what_the_port_makes_of_it(layers) -> None:
    """Each amended row is the port's rule run on its amendment's block,
    number for number; and Portland CI1, codified since the 11/1/26 reprint,
    is the port's rule run on the codified block, which adopts RM1 whole.
    """
    import yaml

    top = yaml.safe_load(pf.RULES.read_text(encoding="utf-8"))["jurisdictions"]
    named = {
        (j, z["zone"]): z["corpus_amendment"]
        for j, spec in top.items() if isinstance(spec, dict)
        for z in spec.get("zones") or [] if z.get("corpus_amendment")
    }
    assert named == {k: v[1] for k, v in AMENDED_ROWS.items()}
    for (slug, zone), (layer_id, amendment) in AMENDED_ROWS.items():
        shipped = next(z for z in top[slug]["zones"] if z["zone"] == zone)
        want = pf.amended_zone_row(layers[layer_id], zone, layer_id, amendment)
        for key in ("quadplex_allowed", "corpus_amendment", *pf.MIRRORED):
            assert shipped.get(key) == want.get(key), (slug, zone, key)
    pdx = layers["or/multnomah/portland"]
    ci1 = pf.zone_row(pdx, "CI1", "or/multnomah/portland", pf.largest_yards(pdx))
    rm1 = pf.zone_row(pdx, "RM1", "or/multnomah/portland", pf.largest_yards(pdx))
    assert {k: ci1.get(k) for k in pf.MIRRORED} == {k: rm1.get(k) for k in pf.MIRRORED}
    assert ci1["quadplex_allowed"] is True
    shipped = next(z for z in top["portland"]["zones"] if z["zone"] == "CI1")
    assert "corpus_amendment" not in shipped
    for key in ("quadplex_allowed", *pf.MIRRORED):
        assert shipped.get(key) == ci1.get(key), ("portland", "CI1", key)


def test_an_amendment_the_corpus_does_not_carry_is_an_error(layers) -> None:
    with pytest.raises(LookupError):
        pf.amended_zone_row(layers["or/multnomah/portland"], "CI1", "or/multnomah/portland", "ricap11")
