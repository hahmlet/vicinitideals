"""The owner of record is asked before a lot is called public or common land (FOLLOWUPS 397).

rulings.yaml 2026-12-23-owner-of-record-before-red: a private owner and a real
value take a roll's or an outline's RED away, never further than the scan; an
association's lot, or a public body's bare one, is held YELLOW.
"""

from __future__ import annotations

import csv
import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

pd = pytest.importorskip("pandas")

from flats.geom import owner_record, roll  # noqa: E402
from flats.geom.owner_record import HOUSING, OUTLINE, SCREEN, Record  # noqa: E402
from flats.ingest import assign as az  # noqa: E402
from flats.ingest import institutional as step  # noqa: E402
from flats.ingest import owner_holds, splice  # noqa: E402
from flats.score.screen import HOUSING_AUTHORITY_LAND  # noqa: E402

pytestmark = pytest.mark.unit

ZERO = {"LANDVAL": 0.0, "BLDGVAL": 0.0, "TOTALVAL": 0.0, "ASSESSVAL": 0.0}
WORTH = {"LANDVAL": 90_000.0, "BLDGVAL": 250_000.0, "TOTALVAL": 340_000.0, "ASSESSVAL": 300_000.0}
W = "washington"
HOME = Record("private", 400_000, True, 5000, "101")


def rules(**records: Record) -> owner_record.Rules:
    return dataclasses.replace(owner_record.load_rules(), records={(W, t): r for t, r in records.items()})


def answer(category: str, record: Record, tlid: str = "1S101AA01100") -> str | None:
    return owner_record.lift(category, W, tlid, rules(**{tlid: record}))


# --- the list -------------------------------------------------------------------


def test_the_list_holds_no_name_and_no_address() -> None:
    with (owner_record.CONFIG.parent / "owner_records.csv").open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
    assert tuple(reader.fieldnames or ()) == owner_record.FIELDS
    assert len(rows) > 5000
    assert {r["kind"] for r in rows} <= set(owner_record.LISTED)
    assert {r["address"] for r in rows} <= {"", "yes"}
    assert all(r["value"].isdigit() and r["area_sqft"].isdigit() for r in rows)
    assert all(r["class"] == "" or (len(r["class"]) <= 4 and r["class"].isalnum()) for r in rows)
    assert {r["county"] for r in rows} == {"multnomah", "clackamas", W}
    assert not any(None in r for r in rows)


@pytest.mark.parametrize(
    "county, tlid, category, expected",
    [
        # Read on the layer 2026-12-23: homes our roll copy still values at $0.
        ("clackamas", "21E12CD06100", "roll_no_address", SCREEN),
        (W, "1N331AC15100", "roll_no_address", SCREEN),
        # A unit's code on an ordinary lot number, and a real condominium tract.
        ("multnomah", "1S1E10CD  -04900", "roll_condo_common", SCREEN),
        ("multnomah", "1N2E33BD  -80002", "roll_condo_common", None),
        # Housing authority land the roll calls public.
        ("clackamas", "11E25CD07900", "roll_public_land", HOUSING),
        # A lot the layer does not hold keeps its answer.
        ("multnomah", "1N1E34BC  -02300", "roll_condo_common", None),
    ],
)
def test_lots_read_on_the_layer(county: str, tlid: str, category: str, expected: str | None) -> None:
    assert owner_record.lift(category, county, tlid, owner_record.load_rules()) == expected


# --- the owner's kind --------------------------------------------------------------


