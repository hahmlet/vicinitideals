"""Edits that can only tighten (flats/ingest/oneway.py, FOLLOWUPS 330).

A RED lot is left out of a place's or zone's reach only when the edit goes one
way there. The costly mistake is leaving out a lot the edit could open, so
most of these are edits that look one-way and are not, and the last ones plant
a wrong direction and require ``reach check`` to fail on it.
"""

from __future__ import annotations

import json
import types
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from flats.ingest import oneway, reach, sleep, trace
from flats.ingest.reach import Reach, built_diff
from flats.rules import caps
from flats.rules.fields import REQUIRED_FIELDS
from flats.rules.model import Layer, Value, Zone
from flats.rules.resolver import RuleSet

pytestmark = pytest.mark.unit

BEHIND, STREET, BAN = (
    "parking_behind_building_lines", "parking_behind_building_lines_street", "parking_front_prohibited")
CITY, TOWN, COUNTY = "or/x/city", "or/x/town", "or/x"
FRONT = {BEHIND: True, STREET: "front"}


def value(name: str, held: Any, *, status: str = "verified", quote: str = "a#L1", **more: Any) -> Value:
    signed = {"reviewer": "s", "reviewed": date(2026, 12, 1)} if status == "verified" else {}
    return Value(name=name, value=held, status=status, **signed, **more,
                 prov={"cite": "1.2.3", "url": "https://example.org/code", "retrieved": date(2026, 1, 1), "quote": quote})


def values(**held: Any) -> dict[str, Value]:
    return {k: v if isinstance(v, Value) else value(k, v) for k, v in held.items()}


def place(lid: str = CITY, defaults: dict[str, Any] | None = None, zones: dict[str, dict[str, Any]] | None = None,
          **more: Any) -> Layer:
    zones = {"R5": {}} if zones is None else zones
    return Layer(layer=lid, kind="city", label=lid, defaults=values(**(defaults or {})),
                 zones={z: Zone(zone=z, values=values(**v)) for z, v in zones.items()}, **more)


def probed(*layers: Layer) -> dict[str, Any]:
    """What the real probe text says of these layers: its own ``dump`` and layer loop, run here."""
    text = reach.PROBE
    asked = json.dumps({"groups": oneway.declared_fields(), "ledger": sorted(reach.LEDGER_FIELDS)})
    held = {x.layer: x for x in layers}
    space: dict[str, Any] = {
        "package": Path(oneway.__file__).resolve().parents[1],
        "quadfit": types.SimpleNamespace(_WORKER={"rules": RuleSet(held)}), "out": {"layers": {}, "built": {}}}
    exec("import dataclasses, enum, hashlib, json, os, re, types\nfrom datetime import date, datetime\n"
         "from pathlib import PurePath\n"
         f"sys = types.SimpleNamespace(argv=['-c', '', '-', '-', {asked!r}])\n"
         + text[text.index("here = ["):text.index('phase[0] = "load"')]
         + text[text.index("layers = quadfit._WORKER"):text.index("# Every module-level constant")], space)
    assert "one_way_failed" not in space["out"], space["out"].get("one_way_failed")
    return space["out"]


def diff_of(before: list[Layer], after: list[Layer], groups: Any = oneway.GROUPS) -> reach.BuiltDiff:
    return built_diff(probed(*before), probed(*after), groups)


def binds(*checks: str, **more: Any) -> str:
    return json.dumps([{"check": c, "observed": 1.0, "threshold": 9.0, "shortfall": 8.0, **more} for c in checks])


def lots_of(*rows: tuple[str, str, str, str]) -> pd.DataFrame:
    return pd.DataFrame([{"TLID": t, "place": p, "zone": z, "colour": c, "screened": True,
                          "binds": binds("min_lot_area_sqft") if c == "red" else ""} for t, p, z, c in rows])


LOTS = lots_of(("red", CITY, "R5", "red"), ("yellow", CITY, "R5", "yellow"), ("unknown", CITY, "R5", "unknown"),
               ("green", CITY, "R5", "green"), ("other", TOWN, "R5", "red"))


def reached(diff: reach.BuiltDiff, lots: pd.DataFrame = LOTS) -> Reach:
    r = Reach()
    reach.built_reach(diff, lots, r)
    return r


# --- what is left out ---------------------------------------------------------------------


