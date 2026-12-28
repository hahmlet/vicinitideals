"""The theoretical maximum beside a lot's price per home (FOLLOWUPS 561)."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import pytest

from flats.encode.load import load_trusted
from flats.rules.resolver import RuleSet
from flats.score import homes_per_lot as h
from flats.score import price as p

CFG = p.settings()
DOCS = Path(h.__file__).resolve().parents[1] / "provenance" / "docs"
FOUR = h.LotLimit(homes=4, cite="four", land_per_lot=Decimal(7000), land_cite="land")


def _homes(area, **kw):
    got = h.most_homes(area, CFG, **kw)
    return (got.homes, got.basis) if got else None


@pytest.fixture(scope="module")
def limits():
    layers = load_trusted(strict=False).layers
    ruleset = RuleSet(layers)
    return h.lot_limits(ruleset), ruleset


def test_size_alone_counts_a_building_per_4500_and_takes_roads_from_three():
    assert _homes(None) is None and _homes(0) is None
    assert _homes(8_999) is None  # one building: no more than is already shown
    assert _homes(9_000) == (8, h.UNREAD)
    assert _homes(13_500) == (8, h.UNREAD)  # 3 buildings less a quarter for roads
    assert _homes(43_560) == (28, h.UNREAD)


def test_the_density_limits_the_rules_hold_still_bite():
    assert _homes(20_000, cap=p.ZoneCap(du_per_acre=Decimal(10))) is None
    assert _homes(20_000, cap=p.ZoneCap(du_per_acre=Decimal(20))) == (8, h.UNREAD)
    assert _homes(20_000, cap=p.ZoneCap(du_per_acre=Decimal(20), density_on_net_area=True), net_area_sqft=15_000) is None
    assert _homes(20_000, cap=p.ZoneCap(unit_lot_sqft=Decimal(2_500))) == (8, h.UNREAD)
    assert _homes(20_000, cap=p.ZoneCap(max_units=Decimal(4))) is None


def test_four_to_a_lot_goes_higher_only_where_the_land_can_be_divided():
    # 3701 SE Van Water St, Portland R7.
    got = h.most_homes(15_195, CFG, limit=FOUR)
    assert got == h.MostHomes(8, h.DIVIDED, "land")
    assert _homes(13_999, limit=FOUR) is None  # one lot of 7,000 and a bit
    assert _homes(43_560, limit=FOUR) == (24, h.DIVIDED)  # six lots of 7,000, though its size says 28
    # No size read for a new lot: the code's own four stands.
    assert _homes(43_560, limit=h.LotLimit(homes=4)) is None
    # A most-homes figure in the rules is for one lot, so dividing gets past it.
    assert _homes(15_195, limit=FOUR, cap=p.ZoneCap(max_units=Decimal(4))) == (8, h.DIVIDED)


def test_homes_per_acre_and_floor_area_limits_hold_the_count_down():
    assert _homes(20_000, limit=h.LotLimit(per_acre=Decimal(16))) is None
    assert _homes(43_560, limit=h.LotLimit(per_acre=Decimal(16))) == (16, h.ACRE)
    assert _homes(43_560, limit=h.LotLimit(per_acre=Decimal(20), divided=True)) == (20, h.DIVIDED)
    assert _homes(9_000, limit=h.LotLimit(far=Decimal(1))) == (8, h.FLOOR)
    assert _homes(20_000, limit=h.LotLimit(far=Decimal("0.5"))) == (8, h.FLOOR)
    assert _homes(9_000, limit=h.LotLimit(far=Decimal("0.5"))) is None


def test_the_floor_area_is_the_building_screened_today():
    from app.api.routers.ui_flats import _designs

    active = _designs()[0]
    assert CFG.pod_floor_sqft == active.footprint.width_ft * active.footprint.depth_ft * active.stories


def test_the_real_rows_read_as_the_code_prints_them(limits):
    held, _ = limits
    assert held[("or/multnomah/portland", "R7")].land_per_lot == 7000
    assert held[("or/multnomah/portland", "RM2")].far == Decimal("1.5")
    assert held[("or/washington/_unincorporated", "R-5")].homes == 4
    assert held[("or/washington/hillsboro", "MR-2")].per_acre == Decimal("21.25")
    assert ("or/clackamas/milwaukie", "R-MD") not in held  # unread: no limit is made up


def test_every_row_names_a_real_zone_one_limit_and_text_that_is_there(limits):
    held, ruleset = limits
    zones = [(layer, zone) for layer, rows in h.rows().items() for row in rows for zone in row["zones"]]
    assert len(zones) == len(set(zones)) == len(held)
    for layer, rows in h.rows().items():
        for row in rows:
            assert sum(key in row for key in ("homes", "per_acre", "floor_area")) == 1, row
            assert bool(row.get("land_per_lot")) == bool(row.get("land_cite")), row
            text = ""
            for cite in (row["cite"], row.get("land_cite")):
                for part in (cite or "").split("; ") if cite else ():
                    path, spans = part.split("#")
                    lines = (DOCS / path).read_text(encoding="utf-8").splitlines()
                    for a, b in re.findall(r"L(\d+)(?:-L(\d+))?", spans):
                        assert 0 < int(a) <= int(b or a) <= len(lines), part
                        text += "\n".join(lines[int(a) - 1 : int(b or a)]) + "\n"
            squeezed = re.sub(r"[\s,]", "", text)
            # The figure itself is in the lines cited.
            if "per_acre" in row:
                assert f"{row['per_acre']:g}" in squeezed, row
            for zone in row["zones"]:
                assert zone in ruleset.layers[layer].zones, (layer, zone)
                land = (row.get("land_per_lot") or {}).get(zone)
                if land:
                    assert str(land) in squeezed, (layer, zone)
                    # Never under the smallest lot the rules let the building stand on.
                    smallest = ruleset.resolve(layer, zone, lot={"lot_sqft": 15_000.0}).values["min_lot_sqft"]
                    assert land >= smallest.value, (layer, zone)
