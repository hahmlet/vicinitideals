"""A lot made by a middle housing land division holds one home (FOLLOWUPS 670)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest

from flats.ingest import middle_parcels as mp

SE_115TH = "1S2E10AB  -02601"  # 2643 SE 115th Ave, Portland: partition plat 2026-002
DOCS = Path(mp.__file__).resolve().parents[1] / "provenance" / "docs"


def _frame(**colours: str) -> pd.DataFrame:
    rows = [
        {"TLID": t, "design": "pod", "colour": c, "triage": c, "if_signed": c, "reasons": "", "if_signed_reasons": "", "flags": "[]", "binds": "[]"}
        for t, c in colours.items()
    ]
    return pd.DataFrame(rows)


def test_2643_se_115th_goes_red_on_the_real_list():
    frame, red, held = mp.run(_frame(**{SE_115TH: "green"}), mp.load())
    assert (red, held, frame.at[0, "colour"], frame.at[0, "reasons"]) == ([SE_115TH], [], "red", mp.RED_REASON)
    bind = json.loads(frame.at[0, "binds"])[0]
    assert bind["check"] == mp.CHECK and "PN2026-002, recorded 2026-01-29" in bind["source"] and "2025-040752" in bind["source"]


def test_each_status_does_what_it_says_and_a_red_lot_is_left_alone():
    parcels = [mp.Parcel("A", mp.ONE_HOME, "P1"), mp.Parcel("B", mp.UNCLEAR, "P2"), mp.Parcel("C", mp.ORDINARY, "P3"),
               mp.Parcel("D", mp.ONE_HOME, "P1"), mp.Parcel("E", mp.UNCLEAR, "", "", "2025-1", "", "signed"), mp.Parcel("F", mp.ONE_HOME, "P1")]
    before = _frame(A="yellow", B="green", C="green", D="red", E="red", F="green", G="green")
    frame, red, held = mp.run(before, parcels)
    assert (red, held) == (["A", "F"], ["B"])
    assert list(frame["colour"]) == ["red", "yellow", "green", "red", "red", "red", "green"]
    assert list(frame["reasons"]) == [mp.RED_REASON, mp.UNREAD, "", "", "", mp.RED_REASON, ""]
    flag = json.loads(frame.at[1, "flags"])[0]
    assert flag["code"] == mp.UNREAD_FLAG and "may hold one home only" in flag["source"]


def test_the_list_holds_the_lots_read_and_refuses_a_bad_row(tmp_path):
    status = {p.tlid: p.status for p in mp.load()}
    assert all(status[t] == mp.ONE_HOME for t in ("1S2E09AA  -04800", "1S2E10AC  -05301", SE_115TH))
    assert all(status[t] == mp.UNCLEAR for t in ("1S2E18CB  -04400", "1N1E14CB  -19100", "1S111CB07400", "1S111CB07500"))
    assert status["1S2E09DD  -00802"] == mp.ORDINARY
    # The roll still shows 19,176 sq ft here under the old number, all of it outside the plat.
    assert "1S2E08AC  -05400" not in status
    assert all(p.note for p in mp.load() if p.status == mp.ORDINARY and not p.case)
    for rows in ("A,one_home,P,,,,\nA,ordinary,P,,,,", "A,maybe,P,,,,", "A,one_home,,,,,"):
        (tmp_path / "x.csv").write_text(",".join(mp.FIELDS) + "\n" + rows + "\n", encoding="utf-8")
        with pytest.raises(ValueError, match="x.csv"):
            mp.load(tmp_path / "x.csv")


@pytest.mark.parametrize("cite", sorted(mp.BARS.values()))
def test_the_code_that_bars_a_second_home_says_so(cite: str):
    path, first, last = re.fullmatch(r"(.+)#L(\d+)-L(\d+)", cite).groups()
    words = " ".join((DOCS / path).read_text(encoding="utf-8").splitlines()[int(first) - 1 : int(last)]).lower()
    assert re.search(r"(one|single|1)\b.{0,40}(dwelling|unit)", words), words


FINAL, PLAIN = "FP_MHP - Middle Housing Partition", "LDP - Land Division Partition"


@pytest.mark.parametrize(("cases", "filed", "name", "want"), [
    ([(FINAL, "Plat Recorded", "2025-05-01")], None, "", mp.ONE_HOME),
    ([(FINAL, "City Approved", "2025-05-01")], "2026-01-29", "", mp.ONE_HOME),
    ([(FINAL, "City Approved", "2025-05-01")], None, "", mp.UNCLEAR),
    # Its plat is older than the middle housing case: the lot is not split yet.
    ([(PLAIN, "Final", "2022-02-01"), (FINAL, "In Review", "2026-05-01")], "2023-04-13", "", mp.ORDINARY),
    ([("MLDP - Middle Housing Partition", "Approved", "2026-05-01")], None, "", None),
    ([(FINAL, "Withdrawn", "2025-05-01")], "2026-01-29", "", mp.UNCLEAR),
    ([(PLAIN, "Final", "2022-02-01")], "2023-04-13", "", mp.ORDINARY),
    ([], "2023-04-13", "", mp.UNCLEAR),
    ([], "2023-04-13", "Hazel Woods Middle Housing", mp.ONE_HOME),
    ([], None, "", None),
])
def test_kind_tells_a_middle_housing_plat_from_an_ordinary_one(cases, filed, name, want):
    assert mp.kind(cases, filed, bars=True, name=name) == want


def test_where_only_the_state_says_one_home_it_is_not_red():
    assert mp.kind([(FINAL, "Plat Recorded", "2025-05-01")], None, bars=False) == mp.UNCLEAR


def test_the_ground_a_plat_left_out_is_not_on_it():
    assert [mp.on_plat(s) for s in (1.0, 0.5, 0.07, 0.0)] == [mp.ONE_HOME, mp.UNCLEAR, None, None]


def test_a_plat_is_old_by_its_date_its_number_or_its_houses():
    assert [mp.recent(*x) for x in (("PN2026-002", ""), ("PN2019-002", ""), ("PL1338-029", ""), ("PL1300-001", ""), ("PL1338-029", "2021-05-01"), ("", ""))] \
        == [True, False, True, False, False, True]
    assert mp.title("HAZEL WOODS MIDDLE HOUSING, LOT 3, ACRES 0.05") == "HAZEL WOODS MIDDLE HOUSING"
    assert mp.title("ACRES 1.20") == ""
    roll = [("OLD", 1950)] * 3 + [("NEW", 2024)] * 9 + [("MIXED", 1990)] * 3 + [("MIXED", 2024)] * 2 + [("2019-004 PARTITION PLAT", 0), ("2022-026 PARTITION PLAT", 2021)]
    assert mp.old_titles(roll) == {"OLD", "2019-004 PARTITION PLAT"}


def test_a_green_lot_the_list_does_not_hold_is_asked_for():
    found = {t: mp.Parcel(t, s, "P") for t, s in (("A", mp.ONE_HOME), ("B", mp.UNCLEAR), ("C", mp.ONE_HOME), ("D", mp.UNCLEAR))}
    have = [mp.Parcel("B", mp.ORDINARY, "P"), mp.Parcel("C", mp.UNCLEAR, "P")]
    assert [p.tlid for p in mp.unread({"A", "B", "C"}, found, have)] == ["A", "C"]