@pytest.mark.parametrize(
    "name, kind",
    [
        ("HOMES ASSOCIATION OF CEDAR HILLS", "association"),
        ("ARBOR LAKES HOMEOWNERS ASSN", "association"),
        ("PORTLAND CITY OF", "public"),
        ("CITY OF OREGON CITY", "public"),
        ("PROSPER PORTLAND", "public"),
        ("HAPPY VALLEY URBAN RENEWAL AGENCY", "public"),
        ("HOUSING AUTHORITY OF CLACKAMAS COUNTY", "housing_authority"),
        ("HOME FORWARD", "housing_authority"),
        ("PORTLAND GENERAL ELECTRIC CO", "utility"),
        ("LUMEN TECHNOLOGIES INC", "utility"),
        ("UNION PACIFIC RAILROAD CO", "railroad"),
        ("OAK LODGE WATER SERVICES", "public_utility"),
        ("SCHOOL DISTRICT NO 1", "public_school"),
        ("MT HOOD COMMUNITY COLLEGE", "public_school"),
        ("OREGON HEALTH & SCIENCE UNIVERSITY", "public_school"),
        ("THE REED INSTITUTE", "school"),
        ("LEWIS & CLARK COLLEGE", "school"),
        ("CENTRAL CATHOLIC HIGH SCHOOL PORTLA", "school"),
        ("EMANUEL HOSPITAL", "hospital"),
        ("KAISER FOUNDATION HEALTH PLAN OF TH", "hospital"),
        # A landlord, a street, a surname, a club, a subdivision: no institution's land.
        ("COLLEGE STREET PROPERTIES LLC", "institution"),
        ("SEMINARY,ANTHONY D", "institution"),
        ("SPRINT JOHN", "institution"),
        ("GENERAL ELECTRIC CO", "institution"),
        ("COLUMBIA GORGE MODEL RAILROAD CLUB", "institution"),
        ("PORTLAND ANIMAL HOSPITAL LLC", "institution"),
        ("JACKSON SCHOOL HOA", "association"),
        ("EAST MULTNOMAH SOIL & WATER CONSERVATION DIST", "public"),
        ("CARPENTERS LOCAL ASSN", "institution"),
        ("FIRST BAPTIST CHURCH", "institution"),
        ("A BUILDER LLC", "private"),
        ("", "unknown"),
        ("PROPERTY OWNER", "unknown"),
    ],
)
def test_kinds(name: str, kind: str) -> None:
    assert owner_record.kind_of(name, owner_record.load_rules()) == kind


def test_a_retired_parcel_has_an_unknown_owner() -> None:
    assert owner_record.kind_of("A BUILDER LLC", owner_record.load_rules(), "LOT 4 CANCEL INTO SOME CONDOS") == "unknown"


# --- the RED taken away --------------------------------------------------------------


@pytest.mark.parametrize("category", ["roll_public_land", "roll_public_owner", "roll_no_address", "roll_condo_common"])
def test_a_private_valued_lot_is_screened(category: str) -> None:
    assert answer(category, HOME) == SCREEN


@pytest.mark.parametrize("category", ["roll_tract", "roll_open_space", "roll_common_area", "roll_substation", "hospital", "rail", "airport", "marina", "municipal", "mall"])
def test_the_other_reds_stand(category: str) -> None:
    assert answer(category, HOME) is None


@pytest.mark.parametrize("category", ["school", "park"])
def test_an_outline_over_a_home_is_scanned_and_held(category: str) -> None:
    assert answer(category, HOME) == OUTLINE
    assert answer(category, dataclasses.replace(HOME, code="201")) is None, "a school may lease a shop building"
    assert answer(category, dataclasses.replace(HOME, code="")) is None


@pytest.mark.parametrize("kind", ["public", "association"])
def test_only_a_private_owner_lifts(kind: str) -> None:
    for category in ("roll_public_land", "roll_no_address", "school"):
        assert answer(category, dataclasses.replace(HOME, kind=kind)) is None


def test_a_record_with_no_worth_changes_nothing() -> None:
    assert answer("roll_no_address", dataclasses.replace(HOME, value=0)) is None
    assert answer("roll_no_address", dataclasses.replace(HOME, value=12_500, address=False)) is None, "$2.5 a sq ft: a strip"
    assert answer("roll_no_address", dataclasses.replace(HOME, value=25_000, address=False)) == SCREEN
    assert answer("roll_no_address", dataclasses.replace(HOME, value=25_000, address=False, area=0)) is None


def test_a_lot_the_layer_lacks_changes_nothing() -> None:
    assert owner_record.lift("roll_no_address", W, "1S101AA01100", rules()) is None
    assert owner_record.not_private({"county": W, "tlid": "1S101AA01100", "PROP_CODE": "100"}, rules()) is None


@pytest.mark.parametrize("tlid", ["1S101AA80100", "1S101AA90001", "1S101AA -TR A"])
def test_a_tract_number_is_never_lifted(tlid: str) -> None:
    assert answer("roll_no_address", HOME, tlid) is None


def test_condominium_ground_needs_a_condominium_lot_number() -> None:
    assert answer("roll_condo_common", HOME, "1S1E10CD  -04900") == SCREEN
    assert answer("roll_condo_common", HOME, "1S1E10CD  -70000") is None


