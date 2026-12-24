"""A drive on a Forest Grove collector whose neighbours in reach are houses
(FOLLOWUPS 513; rulings.yaml 2026-12-24-house-drives-not-counted, coordinator
call).

The city spaces curb cuts 85 to 275 ft apart on a collector by its speed
limit, and leaves those serving one- and two-family houses out of the measure.
What must never clear: a lot near anything but a plain house on its own side
of the street, a county road, an arterial, a commercial zone, or a drive drawn
off the stretch that was cleared.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter

import pandas as pd
import pytest
import shapely
import shapely.affinity
import yaml
from shapely.geometry import LineString, box

from flats.geom import driveway_spacing as ds
from flats.geom import house_drives as hd
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import street_key
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

#: The tree of zone files.
JURISDICTIONS_ROOT = AREAS_ROOT.parent / "jurisdictions"
FOREST_GROVE = "or/washington/forest-grove"
WIDE = 80.0
#: Neighbours to the west and east of the lot, each ``WIDE`` ft along the street.
EACH_WAY = 6
STREET_Y = Y0 - 30
PUBLIC, PRIVATE, ALLEY = 1500, 1800, 1600


def _held() -> hd.HouseDrives:
    held = ds.load_rules()[FOREST_GROVE].house_drives
    assert held is not None
    return held


def _lot_box(k: int) -> shapely.Polygon:
    """The ``k``-th lot along the lot's side; 0 the lot itself."""
    return box(X0 + k * WIDE, Y0, X0 + (k + 1) * WIDE, Y0 + 120)


def _across(k: int) -> shapely.Polygon:
    return box(X0 + k * WIDE, Y0 - 180, X0 + (k + 1) * WIDE, Y0 - 60)


def _read(
    monkeypatch, *, name="Hawthorne", not_house=(), lots=None, gone=(), more=(), streets=(), cls="collector",
    owner=1, houses=True,
):
    """The lot's answer. Every lot each way is a house but ``not_house`` (by
    place), ``gone`` (ground in no taxlot) and ``more`` (added, not houses);
    ``streets`` are ``(line, type, name)`` beside the collector."""
    held: dict[object, shapely.Polygon] = {
        k: _lot_box(k) for k in range(-EACH_WAY, EACH_WAY + 1) if k not in gone
    }
    held.update({("across", k): _across(k) for k in range(-EACH_WAY, EACH_WAY + 1)})
    held.update(lots or {})
    held.update({("more", n): g for n, g in enumerate(more)})
    keys = list(held)
    fabric = ds.Fabric.build([held[k] for k in keys])
    house = frozenset(
        n for n, k in enumerate(keys)
        if k not in not_house and not (isinstance(k, tuple) and k[0] in ("more", "across"))
    )
    far = EACH_WAY * WIDE + 600
    lines = [(LineString(((X0 - far, STREET_Y), (X0 + far, STREET_Y))), PUBLIC, name), *streets]
    network = StreetNetwork.build([g for g, _, _ in lines], [n for _, _, n in lines])
    ends = ds.StreetEnds.build(network, [t for _, t, _ in lines], [t == ALLEY for _, t, _ in lines])
    monkeypatch.setattr(ds, "chain_class", lambda *_a, **_k: cls)
    monkeypatch.setattr(ds, "line_rank", lambda *_a, **_k: owner)
    edges = json.dumps([
        [X0, Y0, X0 + WIDE, Y0, "F"], [X0 + WIDE, Y0, X0 + WIDE, Y0 + 120, "S"],
        [X0 + WIDE, Y0 + 120, X0, Y0 + 120, "R"], [X0, Y0 + 120, X0, Y0, "S"],
    ])
    each: list = []
    got = ds.read_lot(
        edges, [0.0], network, None, ds.load_rules()[FOREST_GROVE], fabric=fabric, ends=ends, each=each,
        houses=hd.Ground(object(), house) if houses else None,
    )
    return got, each