def test_a_tightening_edit_leaves_the_reds_out_and_nobody_else() -> None:
    got = reached(diff_of([place()], [place(defaults=FRONT)]))
    assert set(got.lots) == {"yellow", "unknown", "green"} and got.left_out == {"red"}
    note = got.notes["places"][CITY]
    assert note["lots"] == 4 and note["red_left_out"] == 1 and "only adds a hold" in note["one_way"]


@pytest.mark.parametrize("held, left_out", [
    (binds("fit_ft"), True),
    (binds("fire_access_ft", "use"), True),  # RED on its use whatever its hose reads
    (binds("fire_access_ft"), False),  # another spot may be in the hose's reach
    (binds("foundation_steps_cap", "parking_lot_street"), False),
    (binds("fire_access_ft")[:-1] + ", " + binds("fit_ft", shortfall=0.4)[1:], False),  # a near miss is no wall
    (binds("a_new_check"), False),
    ("", False),
    (None, False),
])
def test_only_a_red_no_other_spot_can_open_is_left_out(held: str | None, left_out: bool) -> None:
    """A plan newly held for its court is turned, and the hose's search may then take a spot it
    refused before, so a RED on the hose or the steps alone may open (FOLLOWUPS 330b)."""
    lots = LOTS.assign(binds=[held, "", "", "", binds("use")])
    got = reached(diff_of([place()], [place(defaults=FRONT)]), lots)
    assert ("red" in got.left_out) is left_out and ("red" in got.lots) is not left_out
    assert got.notes["places"][CITY]["red_a_spot_may_open"] == int(not left_out)


def test_a_red_whose_failed_checks_are_not_known_is_never_left_out() -> None:
    got = reached(diff_of([place()], [place(defaults=FRONT)]), LOTS.drop(columns="binds"))
    assert "red" in got.lots and not got.left_out


def test_a_group_that_names_no_fixed_check_leaves_no_red_out() -> None:
    assert oneway.reds(LOTS) == {"red", "other"}
    bare = oneway.Group("g", ("f",), frozenset(), lambda a, b: True, "why")
    assert oneway.reds(LOTS, [*oneway.GROUPS, bare]) == set()


def test_a_newly_held_drawing_lets_the_hose_search_take_a_spot_it_refused() -> None:
    """Why a RED on the hose is not left out: the refusal is read against the drawing in hand."""
    from flats.ingest.hose_yard import Yard

    def refuses(held: set[str]) -> bool:
        def stands_in(s: Any, drawn: Any = "own", *, full_width: bool = True) -> bool:
            return drawn == "spot" or (full_width and drawn in held)
        return Yard(stands_in, True, bool(held), reached=lambda d: True).refuses(object(), "spot")

    assert refuses(set()) and not refuses({"own"})


def test_a_tightening_edit_to_one_zone_leaves_that_zones_reds_out() -> None:
    got = reached(diff_of([place()], [place(zones={"R5": FRONT})]))
    assert set(got.lots) == {"yellow", "unknown", "green"} and got.left == {f"zone:{CITY}:R5": {"red"}}


def test_a_loosening_edit_leaves_nobody_out_and_says_why() -> None:
    got = reached(diff_of([place(defaults=FRONT)], [place()]))
    assert set(got.lots) == {"red", "yellow", "unknown", "green"} and not got.left
    assert "can loosen it" in got.notes["places"][CITY]["both_ways"]


def test_an_undeclared_field_counts_as_both_ways_even_when_its_number_tightens() -> None:
    got = reached(diff_of([place(zones={"R5": {"max_coverage_pct": 60}})], [place(zones={"R5": {"max_coverage_pct": 40}})]))
    assert "red" in got.lots and not got.left
    assert got.notes["zones"][f"{CITY}:R5"]["both_ways"] == "no direction is declared for max_coverage_pct"


def test_an_edit_that_tightens_one_field_and_touches_another_counts_as_both_ways() -> None:
    before = [place(defaults={"setback_front_ft": 20})]
    assert "red" in reached(diff_of(before, [place(defaults={"setback_front_ft": 10, **FRONT})])).lots
    # Set in the zone, the other field is the zone's own reason; the place's stays one-way.
    got = reached(diff_of([place(zones={"R5": {"setback_front_ft": 20}})],
                          [place(defaults=FRONT, zones={"R5": {"setback_front_ft": 10}})]))
    assert got.lots["red"] == [f"zone:{CITY}:R5"] and got.left == {f"place:{CITY}": {"red"}} and not got.left_out