def test_a_housing_authority_lot_is_held_whatever_it_is_worth() -> None:
    record = Record("housing_authority", 0, False, 5000, "940")
    for category in ("roll_public_land", "roll_public_owner", "school", "park"):
        assert answer(category, record) == HOUSING
    assert answer("rail", record) is None


# --- a lot nothing else made RED ---------------------------------------------------------


def held(record: Record, **row: Any) -> str | None:
    lot = {"county": W, "tlid": "T", "PROP_CODE": "100", "BLDGSQFT": 0.0, **ZERO, **row}
    got = owner_record.not_private(lot, rules(T=record))
    return got[0] if got else None


def test_an_association_is_held_built_or_bare() -> None:
    record = Record("association", 0, True, 9000, "100")
    assert held(record) == "association"
    assert held(record, PROP_CODE="101", BLDGSQFT=3000.0, **WORTH) == "association"


def test_a_public_lot_is_held_built_or_bare() -> None:
    record = Record("public", 0, True, 9000, "100")
    assert held(record) == "public"
    assert held(record, PROP_CODE="940") == "public"
    assert held(record, PROP_CODE="941") == "public", "nothing shows whether its building is in use (Steph 2026-12-24)"
    assert held(record, PROP_CODE="201", BLDGSQFT=3000.0) == "public"
    assert held(record, PROP_CODE="101", BLDGSQFT=1500.0, **WORTH) == "public", "a house the public body owns"
    assert held(record, PROP_CODE="100", BLDGSQFT=3000.0) == "public", "a vacant class is bare whatever the building area says"


def test_a_housing_authority_lot_is_held_built_or_bare() -> None:
    record = Record("housing_authority", 0, True, 9000, "100")
    assert held(record) == "housing_authority"
    assert held(record, PROP_CODE="941") == "housing_authority"
    assert held(record, PROP_CODE="701", BLDGSQFT=9000.0, **WORTH) == "housing_authority"


def test_the_hold_says_what_was_seen() -> None:
    said = {}
    for code, sqft in (("940", 0.0), ("941", 5000.0)):
        lot = {"county": W, "tlid": "T", **ZERO, "PROP_CODE": code, "BLDGSQFT": sqft}
        said[code] = owner_record.not_private(lot, rules(T=Record("public", 0, True, 9000, "")))[1]
    assert "no building on it" in said["940"]
    assert "whether that building is in use" in said["941"]


def test_a_private_owner_is_never_held() -> None:
    assert held(HOME) is None


# --- a school's, hospital's, utility's or railroad's lot (FOLLOWUPS 506) --------------------

M = "multnomah"
PORTLAND = "or/multnomah/portland"


def owned(kind: str, **row: Any) -> tuple[bool, str | None]:
    """Whether the lot is a campus (RED), and the kind that holds it YELLOW."""
    lot = {"county": M, "jurisdiction": PORTLAND, "zone": "R5", "tlid": "T", "PROP_CODE": "101", "BLDGSQFT": 1600.0, **WORTH, **row}
    fixed = dataclasses.replace(owner_record.load_rules(), records={(str(lot["county"]), "T"): Record(kind, 340_000, True, 5000, "")})
    got = owner_record.not_private(lot, fixed)
    return owner_record.campus(lot, fixed) is not None, got[0] if got else None


@pytest.mark.parametrize("kind", ["school", "hospital", "utility", "railroad"])
def test_an_institutions_ordinary_lot_stays_screened(kind: str) -> None:
    assert owned(kind) == (False, None), "a taxed house on an ordinary street"
    assert owned(kind, PROP_CODE="100", BLDGSQFT=0.0) == (False, None), "taxed bare land"
    assert owned(kind, ASSESSVAL=0.0) == (False, kind), "an untaxed house: used for the institution's work"
    assert owned(kind, ASSESSVAL=None) == (False, kind), "a tax the roll does not carry is not shown"
    assert owned(kind, PROP_CODE="201") == (False, kind), "a taxed building that is no home"
    assert owned(kind, PROP_CODE="003", **ZERO) == (False, kind), "land the state values"
    assert owned(kind, zone="CI1") == (False, kind), "taxed, but in a campus zone"


