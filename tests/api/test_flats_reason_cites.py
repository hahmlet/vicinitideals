"""Each reason on the lot page and in the lot report shows what it rests on
(Steph 2026-12-05: "traceability to its reasoning").

Pure helpers: no database. The stored ``cite`` (flats.score.cites) becomes
code links into the code library, ruling ids with their answers, and the
measurement note.
"""

from __future__ import annotations

import pytest

from app.api.routers import flats_api
from app.api.routers.ui_flats import _bind_rows, _cite_view, _flag_rows

pytestmark = pytest.mark.unit

CITE = {
    "code": ["or/multnomah/portland/33.415.txt#L71", "or/nowhere/never-fetched.txt#L3"],
    "ruling": ["2026-11-10-no-public-sewer-red"],
    "measure": "one pod's floor area over the lot area",
    "design": "one pod, 80 x 25 ft, two storeys",
}


def test_a_cite_shows_its_lines_its_rulings_and_its_measurement() -> None:
    got = _cite_view(CITE)
    held, missing = got["code"]
    assert held["link"] == "/flats/code/or/multnomah/portland/33.415.txt#L71"
    assert missing["link"] is None and missing["ref"] == "or/nowhere/never-fetched.txt#L3"
    (ruling,) = got["ruling"]
    assert ruling["id"] == "2026-11-10-no-public-sewer-red" and ruling["ruling"]
    assert got["measure"] == CITE["measure"] and got["design"] == CITE["design"]


def test_a_row_written_before_cites_shows_none() -> None:
    assert _cite_view(None) is None and _cite_view({}) is None
    [b] = _bind_rows({"binds": [{"check": "pdx_min_far", "observed": 0.1, "threshold": 0.5, "shortfall": -0.4}]})
    assert b["cite"] is None


def test_binds_and_flags_carry_their_cite_to_the_page_and_the_report() -> None:
    [b] = _bind_rows({"binds": [{"check": "pdx_min_far", "observed": 0.1, "threshold": 0.5, "shortfall": -0.4, "cite": CITE}]})
    [f] = _flag_rows({"flags": [{"code": "SEWER-UNMEASURED", "key": "lot", "cite": CITE}]})
    assert b["cite"]["code"][0]["ref"] == CITE["code"][0]
    assert f["cite"]["ruling"][0]["id"] == CITE["ruling"][0]
    # The report's citation list names every passage a reason rests on.
    refs = {c["source"] for c in flats_api._citations([{"design": "pod@1", "binds": [b], "flags": [f]}])}
    assert set(CITE["code"]) <= refs
