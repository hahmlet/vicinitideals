"""Which supplier a pasted link belongs to (app/factory/domains.py): read as text, never fetched."""

from __future__ import annotations

import pytest

from app.factory.domains import domains_of, host_of, read_website, supplier_for, taken_by

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("text", "host"),
    [
        ("https://www.HomeDepot.com/p/2x6/123?x=a@b#c", "homedepot.com"),
        ("homedepot.com", "homedepot.com"),
        ("  www.homedepot.com:443/p ", "homedepot.com"),
        ("http://pro.homedepot.com.", "pro.homedepot.com"),
        ("//mcmaster.com/91251A", "mcmaster.com"),
        ("GV0388", None),
        ("1234.56", None),
        ("192.168.1.1", None),
        ("localhost", None),
        ("", None),
        ("see homedepot.com", None),
        ("ftp://homedepot.com", None),
        ("javascript://homedepot.com/%0a", None),
        ("bob@homedepot.com", None),
        ("https://homedepot.com@evil.com", None),
        ("https://homedepot.com\\@evil.com", None),
        ("https://[bad", None),
        ("https://homedepot.com:port/", None),
        ("-bad.com", None),
    ],
)
def test_host_of(text: str, host: str | None) -> None:
    assert host_of(text) == host


def test_read_website_takes_several_and_names_the_bad_one() -> None:
    assert read_website("https://www.A.com/x, b.co.uk,a.com") == (["a.com", "b.co.uk"], None)
    assert read_website(" , ") == ([], None)
    assert read_website("a.com, not-a-domain") == ([], "not-a-domain")


@pytest.mark.parametrize(
    ("name", "domain"),
    [
        ("Home Depot", "homedepot.com"), ("the HOME-DEPOT", "homedepot.com"), ("HD", "homedepot.com"),
        ("McMaster-Carr", "mcmaster.com"), ("McMaster", "mcmaster.com"),
        ("SupplyHouse", "supplyhouse.com"), ("Supply House.com", "supplyhouse.com"),
        ("ULINE", "uline.com"), ("Contract Furnishings Mart", "cfmfloors.com"),
        ("CFM", "cfmfloors.com"), ("CFM Floors", "cfmfloors.com"),
    ],
)  # fmt: skip
def test_known_suppliers_start_with_their_domain(name: str, domain: str) -> None:
    assert domains_of({"name": name}) == [domain]
    assert domains_of({"name": name, "website": ""}) == []
    assert domains_of({"name": name, "website": "other.com"}) == ["other.com"]


def test_supplier_for() -> None:
    sups = [{"id": "hd", "name": "HD"}, {"id": "x", "name": "Yard", "website": "yard.com, shop.net"}, {"id": "n", "name": "Undecided"}]
    assert supplier_for("https://www.homedepot.com/p/1", sups) == "hd"
    assert supplier_for("pro.homedepot.com/p/1", sups) == "hd"
    assert supplier_for("shop.net/a", sups) == "x"
    for no in ("https://nothomedepot.com", "https://homedepot.com.evil.com", "https://evil.com/homedepot.com", "https://uline.com/x", "12345", ""):
        assert supplier_for(no, sups) is None
    # the closer match wins; a tie is left blank
    assert supplier_for("pro.homedepot.com", [*sups, {"id": "p", "name": "Pro", "website": "pro.homedepot.com"}]) == "p"
    assert supplier_for("homedepot.com", [*sups, {"id": "h2", "name": "Home Depot"}]) is None


def test_taken_by() -> None:
    sups = [{"id": "hd", "name": "HD"}, {"id": "x", "name": "Yard"}]
    assert taken_by(["a.com", "homedepot.com"], sups, but="x") == ("homedepot.com", sups[0])
    assert taken_by(["homedepot.com"], sups, but="hd") is None