def test_another_reason_still_brings_a_red_in() -> None:
    got = reached(diff_of([place()], [place(defaults=FRONT)]))
    got.add(["red"], "declared:by_hand")
    assert got.lots["red"] == ["declared:by_hand"] and not got.left_out


# --- edits that look one-way and are not ----------------------------------------------------


def test_the_front_ban_is_not_one_way_it_switches_the_front_reading_off() -> None:
    assert "red" in reached(diff_of([place(defaults=FRONT)], [place(defaults={**FRONT, BAN: True})])).lots
    assert "red" in reached(diff_of([place()], [place(defaults={**FRONT, BAN: True})])).lots


def test_a_default_that_narrows_a_zones_own_stricter_rule_is_a_loosening() -> None:
    """The zone held EVERY street line; the new place default names the front alone, and the zone,
    which never named a street, takes it."""
    zones = {"R5": {}, "MU": {BEHIND: True}}
    got = diff_of([place(zones=zones)], [place(defaults=FRONT, zones=zones)])
    assert not got.one_way and "MU" in got.both_ways[CITY]
    # A zone that names its own street is not moved by the default.
    zones["MU"][STREET] = "EAGLE CREEK RD"
    assert CITY in diff_of([place(zones=zones)], [place(defaults=FRONT, zones=zones)]).one_way


@pytest.mark.parametrize("street", [None, "every", "EAGLE CREEK RD"])
def test_holding_every_street_or_a_named_one_moves_the_court_so_is_both_ways(street: str | None) -> None:
    held = {BEHIND: True, **({STREET: street} if street else {})}
    assert "red" in reached(diff_of([place()], [place(defaults=held)])).lots
    assert "red" in reached(diff_of([place(defaults=FRONT)], [place(defaults=held)])).lots


def test_a_value_with_conditions_and_a_capped_one_count_as_both_ways(monkeypatch: pytest.MonkeyPatch) -> None:
    for held in (value(BEHIND, True, only_when=("corner_lot",)), value(BEHIND, True, preempts="always")):
        got = diff_of([place()], [place(defaults={**FRONT, BEHIND: held})])
        assert not got.one_way and "a value with conditions" in got.both_ways[CITY]
    monkeypatch.setattr(caps, "caps_for", lambda layer, zone: {BEHIND: ("some_fact",)} if zone == "(defaults)" else {})
    assert not diff_of([place()], [place(defaults=FRONT)]).one_way


UNSIGNED = {k: value(k, v, status="encoded") for k, v in FRONT.items()}


def test_an_unsigned_value_is_one_way_where_the_zone_was_unsigned_already() -> None:
    """The colour reads every value as if signed; most places' values are not signed yet."""
    assert CITY in diff_of([place()], [place(defaults=UNSIGNED)]).one_way  # the zone lacks its required numbers


def test_an_edit_that_changes_whether_the_zones_rules_bind_is_both_ways() -> None:
    signed = {f: value(f, 40 if "height" in f else 5) for f in REQUIRED_FIELDS if f != "quadplex_allowed"}
    signed["quadplex_allowed"] = value("quadplex_allowed", True)
    zones = {"R5": signed}
    assert CITY in diff_of([place(zones=zones)], [place(defaults=FRONT, zones=zones)]).one_way
    got = diff_of([place(zones=zones)], [place(defaults=UNSIGNED, zones=zones)])
    assert not got.one_way and "trusted to" in got.both_ways[CITY]


def test_a_change_of_citation_alone_is_no_loosening_on_a_declared_field_and_both_ways_elsewhere() -> None:
    cited = {**FRONT, BEHIND: value(BEHIND, True, quote="a#L9")}
    assert diff_of([place(defaults=FRONT)], [place(defaults=cited)]).one_way
    got = diff_of([place(defaults={"setback_front_ft": 20})],
                  [place(defaults={"setback_front_ft": value("setback_front_ft", 20, quote="a#L9")})])
    assert got.both_ways == {CITY: "no direction is declared for setback_front_ft"}


def test_a_new_zone_and_a_new_place_are_both_ways() -> None:
    got = diff_of([place()], [place(zones={"R5": {}, "R7": FRONT}), place(TOWN)])
    assert not got.one_way and (CITY, "R7") in got.zones and TOWN in got.places
    assert "other" in reached(got).lots


def test_anything_else_changed_about_the_place_is_both_ways() -> None:
    assert not diff_of([place()], [place(defaults=FRONT, large_city=True)]).one_way
    # A reading ledger is nobody's rule.
    assert diff_of([place()], [place(defaults=FRONT, crossrefs={"x": "read"})]).one_way


