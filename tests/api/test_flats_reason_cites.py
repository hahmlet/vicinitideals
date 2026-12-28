"""Each reason on the lot page and in the lot report shows what it rests on
(Steph 2026-12-05: "traceability to its reasoning").

Pure helpers: no database. The stored ``cite`` (flats.score.cites) -- a
short key since 2026-12-05 -- is re-read from today's config for the lot's
zone and becomes code links into the code library, ruling ids with their
answers, and the measurement note; a key today's config does not reproduce
is marked as shown under today's rules.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.api.routers import flats_api
from app.api.routers.ui_flats import _bind_rows, _cite_resolver, _cite_view, _flag_rows, _ruleset
from flats.score import cites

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


#: As the loader stores a lot: the layer id, quadfit's short name in facts.
LOT = SimpleNamespace(
    jurisdiction="or/multnomah/portland", zone="R5", facts={"quadfit_jurisdiction": "portland"}, area_sqft=5000.0
)
RUN = SimpleNamespace(id=7, code_version="abcdef0123456789")


def test_a_stored_key_is_re_read_for_the_lot_and_matches_the_run() -> None:
    bind = {"check": "coverage_pct", "observed": 60.0, "threshold": 50.0, "shortfall": -10.0}
    rules = _ruleset().resolve("or/multnomah/portland", "R5", lot={"lot_sqft": 5000.0})
    today = cites.resolve(bind, rules, jurisdiction="portland")
    assert today.code  # the zone's coverage line
    [b] = _bind_rows({"binds": [{**bind, "cite": today.key}]}, _cite_resolver(LOT, RUN))
    assert b["cite"]["same_as_run"] and b["cite"]["note"] is None
    assert b["cite"]["code"][0]["ref"] == today.code[0]
    # The report names the passage the re-read citation rests on.
    refs = {c["source"] for c in flats_api._citations([{"design": "pod@1", "binds": [b], "flags": []}])}
    assert today.code[0] in refs


def test_a_key_todays_config_does_not_reproduce_says_so() -> None:
    [f] = _flag_rows(
        {"flags": [{"code": "SEWER-UNMEASURED", "key": "lot", "by": "TEST", "cite": "000000"}]},
        _cite_resolver(LOT, RUN),
    )
    assert f["cite"]["same_as_run"] is False
    # Said in words on the page; the run's key and our code's number are no reader's business (FOLLOWUPS 571).
    assert f["cite"]["note"] == "this reference has been updated since the lot was last screened"
    assert f["cite"]["key"] == "000000"
    # Without a lot to re-read it against, a bare key shows nothing.
    [g] = _flag_rows({"flags": [{"code": "SEWER-UNMEASURED", "key": "lot", "by": "TEST", "cite": "000000"}]})
    assert g["cite"] is None