def _drive(at: float, wide: float = 20.0) -> LineString:
    return LineString(((X0 + at, Y0), (X0 + at + wide, Y0)))


# --- what clears ------------------------------------------------------------


def test_a_collector_lot_among_houses_clears(monkeypatch) -> None:
    (answer, why), each = _read(monkeypatch)
    assert answer == ds.CLEAR, why
    assert "2026-12-24-house-drives-not-counted" in why and "105 ft" in why
    assert ds.span_clear(each, _drive(30.0), 20.0) is True


def test_without_the_houses_read_it_stays_barred(monkeypatch) -> None:
    assert _read(monkeypatch, houses=False)[0][0] == ds.BLOCKED


def test_what_stands_across_the_street_is_not_counted(monkeypatch) -> None:
    # Every lot across is no house here, and the lot still clears; the same
    # lot beside it on its own side bars it.
    assert _read(monkeypatch)[0][0] == ds.CLEAR
    assert _read(monkeypatch, not_house={1})[0][0] == ds.BLOCKED


# --- the distance -----------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "nearest", "want"),
    [
        # 25 mph: 105 ft and two 6 ft wings. A lot that begins 80 ft past the
        # lot's line leaves the drive the far 48 ft or so; one next door, none.
        ("Hawthorne", 2, ds.CLEAR), ("Hawthorne", 1, ds.BLOCKED),
        # 35 mph, 150 ft: 162 ft from a lot 160 ft past the line.
        ("19th", 3, ds.CLEAR), ("19th", 2, ds.BLOCKED),
        # No published speed: 275 ft.
        ("Nowhere St", 5, ds.CLEAR), ("Nowhere St", 3, ds.BLOCKED),
    ],
)
def test_the_figure_follows_the_streets_speed(monkeypatch, name, nearest, want) -> None:
    (answer, why), _ = _read(monkeypatch, name=name, not_house={nearest})
    assert answer == want, why


def test_the_drawn_drive_keeps_the_distance_too(monkeypatch) -> None:
    # The nearest counted lot begins 160 ft east of the lot's west corner.
    _, each = _read(monkeypatch, not_house={2})
    assert ds.span_clear(each, _drive(5.0), 20.0) is True
    assert ds.span_clear(each, _drive(40.0), 20.0) is False


