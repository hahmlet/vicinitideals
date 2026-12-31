"""Downloading the county accounts and storing them (FOLLOWUPS 636).

Held here: a layer that answers short stops the download with nothing written; the
file goes into ``flats.county_accounts`` as it was read, replacing what was there; a
file that lost a county's lots is refused; and a dry run leaves the table alone.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.flats import FlatsCountyAccount
from flats.ingest import county_accounts as ca
from scripts import flats_county_accounts as script

ROWS = {
    "multnomah": [{"MAPTAXLOT": f"1S2E08BA  -{n:05d}", "PROPCLASS": "101", "EXEMPTION": "53" if n == 1 else None,
                   "ROLLLAND": 200_000 + n, "ROLLIMP": 0, "SALE_PRICE": None, "SALE_DATE": None, "INST_NUM": None}
                  for n in range(1, 11)],
    "clackamas": [{"TLNO": "21E11AB01401", "LANDCLASS": "101", "LANDVAL": 100_000, "BLDGVAL": 50_000,
                   "SALE_PRICE": 300_000, "DOC_DATE": 1_727_740_800_000, "DOC_NUMBER": "2024-1"}],
    "washington": [{"TLID": "1S118BA00901", "STATECLASS": "101", "LANDVAL": 1, "BLDGVAL": 2, "SALEPRICE": 0,
                    "SALEDATE": None}],
    "extra": [{"COUNTY": "C", "TLID": "21E11AB01401", "PRIMACCNUM": "2", "LANDVAL": 0, "BLDGVAL": 25_000,
               "SALEPRICE": 0, "SALEDATE": None}],
}


def _ask(rows: dict[str, list[dict]], *, short: str = ""):
    """The four layers, answered from ``rows``; ``short`` holds back that layer's last row."""
    of = {f"{layer.url}/query": layer for layer in ca.LAYERS}

    def ask(url: str, params: dict) -> dict:
        layer, held = of[url], rows[of[url].name]
        if params.get("returnCountOnly"):
            return {"count": len(held)}
        if "outStatistics" in params:
            return {"features": [{"attributes": {"MIN": 1, "MAX": len(held)}}]}
        start = int(params["where"].rsplit(">=", 1)[1].split(" ", 1)[0])
        assert set(params["outFields"].split(",")) == set(layer.fields) and params["returnGeometry"] == "false"
        page = held[start - 1:start - 1 + script.PAGE]
        return {"features": [{"attributes": r} for r in (page[:-1] if layer.name == short else page)]}

    return ask


@pytest.fixture
def out(tmp_path: Path) -> Path:
    path = tmp_path / "accounts" / "2026-12-30.csv.gz"
    script.fetch(path, date(2026, 12, 30), _ask(ROWS))
    return path


@pytest.mark.unit
def test_the_download_is_checked_against_each_layer_s_own_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(script, "PAGE", 3)  # the ten Multnomah rows come in four pages
    path = tmp_path / "a.csv.gz"
    report = script.fetch(path, date(2026, 12, 30), _ask(ROWS))
    assert report["layers"] == {"multnomah": 10, "clackamas": 1, "washington": 1, "extra": 1}
    assert report["lots"] == {"multnomah": 10, "clackamas": 1, "washington": 1}
    assert report["more_than_one_account"] == 1 and report["with_a_sale"] == 1
    assert len(script.read_rows(path)) == 12

    gone = tmp_path / "b.csv.gz"
    with pytest.raises(SystemExit, match="extra: the layer holds 1 rows and 0 came back"):
        script.fetch(gone, date(2026, 12, 30), _ask(ROWS, short="extra"))
    renamed = {**ROWS, "clackamas": [{k: v for k, v in ROWS["clackamas"][0].items() if k != "BLDGVAL"}]}
    with pytest.raises(SystemExit, match="BLDGVAL"):
        script.fetch(gone, date(2026, 12, 30), _ask(renamed))
    assert not gone.exists() and not list(tmp_path.glob("*.part"))


async def _held(session: AsyncSession) -> dict[str, FlatsCountyAccount]:
    found = await session.execute(select(FlatsCountyAccount).execution_options(populate_existing=True))
    return {row.tlid: row for row in found.scalars()}


async def test_the_file_replaces_the_table_and_a_dry_run_does_not(session: AsyncSession, out: Path):
    dry = await script.load(settings.database_url, out, dry_run=True)
    assert dry["rolled_back"] is True and await _held(session) == {}
    await session.rollback()

    for _again in range(2):
        report = await script.load(settings.database_url, out)
    assert report["replaced"] == report["lots"] == {"multnomah": 10, "clackamas": 1, "washington": 1}
    held = await _held(session)
    two = held["21E11AB01401"]
    assert (two.land_value, two.building_value, two.accounts) == (Decimal(100_000), Decimal(75_000), 2)
    assert (two.sale_price, two.sale_month, two.sale_deal) == (Decimal(300_000), "2024-10", "2024-1")
    assert held["1S2E08BA  -00001"].exempt is True and held["1S2E08BA  -00002"].exempt is False
    assert held["1S118BA00901"].sale_price is None and held["1S118BA00901"].as_of == date(2026, 12, 30)


async def test_a_file_that_lost_a_county_s_lots_is_refused(session: AsyncSession, out: Path, tmp_path: Path):
    await script.load(settings.database_url, out)
    fewer = tmp_path / "fewer.csv.gz"
    script.fetch(fewer, date(2027, 1, 30), _ask({**ROWS, "multnomah": ROWS["multnomah"][:8]}))
    with pytest.raises(SystemExit, match="far fewer lots"):
        await script.load(settings.database_url, fewer)
    assert len(await _held(session)) == 12