def test_a_county_that_never_shows_an_untaxed_lot_shows_nothing() -> None:
    clackamas = {"county": "clackamas", "jurisdiction": "or/clackamas/gladstone"}
    assert owned("school", **clackamas) == (False, "school")
    assert owned("private", **clackamas) == (False, None)


@pytest.mark.parametrize("kind", ["public_school", "public_utility"])
def test_a_public_bodys_school_or_water_lot_is_never_let_off(kind: str) -> None:
    assert owned(kind) == (False, kind)
    assert owned(kind, PROP_CODE="211", ASSESSVAL=0.0) == (False, kind)


def test_a_public_lot_whose_building_nothing_measured_is_held_in_multnomah() -> None:
    # A water tank on its hill: an improved class, untaxed, no building on the
    # roll (1S1E20AD  -03700 and three more, FOLLOWUPS 506).
    tank = {"PROP_CODE": "211", "BLDGSQFT": 0.0, "ASSESSVAL": 0.0}
    assert owned("public", **tank) == (False, "public")
    assert owned("public", **{**tank, "BLDGSQFT": None}) == (False, "public")
    assert owned("private", **tank) == (False, None)


def test_only_untaxed_school_and_hospital_land_in_a_campus_zone_is_red() -> None:
    for kind in ("school", "hospital", "public_school"):
        assert owned(kind, zone="CI1", ASSESSVAL=0.0)[0]
        assert not owned(kind, ASSESSVAL=0.0)[0]
        assert not owned(kind, zone="CI1", jurisdiction="or/multnomah/gresham", ASSESSVAL=0.0)[0]
    for kind in ("utility", "railroad", "public_utility", "public", "association", "private"):
        assert not owned(kind, zone="CI1", ASSESSVAL=0.0)[0]


def test_churches_and_charities_are_on_no_list() -> None:
    config = owner_record.load_rules()
    for name in ("FIRST BAPTIST CHURCH", "PORTLAND RESCUE MISSION", "PROUD GROUND", "SALVATION ARMY", "CASCADIA BEHAVIORAL HEALTHCARE INC"):
        assert owner_record.kind_of(name, config) not in owner_record.INSTITUTIONS
    assert set(config.institutions) == set(owner_record.INSTITUTIONS)


@pytest.mark.parametrize(
    "tlid, row, expected",
    [
        # Read by a person before release: a college's untaxed building on its campus.
        ("1S1E13BC  -00500", {"zone": "CI1", "PROP_CODE": "200", "BLDGSQFT": 0.0, "ASSESSVAL": 0.0}, "red"),
        ("1S1E24CA  -09900", {"zone": "R5", "ASSESSVAL": 0.0}, "held"),
        ("1S1E27CD  -01700", {"zone": "R10", "ASSESSVAL": 354_790.0}, None),
        ("1S1E01CA  -14900", {"zone": "R5", "PROP_CODE": "211", "ASSESSVAL": 0.0}, "held"),
    ],
)
def test_lots_an_institution_owns(tlid: str, row: dict[str, Any], expected: str | None) -> None:
    lot = {"county": M, "jurisdiction": PORTLAND, "tlid": tlid, "PROP_CODE": "101", "BLDGSQFT": 1600.0, **WORTH, **row}
    config = owner_record.load_rules()
    got = "red" if owner_record.campus(lot, config) else "held" if owner_record.not_private(lot, config) else None
    assert got == expected


# --- the reading step, the splice and assign ------------------------------------------------


@pytest.fixture
def records(monkeypatch: pytest.MonkeyPatch) -> Any:
    def use(**by_tlid: Record) -> None:
        fixed = rules(**by_tlid)
        monkeypatch.setattr(owner_record, "load_rules", lambda *_a, **_k: fixed)

    return use


def _file(folder: Path, rows: list[tuple[str, str, str]]) -> Path:
    folder.mkdir(parents=True)
    frame = pd.DataFrame(
        [{"county": c, "TLID": t, "category": k, "share": 1.0, "source": "osm:way/1", "name": None, "whole_tlid": True} for c, t, k in rows]
    )
    frame.to_parquet(folder / step.INSTITUTIONAL, index=False)
    return folder


