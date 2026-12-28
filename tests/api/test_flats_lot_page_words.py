"""No lot page prints one of our code names, file paths or release tags (FOLLOWUPS 581).

Read by hand on 2026-12-28 on run 170: a Fairview lot said "POWER-LINE-APPROVAL's or
POWER-LINE-OVER-PAVING's", a lot under Clackamas County's rules said "Gresham asks for
clear glass", and the lower half of every page showed library paths, the flood map's
column name and the release the lot was drawn in. The page here carries every flag the
register holds at once, open and in its history, and is read as a browser shows it.
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers import ui_flats as ui
from app.models.flats import FlatsFlagInstance, FlatsLot, FlatsLotResult
from app.services.flats_plain import our_codes, plain, shown
from tests.api.test_ui_flats_foundation import _doc, _store
from tests.api.test_ui_flats_lots import _login, _seed

A = "1S2E08BA  -09500"
#: A path into the repository or the code library, a file of ours, a release tag, a house name.
OURS = re.compile(
    r"(?<![\w/.])(?:or|flats|app|scripts|docs|data)/[\w./#-]+|/root/\S+|[\w.-]+\.(?:ya?ml|py|csv|parquet|geojson|txt)\b"
    r"|\brel\d+\w*|\bquadfit\w*|\bFLD_ZONE\b|\b[A-Z]{2,}(?:_[A-Z0-9]+)+\b"
)
CAPS = re.compile(r"(?<![\w-])[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+(?![\w-])")


def _visible(page: str) -> str:
    """What the page shows, tooltips included; addresses of links are not shown."""
    page = re.sub(r"<!--.*?-->", " ", re.sub(r"(?s)<(script|style|svg)\b.*?</\1>", " ", page))
    titles = " \n ".join(re.findall(r'\btitle="([^"]*)"', page))
    return html.unescape(re.sub(r"<[^>]+>", "\n", page) + "\n" + titles)


def _ours_in(text: str) -> list[str]:
    known = our_codes()
    return sorted({*OURS.findall(text), *(c for c in CAPS.findall(text) if c in known)})


@pytest.mark.asyncio
async def test_a_page_with_every_flag_shows_no_code_name_path_or_release(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    run.code_version = "rel37-42f27381"
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == A))).scalar_one()
    lot.facts = {**lot.facts, "source": "quadfit", "quadfit_jurisdiction": "or/multnomah/portland"}
    codes = sorted(our_codes())
    source = (
        "read yellow there on ENTRANCE-SIDE-DOOR, FACT_UNOBSERVED (or/multnomah/portland/33.110/33.110.230.txt#L33-L34); "
        "rel11 move read G1; flats/config/slope.yaml"
    )
    for r in (await session.execute(select(FlatsLotResult).where(FlatsLotResult.lot_id == lot.id))).scalars():
        r.checks = {
            **r.checks, "colour": "yellow", "head": None, "warnings": ["see flats/config/slope.yaml (rel37)"],
            "binds": [{"check": check, "source": source} for check in sorted(ui._CHECK_WORDS) if check != "roll_red"],
            "flags": [
                {"code": c, "key": f"or/multnomah/portland|{A.lower()}|{r.design_key}|R5", "severity": 5, "source": source}
                for c in codes
            ],
        }
        session.add(r)
    now = datetime(2026, 12, 28, tzinfo=timezone.utc)
    session.add_all([
        FlatsFlagInstance(
            county="multnomah", tlid=A, design_key="pod80x25@3", code=c, key="or/multnomah/portland", raised_by="x",
            status="open", opened_run_id=run.id, opened_at=now, last_seen_run_id=run.id,
        )
        for c in codes
    ])
    doc = _doc(A)
    doc["measured_on"]["drawing"] = "rel37 assign, rel34 inputs, 42f27381"
    await _store(session, doc)

    page = await client.get(f"/flats/lots/multnomah/{A}")

    assert page.status_code == 200
    text = _visible(page.text)
    assert "Open questions over time" in text and "Facts read from our copy of the county map" in text
    left = _ours_in(text)
    assert left == [], [line.strip() for line in text.split("\n") if any(x in line for x in left)][:6]
    assert "Gresham asks for clear glass" not in text


@pytest.mark.unit
def test_a_flag_raised_anywhere_is_not_told_as_one_citys_rule():
    # Run 170 raised these three outside the one city their register text argues from.
    for code in ("MEASURE-WALL-OPENINGS", "NEIGHBOUR-DRIVEWAY-GAP", "FRONT-YARD-AVERAGING"):
        (row,) = ui._flag_rows({"flags": [{"code": code, "key": "21e12ad06000"}]}, tlid="21E12AD06000")
        assert not re.search(r"Gresham|Portland|Wilsonville", row["what"]) and row["beyond"] == ""


@pytest.mark.unit
@pytest.mark.parametrize("before, after", [
    ("Measured under rel37 assign, rel34 inputs, 42f27381, 2026-12-28.", "Measured under the drawn building, 2026-12-28."),
    ("under run 137 (dcourt: assign_dcourt, quadfit_ow s4 + quadfit_rel11 s5o)", "under run 137"),
    ("(GMC 17.12.060(5), or/clackamas/gladstone/17.12/17.12.060.txt#L94,L98)", "(GMC 17.12.060(5), Gladstone code 17.12.060)"),
    ("Portland's 33.266.120.txt#L33-L34 says", "Portland's section 33.266.120 says"),
    ("(CDC 431-6.1 B(3), cdc.431.transit-design.txt#L764-L767)", "(CDC 431-6.1 B(3), section 431)"),
    ("clear (12.50/12.50.130.txt#L114-L115)", "clear (section 12.50.130)"),
    ("or/clackamas/_unincorporated/roadway.220.txt#L25", "Clackamas County code 220"),
    ("or/orsc.2023.summary-of-amendments.txt#L1-L4,L34", "Oregon code"),
    ("held on ENTRANCE-SIDE-DOOR here", "held on entrance side door here"),
    ("in the MUC-2 and SCR-DNC zones, OAR 660-012-0440", "in the MUC-2 and SCR-DNC zones, OAR 660-012-0440"),
])
def test_what_the_page_says_for_each_kind_of_name(before, after):
    assert shown(before) == after and shown(after) == after


@pytest.mark.unit
def test_the_report_for_machines_keeps_the_library_path():
    assert plain("see or/multnomah/fairview/19.163.txt#L405") == "see or/multnomah/fairview/19.163.txt#L405"
