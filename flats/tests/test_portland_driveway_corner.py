"""Portland's driveway distance from the corner and its lowest-classified
street (PBOT TRN-10.40 D.1 Table 1 and D.6, reached from PCC 17.28.110.G;
FOLLOWUPS 227).

The figures are the stored rule's (or/multnomah/portland/trn-10.40.txt); the
measurement is :mod:`flats.geom.driveway_spacing`'s. A cross street's half
right-of-way is 30 ft in every case below.
"""

from __future__ import annotations

import json

import pytest
from shapely.geometry import LineString

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import CLASS_MAPS, build, class_rank
from flats.provenance.store import ProvenanceStore
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"
DOC = "or/multnomah/portland/trn-10.40.txt"
LS = "local_service"
TANC = "traffic_access_neighborhood_collector"
DC = "district_collector"
MCT = "major_city_traffic"


def _rules() -> ds.SpacingRules:
    rules = ds.rules_for(PORTLAND)
    assert rules is not None
    return rules


def _line(n: int) -> str:
    return ProvenanceStore().quote(f"{DOC}#L{n}")


def _at(cross: str | None) -> list[tuple[float, float, str | None]]:
    """One intersection, its centreline at the frontage's start."""
    return [(0.0, 30.0, cross)]


# --- the stored text ------------------------------------------------------


def test_table_1_is_stored_as_printed() -> None:
    assert "Separation from Property Corner" in _line(44)
    assert "corner of a lot where two streets intersect" in _line(44)
    assert "Table 1" in _line(52)
    rows = {n: " ".join(_line(n).split()) for n in range(55, 61)}
    assert rows[55] == "Local Service Traffic All All 25 feet"
    assert rows[56] == "Traffic Access, Neighborhood Collector All All 50 feet"
    assert rows[57] == "District Collector All Unsignalized 50 feet"
    assert rows[58] == "District Collector All Signalized 75 feet"
    assert rows[59] == "Major City Traffic All Unsignalized 75 feet"
    assert rows[60] == "Major City Traffic All Signalized 150 feet"


def test_d6_sends_the_driveway_to_the_lowest_classified_street() -> None:
    text = _line(78)
    assert "Location on Lowest Classified Street" in text
    assert "only from the street with the lowest traffic classification" in text
    assert "Transportation System Plan" in text


def test_the_entry_holds_the_printed_figures() -> None:
    p = _rules()
    by_on = {next(iter(r.on)): r for r in p.intersections}
    assert {k: r.figure_ft for k, r in by_on.items()} == {LS: 25, TANC: 50, DC: 75, MCT: 150}
    # Signals are not mapped: a miss is short of the unsignalized figure.
    assert {k: r.fail_ft for k, r in by_on.items()} == {LS: 25, TANC: 50, DC: 50, MCT: 75}
    # "All" intersecting streets, measured from the lot's corner.
    assert all(r.cross == {LS, TANC, DC, MCT} for r in p.intersections)
    assert all(r.basis == "right_of_way_line" for r in p.intersections)
    assert not p.frontage and not p.unread and p.corner_hold is None
    assert p.lowest_only is not None and p.lowest_only.quote == f"{DOC}#L78"
    assert p.quiet_unlisted is not None and p.quiet_unlisted.ruling == "2026-10-09-quiet-street-both-agree"


def test_the_class_words_off_the_tsp_map() -> None:
    p = _rules()
    spec = ds.spec_of(p.map)
    assert spec is CLASS_MAPS["street_class_portland"]
    words = [p.class_of_rank(r, spec) for r in sorted(set(spec.rank.values()))]
    # Local Service; Traffic Access and Neighborhood Collector (one Table 1
    # row); District Collector; Major City Traffic; Regional Trafficway
    # (not in Table 1: unread).
    assert words == [LS, TANC, DC, MCT, None]
    for code in ("N/A", "UNK", None, "", "Proposed"):
        assert class_rank(code, spec) is None


# --- D.1 Table 1 ----------------------------------------------------------


