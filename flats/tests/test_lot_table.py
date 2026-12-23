"""``flats.ingest.lot_table`` -- a release stops on a lot table older than its rules (FOLLOWUPS 356).

The table of 2026-12-02 said "city not encoded" for 2,536 Forest Grove and
Molalla lots three weeks after both were encoded. The check puts the table's
own facts through the rules in hand: every reading has to come back the same.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pd = pytest.importorskip("pandas")
pytest.importorskip("pyarrow")

from flats.ingest import assign as az  # noqa: E402
from flats.ingest import lot_table as lt  # noqa: E402
from flats.ingest.sources import load_pipeline  # noqa: E402
from flats.rules.loader import load_rules  # noqa: E402

FOREST_GROVE = "or/washington/forest-grove"
PORTLAND = "or/multnomah/portland"
HAPPY_VALLEY = "or/clackamas/happy-valley"
CLACKAMAS = "or/clackamas/_unincorporated"


@pytest.fixture(scope="module")
def rules() -> dict[str, Any]:
    return {"layers": load_rules(), "pipeline": load_pipeline()}


def lot(tlid: str, county: str, city: str | None, raw: str | None, **read: Any) -> dict[str, Any]:
    row = {"county": county, "tlid": tlid, "juris_city": city, "zone_raw": raw, "inside_ugb": True,
           "jurisdiction": None, "zone": raw, "rules_layer": None, "gate": None}
    return {**row, **read}


def current() -> list[dict[str, Any]]:
    return [
        lot("1N1E01AA  -00100", "multnomah", "PORTLAND", "R5", jurisdiction=PORTLAND),
        # Portland's lowercase suffix comes off; the map's own spelling is kept.
        lot("1N1E01AA  -00200", "multnomah", "PORTLAND", "R5h", jurisdiction=PORTLAND, zone="R5"),
        lot("1N1E01AA  -00300", "multnomah", "PORTLAND", None, jurisdiction=PORTLAND, gate="NO_ZONE"),
        # Barlow keeps its own growth boundary, not Metro's: outside Metro's line it has no rules, it is not outside.
        lot("31E01AA00300", "clackamas", "BARLOW", None, inside_ugb=False, gate="JURISDICTION_NOT_ENCODED"),
        # A pocket: county zoning on Happy Valley's map, screened under the county.
        lot("12E01AA00100", "clackamas", "HAPPY VALLEY", "RRFF5", jurisdiction=HAPPY_VALLEY, rules_layer=CLACKAMAS),
        lot("1N401AA00100", "washington", "FOREST GROVE", "R-7", jurisdiction=FOREST_GROVE),
    ]


def test_a_table_todays_rules_would_write_passes(rules: dict[str, Any]) -> None:
    assert lt.differences(pd.DataFrame(current()), **rules) == []


def test_a_city_encoded_since_the_table_was_written_is_named(rules: dict[str, Any]) -> None:
    rows = current()
    rows[-1].update(jurisdiction=None, zone=None, zone_raw=None, gate="JURISDICTION_NOT_ENCODED")
    (found,) = lt.differences(pd.DataFrame([*rows, {**rows[-1], "tlid": "1N401AA00200"}]), **rules)
    assert (found.what, found.table, found.rules, found.lots) == ("place", None, FOREST_GROVE, 2)


def test_a_table_newer_than_the_rules_is_no_better(rules: dict[str, Any]) -> None:
    older = {k: v for k, v in rules["layers"].items() if k != FOREST_GROVE}
    (found,) = lt.differences(pd.DataFrame(current()), layers=older, pipeline=rules["pipeline"])
    assert (found.what, found.table, found.rules) == ("place", FOREST_GROVE, None)


@pytest.mark.parametrize(
    ("which", "change", "what"),
    [
        (0, {"zone": None, "gate": "ZONE_NOT_ENCODED"}, "zone"),  # a zone encoded since
        (1, {"zone": "R7"}, "zone"),
        (0, {"gate": "JURISDICTION_OFF"}, "gate"),  # a city switched on since
        (4, {"zone": None, "rules_layer": None, "gate": "ZONE_POCKET"}, "rules_layer"),
    ],
)
def test_a_zone_or_a_gate_the_rules_have_moved_is_named(rules: dict[str, Any], which: int, change: dict[str, Any], what: str) -> None:
    rows = current()
    rows[which].update(change)
    (found,) = lt.differences(pd.DataFrame(rows), **rules)
    assert found.what == what and found.lots == 1


def test_the_boundary_ruling_is_assigns_to_apply(rules: dict[str, Any]) -> None:
    """A table from before the boundary beat city limits still says None there; assign rules it, so it is not stale."""
    rows = current()
    rows[0].update(inside_ugb=False)
    assert lt.differences(pd.DataFrame(rows), **rules) == []


def test_a_lot_named_by_hand_is_read_by_its_own_zone(rules: dict[str, Any]) -> None:
    layer_id, tlid, zone = next(
        (k, t, z.zone) for k, layer in sorted(rules["layers"].items()) for t, z in sorted(layer.lot_zones.items())
    )
    county = layer_id.split("/")[1]
    city = (rules["layers"][layer_id].ingest.get("juris_city_codes") or [None])[0]
    row = lot(tlid, county, city, "QQ9", jurisdiction=layer_id, zone=zone)
    assert lt.differences(pd.DataFrame([row]), **rules) == []
    (found,) = lt.differences(pd.DataFrame([{**row, "zone": None, "gate": "ZONE_NOT_ENCODED"}]), **rules)
    assert (found.what, found.rules) == ("zone", zone)


def test_the_release_stops_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = current()
    rows[-1].update(jurisdiction=None, zone=None, zone_raw=None, gate="JURISDICTION_NOT_ENCODED")
    normalized = tmp_path / "normalized"
    normalized.mkdir()
    pd.DataFrame(rows).to_parquet(normalized / "lots.parquet", index=False)
    out = tmp_path / "out"
    with pytest.raises(lt.StaleLotTable, match=f"{FOREST_GROVE}: place is none in the table"):
        az.main(["--normalized", str(normalized), "--bridge", str(tmp_path / "bridge"), "--out", str(out)])
    assert not out.exists()

    pd.DataFrame(current()).to_parquet(normalized / "lots.parquet", index=False)
    assert lt.main(["--normalized", str(normalized)]) == 0
    assert "6 lots" in capsys.readouterr().out


def test_a_table_missing_a_column_is_not_waved_through(tmp_path: Path) -> None:
    pd.DataFrame(current()).drop(columns=["juris_city"]).to_parquet(tmp_path / "lots.parquet", index=False)
    with pytest.raises(lt.StaleLotTable, match="has no juris_city"):
        lt.require_current(tmp_path)
