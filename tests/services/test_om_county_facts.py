"""What the OM leaves out, from the county's records (Steph 12-23).

Recorded pages only (``tests/fixtures/om_county_facts``, taken 2026-12-23,
owner names scrubbed); no network.
"""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import om_county_facts as ocf
from app.services import om_taxlot
from app.services.om_reader import OmField, OmLine
from app.services.om_rent import settle_taxes

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "om_county_facts"


def _fix(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


class FakeWeb:
    """Answers from recorded pages by URL; records every request."""

    def __init__(self, *, json_answers=None, pages=None, pdfs=None):
        self.json_answers = json_answers or []  # (url part, where part, payload)
        self.pages = pages or {}  # url part -> text
        self.pdfs = pdfs or {}
        self.calls: list[tuple] = []

    async def json(self, url, params):
        self.calls.append(("json", url, dict(params)))
        where = params.get("where", "") + params.get("geometry", "")
        for part, needle, payload in self.json_answers:
            if part in url and needle in where:
                return payload
        return {"features": []}

    async def text(self, url, *, params=None, headers=None, data=None):
        self.calls.append(("text", url, params, headers, data))
        for part, page in self.pages.items():
            if part in url:
                return page
        return None

    async def pdf_text(self, url):
        self.calls.append(("pdf", url))
        return next((t for part, t in self.pdfs.items() if part in url), None)


TOPANGA = json.loads(_fix("metro_r143136.json"))
MULTCO_PAGES = {"Property-Search-Subscribed": _fix("multco_search.html"),
                "Property-Detail/PropertyQuickRefID/R143136": _fix("multco_detail.html")}


def _topanga_web() -> FakeWeb:
    return FakeWeb(json_answers=[("portlandmaps", "R143136", TOPANGA)], pages=MULTCO_PAGES)


async def _flats(county, tlid):
    assert (county, tlid) == ("Multnomah", "1N1E33CA  -05800")
    return {"area_sqft": Decimal("5724.76"), "as_of": "2026-10-01",
            "assessor": {"year_built": 1909, "building_sqft": 20716.0, "assessed_value": 1242320.0}}


# --- the county pages ------------------------------------------------------------


@pytest.mark.parametrize("name, account, amount", [
    ("multco_detail.html", "R143136", "35314.36"),
    ("washco_detail.html", "R589651", "12645.50"),
    # Josephine's special assessments sit in a table inside the row.
    ("josephine_detail.html", "R300278", "6591.49"),
])
def test_tyler_pages_give_the_latest_total_billed(name, account, amount):
    """The three Tyler sites order their columns differently: by header."""
    assert ocf.tyler_bill(_fix(name), account) == (Decimal(amount), "2026-27")


def test_a_tyler_page_for_another_account_gives_nothing():
    assert ocf.tyler_bill(_fix("washco_detail.html"), "R999999") is None
    assert ocf.tyler_bill("<html>no bills</html>", "R589651") is None


def test_deschutes_takes_the_newest_certified_tax():
    assert ocf.deschutes_bill(_fix("deschutes_tax.html")) == (Decimal("4002.91"), "2026-27")


@pytest.mark.parametrize("name, account, amount", [
    ("clackamas_statement.txt", "00927313", "6134.58"),
    ("yamhill_statement.txt", "210578", "2049.65"),
])
def test_statements_give_the_tax_before_discount(name, account, amount):
    """Not the discounted amount due, not last year's."""
    assert ocf.statement_bill(_fix(name), account) == (Decimal(amount), "2026-27")
    assert ocf.statement_bill(_fix(name), "11111111") is None


@pytest.mark.asyncio
async def test_multnomah_finds_the_party_then_reads_the_bills_with_the_site_as_referrer():
    web = FakeWeb(pages=MULTCO_PAGES)
    bill = await ocf.multnomah_tax(web, "R143136")
    assert bill == ocf.TaxBill(Decimal("35314.36"), "2026-27",
                               "https://multcoproptax.com/Property-Search-Subscribed?searchtext=R143136")
    detail = [c for c in web.calls if "Property-Detail" in c[1]][0]
    assert detail[1].endswith("/PropertyQuickRefID/R143136/PartyQuickRefID/O0247531")
    assert detail[3] == {"Referer": "https://multcoproptax.com/"}


@pytest.mark.asyncio
async def test_clackamas_reads_the_statement_the_search_names(monkeypatch):
    monkeypatch.setattr(ocf, "_recent_years", lambda today=None: [2026, 2025])
    web = FakeWeb(pages={"taxstatements/search/results": _fix("clackamas_search.json")},
                  pdfs={"7b4ff934-fd81-42fc-a766-185a4015a64b": _fix("clackamas_statement.txt")})
    bill = await ocf.clackamas_tax(web, "00927313")
    assert (bill.amount, bill.year) == (Decimal("6134.58"), "2026-27")
    post = [c for c in web.calls if c[0] == "text"][0]
    assert post[4] == {"tax_year": "2026", "parcel_number": "00927313", "situs": ""}


def test_lane_takes_the_taxes_before_discount_on_its_statement_page():
    """Not the discounted $199,035.00 due, not last year's $200,095.45."""
    assert ocf.lane_bill(_fix("lane_statement.html"), "1046869") == (Decimal("205190.72"), "2026-27")
    assert ocf.lane_bill(_fix("lane_statement.html"), "1046870") is None
    # A year not yet billed: the page comes back with its fields empty.
    empty = '<span id="Account"></span><span id="TaxPeriod"></span>&nbsp;TAXES BEFORE DISCOUNT<span id="TotalDue"></span>'
    assert ocf.lane_bill(empty, "1046869") is None


@pytest.mark.asyncio
async def test_lane_asks_the_newest_billed_year_first(monkeypatch):
    monkeypatch.setattr(ocf, "_recent_years", lambda today=None: [2026, 2025])
    web = FakeWeb(pages={"ViewStatement/1046869/2026": _fix("lane_statement.html")})
    bill = await ocf.lane_tax(web, "1046869")
    assert bill == ocf.TaxBill(Decimal("205190.72"), "2026-27",
                               "https://apps.lanecounty.org/PropertyAccountInformation/ViewStatement/1046869/2026")


def test_marion_takes_the_taxes_levied_on_its_summary_page():
    assert ocf.marion_bill(_fix("marion_summary.html"), "107267") == (Decimal("28787.49"), "2026-27")
    assert ocf.marion_bill(_fix("marion_summary.html"), "107268") is None
    # Without the disclaimer accepted the site answers with its disclaimer page.
    assert ocf.marion_bill(_fix("marion_disclaimer.html"), "107267") is None


MARION_PAGES = {"Default.aspx": _fix("marion_disclaimer.html"),
                "PropertySummary.aspx?pid=107267": _fix("marion_summary.html")}


@pytest.mark.asyncio
async def test_marion_accepts_the_disclaimer_then_reads_the_summary():
    web = FakeWeb(pages=MARION_PAGES)
    bill = await ocf.marion_tax(web, "107267")
    assert bill == ocf.TaxBill(Decimal("28787.49"), "2026-27",
                               "https://mcasr.co.marion.or.us/PropertySummary.aspx?pid=107267")
    get, post, summary = [c for c in web.calls if c[0] == "text"]
    assert get[1] == post[1] == "https://mcasr.co.marion.or.us/Default.aspx" and get[4] is None
    assert post[4]["ctl00$ContentPlaceHolder1$Accept"] == "Accept"
    assert post[4]["__VIEWSTATE"] and "__EVENTVALIDATION" in post[4]
    assert summary[1].endswith("/PropertySummary.aspx?pid=107267")


@pytest.mark.asyncio
async def test_marion_with_no_disclaimer_form_asks_nothing_more():
    web = FakeWeb(pages={"Default.aspx": "<html>down for maintenance</html>"})
    assert await ocf.marion_tax(web, "107267") is None
    assert len(web.calls) == 1


def test_jackson_takes_the_newest_year_put_on_the_roll():
    """Its account history, not its tax calculator (which also projects
    the years not yet billed)."""
    assert ocf.jackson_bill(_fix("jackson_history.txt"), "10942530") == (Decimal("65853.51"), "2026-27")
    assert ocf.jackson_bill(_fix("jackson_history.txt"), "10942531") is None


def test_a_jackson_roll_correction_counts_and_a_credit_transfer_does_not():
    text = ("Tax Account # 10586884\n"
            "2026 ADVALOREM 11-15-2026 IMPOSED TAXROLL 11-15-2026 $0.00 $3,604.47 $0.00 $0.00 $0.00\n"
            "2026 ADVALOREM 11-15-2026 IMPOSED TAXROLL 11-15-2026 $0.00 ($0.10) $0.00 $0.00 $0.00\n"
            "2026 ADVALOREM 11-15-2026 IMPOSED TRANSFER TO 2027 11-15-2026 $0.00 ($561.75) $0.00 $0.00 $0.00\n"
            "2026 ADVALOREM 11-15-2026 PAYMENT RECEIPT 10-21-2026 $3,496.34 ($3,604.47) $108.13 $0.00 $0.00\n"
            "2025 ADVALOREM 11-15-2025 IMPOSED TAXROLL 11-15-2025 $0.00 $3,414.16 $0.00 $0.00 $0.00\n")
    assert ocf.jackson_bill(text, "10586884") == (Decimal("3604.37"), "2026-27")


def test_bills_are_asked_for_from_october():
    assert ocf._recent_years(dt.date(2026, 12, 23)) == [2026, 2025]
    assert ocf._recent_years(dt.date(2026, 9, 30)) == [2025, 2024]


# --- the lookup -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_topanga_r_number_takes_flats_copy_then_the_tax_bill():
    """Steph 12-23: R143136 printed, lot size and tax empty."""
    web = _topanga_web()
    found = await ocf.look_up("R143136", "2157 W Burnside Street, Portland, OR 97210", web=web, flats=_flats)
    assert (found.county, found.account, found.tlid) == ("Multnomah", "R143136", "1N1E33CA  -05800")
    facts = found.facts
    # The lot size is the county's own recorded figure, not FLATS' mapped 5,725.
    assert (facts["lot_size"].value, facts["lot_size"].shown) == (Decimal(5820), "5,820 SF")
    assert facts["lot_size"].source == "Multnomah County's assessor records (Portland Maps regional tax lots)"
    # The roll values: FLATS' copy first.
    assert facts["year_built"].normalized == "1909"
    assert facts["building_sf"].shown == "20,716 SF"
    assert facts["building_sf"].source == "Multnomah County's assessor roll (FLATS' stored copy of 2026-10-01)"
    tax = facts["assessor_tax"]
    assert (tax.value, tax.shown, tax.normalized) == (Decimal("35314.36"), "$35,314.36", "35314")
    assert tax.source == "Multnomah County's tax records: the 2026-27 tax billed, account R143136"
    assert ocf.tax_who(tax) == "Multnomah County's 2026-27 tax bill"


@pytest.mark.asyncio
async def test_without_flats_the_regional_roll_answers():
    found = await ocf.look_up("R143136", "2157 W Burnside", web=_topanga_web(), flats=None)
    assert found.facts["lot_size"].shown == "5,820 SF"
    assert "Portland Maps" in found.facts["building_sf"].source


@pytest.mark.asyncio
async def test_with_no_county_lot_size_flats_mapped_area_answers():
    attrs = {**TOPANGA["features"][0]["attributes"], "A_T_SQFT": None, "A_T_ACRES": None}
    web = FakeWeb(json_answers=[("portlandmaps", "R143136", {"features": [{"attributes": attrs}]})],
                  pages=MULTCO_PAGES)
    found = await ocf.look_up("R143136", "2157 W Burnside", web=web, flats=_flats)
    assert found.facts["lot_size"].shown == "5,725 SF"
    assert found.facts["lot_size"].source == (
        "Multnomah County's tax-lot map, mapped area (FLATS' stored copy of 2026-10-01)")


@pytest.mark.asyncio
async def test_an_address_alone_finds_the_portland_area_lot_under_it():
    web = FakeWeb(json_answers=[("portlandmaps", "-122.695596,45.523512", TOPANGA)], pages=MULTCO_PAGES)

    async def geocode(address):
        assert address == "2157 West Burnside Street, Portland, OR, 97210"
        return 45.523512, -122.695596

    found = await ocf.look_up(None, "", address="2157 West Burnside Street, Portland, OR, 97210",
                              web=web, geocode=geocode)
    assert found.account == "R143136" and found.facts["assessor_tax"].shown == "$35,314.36"


@pytest.mark.asyncio
async def test_an_account_shared_with_another_county_goes_where_the_om_points():
    """R300278 is a Multnomah account and a Josephine one: the OM's street
    names Josephine's lot, so the Portland-area one is not used."""
    portland = {"features": [{"attributes": {**TOPANGA["features"][0]["attributes"], "PROPERTYID": "R300278",
                                             "SITEADDR": "1 NE ELSEWHERE ST"}}]}
    jo = {"features": [{"attributes": {"ACCOUNT": "R300278", "SITUS": "397 OLD HWY 99", "SITUS_CITY": "GRANTS PASS",
                                       "SITUS_ZIP": "97526", "ACREAGE": 0.96}}]}
    web = FakeWeb(json_answers=[("portlandmaps", "R300278", portland), ("josephine", "R300278", jo)],
                  pages={"jcpa.josephinecounty.gov": _fix("josephine_detail.html")})
    found = await ocf.look_up("R300278", "397 Old Hwy 99, Grants Pass", web=web)
    assert found.county == "Josephine"
    assert found.facts["lot_size"].shown == "0.96 acres (41,818 SF)"
    assert found.facts["assessor_tax"].shown == "$6,591.49"
    assert not any("Property-Search" in c[1] for c in web.calls if c[0] == "text")


@pytest.mark.asyncio
async def test_a_county_with_no_tax_page_leaves_the_tax_empty():
    benton = {"features": [{"attributes": {"site_address": "1800 NW GRANT AVE", "site_citystatezip": "CORVALLIS, OR 97330",
                                           "county_name": "Benton", "maptaxlot": "11535AB01200", "taxlot_acre": 0.5}}]}
    web = FakeWeb(json_answers=[("wrd.state", "11535AB01200", benton)])
    found = await ocf.look_up("11535AB01200", "Grant Avenue, Corvallis", web=web)
    assert (found.county, found.account) == ("Benton", "")
    assert "assessor_tax" not in found.facts
    assert any("tax left empty" in line for line in found.log)
    assert not [c for c in web.calls if c[0] != "json"]


LANE_LOT = {"features": [{"attributes": {"concat_address": "1700 BAILEY HILL RD", "city_name": "Eugene",
                                         "five_digit_zip_code": "97402", "account": "1046869"}}]}


@pytest.mark.asyncio
async def test_a_lane_lot_takes_its_statement(monkeypatch):
    monkeypatch.setattr(ocf, "_recent_years", lambda today=None: [2026, 2025])
    web = FakeWeb(json_answers=[("lanecounty", "1704344000500", LANE_LOT)],
                  pages={"ViewStatement/1046869/2026": _fix("lane_statement.html")})
    found = await ocf.look_up("17-04-34-40-00500", "Bailey Hill Road", web=web)
    assert (found.county, found.account) == ("Lane", "1046869")
    tax = found.facts["assessor_tax"]
    assert (tax.shown, ocf.tax_who(tax)) == ("$205,190.72", "Lane County's 2026-27 tax bill")


@pytest.mark.asyncio
async def test_a_marion_lot_takes_its_account_from_the_county_parcels():
    found_by = {"features": [{"attributes": {"SITUS": "1570 JAMES ST", "SITUSCSZ": "WOODBURN, OR, 97071"}}]}
    parcel = {"features": [{"attributes": {"TAXLOT": "051W08CD00400", "TAXACCT": "107267", "SITUS": "1570 JAMES ST",
                                           "SITUSCSZ": "WOODBURN, OR, 97071"}}]}
    web = FakeWeb(json_answers=[("gis.co.marion", "051W08CD00400", found_by),
                                ("sYGZnQPdJ0azuLyn", "051W08CD00400", parcel)], pages=MARION_PAGES)
    found = await ocf.look_up("051W08CD00400", "1570 James St, Woodburn", web=web)
    assert (found.county, found.account) == ("Marion", "107267")
    assert found.facts["assessor_tax"].shown == "$28,787.49"
    assert ocf._marion_address(parcel["features"][0]["attributes"]) == "1570 JAMES ST, WOODBURN, OR 97071"


@pytest.mark.asyncio
async def test_a_jackson_lot_takes_its_account_from_the_county_layer_then_its_history():
    """The statewide layer finds the lot without an account; Jackson's own
    tax lots give it by the same map-taxlot."""
    owrd = {"features": [{"attributes": {"site_address": "1648 COKER BUTTE RD", "site_citystatezip": "MEDFORD, OR",
                                         "county_name": "Jackson", "maptaxlot": "371W08BB00301", "taxlot_acre": 0.0}}]}
    jackson = {"features": [{"attributes": {"MAPTAXLOT": "371W08BB00301", "ACCOUNT": 10942530}}]}
    web = FakeWeb(json_answers=[("wrd.state", "371W08BB00301", owrd), ("DwYBkWQPdaJNWrPG", "371W08BB00301", jackson)],
                  pdfs={"OIS/taxhistory/R/10942530/": _fix("jackson_history.txt")})
    found = await ocf.look_up("371W08BB00301", "1648 Coker Butte Rd, Medford", web=web)
    assert (found.county, found.account, found.tlid) == ("Jackson", "10942530", "371W08BB00301")
    tax = found.facts["assessor_tax"]
    assert tax.shown == "$65,853.51"
    assert tax.source == "Jackson County's tax records: the 2026-27 tax billed, account 10942530"


@pytest.mark.asyncio
async def test_a_jackson_lot_with_two_accounts_takes_no_tax():
    jackson = {"features": [{"attributes": {"MAPTAXLOT": "354W34D003500", "ACCOUNT": 10586884}},
                            {"attributes": {"MAPTAXLOT": "354W34D003500", "ACCOUNT": 30126790}}]}
    web = FakeWeb(json_answers=[("DwYBkWQPdaJNWrPG", "354W34D003500", jackson)])
    assert await ocf.own_account(web, "Jackson", "354W34D003500") == ""
    assert await ocf.own_account(web, "Benton", "354W34D003500") == ""


@pytest.mark.asyncio
async def test_several_tax_lots_are_not_looked_up():
    """One lot's size or tax would understate a property on three."""
    web = _topanga_web()
    assert await ocf.look_up("R143136, R143137 & R143138", "2157 W Burnside", web=web, geocode=None) is None
    assert web.calls == []


@pytest.mark.asyncio
async def test_nothing_found_is_none():
    assert await ocf.look_up("R143136", "x", web=FakeWeb(), geocode=None) is None


# --- into the reading ----------------------------------------------------------------


def _tax_line(amount: str) -> OmLine:
    return OmLine(kind="expense", parts=["Real Estate Taxes", amount, "Real Estate Taxes"], state="boxed")


async def _topanga_found():
    return await ocf.look_up("R143136", "2157 W Burnside", web=_topanga_web(), flats=_flats)


@pytest.mark.asyncio
async def test_only_what_the_om_leaves_out_is_filled_and_its_tax_line_stays():
    """Steph 12-23: "trust the OM if they do". The Topanga's statement
    prints its tax ($33,443): the deal keeps it; the county's $35,314 is
    kept aside for information only."""
    reading = SimpleNamespace(
        fields=[OmField(key="apn", printed="R143136", normalized="R143136", state="boxed"),
                OmField(key="year_built", printed="1910", normalized="1910", state="boxed"),
                OmField(key="lot_size", printed="", normalized=None, state="unsourced")],
        lines=[_tax_line("$33,443")], models=[], notes=[])
    assert ocf.missing(reading) == ["lot_size", "building_sf"]
    notes = ocf.apply(reading, await _topanga_found())
    assert notes == []
    by = {f.key: f for f in reading.fields}
    assert (by["year_built"].state, by["year_built"].normalized) == ("boxed", "1910")  # the OM's, not 1909
    assert (by["lot_size"].state, by["lot_size"].normalized, by["lot_size"].printed) == ("county", "5820", "5,820 SF")
    assert by["building_sf"].normalized == "20716"
    assert "assessor_tax" not in by
    line = reading.lines[0].values()
    assert line["amount"] == 33443.0 and "basis" not in line
    (info,) = reading.county_info
    assert (info.key, info.shown) == ("assessor_tax", "$35,314.36")
    assert ocf.source_of(info.quote) == {
        "text": "Multnomah County's tax records: the 2026-27 tax billed, account R143136",
        "url": "https://multcoproptax.com/Property-Search-Subscribed?searchtext=R143136"}


@pytest.mark.asyncio
async def test_figures_the_om_prints_are_never_replaced_and_ask_nothing():
    reading = SimpleNamespace(
        fields=[OmField(key="lot_size", printed="8,000 SF", normalized="8000", state="boxed"),
                OmField(key="building_sf", printed="20,500 SF", normalized="20500", state="boxed"),
                OmField(key="year_built", printed="1925", normalized="1925", state="boxed"),
                OmField(key="assessor_tax", printed="$30,000", normalized="30000", state="boxed")],
        lines=[], models=[], notes=[])
    assert ocf.missing(reading) == []
    assert ocf.apply(reading, await _topanga_found()) == []
    assert [(f.key, f.normalized, f.state) for f in reading.fields] == [
        ("lot_size", "8000", "boxed"), ("building_sf", "20500", "boxed"),
        ("year_built", "1925", "boxed"), ("assessor_tax", "30000", "boxed")]
    assert [f.key for f in reading.county_info] == ["assessor_tax"]


@pytest.mark.asyncio
async def test_a_tax_line_in_another_set_of_numbers_counts_as_the_om_printing_tax():
    alt = SimpleNamespace(n=2, lines=[_tax_line("$31,000")], units=[], notes=[])
    reading = SimpleNamespace(fields=[], lines=[OmLine(kind="expense", parts=["Insurance", "$9,000", "Insurance"])],
                              models=[SimpleNamespace(n=1, lines=[], units=[]), alt], notes=[])
    assert "assessor_tax" not in ocf.missing(reading)
    ocf.apply(reading, await _topanga_found())
    assert len(reading.lines) == 1 and len(alt.lines) == 1


@pytest.mark.asyncio
async def test_an_om_with_no_tax_at_all_takes_the_county_bill_as_its_tax_line():
    reading = SimpleNamespace(
        fields=[], lines=[OmLine(kind="expense", parts=["Insurance", "$9,000", "Insurance"], state="boxed")],
        models=[], notes=[])
    assert ocf.apply(reading, await _topanga_found()) == []
    tax = {f.key: f for f in reading.fields}["assessor_tax"]
    assert (tax.state, tax.normalized) == ("county", "35314")
    added = reading.lines[1]
    assert added.state == "county" and added.prefill
    assert added.values() == {"label": "Real Estate Taxes", "amount": 35314.0, "category": "Real Estate Taxes",
                              "printed_amount": 35314.0,
                              "basis": "not in the OM: Multnomah County's 2026-27 tax bill"}
    assert reading.county_info == []


@pytest.mark.asyncio
async def test_no_tax_and_no_statement_is_a_note_to_add_it_by_hand():
    reading = SimpleNamespace(fields=[], lines=[], models=[], notes=[])
    notes = ocf.apply(reading, await _topanga_found())
    assert notes == ["Property tax: the OM prints none and no operating statement; Multnomah County's "
                     "2026-27 tax bill is $35,314 a year. Add it to the deal's expenses by hand."]
    assert reading.lines == []


def test_settle_taxes_keeps_its_assessor_wording():
    fields = [OmField(key="assessor_tax", printed="$40,000", normalized="40000", state="boxed")]
    lines = [_tax_line("$33,443")]
    assert settle_taxes(fields, lines) == [
        "Property tax: the assessor's page shows $40,000 a year and the statement $33,443 (16% apart). "
        "The deal uses the assessor's figure."]
    assert lines[0].basis == "the assessor's tax; the statement prints $33,443"


def test_the_where_builders_are_the_ones_the_address_lookup_asks():
    assert om_taxlot.metro_where("R143136") == "PROPERTYID='R143136' OR RNO='R143136'"
    assert om_taxlot.lane_where("1704344000500") == "maptaxlot='1704344000500'"
    assert om_taxlot.owrd_where("071W08CD00400", "07-1W-08CD-00400") == (
        "maptaxlot='07-1W-08CD-00400' OR maptaxlot='071W08CD00400'")


# --- FLATS' stored copy (test database) ---------------------------------------------------


@pytest.mark.asyncio
async def test_flats_reader_reads_the_current_copy_only(session):
    from app.models.flats import FlatsLot, FlatsSnapshot

    old = FlatsSnapshot(snapshot_date=dt.date(2026, 9, 18), host="137", status="retired", manifest={}, counts={})
    now = FlatsSnapshot(snapshot_date=dt.date(2026, 10, 1), host="137", status="current", manifest={}, counts={})
    session.add_all([old, now])
    await session.flush()
    tlid = "1N1E33CA  -05800"
    session.add_all([
        FlatsLot(snapshot_id=old.id, tlid=tlid, county="multnomah", jurisdiction="or/multnomah/portland",
                 area_sqft=1, facts={"assessor": {"year_built": 1800}}),
        FlatsLot(snapshot_id=now.id, tlid=tlid, county="multnomah", jurisdiction="or/multnomah/portland",
                 area_sqft=5724.76, facts={"assessor": {"year_built": 1909, "building_sqft": 20716.0}}),
    ])
    await session.flush()
    read = ocf.flats_reader(session)
    got = await read("Multnomah", tlid)
    assert got["as_of"] == "2026-10-01"
    assert float(got["area_sqft"]) == pytest.approx(5724.76)
    assert got["assessor"]["year_built"] == 1909
    assert await read("Washington", tlid) is None