# --- the places an edit travels to ----------------------------------------------------------


def test_a_countys_default_is_judged_in_every_zone_of_every_city_under_it() -> None:
    county = [place(COUNTY, zones={}), place(COUNTY, defaults=FRONT, zones={})]
    got = reached(diff_of([county[0], place()], [county[1], place()]))
    assert got.left == {f"place:{COUNTY}": {"red", "other"}}
    strict = place(zones={"R5": {BEHIND: True}})
    got = diff_of([county[0], strict], [county[1], strict])
    assert not got.one_way and f"{CITY} R5" in got.both_ways[COUNTY]


def _incorporating(target: str = "R5", **held: Any) -> Zone:
    from flats.rules.model import Incorporation

    signed = {"status": "verified", "reviewer": "s", "reviewed": date(2026, 12, 1)}
    return Zone(zone="MU", values=values(**held), like=Incorporation(
        zone=target, prov=value(BAN, True).prov, **signed))


def test_a_zone_that_incorporates_a_tightened_one_is_judged_on_what_it_comes_to() -> None:
    def city(r5: dict[str, Any], **mu: Any) -> Layer:
        base = place(zones={"R5": r5})
        return base.model_copy(update={"zones": {**base.zones, "MU": _incorporating(**mu)}})

    got = diff_of([city({})], [city(FRONT)])
    assert set(got.one_way) == {(CITY, "R5"), (CITY, "MU")}
    got = diff_of([city({"setback_front_ft": 20})], [city({"setback_front_ft": 10})])
    assert set(got.both_ways) == {(CITY, "R5"), (CITY, "MU")}


def test_a_place_that_reads_its_pockets_under_the_changed_place_goes_the_same_way() -> None:
    pocket = {"zone_rulings": {"R-5": {"outcome": "pocket", "note": "county land", "of": TOWN}}}
    city = place(**pocket)
    got = reached(diff_of([city, place(TOWN)], [city, place(TOWN, defaults=FRONT)]))
    assert got.left == {f"place:{TOWN}": {"other"}, f"place:{CITY}": {"red"}}
    # The named place loosens: the one that names it is both ways, its own tightening edit notwithstanding.
    after = place(defaults=FRONT, **pocket)
    got = diff_of([city, place(TOWN, defaults=FRONT)], [after, place(TOWN)])
    assert not got.one_way and "counts as both ways" in got.both_ways[CITY]


def test_a_place_that_names_the_changed_one_any_other_way_is_both_ways() -> None:
    city = place(ingest={"definitions": TOWN})
    got = diff_of([city, place(TOWN)], [city, place(TOWN, defaults=FRONT)])
    assert set(got.one_way) == {TOWN} and "more than its pockets" in got.both_ways[CITY]


# --- when the direction is unknown ----------------------------------------------------------


def test_a_probe_that_could_not_read_direction_leaves_nobody_out() -> None:
    before, after = probed(place()), probed(place(defaults=FRONT))
    before["layers"][CITY].pop("one_way")
    got = reached(built_diff(before, after))
    assert "red" in got.lots and got.notes["places"][CITY]["both_ways"] == oneway.UNREAD


def test_the_declarations_name_every_function_that_reads_their_fields() -> None:
    """A failure here means the screen reads a declared field somewhere new (or no longer where it
    did). The scope tool already counts its edits as both ways; read the code, settle the
    direction again, then update ``Group.readers``."""
    root = Path(oneway.__file__).resolve().parents[1]
    sources = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") for p in root.rglob("*.py")}
    assert oneway.lapsed(sources) == {}


def test_a_new_reader_of_a_declared_field_lapses_its_declaration() -> None:
    group = oneway.Group("g", ("some_field",), frozenset({"a.py:reads"}), lambda a, b: True, "why")
    source = 'KEY = "some_field"\n\ndef reads(r):\n    return r.get(KEY)\n'
    assert oneway.lapsed({"a.py": source}, [group]) == {}
    new = {"a.py": source, "b.py": "from flats import a\n\nclass C:\n    def also(self, r):\n        return r.get(a.KEY)\n"}
    assert "b.py:C.also" in oneway.lapsed(new, [group])["g"]
    assert "no longer read by a.py:reads" in oneway.lapsed({"a.py": 'KEY = "some_field"\n'}, [group])["g"]
    assert not diff_of([place()], [place(defaults=FRONT)], groups=[]).one_way