def test_the_bridge_scans_a_lifted_lot_and_only_that(tmp_path: Path, records: Any) -> None:
    records(HOME=HOME, CITY=Record("public", 0, False, 5000, "940"))
    path = _file(tmp_path / "i", [(W, "HOME", "park"), (W, "CITY", "park"), (W, "NONE", "school")])
    assert step.skip_tlids(path) == {"CITY", "NONE"}
    assert set(step.by_lot(path)) == {(W, "CITY"), (W, "NONE")}
    assert {k: v[0] for k, v in step.lifted(path).items()} == {(W, "HOME"): OUTLINE}


def test_a_parcel_number_two_counties_share_is_no_longer_whole(tmp_path: Path, records: Any) -> None:
    records(SAME=HOME)
    path = _file(tmp_path / "i", [(W, "SAME", "park"), ("clackamas", "SAME", "park")])
    assert step.skip_tlids(path) == set(), "the lifted lot must be scanned"


def test_a_splice_keeps_the_outline_a_record_lifts(tmp_path: Path, records: Any) -> None:
    records(HOME=HOME)
    base, partial = _file(tmp_path / "base", [(W, "HOME", "park")]), _file(tmp_path / "part", [(W, "OTHER", "park")])
    (tmp_path / "out").mkdir()
    merged = splice._merge_readings(base, partial, {"OTHER"}, tmp_path / "out")
    assert set(step.read_file(merged)["TLID"]) == {"HOME", "OTHER"}
    assert (W, "HOME") in step.lifted(merged), "without its row the lot would lose its YELLOW hold"


GREEN = {"design": "d1", "triage": "green", "if_signed": "green", "colour": "green", "reasons": ""}


def _assign(tmp_path: Path, lots: list[dict[str, Any]], measured: list[dict[str, Any]], institutional: Path | None = None) -> tuple[Any, Any]:
    bridge, normalized = tmp_path / "bridge", tmp_path / "normalized"
    # A zone with the fast split into for-sale lots: a GREEN in a zone nobody has read is held (FOLLOWUPS 614).
    splits = {"layer_id": "or/washington/beaverton", "zone": "RMB"}
    bridge.mkdir()
    normalized.mkdir()
    pd.DataFrame([{**{c: None for c in az.ROW_COLUMNS}, **splits, **GREEN, **r} for r in measured]).to_parquet(bridge / "lots.parquet", index=False)
    (bridge / "meta.json").write_text("{}", encoding="utf-8")
    base = {"county": W, "jurisdiction": "or/a", "zone": "R5", "zone_raw": "R5", "area_sqft": 5000.0, "gate": None, "site_address": "1 MAIN ST"}
    pd.DataFrame([{**base, **WORTH, "BLDGSQFT": 0.0, "PROP_CODE": "100", **r} for r in lots]).to_parquet(normalized / "lots.parquet", index=False)
    meta = az.assign(normalized, bridge, tmp_path / "out", institutional=institutional)
    return pd.read_parquet(tmp_path / "out" / "lots.parquet").set_index("TLID"), meta["assign"]


