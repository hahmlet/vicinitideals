"""Homes on a private street, West Linn CDC 48.030(D) (fg6 leftovers, 2026-12-12).

"Access to five or more single-family homes shall be by a street built to
City of West Linn standards ... All streets shall be public. This full street
provision may only be waived by variance." Lot 21E24DD00207 sat GREEN on
Windham Oaks Ct, a street RLIS draws as an ordinary local street (TYPE 1500)
but which runs in a private tract (21E24DD00210) already serving about six
homes. The contracts:

* a street line is private where s4 drew it from a private road or drive, or
  the street beside it runs on a private lot of the taxlot fabric;
* a lot with any street line read as open right-of-way is not asked;
* a West Linn lot whose every street line is private is YELLOW with
  PRIVATE-STREET-HOMES, never RED on this; another city is not asked.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

shapely = pytest.importorskip("shapely")

from flats.geom import private_street as ps  # noqa: E402
from flats.ingest.quadfit import (  # noqa: E402
    PRIVATE_STREET_HOMES,
    private_street_homes_checked,
    with_private_street,
)
from flats.score.screen import FACT_UNOBSERVED, Triage  # noqa: E402
from flats.tests.test_levee_review import _coloured, _screened  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

STORE = Path(__file__).resolve().parents[1] / "provenance" / "docs"
WEST_LINN = "or/clackamas/west-linn"

# The lot: 100 x 150, its street line along y = 0, the street to the south.
LOT = shapely.box(0, 0, 100, 150)
EDGES = [[0, 0, 100, 0, "F"], [100, 0, 100, 150, "S"], [100, 150, 0, 150, "R"], [0, 150, 0, 0, "S"]]
CORNER = [[0, 0, 100, 0, "F"], [100, 0, 100, 150, "F"], [100, 150, 0, 150, "R"], [0, 150, 0, 0, "S"]]
# A tract the street runs in, butting the lot's street line, and a private
# lot across a 50 ft right-of-way.
TRACT = shapely.box(-50, -24, 250, 0)
ACROSS = shapely.box(-50, -200, 250, -50)


def _tree(*polys):
    polys = [LOT, *polys]
    return shapely.STRtree(polys), polys


def test_the_cites_say_what_the_code_says() -> None:
    place = ps.place_for(WEST_LINN)
    assert place is not None and place.max_homes_on_private == 4

    def said(cite: str) -> str:
        path, _, span = cite.partition("#L")
        text = (STORE / path).read_text(encoding="utf-8").splitlines()
        out = []
        for part in span.split(","):
            a, _, b = part.lstrip("L").partition("-L")
            out += text[int(a) - 1 : int(b or a)]
        return " ".join(out)

    d = said(place.quote)
    assert "Access to five or more single-family homes shall be by a street built to City of West Linn standards" in d
    assert "All streets shall be public." in d and "may only be waived by variance" in d
    r = said(place.reaches)
    assert "land division chapter" in r and "No building or other permit shall be issued" in r
    sf = said(place.single_family)
    assert "attached side by side" in sf and "on separate lots or parcels" in sf
    assert ps.place_for("or/clackamas/milwaukie") is None


def test_a_street_in_a_tract_is_read_private_and_a_right_of_way_public() -> None:
    tree, polys = _tree(TRACT)
    assert ps.on_parcel(EDGES[0], LOT, tree, polys) is True
    tree, polys = _tree(ACROSS)
    assert ps.on_parcel(EDGES[0], LOT, tree, polys) is False
    # The lot itself is looked through, and a short chord is not read.
    tree, polys = _tree()
    assert ps.on_parcel(EDGES[0], LOT, tree, polys) is False
    assert ps.on_parcel([0, 0, 10, 0, "F"], LOT, tree, polys) is None
    assert ps.lines(CORNER, LOT, *_tree(TRACT)) == [True, False]


def _row(edges, kinds=None, parcel=None):
    return {
        "edges_json": json.dumps(edges),
        "street_kind_json": None if kinds is None else json.dumps(kinds),
        ps.ROW_KEY: None if parcel is None else json.dumps(parcel),
    }


def test_every_street_line_must_be_private() -> None:
    assert ps.private_only(_row(EDGES, parcel=[True]))
    assert ps.private_only(_row(EDGES, kinds=["drive", None, None, None]))
    assert ps.private_only(_row(CORNER, kinds=["street", "drive", None, None], parcel=[True, None]))
    assert not ps.private_only(_row(CORNER, parcel=[True, False]))
    assert not ps.private_only(_row(EDGES, kinds=["street", None, None, None], parcel=[False]))
    # Read neither way: not opened, not held.
    assert not ps.private_only(_row(EDGES))
    assert not ps.private_only(_row(EDGES, parcel=[None]))
    no_street = [[0, 0, 100, 0, "S"], [100, 0, 100, 150, "S"], [100, 150, 0, 150, "R"], [0, 150, 0, 0, "S"]]
    assert not ps.private_only(_row(no_street, parcel=[]))


def test_the_bridge_reads_only_the_places_with_a_cap(tmp_path) -> None:
    import pandas as pd

    fabric = tmp_path / "s1_lots.parquet"
    pd.DataFrame(
        {"TLID": ["21E24DD00207", "21E24DD00210", "21E24DDROADS"],
         "wkb": [shapely.to_wkb(LOT), shapely.to_wkb(TRACT), shapely.to_wkb(shapely.box(-50, -50, 250, -24))]}
    ).to_parquet(fabric)
    rows = [
        {"TLID": "21E24DD00207", "jurisdiction": "west_linn", "lot_wkb": shapely.to_wkb(LOT), "edges_json": json.dumps(EDGES)},
        {"TLID": "X", "jurisdiction": "milwaukie", "lot_wkb": shapely.to_wkb(LOT), "edges_json": json.dumps(EDGES)},
    ]
    assert with_private_street(rows, fabric) == 1
    assert json.loads(rows[0][ps.ROW_KEY]) == [True]
    assert ps.ROW_KEY not in rows[1]


def _west_linn(corpus, policies, triage=Triage.green):  # noqa: F811
    _, s = _screened(corpus, policies)
    s = _coloured(s, triage)
    return dataclasses.replace(s, lot=dataclasses.replace(s.lot, layer_id=WEST_LINN, zone="R-7"))


def test_a_west_linn_lot_on_a_private_street_is_held_yellow(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import lot_from_row
    from flats.tests.test_split_zone import big_row

    row = {**big_row(jurisdiction="west_linn", zone="R-7"), ps.ROW_KEY: "[true]"}
    lot = lot_from_row(row, corpus.layers)
    assert lot.layer_id == WEST_LINN and lot.private_street_only
    s = _west_linn(corpus, policies)
    got = private_street_homes_checked(s, lot)
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert FACT_UNOBSERVED in got.signed.reasons
    (flag,) = [f for f in got.signed.flags if f.code == PRIVATE_STREET_HOMES]
    assert "48.030(D)" in flag.source and "not measured" in flag.source
    red = private_street_homes_checked(_west_linn(corpus, policies, Triage.red), lot)
    assert red.signed.triage is Triage.red
    assert [f.code for f in red.signed.flags if f.code == PRIVATE_STREET_HOMES] == [PRIVATE_STREET_HOMES]


def test_a_public_street_or_another_city_is_not_asked(corpus, policies) -> None:  # noqa: F811
    from flats.ingest.quadfit import lot_from_row
    from flats.tests.test_split_zone import big_row

    s = _west_linn(corpus, policies)
    public = lot_from_row({**big_row(jurisdiction="west_linn", zone="R-7"),
                           ps.ROW_KEY: "[false]"}, corpus.layers)
    assert not public.private_street_only
    assert private_street_homes_checked(s, public) is s
    other = lot_from_row({**big_row(jurisdiction="milwaukie", zone="R-MD"),
                          ps.ROW_KEY: "[true]"}, corpus.layers)
    assert not other.private_street_only
    assert private_street_homes_checked(s, dataclasses.replace(other, private_street_only=True)) is s