def test_a_street_with_a_speed_read_on_one_stretch_only() -> None:
    held = _held()
    key = street_key("Main")
    bounds = held.speeds[key].box
    assert bounds is not None
    x, y = (bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2
    assert held.figure([key], LineString(((x, y), (x + 60, y))))[0] == 105
    assert held.figure([key], LineString(((x, bounds[3] + 50), (x + 60, bounds[3] + 50))))[0] == 275
    assert held.figure([], LineString(((x, y), (x + 60, y))))[0] == 275
    # Two streets beside one frontage: the faster; one unread: the largest.
    assert held.figure([street_key("Hawthorne"), street_key("19th")], LineString(((x, y), (x + 9, y))))[0] == 150
    assert held.figure([street_key("Hawthorne"), "NOWHERE"], LineString(((x, y), (x + 9, y))))[0] == 275


# --- what counts as a driveway ----------------------------------------------


def test_ground_in_no_taxlot_beside_the_street_counts(monkeypatch) -> None:
    assert _read(monkeypatch, gone={1})[0][0] == ds.BLOCKED


def test_a_flag_lots_narrow_line_counts(monkeypatch) -> None:
    # The next lot is a house 20 ft wide at the street.
    pole = box(X0 + WIDE, Y0, X0 + WIDE + 20, Y0 + 120)
    rest = box(X0 + WIDE + 20, Y0, X0 + 2 * WIDE, Y0 + 120)
    assert _read(monkeypatch, lots={1: pole, 1.5: rest})[0][0] == ds.BLOCKED


@pytest.mark.parametrize(("keep", "counts"), [(117.0, False), (150.0, True)])
def test_ground_past_the_streets_end_counts_only_within_the_distance(keep, counts) -> None:
    # A lot across the street runs on past the street's end, 120 ft past the
    # lot's line, where neither side can be told.
    path = LineString(((X0 - 400, STREET_Y), (X0 + WIDE + 120, STREET_Y)))
    across = box(X0 - 400, Y0 - 180, X0 + 500, Y0 - 60)
    lots = [*(_lot_box(k) for k in range(-3, 4)), across]
    network = StreetNetwork.build([path], ["Hawthorne"])
    got = hd.counted(
        LineString(((X0, Y0), (X0 + WIDE, Y0))), path, _lot_box(0), keep, ds.Fabric.build(lots),
        frozenset(range(7)), network, [PUBLIC],
    )
    assert got is not None and any(g.intersects(across) for g in got) is counts


def _lane(to_y: float) -> LineString:
    return LineString(((X0 + 1.4 * WIDE, STREET_Y), (X0 + 1.4 * WIDE, to_y)))


@pytest.mark.parametrize("kind", [PRIVATE, ALLEY, None])
def test_a_private_road_or_an_alley_counts(monkeypatch, kind) -> None:
    assert _read(monkeypatch, streets=[(_lane(Y0 + 400), kind, "")])[0][0] == ds.BLOCKED


def test_a_private_road_across_the_street_does_not(monkeypatch) -> None:
    assert _read(monkeypatch, streets=[(_lane(Y0 - 400), PRIVATE, "")])[0][0] == ds.CLEAR


def test_a_house_beside_a_lot_with_no_street_counts(monkeypatch) -> None:
    # The lot behind the next door's touches no street: it may drive over it.
    behind = box(X0 + WIDE, Y0 + 120, X0 + 2 * WIDE, Y0 + 240)
    around = [
        box(X0 + 0, Y0 + 120, X0 + WIDE, Y0 + 240), box(X0 + 2 * WIDE, Y0 + 120, X0 + 3 * WIDE, Y0 + 240),
        box(X0 + 0, Y0 + 240, X0 + 3 * WIDE, Y0 + 300),
    ]
    assert _read(monkeypatch, more=[behind, *around])[0][0] == ds.BLOCKED


def _roll(tmp_path, **over):
    """A fabric of one lot (its roll row changed by ``over``) after a strip
    of street the county draws as a taxlot, which the places do not count."""
    row = {"TLID": "1N331AC00100", "LANDUSE": "SFR", "PROP_CODE": "101", "BLDGSQFT": 1400.0, **over}
    path = tmp_path / "s1_lots.parquet"
    pd.DataFrame([{**row, "TLID": "1N331ACROADS", "BLDGSQFT": 0.0}, row]).to_parquet(path)
    return path


@pytest.mark.parametrize(
    ("over", "house"),
    [
        ({}, True), ({"LANDUSE": "MFR"}, False), ({"LANDUSE": "VAC"}, False), ({"LANDUSE": None}, False),
        ({"PROP_CODE": "100"}, False), ({"PROP_CODE": "701"}, False), ({"PROP_CODE": None}, False),
        ({"PROP_CODE": "1019"}, False), ({"BLDGSQFT": 0.0}, False), ({"BLDGSQFT": None}, False),
        # The county gives it three addresses, or none.
        ({"TLID": "1N331AC00200"}, False),
    ],
)
def test_only_a_plain_house_is_left_out(tmp_path, over, house) -> None:
    got = hd.house_rows(_roll(tmp_path, **over), frozenset({"1N331AC00100"}))
    assert got == (frozenset({0}) if house else frozenset())


def test_a_taxlot_the_roll_holds_twice_is_no_house(tmp_path) -> None:
    path = _roll(tmp_path)
    frame = pd.read_parquet(path)
    pd.concat([frame, frame.tail(1)]).to_parquet(path)
    assert hd.house_rows(path, frozenset({"1N331AC00100"})) == frozenset()


# --- the street -------------------------------------------------------------


def test_a_crossing_street_does_not_end_the_measure(monkeypatch) -> None:
    # A side street 2 lots east, 30 ft each side of its line, and a shop past it.
    side = LineString(((X0 + 2 * WIDE + 30, STREET_Y), (X0 + 2 * WIDE + 30, Y0 + 900)))
    shop = box(X0 + 2 * WIDE + 60, Y0, X0 + 3 * WIDE + 60, Y0 + 120)
    lots = {2: shop}
    streets = [(side, PUBLIC, "Side St")]
    # No speed read: 287 ft reaches the shop from the whole line.
    assert _read(monkeypatch, name="Nowhere St", lots=lots, gone={3}, not_house={2}, streets=streets)[0][0] == ds.BLOCKED
    assert _read(monkeypatch, lots=lots, gone={3}, not_house={2}, streets=streets)[0][0] == ds.CLEAR


def test_a_corner_keeps_the_collectors_fifty_feet(monkeypatch) -> None:
    # A street down the lot's own east side, its line 30 ft off.
    side = LineString(((X0 + WIDE + 30, STREET_Y), (X0 + WIDE + 30, Y0 + 900)))
    lots = {k: shapely.affinity.translate(_lot_box(k), 60.0) for k in range(1, EACH_WAY + 1)}
    (answer, why), each = _read(monkeypatch, lots=lots, streets=[(side, PUBLIC, "Side St")])
    assert answer == ds.CLEAR, why
    assert ds.span_clear(each, _drive(5.0), 20.0) is True
    assert ds.span_clear(each, _drive(35.0), 20.0) is False


def test_a_street_that_does_not_follow_as_one_line_is_not_read(monkeypatch) -> None:
    # The street splits in two of the same name just past the next lot.
    far = X0 + 2 * WIDE
    run = [
        (LineString(((X0 - 2000, STREET_Y), (far, STREET_Y))), PUBLIC, "Hawthorne"),
        (LineString(((far, STREET_Y), (far + 900, STREET_Y + 90))), PUBLIC, "Hawthorne"),
        (LineString(((far, STREET_Y), (far + 900, STREET_Y - 90))), PUBLIC, "Hawthorne"),
    ]
    network = StreetNetwork.build([g for g, _, _ in run], [n for _, _, n in run])
    line = LineString(((X0, Y0), (X0 + WIDE, Y0)))
    assert hd.street_along(line, (0,), network, (PUBLIC,) * 3, 150.0) is None
    # The name turns off down a side street and another road runs straight on.
    turned = [run[0][0], LineString(((far, STREET_Y), (far, STREET_Y - 900))), LineString(((far, STREET_Y), (far + 900, STREET_Y)))]
    off = StreetNetwork.build(turned, ["Hawthorne", "Hawthorne", "Other"])
    assert hd.street_along(line, (0,), off, (PUBLIC,) * 3, 150.0) is None
    one = hd.street_along(line, (0,), network, (PUBLIC,) * 3, 60.0)
    assert one is not None and one.length > 200


def test_a_bend_adds_to_the_distance_kept() -> None:
    quarter = LineString([(math.cos(t / 20 * math.pi / 2), math.sin(t / 20 * math.pi / 2)) for t in range(21)])
    assert hd._bend(quarter) == pytest.approx(math.pi / 2, abs=0.1)
    assert hd._bend(LineString(((0, 0), (5, 0), (9, 0)))) == 0


# --- what stays barred whatever the neighbours are ---------------------------


def test_the_holds_that_stay(monkeypatch) -> None:
    assert _read(monkeypatch, cls="arterial")[0][0] == ds.BLOCKED
    # A street the city does not own (a county road or state highway), or whose
    # owner is not read.
    assert _read(monkeypatch, owner=None)[0][0] == ds.BLOCKED


def test_every_commercial_zone_of_the_city_is_held() -> None:
    # 17.8.135 C asks a shared drive in all commercial zones; the zones not
    # held are the homes', the institutions' and the industrial ones.
    path = JURISDICTIONS_ROOT / "or/washington/forest-grove.yaml"
    zones = set(yaml.safe_load(path.read_text(encoding="utf-8"))["zones"])
    assert zones - _held().held_zones == {"SR", "R-7", "R-5", "RM", "RH", "INST", "LI", "GI", "BIP"}


# --- the text and the held files ---------------------------------------------


def _printed(quote: str) -> str:
    doc, span = quote.split("#L")
    out: list[str] = []
    text = ProvenanceStore().text_path(doc).read_text(encoding="utf-8").splitlines()
    for piece in span.split(","):
        lo, hi = (int(v.strip("L")) for v in (piece.split("-") * 2)[:2])
        out += text[lo - 1 : hi]
    return " ".join(" ".join(out).split())


def test_the_code_prints_every_figure_beside_its_speed() -> None:
    held = _held()
    assert held.words in _printed(held.quote)
    assert "same side of any such street" in _printed(held.side_quote)
    words = ["Eighty-five", "One hundred five", "One hundred twenty-five", "One hundred fifty",
             "One hundred eighty-five", "Two hundred thirty", "Two hundred seventy-five"]
    assert [f[1] for f in held.figures] == [85, 105, 125, 150, 185, 230, 275]
    for (top, _, quote), word in zip(held.figures, words, strict=True):
        line = _printed(quote)
        assert f"{word} feet where the speed limit is" in line
        assert (f"{top:g} mph" in line) if top != math.inf else ("50 mph or greater" in line)
    assert "commercial" in _printed(held.held_quote)


def test_only_forest_grove_is_opened_and_only_its_collectors() -> None:
    opened = {k: r.house_drives for k, r in ds.load_rules().items() if r.house_drives is not None}
    assert set(opened) == {FOREST_GROVE}
    assert opened[FOREST_GROVE].on == {"collector"}
    assert "collector" in ds.load_rules()[FOREST_GROVE].frontage  # barred without the houses


def test_every_speed_names_what_printed_it() -> None:
    held = json.loads((AREAS_ROOT / "or/washington/forest-grove/posted-speed.json").read_text(encoding="utf-8"))
    docs = held["source"]["orders"]["documents"]
    assert all(len(d["sha256"]) == len(hashlib.sha256().hexdigest()) for d in docs.values())
    names = Counter(street_key(s["centreline"]) for s in held["streets"])
    assert max(names.values()) == 1
    # Metro's street file leaves the street type off: no other collector of
    # the city may share the name a speed is read by.
    classes = json.loads((AREAS_ROOT / "or/washington/forest-grove/street-class.geojson").read_text(encoding="utf-8"))
    kinds: dict[str, set[str]] = {}
    for f in classes["features"]:
        if "Collector" in f["properties"]["tsp_class"]:
            kinds.setdefault(street_key(f["properties"]["STREETNAME"]), set()).add(f["properties"]["FTYPE"])
    for s in held["streets"]:
        assert s["mph"] in {25, 35, 40} and s["read"], s["name"]
        assert f"{s['centreline']} {' '.join(kinds[street_key(s['centreline'])])}" == s["name"]


def test_an_entry_not_spaced_from_every_corner_is_refused() -> None:
    raw = {
        "order": ["local", "collector"], "opens": ["collector"], "wing_ft": 6, "cite": "c", "quote": "q",
        "words": "w", "side_quote": "q", "ruling": "r", "owner_map": "m", "held_zones": [], "held_cite": "c",
        "held_quote": "q", "speeds": "or/washington/forest-grove/posted-speed.json",
        "addresses": "or/washington/forest-grove/site-addresses.json",
        "figures": [{"up_to_mph": 25, "figure_ft": 105, "quote": "q"}, {"figure_ft": 275, "quote": "q"}],
    }
    with pytest.raises(ValueError, match="not spaced"):
        hd.parse("x", raw, ())
    with pytest.raises(ValueError, match="must rise"):
        hd.parse("x", {**raw, "figures": raw["figures"][:1]}, ())
    assert hd.parse("x", None, ()) is None
