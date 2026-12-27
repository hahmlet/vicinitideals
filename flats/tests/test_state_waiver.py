"""A lot RED only on a design rule the city must waive on request (FOLLOWUPS 557):
flagged, never recoloured (:mod:`flats.ingest.state_waiver`)."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pandas as pd
import pytest

from flats.ingest import state_waiver as w
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules as load_places
from flats.score import flags as flag_plan

pytestmark = pytest.mark.unit

RULES = w.load_rules()
DAY = date(2026, 12, 27)
HILLSBORO, WEST_LINN = "or/washington/hillsboro", "or/clackamas/west-linn"
ROOF = {"check": "roof_pitch", "observed": 0.0, "threshold": 4.0, "shortfall": 4.0}
PORCH = {"check": "front_porch_sqft", "observed": 0.0, "threshold": 48.0, "shortfall": 48.0}
OFFSET = {"check": "townhouse_offset", "observed": 4.0, "threshold": 2.0, "shortfall": 2.0}
WIDTH = {"check": "min_lot_width_ft", "observed": 54.96, "threshold": 60.0, "shortfall": 5.04}


def _row(*binds, colour="red", forms=None, **over):
    held = {k: {"colour": "red", "binds": list(v), "flags": []} for k, v in (forms or {}).items()}
    return {
        "TLID": "1S1W01AA  -00100", "design": "pod80x25@3", "zone": "SCR-MD", "colour": colour, "lot_sqft": 9000.0,
        "binds": json.dumps(binds), "forms": json.dumps(held) if held else None, "flags": "", "reasons": "", **over,
    }


def _by(row, place=HILLSBORO, on=DAY, rules=RULES):
    got = w.answer(row, place, rules, on)
    return got.by if got else None


@pytest.mark.parametrize(("binds", "by"), [
    ((ROOF,), w.STATE_WAIVER_ROOF), ((PORCH,), w.STATE_WAIVER_PORCH), ((OFFSET,), w.STATE_WAIVER_OFFSET),
    ((ROOF, PORCH), w.STATE_WAIVER_SEVERAL),
])
def test_a_red_on_such_a_rule_alone_says_so(binds, by):
    got = w.answer(_row(*binds), HILLSBORO, RULES, DAY)
    assert (got.code, got.by) == (w.FLAG, by)
    assert "the city must waive it on request" in got.said and "about $3,600 in Portland" in got.said
    assert "January 2, 2032" in got.said and "Not checked" in got.said


def test_a_second_miss_means_no_flag():
    # Wood Village 1N3E27DD  -13000: 54.96 ft wide of 60. The width cut is not in the ruling.
    assert _by(_row(ROOF, WIDTH)) is None
    assert _by(_row()) is None


def test_each_form_of_the_building_is_read_alone_and_a_miss_of_the_whole_lot_counts_on_both():
    roof_or_width = {"apartment": [WIDTH], "townhomes": [ROOF]}
    got = w.answer(_row(WIDTH, forms=roof_or_width), HILLSBORO, RULES, DAY)
    assert got.by == w.STATE_WAIVER_ROOF and "four townhouse lots" in got.said
    assert _by(_row(ROOF, WIDTH, forms={"apartment": [ROOF, WIDTH], "townhomes": [ROOF, WIDTH]})) is None
    grave = {"check": "institutional_use", "source": "a cemetery"}
    assert _by(_row(grave, forms=roof_or_width)) is None


def test_a_lot_with_open_questions_of_its_own_says_the_waiver_does_not_make_it_green():
    note, holds = ({"code": c, "key": "A", "by": "X"} for c in ("WINDOWS-SHORT", "WINDOWS-HELD"))
    said = "would keep it from green"
    assert said not in w.answer(_row(ROOF, flags=json.dumps([note])), HILLSBORO, RULES, DAY).said
    assert said in w.answer(_row(ROOF, flags=json.dumps([note, holds])), HILLSBORO, RULES, DAY).said
    # The form with the fewest open questions is the one spoken of.
    forms = {"apartment": {"colour": "red", "binds": [ROOF], "flags": [holds]},
             "townhomes": {"colour": "red", "binds": [ROOF, PORCH], "flags": []}}
    got = w.answer({**_row(ROOF), "forms": json.dumps(forms)}, HILLSBORO, RULES, DAY)
    assert "four townhouse lots" in got.said and said not in got.said


def test_only_a_red_lot_in_a_city_the_law_reaches_on_a_small_enough_lot_before_the_law_ends():
    assert _by(_row(ROOF, colour="yellow")) is None and _by(_row(ROOF, colour="green")) is None
    for place in (*RULES.exempt, "or/washington/_unincorporated", "or/clackamas/_unincorporated", None):
        assert _by(_row(ROOF), place) is None, place
    assert _by(_row(ROOF, lot_sqft=10_249.0)) and _by(_row(ROOF, lot_sqft=10_250.0)) is None
    assert _by(_row(ROOF, lot_sqft=29_040.0), "or/clackamas/canby") and _by(_row(ROOF, lot_sqft=29_041.0), "or/clackamas/canby") is None
    assert _by(_row(ROOF, lot_sqft=None)) is None and _by(_row(ROOF, lot_sqft=float("nan"))) is None
    assert _by(_row(ROOF), on=RULES.ends - timedelta(days=1)) and _by(_row(ROOF), on=RULES.ends) is None


def test_west_linns_historic_roof_rule_is_not_settled():
    got = w.answer(_row(ROOF, zone="R-5"), WEST_LINN, RULES, DAY)
    assert (got.code, got.by) == (w.FLAG_UNCLEAR, w.STATE_WAIVER_UNCLEAR) and "not settled" in got.said
    assert "must waive it" not in got.said
    assert _by(_row(PORCH, zone="MU"), WEST_LINN) == w.STATE_WAIVER_PORCH


def test_portland_names_its_own_fee():
    assert "about $3,586 in this city" in w.answer(_row(ROOF), "or/multnomah/portland", RULES, DAY).said


def test_the_flag_moves_no_colour_and_nothing_else_on_any_row():
    rows = [
        _row(ROOF, TLID="A  -1"), _row(ROOF, WIDTH, TLID="B  -1"), _row(ROOF, TLID="C  -1"), _row(ROOF, TLID="D  -1"),
        _row(TLID="E  -1", colour="green"), _row(ROOF, TLID="F  -1"), _row(ROOF, TLID="F  -1", colour="yellow"),
    ]
    frame = pd.DataFrame(rows)
    lots = [{"tlid": r["TLID"], "jurisdiction": HILLSBORO} for r in rows]
    lots[2]["jurisdiction"] = "or/clackamas/sandy"
    lots.append({"tlid": "D  -1", "jurisdiction": "or/clackamas/canby"})  # one number, two counties
    out, meta = w.run(frame, w.places_of(lots), RULES, DAY)
    assert meta == {"lots": {w.STATE_WAIVER_ROOF: ["A  -1"]}, "by_city": {HILLSBORO: 1}}
    pd.testing.assert_frame_equal(out.drop(columns="flags"), frame.drop(columns="flags"))
    assert [bool(f) for f in out["flags"]] == [True, *[False] * 6]
    (flag,) = json.loads(out["flags"].iloc[0])
    assert (flag["code"], flag["by"]) == (w.FLAG, w.STATE_WAIVER_ROOF) and flag["cite"]
    assert w.run(frame.iloc[:0], {}, RULES, DAY)[1]["lots"] == {}


def test_the_flags_sit_below_the_yellow_line_and_name_every_reason():
    reg, line = flag_plan.registry(), flag_plan.colour_rules().yellow_at_severity
    assert reg[w.FLAG].severity < line and reg[w.FLAG_UNCLEAR].severity < line
    assert {*reg[w.FLAG].raised_from, *reg[w.FLAG_UNCLEAR].raised_from} == set(w.REASONS)


def test_the_config_names_places_we_hold_and_text_that_resolves():
    layers = load_places()
    named = {*RULES.largest_sqft, *RULES.exempt}
    assert named <= set(layers), named - set(layers)
    assert not [p for p in named if "_unincorporated" in p]
    held = {p for p in layers if p.count("/") == 2 and "_unincorporated" not in p}
    assert held <= named, f"a city with no answer on the state's exemption list: {held - named}"
    for u in RULES.unclear:
        assert ProvenanceStore().quote(u["doc"]).strip() and u["jurisdiction"] in RULES.largest_sqft


def test_a_city_cannot_be_both_reached_and_exempt(tmp_path):
    text = w.CONFIG.read_text(encoding="utf-8").replace("  or/clackamas/sandy: 2025", "  or/clackamas/canby: 2025")
    path = tmp_path / "state_waiver.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="both reached and exempt"):
        w.load_rules(path)


def test_the_window_share_is_named_where_the_law_reaches_the_lot():
    said = w.window_words(_row(colour="green"), HILLSBORO, RULES, DAY)
    assert "by up to 30% and to no less than 12% of the wall, and at that share the building has enough." in said
    assert "The lot stays yellow" in said and "doors" not in said
    assert "if its doors count as window, which the law does not say" in w.window_words(_row(), HILLSBORO, RULES, DAY, True)
    # Not outside a city, on a lot too big for 17 homes an acre, before the law is live, or after it ends.
    assert w.window_words(_row(), "or/washington/_unincorporated", RULES, DAY) == ""
    assert w.window_words(_row(lot_sqft=20000.0), HILLSBORO, RULES, DAY) == ""
    assert w.window_words(_row(), HILLSBORO, RULES, date(2032, 1, 3)) == ""