def test_assign_screens_a_lifted_lot_and_holds_what_the_record_doubts(tmp_path: Path, records: Any) -> None:
    records(
        STALE=HOME, YARD=HOME, TIGHT=HOME,
        POOL=Record("association", 300_000, True, 5000, "100"),
        BARE=Record("public", 0, False, 5000, "100"),
        HALL=Record("public", 0, True, 5000, "941"),
        HA=Record("housing_authority", 0, False, 5000, "940"),
        FLATS=Record("housing_authority", 900_000, True, 5000, "701"),
        AGENCY=Record("public", 90_000, True, 5000, "940"),
    )
    bare = {"PROP_CODE": "000", "site_address": None, **ZERO}
    lots = [
        {"tlid": "STALE", **bare}, {"tlid": "LEFTOVER", **bare}, {"tlid": "YARD"}, {"tlid": "TIGHT"}, {"tlid": "POOL"},
        {"tlid": "BARE"}, {"tlid": "HALL", "PROP_CODE": "941"}, {"tlid": "HA", "PROP_CODE": "940", **ZERO},
        {"tlid": "AGENCY", "PROP_CODE": "940", **ZERO}, {"tlid": "HOUSE"},
        {"tlid": "FLATS", "PROP_CODE": "701", "BLDGSQFT": 9000.0},
    ]
    measured = [{"TLID": x["tlid"]} for x in lots if x["tlid"] not in ("TIGHT", "HA")]
    measured += [{"TLID": "TIGHT", "triage": "red", "if_signed": "red", "colour": "red"}]
    measured += [{"TLID": "HA", "triage": "yellow", "if_signed": "yellow", "colour": "yellow", "reasons": HOUSING_AUTHORITY_LAND}]
    path = _file(tmp_path / "i", [(W, "YARD", "park"), (W, "TIGHT", "school")])
    by, meta = _assign(tmp_path, lots, measured, path)

    assert by.loc["STALE"]["colour"] == "green", "screened: the scan's own answer"
    assert by.loc["LEFTOVER"]["colour"] == "red" and by.loc["AGENCY"]["colour"] == "red"
    assert by.loc["TIGHT"]["colour"] == "red", "a lifted lot the scan makes RED stays RED"
    for tlid, reason, flag in (
        ("YARD", owner_record.OUTLINE_OWNER_DISAGREE, owner_record.OUTLINE_FLAG),
        ("POOL", owner_record.OWNER_NOT_PRIVATE, owner_record.NOT_PRIVATE_FLAG),
        ("BARE", owner_record.OWNER_NOT_PRIVATE, owner_record.NOT_PRIVATE_FLAG),
        ("HALL", owner_record.OWNER_NOT_PRIVATE, owner_record.NOT_PRIVATE_FLAG),
    ):
        assert (by.loc[tlid]["colour"], by.loc[tlid]["reasons"]) == ("yellow", reason)
        assert json.loads(by.loc[tlid]["flags"])[0]["code"] == flag
    assert "public park" in by.loc["YARD"]["flags"]
    assert by.loc["HA"]["colour"] == "yellow" and by.loc["HA"]["reasons"].split(",").count(HOUSING_AUTHORITY_LAND) == 1
    assert (by.loc["FLATS"]["colour"], by.loc["FLATS"]["reasons"]) == ("yellow", HOUSING_AUTHORITY_LAND)
    assert by.loc["HOUSE"]["colour"] == "green"
    assert meta["owner_lifted_lots"] == ["HA", "STALE", "TIGHT", "YARD"]
    assert "owner of record: 4 lots" in (tmp_path / "out" / "summary.md").read_text(encoding="utf-8")


def test_assign_reads_what_an_institution_owns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    owners = {"CAMPUS": "school", "WARD": "hospital", "CLASS": "school", "RENTAL": "school", "YARD": "utility", "TIGHT": "school"}
    fixed = dataclasses.replace(owner_record.load_rules(), records={(M, t): Record(k, 340_000, True, 5000, "") for t, k in owners.items()})
    monkeypatch.setattr(owner_record, "load_rules", lambda *_a, **_k: fixed)
    base = {"county": M, "jurisdiction": PORTLAND, "zone": "R5", "PROP_CODE": "101", "BLDGSQFT": 1600.0}
    lots = [
        {"tlid": "CAMPUS", **base, "zone": "CI1", "ASSESSVAL": 0.0}, {"tlid": "WARD", **base, "zone": "CI2", "ASSESSVAL": 0.0},
        {"tlid": "CLASS", **base, "ASSESSVAL": 0.0}, {"tlid": "RENTAL", **base}, {"tlid": "YARD", **base, "PROP_CODE": "301"},
        {"tlid": "TIGHT", **base, "ASSESSVAL": 0.0},
    ]
    red = {"triage": "red", "if_signed": "red", "colour": "red"}
    by, _meta = _assign(tmp_path, lots, [{"TLID": x["tlid"], **(red if x["tlid"] == "TIGHT" else {})} for x in lots])
    for tlid, words in (("CAMPUS", "a school, college or university campus"), ("WARD", "a hospital")):
        assert (by.loc[tlid]["colour"], by.loc[tlid]["reasons"]) == ("red", "INSTITUTIONAL_USE")
        assert words in by.loc[tlid]["binds"] and "a campus zone" in by.loc[tlid]["binds"]
    for tlid in ("CLASS", "YARD"):
        assert (by.loc[tlid]["colour"], by.loc[tlid]["reasons"]) == ("yellow", owner_record.INSTITUTION_OWNS_LOT)
        assert json.loads(by.loc[tlid]["flags"])[0]["code"] == owner_record.INSTITUTION_FLAG
    assert by.loc["RENTAL"]["colour"] == "green"
    assert by.loc["TIGHT"]["colour"] == "red" and "INSTITUTION" not in str(by.loc["TIGHT"]["reasons"])


