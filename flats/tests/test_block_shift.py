"""A block drawn off the ground is found from its houses, and its new GREENs wait for a person (FOLLOWUPS 662)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pandas as pd
import pytest
from shapely.affinity import translate
from shapely.geometry import box, mapping

from flats.ingest import block_shift, map_shift
from scripts import flats_map_shift as finder

pytestmark = pytest.mark.unit

#: The county draws block A's lines 10 ft west of the true ones, and block B's right. A street lies between.
OFF = {"1N1E07AA": -10.0, "1N1E07BB": 0.0}


def _block(name: str, at: float) -> tuple[dict[str, object], list[object]]:
    """Two rows of eight 50 by 100 ft lots back to back, a 34 ft house 8 ft from each true side line."""
    lots, houses = {}, []
    for n in range(16):
        x, y = at + 50 * (n % 8), 100.0 * (n // 8)
        lots[f"{name}  -{n + 1:03d}00"] = translate(box(x, y, x + 50, y + 100), OFF[name])
        houses.append(box(x + 8, y + 30, x + 42, y + 70))
    return lots, houses


def _town() -> tuple[dict[str, object], list[object]]:
    lots, houses = _block("1N1E07AA", 0.0)
    more, others = _block("1N1E07BB", 1000.0)
    return {**lots, **more}, [*houses, *others]


def test_a_shifted_block_is_measured_and_proven_and_its_neighbour_is_not() -> None:
    lots, houses = _town()
    got = block_shift.measure(list(lots), lots, houses)
    bad, good = got["1N1E07AA  -00400"], got["1N1E07BB  -00400"]
    assert bad is not None and good is not None
    # The houses must move west onto the lots; the true line lies the other way.
    assert bad.proven and bad.houses == 16 and bad.x == pytest.approx(-10, abs=2.5) and abs(bad.y) <= 1
    assert bad.over_before > 0.9 and bad.over_after == 0
    assert good.feet < 4 and not good.reads and not good.proven
    # Asked alone or with others, a lot gets the same answer.
    assert block_shift.measure(["1N1E07AA  -00400"], lots, houses) == {"1N1E07AA  -00400": bad}


def test_too_few_houses_say_nothing() -> None:
    lots, houses = _block("1N1E07AA", 0.0)
    assert block_shift.measure(list(lots)[:1], lots, houses[:5]) == {"1N1E07AA  -00100": None}
    few = block_shift.measure(list(lots)[:1], lots, houses[:9])["1N1E07AA  -00100"]
    assert few is not None and few.reads and not few.proven


def test_a_neighbours_building_is_over_the_true_line_only_when_it_is_over_once_the_shift_is_out() -> None:
    lots, houses = _block("1N1E07AA", 0.0)
    shift = block_shift.Shift(16, -10.0, 0.0, 1.0, 80, 5, 1.0, 0.0)
    lot = lots["1N1E07AA  -00400"]
    assert block_shift.still_over(lot, houses, shift) == 0
    # A garage 4 ft over the true east line of the lot, which the county draws 10 ft west of it.
    assert block_shift.still_over(lot, [*houses, box(196, 30, 220, 50)], shift) == pytest.approx(4, abs=0.2)


def _files(folder: Path) -> list[str]:
    lots, houses = _town()
    taxlots, footprints = folder / "taxlots.geojson", folder / "footprints.geojsonl.gz"
    lines = [json.dumps({"type": "Feature", "properties": {"TLID": t}, "geometry": mapping(g)}, separators=(",", ":")) for t, g in lots.items()]
    taxlots.write_text('{"type":"FeatureCollection","features":[\n' + ",\n".join(lines) + "\n]}\n", encoding="utf-8")
    with gzip.open(footprints, "wt", encoding="utf-8") as out:
        out.writelines(json.dumps({"p": {"SUBAREA": "METRO"}, "g": mapping(h)}) + "\n" for h in houses)
    return [str(taxlots), str(footprints)]


def _assigned(path: Path, green: list[str]) -> str:
    lots = list(_town()[0])
    pd.DataFrame({"TLID": lots, "colour": ["green" if t in green else "yellow" for t in lots]}).to_parquet(path)
    return str(path)


def test_the_finder_adds_the_new_lots_of_a_shifted_block_and_asks_none_twice(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    files, out = _files(tmp_path), tmp_path / "blocks.csv"
    a4, a5, b4 = "1N1E07AA  -00400", "1N1E07AA  -00500", "1N1E07BB  -00400"
    out.write_text("# kept\n" + ",".join(map_shift.FIELDS) + "\n", encoding="utf-8")
    before, now = _assigned(tmp_path / "before.parquet", [a5]), _assigned(tmp_path / "now.parquet", [a4, a5, b4])
    argv = [now, *files, "--before", before, "--out", str(out), "--seen", "2026-12-31"]
    assert finder.main(argv) == 0
    rows = {b.tlid: b for b in map_shift.load_blocks(out)}
    # The new lot is shifted; that makes the old GREEN of the same map area worth a row; the other area is sound.
    assert set(rows) == {a4, a5} and {b.status for b in rows.values()} == {map_shift.LOOK}
    assert rows[a4].east_ft == pytest.approx(10, abs=2.5) and rows[a4].still_over_ft == 0
    assert out.read_text(encoding="utf-8").startswith("# kept\n") and "2 to look at: " + a4 in capsys.readouterr().out
    # A person's word stands: nothing is measured again.
    out.write_text(out.read_text(encoding="utf-8").replace(",look,", ",outlines,"), encoding="utf-8")
    said = out.read_text(encoding="utf-8")
    assert finder.main([now, *files, "--before", now, "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == said and "0 measured" in capsys.readouterr().out


def test_a_lot_new_in_an_area_known_to_be_shifted_gets_a_row(tmp_path: Path) -> None:
    files, out = _files(tmp_path), tmp_path / "blocks.csv"
    b4 = "1N1E07BB  -00400"
    map_shift_row = map_shift.Block("1N1E07BB  -09900", 14, 9, 0, 2, 50, 0, None, map_shift.READ, "2026-12-31")
    finder.write(out, [map_shift_row])
    now = _assigned(tmp_path / "now.parquet", [b4])
    assert finder.main([now, *files, "--before", now, "--out", str(out)]) == 0
    assert {b.tlid: b.status for b in map_shift.load_blocks(out)} == {b4: map_shift.CLEAR, "1N1E07BB  -09900": map_shift.READ}
