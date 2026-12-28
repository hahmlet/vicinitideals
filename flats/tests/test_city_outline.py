"""The city's current lot outlines against ours (FOLLOWUPS 562)."""

from __future__ import annotations

import json

import pytest
from shapely.affinity import translate
from shapely.geometry import box

from flats.ingest import city_outline as co
from flats.ingest.lot_map import FLAG, HOLD_COLUMNS, held

pd = pytest.importorskip("pandas")
SHIFT = (3.6, -2.2)


def fabric(n: int = 30) -> dict:
    return {f"L{i:03d}": box(100 * i, 0, 100 * i + 50, 100) for i in range(n)}


def city_of(ours: dict) -> dict:
    return {t: translate(s, -SHIFT[0], -SHIFT[1]) for t, s in ours.items()}


def moved(ours: dict, now: dict):
    frame = pd.DataFrame({"county": "multnomah", "TLID": list(ours), "geom": list(ours.values())})
    return co.moved(frame, city_of(now))


def test_a_shift_between_the_grids_is_no_change() -> None:
    assert moved(fabric(), fabric()).empty


def test_cut_gone_and_grown_lots_are_told_apart() -> None:
    now = fabric()
    now["L001"] = box(100, 10, 150, 100)  # ten feet taken along the front
    now["L002"] = box(200, -5, 250, 100)
    now["L003"] = box(300, 0.4, 350, 100)  # under half a foot: the drawing
    del now["L004"]
    got = moved(fabric(), now).set_index("TLID")
    assert got["kind"].to_dict() == {"L001": "cut", "L002": "grew", "L004": "gone"}
    assert got.at["L001", "lost_sqft"] == 500


def test_a_new_number_on_the_same_ground_is_not_gone() -> None:
    ours, now = fabric(), fabric()
    now["N900"] = now.pop("L004")
    got = moved(ours, now)
    assert list(got["kind"]) == ["renumbered"] and list(got["now"]) == ["N900"]


def test_too_few_lots_to_measure_the_shift_stops() -> None:
    with pytest.raises(SystemExit, match="shift"):
        moved(fabric(5), fabric(5))


def test_an_answer_cut_short_stops() -> None:
    with pytest.raises(SystemExit, match="cut its answer short"):
        co.fetch(["1S2E08DB  -04800"], lambda _: {"features": [], "exceededTransferLimit": True})


def test_only_the_lot_number_is_asked_for() -> None:
    seen: list = []
    outer, hole = [[0, 0], [0, 9], [9, 9], [9, 0], [0, 0]], [[2, 2], [4, 2], [4, 4], [2, 4], [2, 2]]

    def post(data):
        seen.append(data)
        return {"features": [{"attributes": {"TLID": "1S2E08DB  -04800"}, "geometry": {"rings": [outer, hole]}}]}

    assert co.fetch(["1S2E08DB  -04800"], post)["1S2E08DB  -04800"].area == 81 - 4
    assert seen[0]["outFields"] == "TLID"


def test_the_list_holds_a_cut_lot_and_never_a_red(tmp_path) -> None:
    now = fabric()
    now["L001"] = now["L003"] = box(100, 10, 150, 100)
    now["L002"] = box(200, -5, 250, 100)
    path = tmp_path / "c.csv"
    path.write_text(co.dump(moved(fabric(), now), "2026-12-27"), encoding="utf-8")
    readings, day = co.load(path)
    row = dict.fromkeys(HOLD_COLUMNS, "")
    frame = pd.DataFrame([{**row, "TLID": t, "colour": c, "triage": c, "if_signed": c, "flags": "[]"}
                          for t, c in (("L001", "green"), ("L002", "green"), ("L003", "red"))])
    out, lots = held(frame, readings, {}, day)
    assert lots == {"L001": "cut"} and list(out["colour"]) == ["yellow", "green", "red"]
    flag = json.loads(out.at[0, "flags"])[0]
    assert flag["code"] == FLAG and "2026-12-27" in flag["source"]


def test_a_lot_measured_again_on_the_new_outline_is_let_go(tmp_path) -> None:
    now = fabric()
    now["L001"] = box(100, 10, 150, 100)
    now["L002"] = box(200, 10, 250, 100)
    path = tmp_path / "c.csv"
    path.write_text(co.dump(moved(fabric(), now), "2026-12-27"), encoding="utf-8")
    readings, _ = co.load(path)
    frame = pd.DataFrame({"TLID": ["L001", "L002"], "lot_sqft": [4500.4, 5000.0]})
    assert [t for _, t in co.still_old(readings, frame)] == ["L002"]


def test_the_four_lots_a_person_found_are_on_the_list() -> None:
    cut = {t for (_, t), r in co.load()[0].items() if r["kind"] == "cut"}
    assert {"1S2E08DB  -04800", "1S2E08DB  -04900", "1S2E17CB  -17100", "1S3E07AC  -04000"} <= cut