def test_a_local_service_frontage_takes_25_ft_from_the_corner() -> None:
    p = _rules()
    # Pass: 25 ft + 30 ft half right-of-way, then a 20 ft apron and a 5 ft
    # inset: 80 ft.
    assert ds.chain_answer(80.0, _at(LS), LS, p) == ds.CLEAR
    assert ds.chain_answer(60.0, _at(MCT), LS, p) == ds.UNREAD
    assert ds.chain_answer(20.0, _at(LS), LS, p) == ds.BLOCKED
    # A cross street the map does not read (a Regional Trafficway): the
    # same 25 ft, "All", for a pass; never a miss on its own.
    assert ds.chain_answer(80.0, _at(None), LS, p) == ds.CLEAR
    assert ds.chain_answer(20.0, _at(None), LS, p) == ds.UNREAD


def test_a_neighborhood_collector_frontage_takes_50_ft() -> None:
    p = _rules()
    assert ds.chain_answer(105.0, _at(LS), TANC, p) == ds.CLEAR
    assert ds.chain_answer(100.0, _at(LS), TANC, p) == ds.UNREAD
    assert ds.chain_answer(45.0, _at(LS), TANC, p) == ds.BLOCKED


def test_a_district_collector_clears_the_signalized_figure_and_misses_the_unsignalized() -> None:
    p = _rules()
    # 75 + 30 + 20 + 5 = 130.
    assert ds.chain_answer(130.0, _at(LS), DC, p) == ds.CLEAR
    # 60 ft from the centreline clears an unsignalized corner (50 ft), not
    # a signalized one (75 ft): signals are not mapped, so unread.
    assert ds.chain_answer(100.0, _at(LS), DC, p) == ds.UNREAD
    assert ds.chain_answer(60.0, _at(LS), DC, p) == ds.UNREAD
    # Short of 50 ft everywhere.
    assert ds.chain_answer(45.0, _at(LS), DC, p) == ds.BLOCKED


def test_a_major_city_traffic_frontage_takes_150_ft_signalized() -> None:
    p = _rules()
    # 150 + 30 + 20 + 5 = 205.
    assert ds.chain_answer(205.0, _at(LS), MCT, p) == ds.CLEAR
    assert ds.chain_answer(200.0, _at(LS), MCT, p) == ds.UNREAD
    assert ds.chain_answer(80.0, _at(LS), MCT, p) == ds.UNREAD
    assert ds.chain_answer(70.0, _at(LS), MCT, p) == ds.BLOCKED


def test_a_mid_block_frontage_clears() -> None:
    p = _rules()
    for cls in (LS, TANC, DC, MCT):
        assert ds.chain_answer(60.0, [], cls, p) == ds.CLEAR


# --- D.6 lowest classified street -----------------------------------------


def test_the_lowest_frontages() -> None:
    lo = _rules().lowest_only
    assert lo is not None
    assert ds.lowest_frontages([MCT, LS], lo) == [1]
    assert ds.lowest_frontages([DC, TANC], lo) == [1]
    assert ds.lowest_frontages([TANC, TANC], lo) == [0, 1]
    # An unread street cannot be below Local Service ...
    assert ds.lowest_frontages([None, LS], lo) == [1]
    # ... but may be below anything busier: which street is lowest is not known.
    assert ds.lowest_frontages([None, DC], lo) is None
    assert ds.lowest_frontages([None, None], lo) is None


CORNER = json.dumps(
    [
        [X0, Y0, X0 + 300, Y0, "F"],
        [X0 + 300, Y0, X0 + 300, Y0 + 300, "S"],
        [X0 + 300, Y0 + 300, X0, Y0 + 300, "R"],
        [X0, Y0 + 300, X0, Y0, "F"],
    ]
)


def _corner(monkeypatch, classes: list[str | None], answers: dict[str, str]) -> tuple[str, str]:
    it = iter(classes)
    monkeypatch.setattr(ds, "chain_class", lambda chain, cmap, rules: next(it))
    monkeypatch.setattr(ds, "chain_junctions", lambda *a, **k: [])
    monkeypatch.setattr(ds, "chain_answer", lambda length, junctions, on, rules: answers[on])
    return ds.read_lot(CORNER, [0.0, 90.0], object(), None, _rules())


def test_a_busier_frontage_that_clears_does_not_clear_the_lot(monkeypatch) -> None:
    answer, why = _corner(monkeypatch, [MCT, LS], {MCT: ds.CLEAR, LS: ds.BLOCKED})
    assert answer == ds.BLOCKED and "lowest-classified" in why
    answer, _ = _corner(monkeypatch, [MCT, LS], {MCT: ds.CLEAR, LS: ds.UNREAD})
    assert answer == ds.UNREAD
    answer, _ = _corner(monkeypatch, [MCT, LS], {MCT: ds.BLOCKED, LS: ds.CLEAR})
    assert answer == ds.CLEAR


