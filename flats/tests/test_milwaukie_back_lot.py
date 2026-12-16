"""Milwaukie back lots, MMC 19.504.6.C (lane cards-live-clack, 2026-12-10).

A back lot is "a lot that does not have frontage on a public street,
typically accessed via an easement over another property" (MMC 19.201), and
19.504.6.C holds it to 20 ft front and rear yards for middle housing, 10 ft
side yards, a 14 to 20 ft paved driveway and an access easement 6 ft wider
than the drive. flag_lot.yaml reads flag lots only. A Milwaukie lot whose
every street line is a private road or drive was screened on the zone's
ordinary yards with the drive as its street (rulings.yaml
2026-11-28-private-drive-is-the-street-for-doors), a possible false GREEN.
The contracts:

* a lot with a public street line, or one s4 read no kinds for, is no back lot;
* a Milwaukie back lot is YELLOW with BACK-LOT-STANDARDS, never RED on this;
* a back lot elsewhere is not asked.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

shapely = pytest.importorskip("shapely")

from flats.ingest.quadfit import (  # noqa: E402
    BACK_LOT,
    BACK_LOT_CODES,
    back_lot_checked,
    back_lot_of,
)
from flats.score.screen import FACT_UNOBSERVED, Triage  # noqa: E402
from flats.tests.test_levee_review import _coloured, _screened  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

STORE = Path(__file__).resolve().parents[1] / "provenance" / "docs"
MILWAUKIE = "or/clackamas/milwaukie"

EDGES = [[0, 0, 100, 0, "F"], [100, 0, 100, 150, "S"], [100, 150, 0, 150, "R"], [0, 150, 0, 0, "S"]]
CORNER = [[0, 0, 100, 0, "F"], [100, 0, 100, 150, "F"], [100, 150, 0, 150, "R"], [0, 150, 0, 0, "S"]]


def _row(edges, kinds):
    return {"edges_json": json.dumps(edges), "street_kind_json": None if kinds is None else json.dumps(kinds)}


def test_a_lot_reached_only_by_a_private_drive_is_a_back_lot() -> None:
    assert back_lot_of(_row(EDGES, ["drive", None, None, None]))
    assert back_lot_of(_row(EDGES, ["drive_off_lot", None, None, None]))


def test_a_public_street_line_makes_it_no_back_lot() -> None:
    assert not back_lot_of(_row(EDGES, ["street", None, None, None]))
    assert not back_lot_of(_row(CORNER, ["drive", "street", None, None]))
    assert not back_lot_of(_row(CORNER, ["drive", "connector", None, None]))


def test_unread_kinds_and_no_street_are_not_answered_here() -> None:
    assert not back_lot_of(_row(EDGES, None))  # s4 read no kinds: as s4 read it
    assert not back_lot_of(_row(EDGES, ["drive", None]))  # kinds do not line up
    no_street = [[0, 0, 100, 0, "S"], [100, 0, 100, 150, "S"], [100, 150, 0, 150, "R"], [0, 150, 0, 0, "S"]]
    assert not back_lot_of(_row(no_street, [None, None, None, None]))  # landlocked: its own answer
    assert not back_lot_of(_row(EDGES, ["freeway", None, None, None]))  # the limited reading's hold


def test_the_cites_say_what_the_code_says() -> None:
    cite, defined, quote = BACK_LOT_CODES[MILWAUKIE]
    path, line = defined.split("#L")
    said = (STORE / path).read_text(encoding="utf-8").splitlines()[int(line) - 1]
    assert '"Back lot" means a lot that does not have frontage on a public street' in said
    path, span = quote.split("#L")
    a, b = (int(x.lstrip("L")) for x in span.split("-"))
    text = " ".join((STORE / path).read_text(encoding="utf-8").splitlines()[a - 1 : b])
    assert "Development Standards—Back Lots" in text
    assert "reduced to 20 ft for the development of middle housing" in text
    assert "minimum side yard for principal and accessory structures on back lots is 10 ft" in text
    assert "minimum pavement width of 14 ft and maximum pavement width of 20 ft" in text
    assert "minimum width of 6 ft wider than the driveway throughout its entire length" in text
    assert "20 ft" in cite and "10 ft" in cite and "6 ft wider" in cite


def _milwaukie(corpus, policies, triage=Triage.green):  # noqa: F811
    _, s = _screened(corpus, policies)
    s = _coloured(s, triage)
    return dataclasses.replace(s, lot=dataclasses.replace(s.lot, layer_id=MILWAUKIE, zone="R-MD"))


def test_a_milwaukie_back_lot_is_held_yellow(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import lot_from_row
    from flats.tests.test_split_zone import big_row

    lot = lot_from_row(big_row(jurisdiction="milwaukie", zone="R-MD"), corpus.layers)
    lot = dataclasses.replace(lot, layer_id=MILWAUKIE, back_lot=True)
    s = _milwaukie(corpus, policies)
    got = back_lot_checked(s, lot)
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert FACT_UNOBSERVED in got.signed.reasons
    (flag,) = [f for f in got.signed.flags if f.code == BACK_LOT]
    assert "19.504.6.C" in flag.source and "no frontage on a public street" in flag.source
    # Never toward RED on this alone, and a RED stays RED.
    red = back_lot_checked(_milwaukie(corpus, policies, Triage.red), lot)
    assert red.signed.triage is Triage.red
    assert [f.code for f in red.signed.flags if f.code == BACK_LOT] == [BACK_LOT]


def test_an_ordinary_lot_or_another_city_is_not_asked(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import lot_from_row
    from flats.tests.test_split_zone import big_row

    lot = lot_from_row(big_row(jurisdiction="milwaukie", zone="R-MD"), corpus.layers)
    s = _milwaukie(corpus, policies)
    assert back_lot_checked(s, dataclasses.replace(lot, layer_id=MILWAUKIE, back_lot=False)) is s
    other = dataclasses.replace(lot, layer_id="or/clackamas/gladstone", back_lot=True)
    assert back_lot_checked(s, other) is s