def test_this_tool_is_not_the_screen() -> None:
    assert "ingest/oneway.py" in trace.TOOLING


# --- the sample, and catching a wrong direction ----------------------------------------------


def test_the_control_holds_lots_every_edit_left_out() -> None:
    left = {"place:big": {f"B{i}" for i in range(5000)}, "zone:small:R5": {f"S{i}" for i in range(150)}}
    known = set().union(*left.values()) - {"S0"}
    got = oneway.control(left, ["B1", "OUTSIDE"], known, size=1000, seed=1)
    assert not set(got) & {"B1", "OUTSIDE", "S0"}
    assert sum(t.startswith("S") for t in got) == 100 and 960 <= sum(t.startswith("B") for t in got) <= 975
    assert got == oneway.control(left, ["B1", "OUTSIDE"], known, size=1000, seed=1)
    assert oneway.control({}, ["B1"], known) == []


def _scoped(tmp_path: Path, declared: bool = False) -> tuple[Path, Path, pd.DataFrame]:
    lots = lots_of(*((f"L{i}", CITY, "R5", "red") for i in range(6)), ("Y", CITY, "R5", "yellow"))
    got = reached(diff_of([place()], [place(defaults=FRONT)]), lots)
    out = tmp_path / "scope"
    control = oneway.control(got.left, [], got.left_out, size=4)
    said = reach.write_scope(out, lots, got, control, base="a", new="b", declared=declared)
    assert said["one_way_left_out"] == 6 and said["scope"] == 1
    base = tmp_path / "base"
    base.mkdir()
    rows = [{"TLID": t, "design": "pod", "colour": c, "triage": "unknown", "if_signed": "yellow", "reasons": "FIRE"}
            for t, c in zip(lots["TLID"], lots["colour"])]
    pd.DataFrame(rows).to_parquet(base / "lots.parquet", index=False)
    return out, base, pd.DataFrame(rows)


def test_the_outputs_say_how_many_were_left_out_and_why(tmp_path: Path) -> None:
    out, _, _ = _scoped(tmp_path)
    detail = json.loads((out / "reach.json").read_text(encoding="utf-8"))
    assert detail["one_way"] == {"left_out": 6, "control_from_left_out": 6, "by_change": {f"place:{CITY}": 6}}
    assert detail["notes"]["places"][CITY]["red_left_out"] == 6
    assert "red,control,control:one_way" in (out / "scope.csv").read_text(encoding="utf-8")
    assert set((out / reach.ONE_WAY_FILE).read_text(encoding="utf-8").split()) <= set(
        (out / "scan.txt").read_text(encoding="utf-8").split())


@pytest.mark.parametrize("declared", [False, True])
@pytest.mark.parametrize("change, code", [
    ({"reasons": "FIRE COURT"}, 0),  # the new rule shows in the working: what the edit was for
    ({"triage": "yellow"}, 0),  # the as-signed answer, which an unsigned value moves on its own
    ({"triage": "red", "if_signed": "red"}, 0),  # a RED made redder
    ({"colour": "yellow"}, 2),  # the direction was wrong
    ({"if_signed": "green"}, 2),
])
def test_a_wrong_direction_fails_the_check_and_a_new_reason_does_not(
        tmp_path: Path, declared: bool, change: dict[str, str], code: int, capsys) -> None:
    out, base, rows = _scoped(tmp_path, declared)
    moved = (out / reach.ONE_WAY_FILE).read_text(encoding="utf-8").split()[0]
    for column, now in change.items():
        rows.loc[rows["TLID"] == moved, column] = now
    partial = tmp_path / "partial"
    partial.mkdir()
    rows.to_parquet(partial / "lots.parquet", index=False)
    assert reach.main(["check", "--scope", str(out), "--base", str(base), "--partial", str(partial)]) == code
    assert ("ONE-WAY MISS" in capsys.readouterr().out) == bool(code)


def test_a_red_left_out_is_not_woken_and_a_both_ways_edit_wakes_it() -> None:
    asleep = sleep.Asleep(sleeping=frozenset({"red"}), on_hold=frozenset())
    skipped, counts = asleep.skipped(reached(diff_of([place()], [place(defaults=FRONT)])).lots)
    assert skipped == {"red": sleep.SLEEPING} and counts["woke"] == 0
    skipped, counts = asleep.skipped(reached(diff_of([place(defaults=FRONT)], [place()])).lots)
    assert not skipped and counts["woke"] == 1
