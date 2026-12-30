"""The cars a lot page says are seated are the ones its own plan holds (FOLLOWUPS 583).

Real rows of the rel38 run, cut to what the count reads. The screen's count asks
for a plain row of stalls, not the longer or wider court the plan was drawn with,
so 1,818 GREEN plans that seat four cars said 0. A lot whose plan does not stand,
or whose cars cannot turn, really seats too few and keeps saying so.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers import ui_flats as ui
from app.models.flats import FlatsLot, FlatsLotResult
from tests.api.test_ui_flats_lots import _login, _seed

ROWS = {r["tlid"]: r for r in json.loads((Path(__file__).parents[1] / "fixtures/flats_seat_rows.json").read_text("utf-8"))}
A = "1S2E08BA  -09500"

#: Lot: (seated, only inside the survey margin, the page's words, the list's words).
CASES = {
    "1S1E18CD  -00800": (4, False, "4 cars charged, 4 seated", "4 cars"),  # GREEN, the plan stands with room
    "1N2E35BA  -01700": (4, False, "4 cars charged, 4 seated", "4 cars"),  # GREEN, tight, yet the plan stands whole
    "1S2E03AC  -05700": (4, False, "4 cars charged, 4 seated", "4 cars"),  # YELLOW for another reason, same plan proof
    "1S2E17BD  -18000": (4, True, "4 cars charged, all 4 seated only within the 6-inch survey margin (tight fit)", "4 cars, tight"),
    "1S116AD06600": (None, False, "4 cars charged", None),  # YELLOW: nobody drove this court, so no count is claimed
    "1S1E30DA  -01700": (0, False, "4 cars charged, 0 seated", "0 cars"),  # YELLOW: the plan is 63 ft short
    "1S121DA11500": (0, False, "4 cars charged, 0 seated", "0 cars"),  # RED: short, and no car can turn
}


@pytest.mark.unit
@pytest.mark.parametrize("tlid", CASES)
def test_the_count_off_a_real_row(tlid):
    checks = ROWS[tlid]["checks"]
    assert checks["stalls"] == {"charged": 4, "seated": 0, "band": None}
    assert ui._cars_seated(checks) == CASES[tlid][:2]


@pytest.mark.unit
def test_a_count_that_meets_the_charge_is_left_as_the_screen_wrote_it():
    checks = {**ROWS["1S1E18CD  -00800"]["checks"], "stalls": {"charged": 4, "seated": 8, "band": "preferred"}}
    assert ui._cars_seated(checks) == (8, False)
    assert ui._cars_seated({**checks, "stalls": {"charged": None, "seated": None}}) == (None, False)


@pytest.mark.unit
@pytest.mark.parametrize("check", ["fit_ft", "steep_ground", "court_turns", "parking_stalls", "parking_cap"])
def test_a_missed_parking_or_fit_check_is_never_talked_away(check):
    checks = {**ROWS["1S1E18CD  -00800"]["checks"], "binds": [{"check": check}]}
    assert ui._cars_seated(checks) == (0, False)


@pytest.mark.asyncio
async def test_the_page_the_list_and_the_report_say_the_same(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)
    results = (
        await session.execute(
            select(FlatsLotResult).join(FlatsLot, FlatsLot.id == FlatsLotResult.lot_id).where(FlatsLot.tlid == A)
        )
    ).scalars().all()
    keep, others = results[0], results[1:]
    for other in others:
        await session.delete(other)
    for tlid, (seated, tight, said, listed) in CASES.items():
        keep.checks = ROWS[tlid]["checks"]
        await session.commit()
        page = await client.get("/flats/lots/multnomah/1S2E08BA%20%20-09500")
        cell = re.search(r">Parking</td>\s*<td>(.*?)</td>", page.text, re.S).group(1)
        words = " ".join(re.sub(r"<[^>]+>", "", cell).split())
        assert words == said, tlid
        assert "\u2014" not in words
        report = (await client.get("/api/flats/lot/multnomah/1S2E08BA%20%20-09500")).json()
        (design,) = report["designs"]
        assert (design["stalls_charged"], design["stalls_seated"], design["stalls_tight"]) == (4, seated, tight), tlid
        row = (await client.get("/flats/lots?q=2833")).text.split(A, 1)[1].split("</tr>", 1)[0]
        cars = re.findall(r">(\d+ cars[^<]*)<", row)
        assert cars == ([listed] if listed else []), tlid
