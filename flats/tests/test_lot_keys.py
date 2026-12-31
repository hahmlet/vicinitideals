"""scripts/flats_lot_keys.py: a hold on a lot the county renumbered must be named, not lost."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("flats_lot_keys", Path(__file__).resolve().parents[2] / "scripts" / "flats_lot_keys.py")
assert SPEC and SPEC.loader
keys = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(keys)


def _outline(tlid, kind, lost=0.0, gained=0.0, now=None):
    return {"TLID": tlid, "kind": kind, "lost_ft": lost, "gained_ft": gained, "now": now}


def _change(tlid, kind, role="", related=""):
    return {"tlid": tlid, "kind": kind, "role": role, "related_tlids": related}


def test_every_county_spelling_is_read():
    said = '"1N2E20DC  -00100": x\n11E25AA01300,1\n1S116DD01600 1N2150000200;"32E05D  01204", 11E25  00121'
    assert keys.tlids(said) == {"1N2E20DC  -00100", "11E25AA01300", "1S116DD01600", "1N2150000200", "32E05D  01204", "11E25  00121"}


def test_a_dead_number_carries_its_heirs_and_a_kept_one_is_redrawn():
    bad = keys.stale(
        [_change("1S101DD01500", "split", "parent", "1S101DD01501|1S101DD01502"),
         _change("1S1E05CD  -06900", "split", "parent", "1S1E05CD  -06900|1S1E05CD  -06901"),
         _change("11E25AA01300", "attr_change")],
        [_outline("1S101DD01500", "gone", 50.0), _outline("1S1E05CD  -06900", "cut", 30.0),
         _outline("11E25AA01400", "renumbered", now="11E25AA01499"), _outline("11E25AA01500", "grew", gained=0.8)],
    )
    assert bad["1S101DD01500"] == ("dead", "split", "1S101DD01501|1S101DD01502")
    assert bad["1S1E05CD  -06900"][0] == "redrawn"
    assert bad["11E25AA01400"] == ("dead", "renumbered", "11E25AA01499")
    assert "11E25AA01300" not in bad  # new owner or value: every list entry still stands
    assert "11E25AA01500" not in bad  # under a foot


def test_a_hold_on_a_dead_lot_is_named(tmp_path):
    f = tmp_path / "reader_holds.yaml"
    f.write_text('lots:\n  "1S101DD01500": {item: 1, why: "x"}\n  "1S101DD09999": {item: 1, why: "x"}\n', encoding="utf-8")
    got = keys.check([f], {"1S101DD01500": ("dead", "split", "1S101DD01501")}, tmp_path)
    assert got == [{"file": "reader_holds.yaml", "tlid": "1S101DD01500", "state": "dead", "kind": "split", "now": "1S101DD01501"}]


def test_a_second_reading_of_other_lines_is_named(tmp_path):
    from flats.ingest.strip_lines import lines_key

    at = tmp_path / "flats" / "config"
    at.mkdir(parents=True)
    (at / "strip_lines.jsonl").write_text(
        "".join(json.dumps({"tlid": t, "was": lines_key("[1]")}) + "\n" for t in ("A", "B", "C")), encoding="utf-8")
    (at / "missed_streets.jsonl").write_text('{"tlid": "A", "kind": "unbuilt"}\n', encoding="utf-8")
    (at / "lane_streets.jsonl").write_text(json.dumps({"tlid": "B", "was": lines_key("[1]")}) + "\n", encoding="utf-8")
    got = keys.unused({"A": "[1]", "B": "[2]"}, tmp_path)
    assert [(r["tlid"], r["state"]) for r in got] == [("B", "unused")] * 2
