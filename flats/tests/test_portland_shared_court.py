"""Portland's shared courts are held out of GREEN (pdx-gaps-1204, 2026-12-04).

PCC 33.110.263.C.1 (R20 to R2.5) and 33.120.282.C.1 (RM1 to RM4, RX, and CI1
through 33.150.200) limit a lot with a front lot line on a shared court to a
house, an attached house or a duplex: no fourplex. A shared court is a street
paved as one space for cars and people (33.910.030), and no layer marks one.
The fact ``pdx_shared_court_front`` is answered False only where none of the
lot's street lines is one a private road or drive makes (s4's
``street_kind_json``); a lot that touches one is left unanswered and held.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

pytest.importorskip("shapely")

from flats.ingest.quadfit import (  # noqa: E402
    OBSERVABLE,
    SHARED_COURT_FACT,
    SHARED_COURT_ZONES,
    observed_facts,
    observed_shared_court_front,
)
from flats.provenance.store import ProvenanceStore  # noqa: E402
from flats.rules.conditions import CONDITIONS  # noqa: E402
from flats.rules.loader import load_rules  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.flags import fact_code  # noqa: E402
from flats.tests.test_portland_plan_districts_2 import (  # noqa: E402
    _clear,
    _screen,
    corpus,  # noqa: F401 -- the module fixture
)
from flats.tests.test_quadfit_bridge import row  # noqa: E402

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"


def _kinds(*kinds: str) -> dict[str, object]:
    return {"street_kind_json": json.dumps(list(kinds))}


def test_the_fact_is_a_site_fact_never_assumed() -> None:
    fact = CONDITIONS[SHARED_COURT_FACT]
    assert fact.kind == "site_fact"
    assert fact.assume is None
    assert SHARED_COURT_FACT in OBSERVABLE


@pytest.mark.parametrize("drive", ["drive", "drive_on_lot", "drive_off_lot"])
def test_a_lot_on_a_private_way_is_left_unanswered(drive: str) -> None:
    assert observed_shared_court_front(_kinds("street", drive, None, None), PORTLAND, "R5") == {}
    assert observed_shared_court_front(_kinds(drive, None, None, None), PORTLAND, "RM1") == {}


def test_a_lot_on_streets_alone_is_not_on_a_shared_court() -> None:
    assert observed_shared_court_front(_kinds("street", None, None, None), PORTLAND, "R5") == {
        SHARED_COURT_FACT: False
    }
    # Never True, and asked nowhere else.
    assert observed_shared_court_front(_kinds("drive"), PORTLAND, "CM2") == {}
    assert observed_shared_court_front(_kinds("street"), "or/multnomah/gresham", "R5") == {}
    got = observed_facts(row(**_kinds("street", None, None, None)))
    assert got[SHARED_COURT_FACT] is False
    assert SHARED_COURT_FACT not in observed_facts(row(**_kinds("drive", None, None, None)))


def test_the_fact_turns_quadplex_allowed_in_exactly_the_listed_zones() -> None:
    portland = load_rules()[PORTLAND]
    turned = {
        zone
        for zone, z in portland.zones.items()
        if (field := z.values.get("quadplex_allowed")) is not None
        and any(SHARED_COURT_FACT in v.when for v in field.variants)
    }
    assert turned == set(SHARED_COURT_ZONES)


def test_the_quotes_say_what_the_rule_says() -> None:
    store = ProvenanceStore()
    single = store.quote("or/multnomah/portland/33.110/33.110.263.txt#L15-L16")
    multi = store.quote("or/multnomah/portland/33.120/33.120.282.txt#L17")
    for text in (single, multi):
        assert "On a lot with a front lot line on a shared court, housing types are limited to" in text
        assert "plex" not in text.replace("duplex", "")
    court = store.quote("or/multnomah/portland/33.910/33.910.030.txt#L1003-L1005")
    assert "Shared Court" in court and "A street" in court


# --- through the screen ---------------------------------------------------------


def _without(lot, name: str):
    return dataclasses.replace(lot, observed={k: v for k, v in lot.observed.items() if k != name})


@pytest.mark.parametrize("zone", ["R5", "RM2"])
def test_an_unanswered_lot_is_held_by_name_and_a_court_lot_is_not_green(corpus, zone) -> None:  # noqa: F811
    lot = _clear(corpus, zone)
    assert lot.observed[SHARED_COURT_FACT] is False
    assert _screen(corpus, lot).colour is flag_plan.Colour.green
    held = _screen(corpus, _without(lot, SHARED_COURT_FACT))
    assert held.colour is flag_plan.Colour.yellow
    assert fact_code(SHARED_COURT_FACT) in {f.code for f in held.flags}
    court = dataclasses.replace(lot, observed={**lot.observed, SHARED_COURT_FACT: True})
    assert _screen(corpus, court).colour is not flag_plan.Colour.green


def test_the_flag_reads_in_plain_english() -> None:
    flag = flag_plan.registry().types[fact_code(SHARED_COURT_FACT)]
    assert "shared court" in flag.description and "33.110.263" in flag.description
