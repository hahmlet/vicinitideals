"""New homes on the cities' permits (FOLLOWUPS 635): which permits count, which lot
each belongs to, and what the page says. The rows are Portland's and Oregon City's
own, cut to the fields the reader uses."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from flats.ingest import new_homes as nh
from scripts import flats_new_home_permits as job

pytestmark = pytest.mark.unit

DATA = Path(__file__).resolve().parents[2] / "data" / "flats" / "new_homes"


def _ms(day: str) -> float | None:
    return datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp() * 1000 if day else None


def _pdx(**over: Any) -> dict[str, Any]:
    row = {
        "APPLICATION": "2024-073922-000-00-RS", "STATUS": "Final", "TYPE": "Townhouse (3 or more units)",
        "WORK_DESCRIPTION": "New Construction", "HOUSE": "  4391", "DIRECTION": "NE", "PROPSTREET": "PRESCOTT",
        "STREETTYPE": "ST", "STATEIDKEY": "1N2E19BC  16401", "CREATEDATE": "2024-08-01", "ISSUED": "2025-02-01",
        "FINALED": "2026-09-10", "NUMNEWUNITS": 1, "GIS_LOCATION_TYPE": "Property", "DESCRIPTION": "NEW TOWNHOUSE",
        "x": 7_660_000.0, "y": 690_000.0, **over,
    }
    return {**row, **{k: _ms(row[k]) for k in ("CREATEDATE", "ISSUED", "FINALED")}}


def _permit(**over: Any) -> nh.Permit:
    got = nh.portland(_pdx())
    assert got is not None
    return replace(got, **over)


def test_a_portland_row_reads_as_one_finished_home_on_our_lot_number() -> None:
    got = nh.portland(_pdx())
    assert got is not None
    assert (got.permit, got.kind, got.stage, got.homes, got.on) == ("2024-073922", "homes", "built", 1, "2026-09-10")
    assert (got.map_lot, got.address) == ("1N2E19BC  -16401", "4391 NE PRESCOTT ST")
    assert nh.from_row({k: str(v) for k, v in nh.as_row(got).items()}) == got


@pytest.mark.parametrize(
    ("status", "stage"),
    [("Issued", "going_up"), ("Under Inspection", "going_up"), ("Approved to Issue", "applied"), ("Under Review", "applied")],
)
def test_the_city_s_status_is_the_stage(status: str, stage: str) -> None:
    got = nh.portland(_pdx(STATUS=status, FINALED=""))
    assert got is not None and got.stage == stage


@pytest.mark.parametrize(
    "over",
    [
        {"STATUS": "Expired"},  # dropped
        {"APPLICATION": "2024-073922-REV-01-RS"},  # a change to the permit above
        {"DESCRIPTION": "FINALS ONLY FOR EXPIRED PERMIT 02-151234"},  # last looks at an old house
        {"DESCRIPTION": "NEW DETACHED ACCESSORY BUILDING FOR STORAGE"},
        {"CREATEDATE": "2012-05-01"},  # 2012-144528: old paperwork closed late
        {"ISSUED": "1997-05-16"},  # 1997-051080: a pole barn, entered again in 2017
        {"TYPE": "Garage/Carport"},
        {"TYPE": "Assembly", "NUMNEWUNITS": 0, "DESCRIPTION": "NEW PAVILION WITH LIGHTING"},  # 6220 SE 92nd
        {"TYPE": "Business", "NUMNEWUNITS": 0, "DESCRIPTION": "TEMPORARY SHELTER; 20 PODS"},
        {"WORK_DESCRIPTION": "Alteration"},
    ],
)
def test_what_is_no_new_building_is_left_out(over: dict[str, Any]) -> None:
    assert nh.portland(_pdx(**over)) is None


def test_last_looks_at_a_recent_permit_and_a_building_with_a_canopy_stay() -> None:
    assert nh.portland(_pdx(DESCRIPTION="FINALS ONLY FOR 19-123456")) is not None
    got = nh.portland(_pdx(TYPE="Business", NUMNEWUNITS=0, DESCRIPTION="NEW BANK WITH CANOPY"))
    assert got is not None and (got.kind, got.homes) == ("other", None)


@pytest.mark.parametrize(
    ("over", "kind", "homes"),
    [
        ({"NUMNEWUNITS": 9}, "homes", 1),  # each of the row's nine permits says nine
        ({"TYPE": "Duplex/Two Family Dwelling"}, "homes", 2),
        ({"TYPE": "Apartments/Condos (3 or more units)", "NUMNEWUNITS": 41}, "homes", 41),
        ({"TYPE": "Apartments/Condos (3 or more units)", "NUMNEWUNITS": 0, "DESCRIPTION": "NEW 14 UNIT"}, "homes", 14),
        ({"TYPE": "Accessory Dwelling Unit"}, "backyard", 1),
        ({"TYPE": "Single Family Dwelling", "DESCRIPTION": "NEW DETACHED ADU"}, "backyard", 1),
    ],
)
def test_how_many_homes_one_permit_is_for(over: dict[str, Any], kind: str, homes: int) -> None:
    got = nh.portland(_pdx(**over))
    assert got is not None and (got.kind, got.homes) == (kind, homes)


def test_the_newest_revision_says_where_the_home_is() -> None:
    """2023-006174: filed at 8429 NE Eugene, built at 8491 on a lot divided since."""
    first = _pdx(APPLICATION="2023-006174-000-00-RS", HOUSE="8429", PROPSTREET="EUGENE", STATEIDKEY="1N2E28BC  100")
    later = _pdx(APPLICATION="2023-006174-REV-01-RS", HOUSE="8491", PROPSTREET="EUGENE", STATEIDKEY="1N2E28BC  103",
                 CREATEDATE="2025-01-05")
    stale = {**later, "APPLICATION": "2023-006174-DFS-01-RS", "HOUSE": "8450", "CREATEDATE": _ms("2024-01-05")}
    base = nh.portland(first)
    assert base is not None
    (got,) = nh.revised([base], [first, later, stale])
    assert (got.address, got.map_lot) == ("8491 NE EUGENE ST", "1N2E28BC  -00103")
    assert (got.was_address, got.was_lot) == ("8429 NE EUGENE ST", "1N2E28BC  -00100")


def test_oregon_city_s_own_words() -> None:
    row = {"PermitNumber": "B-24-1", "PermitStatus": "Issued", "WorkClass": "New", "Description": "New 12 unit building",
           "MainAddress": "100 MAIN ST", "ApplicationDate": _ms("2024-01-02"), "ISSUEDATE": _ms("2024-06-01"),
           "FinaledDate": None, "x": 1.0, "y": 2.0}
    got = nh.oregon_city(row)
    assert got is not None and (got.stage, got.kind, got.homes, got.on) == ("going_up", "homes", 12, "2024-06-01")
    assert nh.oregon_city({**row, "PermitStatus": "Void"}) is None


OLD, NEW, FAR = (nh.Lot(i, "multnomah", t) for i, t in ((1, "1N2E19BC  -00100"), (2, "1N2E19BC  -16401"), (3, "1S1E01AA  -00200")))


def test_a_permit_with_the_old_lot_s_number_goes_to_the_lot_with_its_address() -> None:
    p = _permit(on_building=False)
    assert nh.settle(p, NEW, [NEW], None) == (NEW, "both")
    assert nh.settle(p, OLD, [NEW], None) == (NEW, "address")
    assert nh.settle(p, OLD, [FAR], None) == (OLD, "number")  # the same address across town is another street
    assert nh.settle(p, OLD, [NEW, FAR], None) == (OLD, "number")
    assert nh.settle(p, None, [], NEW) == (NEW, "place")
    assert nh.settle(p, None, [], None) is None


def test_a_point_on_the_building_beats_the_number_and_one_in_the_lot_does_not() -> None:
    assert nh.settle(_permit(on_building=True), OLD, [], NEW) == (NEW, "place")
    assert nh.settle(_permit(on_building=False), OLD, [], NEW) == (OLD, "number")


def test_somebody_s_reading_moves_or_drops_a_permit() -> None:
    p, q = _permit(permit="a"), _permit(permit="b")
    found = {k: {"number": [OLD], "address": [], "point": []} for k in "ab"}
    reads = {
        "a": {"verdict": "wrong_lot", "to_county": "multnomah", "to_tlid": NEW.tlid},
        "b": {"verdict": "not_new", "to_county": "", "to_tlid": ""},
    }
    lots, how, _ = job.match([p, q], found, reads, {("multnomah", NEW.tlid): NEW})
    assert {k: [x.permit for x in v] for k, v in lots.items()} == {NEW.id: ["a"]}
    assert how["no lot"] == 1


def _note(*permits: nh.Permit) -> tuple[nh.Summary, dict[str, Any]]:
    said = nh.summarise(permits)
    return said, nh.note(said.stage, said.kind, said.parts)


def test_the_note_counts_the_homes_and_says_the_page_is_older() -> None:
    said, note = _note(*(_permit(permit=str(i), finished=f"2026-0{8 + i % 2}-10") for i in range(31)))
    assert (said.stage, said.kind, said.homes, said.on) == ("built", "homes", 31, "2026-09-10")
    assert note["sentences"] == ["Portland's records show 31 new homes finished here, the last in September 2026."]
    assert note["short"] == "New homes built" and "price" in note["older"] and len(note["permits"]) == 31


def test_one_home_going_up_and_one_applied_for_say_so_with_the_date() -> None:
    _, note = _note(
        _permit(permit="1", kind="backyard", stage="applied", applied="2026-09-02", status="Under Review"),
        _permit(permit="2", stage="going_up", issued="2020-03-01", finished=""),
    )
    assert note["sentences"] == [
        "Portland gave the building permit for one new home here in March 2020, and does not show it finished yet.",
        "Somebody applied in September 2026 to build a new backyard home here; Portland has not approved it yet.",
    ]
    assert note["stage"] == "going_up" and note["older"] == ""  # our photos are newer than the permit


def test_an_approved_home_nobody_collected_is_still_only_applied_for() -> None:
    said, note = _note(*(_permit(permit=str(i), stage="applied", status="Approved to Issue") for i in range(9)))
    assert said.stage == "applied" and not nh.takes_the_land(said.stage)
    assert "has approved it but not handed it over" in note["sentences"][0] and note["older"] == ""


def test_a_building_with_no_homes_is_not_called_homes() -> None:
    _, note = _note(_permit(kind="other", homes=None))
    assert note["short"] == "New building built" and "a new building (not homes)" in note["sentences"][0]


def test_an_apartment_house_asked_for_twice_is_counted_once() -> None:
    built = _permit(permit="2021-1", homes=20)
    said, _ = _note(built, replace(built, permit="2020-1", stage="applied"))
    assert [p["stage"] for p in said.parts] == ["built"] and said.homes == 20


def test_the_stored_copy_reads_and_holds_what_was_found() -> None:
    permits = {p.permit: p for p in job.read_copy(job.newest_copy(DATA))}
    reads = job.read_reads(DATA / job.READS_FILE)
    assert len(permits) > 10_000 and set(reads) <= set(permits)
    assert {p.stage for p in permits.values()} == set(nh.STAGES)
    assert {p.kind for p in permits.values()} == set(nh.KINDS)
    assert all(p.on >= nh.SINCE.isoformat() for p in permits.values())
    # The nine at 3051 SE 73rd, and the lots Steph's list was wrong about.
    assert sum(r["to_tlid"] == "1S2E08AC  -05401" for r in reads.values()) == 9
    prescott = [p for p in permits.values() if p.map_lot == "1N2E19BC  -16401"]
    assert prescott and all(p.stage == "built" for p in prescott)


def test_the_copy_holds_nobody_s_name() -> None:
    assert set(nh.COLUMNS) == {
        "city", "permit", "kind", "stage", "homes", "applied", "issued", "finished", "map_lot", "address", "x", "y",
        "on_building", "type", "status", "was_lot", "was_address",
    }
