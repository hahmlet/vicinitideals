"""Matching an OM to the same property, and its lines to a deal's (FOLLOWUPS 275)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.services.om_merge import Line, Place, beds_baths, pair, parse_address, same_address, tax_lots
from app.services.om_merge import _UNIT_KEYS, _figure, _money, plain_number


@pytest.mark.parametrize("a, b", [
    ("928 FIR STREET S | Salem, OR 97302", "928 Fir St S, Salem, OR, 97302"),
    ("110-162 NW 15th Ave. Gresham, OR 97030", "110 NW 15th Avenue, Gresham, Oregon 97030"),
    ("1570-1590 James Street", "1570 James St, Woodburn, OR 97071"),
    ("1700 Bailey Hill Road, Eugene, OR, 97402", "1700 Bailey Hill Rd, Eugene"),
    ("51376 Preble Way | La Pine, OR", "51376 PREBLE WAY, LA PINE, OR, 97739"),
    ("12 Southeast Oak St, Portland", "12 SE Oak St, Portland, OR 97214"),
    ("400 St Johns Ave, Portland", "400 St. Johns Avenue, Portland"),
])
def test_one_address_written_two_ways(a, b):
    assert same_address(parse_address(a), parse_address(b))


@pytest.mark.parametrize("a, b", [
    ("110 NW 15th Ave, Gresham", "110 SW 15th Ave, Gresham"),
    ("110 NW 15th Ave, Gresham", "112 NW 15th Ave, Gresham"),
    ("100 Main St, Salem, OR", "100 Main St, Bend, OR"),
    ("100 Main St, Salem, OR 97301", "100 Main St, Salem, OR 97302"),
    ("Bailey Hill Rd & Westleigh St, Eugene", "Bailey Hill Rd & Westleigh St, Eugene"),
    ("", None),
])
def test_not_the_same_address(a, b):
    assert not same_address(parse_address(a), parse_address(b))


def test_a_shared_tax_lot_is_the_same_property():
    a = Place.of("Bailey Hill Rd", "R12-345-67 | 17 04 03 00 01200")
    assert a.same(Place.of(None, "17040300 01200"))
    assert not a.same(Place.of(None, "17040300 01300"))
    assert tax_lots("n/a, 12") == frozenset()


@pytest.mark.parametrize("name, want", [
    ("2BR/1BA", (2, 1.0)), ("2 Bed 1 Bath", (2, 1.0)), ("2x1", (2, 1.0)), ("2/1.5", (2, 1.5)),
    ("3 Bedroom / 2.5 Bath Townhome", (3, 2.5)), ("2 BR 850 SF", (2, None)), ("Studio", (0, None)),
    ("Retail suite", None), ("Unit 1590B", None),
])
def test_beds_and_baths_from_a_unit_type(name, want):
    assert beds_baths(name) == want


def test_lines_pair_by_name_then_by_beds_when_only_one_fits():
    def u(name, rent):
        return Line(name, Decimal(rent))

    deal = [u("2BR/1BA Rent", 1400), u("2BR/1BA Rent", 1500), u("1BR/1BA Rent", 1200), u("Cottage Rent", 900)]
    new = [u("2BR/1BA", 1510), u("2BR/1BA", 1400), u("1 Bed 1 Bath", 1250), u("3BR/2BA", 1900)]
    got = [(a.name if a else None, b.name if b else None, float(b.amount) if b else None)
           for a, b in pair(deal, new, _UNIT_KEYS)]
    assert got == [
        ("2BR/1BA Rent", "2BR/1BA", 1400.0), ("2BR/1BA Rent", "2BR/1BA", 1510.0),
        ("1BR/1BA Rent", "1 Bed 1 Bath", 1250.0), ("Cottage Rent", None, None), (None, "3BR/2BA", 1900.0),
    ]
    # Two kinds of two-bedroom: which is which cannot be told, so neither pairs.
    loose = pair([u("2 Bed 1 Bath A", 1), u("2 Bed 1 Bath B", 2)], [u("2x1", 3)], _UNIT_KEYS)
    assert [bool(a and b) for a, b in loose] == [False, False, False]


@pytest.mark.parametrize("said", ["1e999999", "1e-999999", "NaN", "9" * 40, "", None, "call broker"])
def test_a_silly_number_is_no_number_and_never_written_out(said):
    assert plain_number(said) is None
    assert len(_money(said)) < 50 and len(_figure(said)) < 50


def test_ordinary_numbers_still_read():
    assert plain_number("$2,400,000") == 2_400_000
    assert plain_number("6.25%") == Decimal("6.25")
    assert plain_number("0e999999") == 0 and plain_number("0.00") == 0
    # A worked-out number carries more digits than anyone would type.
    assert plain_number(Decimal(1) / Decimal(30)) is not None
