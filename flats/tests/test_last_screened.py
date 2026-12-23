"""Each lot of a spliced bridge says which run's code last screened it (FOLLOWUPS 339)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from flats.ingest import last_screened as ls
from flats.ingest.splice import splice
from flats.tests.test_splice import ALL_RED, bridge


def _day(n: int) -> str:
    return f"2026-12-{n:02d}T00:00:00+00:00"


@pytest.fixture
def chain(tmp_path: Path) -> Path:
    """rel1 full, rel2 screens W1 and W2, rel3 screens W1: the folders as 137 lays them out."""
    full = bridge(tmp_path / "rel1" / "new", ALL_RED, finished_at=_day(1))
    (tmp_path / "rel1" / "versions.txt").write_text("RV=1 SV=2 CV=" + "a1" * 20 + "\n", encoding="utf-8")
    two = bridge(tmp_path / "rel2" / "new", {"W1": "green", "W2": "yellow"}, tlids=["W1", "W2"], finished_at=_day(2))
    three = bridge(tmp_path / "rel3" / "new", {"W1": "yellow"}, tlids=["W1"], finished_at=_day(3))
    splice(full, two, tmp_path / "s2", change="b2b2b2b2: rel2 scoped")
    splice(tmp_path / "s2", three, tmp_path / "s3", change="c3c3c3c3: rel3 scoped")
    return tmp_path


def _said(bridge_dir: Path) -> dict[str, tuple[str, str, str]]:
    t = ls.read(bridge_dir)
    assert list(t.columns) == list(ls.COLUMNS) and t["TLID"].is_unique
    return {r.TLID: (r.release, r.commit, r.screened_at) for r in t.itertuples()}


def test_a_splice_says_which_run_screened_each_lot(chain: Path) -> None:
    want = {
        "W1": ("rel3", "c3c3c3c3", _day(3)),
        "W2": ("rel2", "b2b2b2b2", _day(2)),
        "T1": ("rel1", "a1" * 20, _day(1)),
        "G1": ("rel1", "a1" * 20, _day(1)),
    }
    assert (chain / "s3" / ls.FILE).is_file()
    assert _said(chain / "s3") == want
    # A bridge spliced before the file existed is answered the same from its lineage.
    (chain / "s3" / ls.FILE).unlink()
    assert _said(chain / "s3") == want
    assert ls.main(["write", "--bridge", str(chain / "s3")]) == 0
    assert _said(chain / "s3") == want


def test_a_splice_onto_a_bridge_without_the_file_still_knows_the_carried_lots(chain: Path) -> None:
    (chain / "s2" / ls.FILE).unlink()
    splice(chain / "s2", chain / "rel3" / "new", chain / "again", change="c3c3c3c3: rel3 scoped")
    assert _said(chain / "again") == _said(chain / "s3")


def test_a_run_that_is_gone_leaves_its_lots_unknown_not_older(chain: Path) -> None:
    """rel2 screened W2; with rel2's folder gone, saying rel1 did would be a guess."""
    (chain / "s3" / ls.FILE).unlink()
    shutil.rmtree(chain / "rel2")
    said = _said(chain / "s3")
    assert said["W1"][0] == "rel3"
    assert {said[t] for t in ("W2", "T1", "G1")} == {(ls.UNKNOWN, "", "")}


def test_the_rows_and_the_meta_are_what_they_were(chain: Path) -> None:
    """The mark is a file of its own: nothing that reads the bridge sees it."""
    rows = pd.read_parquet(chain / "s3" / "lots.parquet")
    assert list(rows.columns) == ["TLID", "jurisdiction", "zone", "design", "triage", "if_signed"]
    assert "last_screened" not in json.dumps(json.loads((chain / "s3" / "meta.json").read_text(encoding="utf-8")))


def test_a_list_is_split_into_the_baselines_own_and_the_carried(chain: Path) -> None:
    got = ls.split(["W1", "w-2", "G1", "", "Z9"], chain / "s3")
    assert got.screened == ("W1",) and got.baseline == ("rel3",)
    assert got.carried == ("w-2", "G1") and got.carried_from == {"rel2": 1, "rel1": 1}
    assert got.absent == ("Z9",)
    # A small scan on top of a big one: the big one counts too when it is named.
    assert ls.split(["W1", "W2", "G1"], chain / "s3", also=["b2b2b2b2ffff"]).screened == ("W1", "W2")
    assert ls.split(["W1", "W2", "G1"], chain / "s3", also=["rel2"]).carried == ("G1",)
    with pytest.raises(ValueError, match="no such run"):
        ls.split(["W1"], chain / "s3", also=["rel9"])


def test_an_unknown_lot_is_carried(chain: Path) -> None:
    (chain / "s3" / ls.FILE).unlink()
    shutil.rmtree(chain / "rel2")
    got = ls.split(["W1", "W2"], chain / "s3", also=["rel1"])
    assert got.carried == ("W2",) and got.carried_from == {ls.UNKNOWN: 1}


def test_a_full_run_screened_every_lot_itself(chain: Path) -> None:
    assert {r[0] for r in _said(chain / "rel1" / "new").values()} == {"rel1"}
    assert ls.split(["W1", "G1"], chain / "rel1" / "new").carried == ()


def test_the_command_writes_both_lists(chain: Path, capsys: pytest.CaptureFixture[str]) -> None:
    asked = chain / "mine.txt"
    asked.write_text("W1\nT1\n", encoding="utf-8")
    assert ls.main(["split", "--bridge", str(chain / "s3"), "--tlids", str(asked), "--out", str(chain / "mine")]) == 0
    assert (chain / "mine.screened.txt").read_text(encoding="utf-8") == "W1\n"
    assert (chain / "mine.carried.txt").read_text(encoding="utf-8") == "T1\n"
    assert "1 carried from older runs {'rel1': 1}" in capsys.readouterr().out