def test_two_frontages_of_one_class_either_serves(monkeypatch) -> None:
    answer, _ = _corner(monkeypatch, [LS, LS], {LS: ds.CLEAR})
    assert answer == ds.CLEAR


def test_an_unread_frontage_beside_a_busier_one_holds_the_lot(monkeypatch) -> None:
    answer, why = _corner(monkeypatch, [None, DC], {DC: ds.CLEAR})
    assert answer == ds.UNREAD and "not read" in why
    # Beside a Local Service frontage the unread one cannot be lower.
    answer, _ = _corner(monkeypatch, [None, LS], {LS: ds.CLEAR})
    assert answer == ds.CLEAR


def test_only_portland_takes_the_driveway_from_the_lowest_street_alone() -> None:
    assert [k for k, r in ds.load_rules().items() if r.lowest_only is not None] == [PORTLAND]


# --- read off the map -----------------------------------------------------


def _map(front: LineString, cross: LineString, front_code: str, cross_code: str):
    spec = CLASS_MAPS["street_class_portland"]
    return build(
        [PORTLAND],
        [front, cross],
        ["", ""],
        ["SE MAIN ST", "SE 30TH AVE"],
        [front, cross],
        ["SE MAIN ST", "SE 30TH AVE"],
        [1500, 1500],
        [spec.rank[front_code], spec.rank[cross_code]],
        key="street_class_portland",
    )


def _read(w: float, front_code: str, cross_code: str = "LS") -> tuple[str, str]:
    # The lot's west line 20 ft east of the cross street's centreline, its
    # front 20 ft north of the front street's.
    edges = json.dumps(
        [
            [X0, Y0, X0 + w, Y0, "F"],
            [X0 + w, Y0, X0 + w, Y0 + 200, "S"],
            [X0 + w, Y0 + 200, X0, Y0 + 200, "R"],
            [X0, Y0 + 200, X0, Y0, "S"],
        ]
    )
    front = LineString(((X0 - 600, Y0 - 20), (X0 + w + 600, Y0 - 20)))
    cross = LineString(((X0 - 20, Y0 - 300), (X0 - 20, Y0 + 300)))
    network = StreetNetwork.build([front, cross], ["SE MAIN ST", "SE 30TH AVE"])
    return ds.read_lot(edges, [0.0], network, _map(front, cross, front_code, cross_code), _rules())


def test_a_lot_on_a_mapped_local_service_street() -> None:
    answer, why = _read(100.0, "LS")
    assert answer == ds.CLEAR, why
    # 20 ft of frontage, 20 to 40 ft from the cross street's centreline: a
    # driveway centreline can sit past 25 ft, but not 25 ft past the
    # right-of-way line with the apron: unread.
    answer, why = _read(20.0, "LS")
    assert answer == ds.UNREAD, why


def test_a_lot_on_a_mapped_major_city_traffic_street_near_the_corner() -> None:
    # 100 ft of frontage starting 20 ft from the cross street's centreline:
    # 150 ft signalized cannot be shown, 75 ft unsignalized can: unread.
    answer, why = _read(100.0, "MCT")
    assert answer == ds.UNREAD, why
    # 40 ft: short of 75 ft from the centreline everywhere.
    answer, why = _read(40.0, "MCT")
    assert answer == ds.BLOCKED, why


def test_a_lot_on_a_regional_trafficway_is_unread() -> None:
    answer, why = _read(400.0, "RT")
    assert answer == ds.UNREAD and "not read" in why


# --- the quieter street on the drawing ------------------------------------


def test_portland_sends_a_corner_lots_driveway_to_the_lowest_class() -> None:
    from flats.encode.load import load_trusted

    corpus = load_trusted(strict=False).rules
    for zone in ("R5", "R2.5", "RM1", "RM2"):
        resolved = corpus.resolve("or/multnomah/portland", zone)
        got = resolved.values["corner_access_street"]
        assert got.value == "lowest_class", zone
        assert got.prov.quote == f"{DOC}#L78", zone