def test_the_common_land_holds_are_not_weakened(tmp_path: Path, records: Any) -> None:
    # FOLLOWUPS 389's hold and its lots named RED stand, whatever a record says.
    records(OLD=HOME, **{"1N118DA11300": HOME})
    by, _meta = _assign(
        tmp_path, [{"tlid": "OLD", **ZERO}, {"tlid": "1N118DA11300", **ZERO}], [{"TLID": "OLD"}, {"TLID": "1N118DA11300"}]
    )
    assert (by.loc["OLD"]["colour"], by.loc["OLD"]["reasons"]) == ("yellow", "MAY_BE_COMMON_LAND")
    assert by.loc["1N118DA11300"]["colour"] == "red"


def test_the_names_agree() -> None:
    assert owner_record.HOUSING_AUTHORITY_LAND == HOUSING_AUTHORITY_LAND
    assert set(owner_holds.FLAGS) == {"OUTLINE_OWNER_DISAGREE", "OWNER_NOT_PRIVATE", "INSTITUTION_OWNS_LOT", HOUSING_AUTHORITY_LAND, owner_record.LOT_IN_INSTITUTION_SITE}
    tiers = {roll.PREFIX + t.key for t in roll.load_rules().tiers}
    assert {c for c in owner_record.load_rules().screened | owner_record.load_rules().housing if c.startswith(roll.PREFIX)} <= tiers


# --- the script that draws the list ------------------------------------------------------------


def test_the_script_drops_names_and_keeps_only_rows_of_use() -> None:
    from scripts import flats_owner_records as draw

    def rec(tlid: str, owner: str, value: float, addr: str = "1 MAIN ST") -> dict[str, Any]:
        return {"TLID": tlid, "COUNTY": "W", "OWNER1": owner, "LEGAL_DESC": "", "SITEADDR": addr, "TOTALVAL1": value}

    r = owner_record.load_rules()
    seen = draw.gather(
        [
            rec("STALE", "A PERSON", 9e5), rec("HOUSE", "A PERSON", 9e5), rec("CITY", "TUALATIN CITY OF", 0),
            rec("TWO", "A PERSON", 9e5), rec("TWO", "TUALATIN CITY OF", 0), rec("ZERO", "A PERSON", 0),
            {**rec("ELSEWHERE", "A PERSON", 1), "COUNTY": "Y"},
        ],
        r,
    )
    assert seen[W, "TWO"][0] == "unknown", "two records that disagree"
    lots = [
        {"county": W, "tlid": t, "area_sqft": 5000.0, "PROP_CODE": "000", "site_address": None, **ZERO}
        for t in ("STALE", "CITY", "TWO", "ZERO", "ABSENT")
    ] + [{"county": W, "tlid": "HOUSE", "area_sqft": 5000.0, "PROP_CODE": "101", "site_address": "1 MAIN ST", **WORTH}]
    got = draw.rows(lots, seen, [], r, roll.load_rules())
    assert [(x["tlid"], x["kind"]) for x in got] == [("CITY", "public"), ("STALE", "private")]
    assert all(set(x) == set(owner_record.FIELDS) for x in got) and "A PERSON" not in str(got)


# --- a lot inside its owner's own land use site (FOLLOWUPS 609) ----------------------------------


HOUSE = {"county": M, "jurisdiction": PORTLAND, "zone": "R10", "PROP_CODE": "101", "BLDGSQFT": 1600.0, **WORTH}


@pytest.mark.parametrize("tlid", ["1S1E27CA  -01200", "1S1E27CA  -01300", "1S1E27CA  -01400", "1S1E27CD  -01700", "1S1E27CD  -00100", "1N2E26DC  -07100"])
def test_a_taxed_house_inside_its_schools_own_site_is_held(tlid: str) -> None:
    # Five houses a college owns beside its campus, and one of a church's with a
    # school: taxed, ordinary, GREEN until a person read the city's case map.
    why = owner_record.case_site({**HOUSE, "tlid": tlid}, owner_record.load_rules())
    assert why and "case map" in why and "need a review" in why


