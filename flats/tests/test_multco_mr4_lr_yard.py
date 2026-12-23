"""Multnomah County MR-4's yard beside LR land, held against the drawn plan
(FOLLOWUPS 222, mult-uninc item 5; cov-mult 2026-12-05).

MCC 39.4990(K): "In the case of an apartment structure in this base zone, a
yard equal to the structure height shall be provided between the structure in
this base zone and any adjacent LR base zone lot line"
(``39/39.4990.txt#L24``). It rides :mod:`flats.geom.lot_line_buffer` with the
settings that make it a zone rule rather than a use rule. The contracts:

* a GREEN MR-4 plan whose drawn building stands inside the design height
  (20 ft) of a line with a county LR lot across it is YELLOW with
  MEASURE-LOT-LINE-BUFFER;
* the same building beside a county zone that is not LR, or beside another
  jurisdiction's zoned lots, is untouched (only the county's own LR base
  zones owe the yard);
* a line nobody read (split, unzoned, a code on no list) owes the yard;
* the yard keeps out the building only: the drive and court may stand in it
  (39.6580(A) bars them only from yards on a street lot line);
* the neighbours' owners are never asked, nor measured by the bridge;
* other zones of the layer are untouched, and nothing moves toward GREEN;
* the config holds the printed words, and its quotes print them.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

shapely = pytest.importorskip("shapely")

from flats.geom import lot_line_buffer as llb  # noqa: E402
from flats.ingest.quadfit import lot_from_row, screen_lot  # noqa: E402
from flats.rules.fields import DESIGN_HEIGHT_FT  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import CLOSER_LOOK_LOT_LINE_BUFFER, Triage  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    X0,
    Y0,
    across,
    corpus,  # noqa: F401  (fixture)
    pod,
    policies,  # noqa: F401  (fixture)
    zoned,
)
from flats.tests.test_split_zone import big_row  # noqa: E402

pytestmark = pytest.mark.unit

DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"
JURIS = "multnomah_unincorporated"
LAYER = "or/multnomah/_unincorporated"
LR7 = (JURIS, "LR7")
R5 = (JURIS, "R5")


def _box(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [list(p) for p in shapely.box(x0, y0, x1, y1).exterior.coords]


#: The building 4 ft off the EAST line of the 100 x 150 fixture lot, the lane
#: up the west side, the court behind the building.
BUILDING_EAST = {
    "fits": True,
    "building": _box(X0 + 40, Y0 + 10, X0 + 96, Y0 + 50),
    "lane": _box(X0 + 8, Y0, X0 + 18, Y0 + 60),
    "court": _box(X0 + 20, Y0 + 60, X0 + 96, Y0 + 100),
}
#: The building 30 ft off the east line, the court 4 ft off it.
COURT_EAST = dict(BUILDING_EAST, building=_box(X0 + 14, Y0 + 10, X0 + 70, Y0 + 50))


def _screened(corpus, policies, east, rear=R5, west=R5, *, zone="MR4", drawing=BUILDING_EAST, public=b""):  # noqa: F811
    e = east if isinstance(east, dict) else zoned(east)
    r = rear if isinstance(rear, dict) else zoned(rear)
    w = west if isinstance(west, dict) else zoned(west)
    extra = {} if public is None else {llb.PUBLIC_BESIDE_KEY: public}
    lot = lot_from_row(
        big_row(jurisdiction=JURIS, zone=zone, neighbour_zones_json=across(e, r, w), **extra),
        corpus.layers,
    )
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)

    def green(x):
        return dataclasses.replace(x, triage=Triage.green, reasons=(), flags=(), binds=())

    s = dataclasses.replace(s, screening=green(s.screening), signed=green(s.signed), drawing=drawing)
    return lot, s


def _held(s) -> bool:
    return (
        s.signed.triage is Triage.yellow
        and s.screening.triage is Triage.yellow
        and CLOSER_LOOK_LOT_LINE_BUFFER in s.signed.reasons
        and any(f.code == llb.FLAG for f in s.signed.flags)
    )


def test_the_lot_reads_the_county_layer(corpus, policies) -> None:  # noqa: F811
    lot, _ = _screened(corpus, policies, LR7)
    assert lot.layer_id == LAYER and lot.zone == "MR4"


def test_a_building_inside_the_yard_owed_an_lr_line_is_not_green(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, LR7)
    out = llb.checked(s, lot)
    assert _held(out)
    (flag,) = [f for f in out.signed.flags if f.code == llb.FLAG]
    assert flag.source.startswith(f"{DESIGN_HEIGHT_FT:g} ft buffer owed by an adjacent LR zone")
    assert "building 4.0 ft off a side line (beside LR7)" in flag.source


@pytest.mark.parametrize("code", ["LR5", "LR10"])
def test_every_lr_base_zone_owes_it(corpus, policies, code) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, (JURIS, code))
    assert _held(llb.checked(s, lot))


@pytest.mark.parametrize(
    "east",
    [
        (JURIS, "MR4"),
        (JURIS, "R5"),  # a Portland-run pocket's code, a county-layer zone
        (JURIS, "EFU"),
        ("portland", "R2.5"),  # another jurisdiction's lots: not an LR base zone
        ("gresham", "LDR-7"),
    ],
)
def test_a_building_beside_land_that_is_not_lr_is_untouched(corpus, policies, east) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, east)
    assert llb.checked(s, lot) is s


@pytest.mark.parametrize(
    "east",
    [
        zoned(R5, split=1),  # a split-zone neighbour
        zoned(none=5),  # no zoned private land read
        zoned((JURIS, "XYZ")),  # a code on no list
        zoned(("portland", "R5"), LR7),  # part of the line in LR
    ],
)
def test_an_unread_or_partly_lr_neighbour_owes_the_yard(corpus, policies, east) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, east)
    assert _held(llb.checked(s, lot))


def test_the_drive_and_court_may_stand_in_the_yard(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, LR7, drawing=COURT_EAST)
    assert llb.checked(s, lot) is s


def test_the_owners_are_not_asked(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, R5, public=None)
    assert lot.public_beside is None
    assert llb.checked(s, lot) is s


def test_other_zones_and_held_lots_are_untouched(corpus, policies) -> None:  # noqa: F811
    lot, s = _screened(corpus, policies, LR7, zone="LR7")
    assert llb.checked(s, lot) is s
    lot, s = _screened(corpus, policies, LR7)
    flag = (flag_plan.Flag("ENTRANCE-DRAWN", flag_plan.LOT, "ENTRANCE-DRAWN"),)
    for colour in (Triage.yellow, Triage.red):
        held = dataclasses.replace(
            s,
            screening=dataclasses.replace(s.screening, triage=colour, flags=flag),
            signed=dataclasses.replace(s.signed, triage=colour, flags=flag),
        )
        assert llb.checked(held, lot) is held


def test_the_bridge_does_not_measure_owners_for_the_county(tmp_path) -> None:
    import pandas as pd

    from flats.ingest.quadfit import with_public_beside

    lot = shapely.box(X0, Y0, X0 + 100, Y0 + 150)
    path = tmp_path / "s1_lots.parquet"
    pd.DataFrame({"TLID": ["OWN  00100"], "wkb": [shapely.to_wkb(lot)]}).to_parquet(path)
    row = {"TLID": "OWN  00100", "jurisdiction": JURIS, "lot_wkb": shapely.to_wkb(lot)}
    assert with_public_beside([row], path, set()) == 0
    assert llb.PUBLIC_BESIDE_KEY not in row


def _quoted(quote: str) -> str:
    path, lines = quote.split("#")
    text = (DOCS / path).read_text(encoding="utf-8").splitlines()
    out = []
    for part in lines.split(","):
        a, _, b = part.lstrip("L").partition("-L")
        out.extend(text[int(a) - 1 : int(b or a)])
    return " ".join(" ".join(out).split())


def test_the_config_holds_the_printed_words() -> None:
    place = llb.places()[LAYER]
    assert place.per_height_ft == 1
    assert place.width_ft == DESIGN_HEIGHT_FT
    assert place.keeps_out == ("building",)
    assert place.zones == {"MR4"}
    assert not place.owner_matters and not place.other_places_owe
    assert not {"LR5", "LR7", "LR10"} & place.not_owed_beside
    text = _quoted(place.quote)
    assert "(K) In the case of an apartment structure in this base zone" in text
    assert "a yard equal to the structure height" in text
    assert "any adjacent LR base zone lot line" in text
    apartment = _quoted("or/multnomah/_unincorporated/39.2000.definitions.txt#L188-L190")
    assert apartment == "Apartment – Any building or portion thereof used for or containing three or more dwelling units."
    yard = _quoted("or/multnomah/_unincorporated/39.2000.definitions.txt#L1297-L1300")
    assert yard.startswith("Yard – An open space, on a lot with a building")
    parking = _quoted("or/multnomah/_unincorporated/39.parking.txt#L433-L437")
    assert "Any required yard which abuts upon a street lot line shall not be used for a parking" in parking


def test_a_place_states_one_width_form(tmp_path) -> None:
    bad = {"width_ft": 10, "per_height_ft": 1, "keeps_out": ["building"], "quote": "x#L1"}
    with pytest.raises(ValueError, match="not both"):
        llb._place("x", bad)
    with pytest.raises(ValueError, match="positive ratio"):
        llb._place("x", {"per_height_ft": 0, "keeps_out": ["building"], "quote": "x#L1"})
    with pytest.raises(ValueError, match="true or false"):
        llb._place("x", {"width_ft": 10, "keeps_out": ["building"], "quote": "x#L1", "owner_matters": "no"})