def test_a_lot_outside_its_owners_site_or_owned_by_somebody_else_is_not_held() -> None:
    config = owner_record.load_rules()
    # A college's house and a hospital foundation's outside any such site; a
    # commercial zone, where a school needs no conditional use.
    for tlid in ("1S1E27CD  -01100", "1S2E03DB  -13100"):
        assert owner_record.case_site({**HOUSE, "tlid": tlid}, config) is None
    assert owner_record.case_site({**HOUSE, "tlid": "1S1E27CA  -01200", "zone": "CM1"}, config) is None
    assert owner_record.case_site({**HOUSE, "tlid": "1S1E27CA  -01200", "county": "washington"}, config) is None


def test_a_churchs_own_site_is_held_only_where_a_school_is_in_it() -> None:
    config = owner_record.load_rules()
    sites = config.case_sites
    assert "church" not in sites.held and {"school", "hospital", "church_school"} == set(sites.held)
    church = [t for (_c, t), (kind, _case) in sites.lots.items() if kind == "church"]
    assert church and all(owner_record.case_site({**HOUSE, "tlid": t}, config) is None for t in church)


def test_the_case_site_list_names_nobody() -> None:
    import csv

    with (owner_record.CONFIG.parent / "case_site_lots.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert set(rows[0]) == set(owner_record.CASE_FIELDS)
    for row in rows:
        assert row["site"] in owner_record.CASE_KINDS and int(row["lots"]) >= 2 and float(row["share"]) > 0.5
        assert not set(row["case"].split()) & {"CHURCH", "COLLEGE", "SCHOOL"}, row


def test_assign_holds_a_green_lot_inside_its_owners_site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = owner_record.load_rules()
    sites = dataclasses.replace(config.case_sites, lots={(M, "IN"): ("school", "PR 1"), (M, "RED"): ("school", "PR 1"), (M, "CH"): ("church", "PR 2")})
    monkeypatch.setattr(owner_record, "load_rules", lambda *_a, **_k: dataclasses.replace(config, records={}, case_sites=sites))
    red = {"triage": "red", "if_signed": "red", "colour": "red"}
    lots = [{**HOUSE, "zone": "R5", "tlid": t} for t in ("IN", "RED", "CH", "NEXT DOOR")]
    by, _meta = _assign(tmp_path, lots, [{"TLID": x["tlid"], **(red if x["tlid"] == "RED" else {})} for x in lots])
    assert (by.loc["IN"]["colour"], by.loc["IN"]["reasons"]) == ("yellow", owner_record.LOT_IN_INSTITUTION_SITE)
    assert json.loads(by.loc["IN"]["flags"])[0]["code"] == owner_record.SITE_FLAG
    assert by.loc["CH"]["colour"] == by.loc["NEXT DOOR"]["colour"] == "green"
    assert by.loc["RED"]["colour"] == "red" and "SITE" not in str(by.loc["RED"]["reasons"])


def test_the_script_tells_an_owners_own_site_from_one_drawn_over_it() -> None:
    from scripts import flats_case_sites as draw

    college, other = draw.words("LEWIS & CLARK COLLEGE"), draw.words("SMITH, A")
    assert college == draw.words("LEWIS AND CLARK COLLEGE") != other
    own = [("MAIN", college, 90_000.0), ("HOUSE", college, 9_000.0), ("HOME", other, 9_000.0)]
    assert draw.site("HOUSE", "school", own, frozenset()) == ("school", 2, 0.92)
    assert draw.site("HOME", "school", own, frozenset()) is None, "a private home drawn inside the campus"
    assert draw.site("HOUSE", "school", [("HOUSE", college, 9_000.0), ("BIG", other, 90_000.0), ("LOT", college, 5_000.0)], frozenset()) is None
    assert draw.site("HOUSE", "school", [("HOUSE", college, 9_000.0)], frozenset()) is None, "its own case, one lot"
    assert draw.site("HOUSE", "church", own, frozenset()) == ("church", 2, 0.92)
    assert draw.site("HOUSE", "church", own, frozenset({"MAIN"})) == ("church_school", 2, 0.92)
    rows = draw.rows({"HOUSE": "school", "HOME": "church"}, {"HOUSE": [("PR 1", own)], "HOME": [("PR 1", own)]}, frozenset())
    assert rows == [{"county": M, "tlid": "HOUSE", "site": "school", "case": "PR 1", "lots": 2, "share": 0.92}]
