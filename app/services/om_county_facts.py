"""What the OM leaves out, from the county's own records (Steph 12-23).

The Topanga's OM printed its R number but no lot size and no assessor's
tax. Steph: "These could be back-fed into the deal after looking up the
details from the R number. Oh, and if it's Multnomah, Clackamas, or
Washington Counties, FLATS would have that data in an offline hardcopy."

So once the OM is read, a lot it names -- by R number, account or
map-taxlot (``om_taxlot`` reads all three), or failing those by an address
inside the Portland area -- is looked up, and any of these four the OM
leaves empty is filled in, marked as the county's (never the OM's):

- **lot size**: the county's own recorded figure (the assessor's: the
  regional tax-lot service for Multnomah, Washington and Clackamas, else
  the county's own layer, which many carry acreage on); FLATS' mapped area
  of the lot (``flats.lots``) only when the county gives none;
- **year built**, **building size**: first FLATS' stored copy of the
  assessor roll for the three Portland-area counties, then the county's
  records;
- **property tax**: the tax the county actually billed this year, from the
  county's own public tax pages (``TAX_SOURCES``). Where a county has no
  such page the tax is left empty: an estimate is never passed off as the
  assessor's figure.

Steph 12-23: "We only look up county figures if the OM doesn't offer them
and trust the OM if they do." A figure the OM prints is never replaced; a
tax the OM prints anywhere (the assessor's page or a statement's tax line)
keeps the deal's tax, and the county's bill is at most shown beside it for
information. Only a tax the OM leaves out entirely goes into the deal.

Nothing here imports anything under ``flats/``: FLATS' rows are read from
the shared database (``app.models.flats``), read-only.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

from app.services import om_taxlot

#: The reading's fields this fills.
KEYS = ("lot_size", "year_built", "building_sf", "assessor_tax")

#: ``OmField.state`` (and the stored ``source_state``) of a county figure.
STATE = "county"

LABELS = {"lot_size": "Lot size", "year_built": "Year built", "building_sf": "Building size",
          "assessor_tax": "Property tax"}


# --- what is found ------------------------------------------------------------


@dataclass(frozen=True)
class Fact:
    """One figure from the county's records."""

    key: str
    value: Decimal
    #: As the page shows it: "5,725 SF", "1909", "$35,314.36".
    shown: str
    #: Where it came from, in plain words.
    source: str
    #: A page Steph can open to see it (may be empty).
    url: str = ""

    @property
    def normalized(self) -> str:
        """As the deal stores it (``om_reader.normalize``): whole numbers."""
        return str(self.value.quantize(Decimal(1)))

    @property
    def quote(self) -> str:
        """What ``source_quote`` keeps: the source, then the link."""
        return f"{self.source}\n{self.url}".strip()


@dataclass
class Found:
    county: str = ""
    account: str = ""
    tlid: str = ""
    facts: dict[str, Fact] = field(default_factory=dict)
    log: list[str] = field(default_factory=list)


def source_of(quote: str | None) -> dict[str, str]:
    """``{"text", "url"}`` from a county figure's stored ``source_quote``."""
    text, _, url = (quote or "").partition("\n")
    return {"text": text.strip(), "url": url.strip() if url.strip().startswith("http") else ""}


# --- the web -----------------------------------------------------------------


class WebLike(Protocol):
    async def json(self, url: str, params: dict[str, str]) -> dict[str, Any] | None: ...
    async def text(self, url: str, *, params: dict[str, str] | None = None,
                   headers: dict[str, str] | None = None,
                   data: dict[str, str] | None = None) -> str | None: ...
    async def pdf_text(self, url: str) -> str | None: ...


def pdf_to_text(data: bytes) -> str:
    import pypdfium2 as pdfium  # noqa: PLC0415

    doc = pdfium.PdfDocument(data)
    try:
        return "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc))).replace("\r\n", "\n")
    finally:
        doc.close()


class Web:
    """The few public pages the lookup reads, through one client. Every
    failure is None: a county that does not answer leaves its figure empty."""

    def __init__(self, timeout: float = 15.0) -> None:
        import httpx  # noqa: PLC0415

        self._client = httpx.AsyncClient(
            timeout=timeout, follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (compatible; property-records lookup)"})

    async def __aenter__(self) -> Web:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self._client.aclose()

    async def json(self, url: str, params: dict[str, str]) -> dict[str, Any] | None:
        try:
            resp = await self._client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            return None
        return data if isinstance(data, dict) and "error" not in data else None

    async def text(self, url: str, *, params: dict[str, str] | None = None,
                   headers: dict[str, str] | None = None,
                   data: dict[str, str] | None = None) -> str | None:
        try:
            if data is not None:
                resp = await self._client.post(url, data=data, headers=headers)
            else:
                resp = await self._client.get(url, params=params, headers=headers)
            resp.raise_for_status()
            return resp.text
        except Exception:
            return None

    async def pdf_text(self, url: str) -> str | None:
        try:
            resp = await self._client.get(url)
            resp.raise_for_status()
            if not resp.content.startswith(b"%PDF"):
                return None
            return pdf_to_text(resp.content)
        except Exception:
            return None


# --- small readers -----------------------------------------------------------


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        n = Decimal(str(value).replace(",", "").replace("$", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return n if n.is_finite() and n > 0 else None


def _year(value: Any) -> Decimal | None:
    n = _dec(value)
    return n if n is not None and 1700 <= n <= date.today().year + 1 else None


def _sf(n: Decimal) -> str:
    return f"{n.quantize(Decimal(1)):,} SF"


def _dollars(n: Decimal) -> str:
    return f"${n:,.2f}"


def _lot_fact(sqft: Decimal | None, acres: Decimal | None, source: str, url: str = "") -> Fact | None:
    if sqft is not None and sqft >= 100:
        return Fact("lot_size", sqft.quantize(Decimal(1)), _sf(sqft), source, url)
    if acres is not None:
        sq = (acres * 43560).quantize(Decimal(1))
        if sq >= 100:
            return Fact("lot_size", sq, f"{acres.normalize():f} acres ({sq:,} SF)", source, url)
    return None


def _year_fact(value: Any, source: str, url: str = "") -> Fact | None:
    y = _year(value)
    return Fact("year_built", y, str(int(y)), source, url) if y is not None else None


def _bldg_fact(value: Any, source: str, url: str = "") -> Fact | None:
    n = _dec(value)
    return Fact("building_sf", n.quantize(Decimal(1)), _sf(n), source, url) if n is not None and n >= 100 else None


# --- the lot: which county, which account ------------------------------------

#: The regional service's county letter -> county.
METRO_COUNTIES = {"M": "Multnomah", "W": "Washington", "C": "Clackamas"}
_METRO_FIELDS = ("COUNTY,PROPERTYID,RNO,TLID,STATE_ID,SITEADDR,SITECITY,SITEZIP,"
                 "A_T_SQFT,A_T_ACRES,YEARBUILT,BLDGSQFT")
_CLACKAMAS_ACCOUNT = re.compile(r"^\d{8}$")


def _is_account(key: str) -> bool:
    return om_taxlot.is_account(key) or bool(_CLACKAMAS_ACCOUNT.match(key))


def _hinted(address: str, om_text: str) -> bool:
    """The OM names the address's street, city or ZIP code."""
    text = (om_text or "").upper()
    return bool(text) and (om_taxlot._street_mention(address, text) is not None
                           or om_taxlot._city_named(address, text) or om_taxlot._zip_named(address, text))


def _metro_address(r: dict[str, Any]) -> str:
    return (f"{str(r.get('SITEADDR') or '').strip()}, {str(r.get('SITECITY') or '').strip()}, OR "
            f"{str(r.get('SITEZIP') or '').strip()}")


def metro_account(r: dict[str, Any]) -> str:
    """The county's own account: Multnomah's PROPERTYID (R143136);
    Washington's R number and Clackamas' 8-digit account sit in RNO."""
    county = str(r.get("COUNTY") or "").strip()
    raw = r.get("PROPERTYID") if county == "M" else r.get("RNO")
    return str(raw or "").strip()


def _query(where: str, fields: str) -> dict[str, str]:
    return {"where": where, "outFields": fields, "returnGeometry": "false", "f": "json"}


def _rows(payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    return [f.get("attributes") or {} for f in (payload or {}).get("features") or []]


def _chosen(rows: list[dict[str, Any]], address: Callable[[dict[str, Any]], str | None], om_text: str) -> dict[str, Any]:
    """The row whose address the OM names (``om_taxlot.pick``), else the first."""
    addrs = [a for r in rows if (a := address(r))]
    best = om_taxlot.pick(addrs, om_text) if addrs else None
    return next((r for r in rows if best and address(r) == best), rows[0])


async def metro_lot(web: WebLike, key: str, om_text: str) -> dict[str, Any] | None:
    """The regional tax-lot row for an R number, Clackamas account or map-taxlot."""
    parts = [w] if (w := om_taxlot.metro_where(key)) else []
    if _CLACKAMAS_ACCOUNT.match(key):
        parts.append(f"RNO='{key}'")
    if not parts:
        return None
    rows = [r for r in _rows(await web.json(om_taxlot.METRO[1], _query(" OR ".join(parts), _METRO_FIELDS)))
            if str(r.get("COUNTY") or "").strip() in METRO_COUNTIES]
    return _chosen(rows, _metro_address, om_text) if rows else None


async def metro_lot_at(web: WebLike, lat: float, lon: float) -> dict[str, Any] | None:
    """The regional tax-lot row under a point (an OM with an address only)."""
    params = {"geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": "4326",
              "spatialRel": "esriSpatialRelIntersects", "outFields": _METRO_FIELDS,
              "returnGeometry": "false", "f": "json"}
    rows = [r for r in _rows(await web.json(om_taxlot.METRO[1], params))
            if str(r.get("COUNTY") or "").strip() in METRO_COUNTIES]
    return rows[0] if len(rows) == 1 else None


@dataclass(frozen=True)
class Layer:
    """Which fields of a county service ``om_taxlot`` asks hold the facts.

    Only fields whose meaning is plain are named: acreage and year built
    where the layer carries them, and the account the tax pages key on.
    """

    county: str
    url: str
    where: Callable[[str, str], str | None]
    address_fields: str
    address: Callable[[dict[str, Any]], str | None]
    account: str | None = None
    acres: str | None = None
    sqft: str | None = None
    year: str | None = None
    #: The lot's map-taxlot as the layer spells it (to ask the county's own
    #: layer for an account the layer does not carry: ``ACCOUNT_LAYERS``).
    tlid: str | None = None


def _county_layer(c: om_taxlot.County, **kw: Any) -> Layer:
    return Layer(c.name, c.url, c.where, c.out_fields, c.address, **kw)


def _marion_address(r: dict[str, Any]) -> str | None:
    # "WOODBURN, OR, 97071": city, state and ZIP code in one field.
    csz = str(r.get("SITUSCSZ") or "")
    zipcode = re.search(r"\b(\d{5})\s*$", csz)
    return om_taxlot._fmt(r.get("SITUS"), csz.split(",")[0], zipcode.group(1) if zipcode else "")


#: Marion County's own copy of its tax lots (the one its assessor's map app
#: reads), which carries the tax account; ``om_taxlot.MARION`` finds the lot.
MARION_PARCELS = "https://services1.arcgis.com/sYGZnQPdJ0azuLyn/arcgis/rest/services/Parcels/FeatureServer/0/query"

#: ``om_taxlot`` service name -> its layer's facts. The regional service is
#: read apart (``metro_lot``); Malheur carries none known.
LAYERS: dict[str, Layer] = {
    om_taxlot.LANE[0]: Layer("Lane", om_taxlot.LANE[1], om_taxlot.lane_where,
                             "concat_address,city_name,five_digit_zip_code",
                             lambda r: om_taxlot._fmt(r.get("concat_address"), r.get("city_name"),
                                                      r.get("five_digit_zip_code")),
                             account="account"),
    om_taxlot.MARION[0]: Layer("Marion", MARION_PARCELS, om_taxlot.marion_where, "SITUS,SITUSCSZ",
                               _marion_address, account="TAXACCT"),
    om_taxlot.OWRD[0]: Layer("", om_taxlot.OWRD[1], om_taxlot.owrd_where,
                             "site_address,site_citystatezip,county_name",
                             lambda r: om_taxlot._fmt(r.get("site_address"), r.get("site_citystatezip")),
                             acres="taxlot_acre", tlid="maptaxlot"),
    "Deschutes": _county_layer(om_taxlot.DESCHUTES, account="dbo_GIS_MAILING.ACCOUNT_ID"),
    "Linn": _county_layer(om_taxlot.LINN, account="ACT_NUM", year="YRBUILT"),
    "Douglas": _county_layer(om_taxlot.DOUGLAS, account="PROP_ID", acres="ACCT_ACREAGE"),
    "Yamhill": _county_layer(om_taxlot.YAMHILL, account="acctnbr", acres="account_acres"),
    "Polk": _county_layer(om_taxlot.POLK, account="AcctTable_PrimAccNum", acres="AcctTable_Acct_Acres"),
    "Josephine": _county_layer(om_taxlot.JOSEPHINE, account="ACCOUNT", acres="ACREAGE", year="YR_BLT"),
    "Umatilla": _county_layer(om_taxlot.UMATILLA, account="account_id", acres="SUM_OF_ACR"),
    "Columbia": _county_layer(om_taxlot.COLUMBIA, account="ACCOUNT_ID", acres="ACRES"),
    "Clatsop": _county_layer(om_taxlot.CLATSOP, account="ACCOUNT_ID", year="YEAR_BUILT"),
    "Hood River": _county_layer(om_taxlot.HOOD_RIVER, account="ACCOUNT", acres="TAXLOT_ACRES",
                                year="YEAR_BUILT"),
    "Crook": _county_layer(om_taxlot.CROOK, account="account"),
}


async def layer_row(web: WebLike, layer: Layer, key: str, printed: str, om_text: str) -> dict[str, Any] | None:
    where = layer.where(key, printed)
    if not where:
        return None
    extra = [f for f in (layer.account, layer.acres, layer.sqft, layer.year, layer.tlid,
                         "county_name" if not layer.county else None) if f]
    fields = ",".join(dict.fromkeys([*layer.address_fields.split(","), *extra]))
    rows = _rows(await web.json(layer.url, _query(where, fields)))
    return _chosen(rows, layer.address, om_text) if rows else None


def _account_text(value: Any) -> str:
    """An account as its tax pages take it: 10942530.0 -> "10942530"."""
    text = str(value if value is not None else "").strip()
    return text[:-2] if text.endswith(".0") else text


#: County -> (its own tax-lot layer, map-taxlot field, account field), for a
#: county whose lot the statewide water-records layer finds without an
#: account. Jackson's is the county GIS office's own published layer.
ACCOUNT_LAYERS: dict[str, tuple[str, str, str]] = {
    "Jackson": ("https://services1.arcgis.com/DwYBkWQPdaJNWrPG/arcgis/rest/services/Taxlots/FeatureServer/0/query",
                "MAPTAXLOT", "ACCOUNT"),
}


async def own_account(web: WebLike, county: str, maptaxlot: str) -> str:
    """The county's tax account for a map-taxlot, from its own layer; "" when
    it has none, or the lot carries more than one."""
    spec = ACCOUNT_LAYERS.get(county)
    if spec is None or not om_taxlot._SAFE.match(maptaxlot or ""):
        return ""
    url, lot_field, account_field = spec
    rows = _rows(await web.json(url, _query(f"{lot_field}='{maptaxlot}'", f"{lot_field},{account_field}")))
    accounts = {_account_text(r.get(account_field)) for r in rows} - {"", "0"}
    return accounts.pop() if len(accounts) == 1 else ""


# --- FLATS' stored copy ---------------------------------------------------------

FlatsReader = Callable[[str, str], Awaitable[dict[str, Any] | None]]


def flats_reader(session: Any) -> FlatsReader:
    """``(county, tlid) -> {"area_sqft", "assessor", "as_of"}`` from the copy
    of the county map FLATS uses now; read-only."""

    async def read(county: str, tlid: str) -> dict[str, Any] | None:
        from sqlalchemy import select  # noqa: PLC0415

        from app.models.flats import FlatsLot, FlatsSnapshot  # noqa: PLC0415

        row = (await session.execute(
            select(FlatsLot.area_sqft, FlatsLot.facts["assessor"], FlatsSnapshot.snapshot_date)
            .join(FlatsSnapshot, FlatsSnapshot.id == FlatsLot.snapshot_id)
            .where(FlatsSnapshot.status == "current", FlatsLot.county == county.lower(),
                   FlatsLot.tlid == tlid)
            .limit(1)
        )).first()
        if row is None:
            return None
        area, roll, as_of = row
        return {"area_sqft": area, "assessor": roll if isinstance(roll, dict) else {},
                "as_of": as_of.isoformat() if as_of else ""}

    return read


# --- the tax billed ---------------------------------------------------------------


@dataclass(frozen=True)
class TaxBill:
    amount: Decimal
    #: "2026-27"
    year: str
    url: str


def _tax_year(first: str) -> str:
    y = int(first)
    return f"{y}-{str(y + 1)[-2:]}"


def _cells(row_html: str) -> list[str]:
    row_html = re.sub(r"(?s)<div[^>]*spec-asmt-modal.*?</table>\s*</div>", "", row_html)
    return [html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
            for c in re.findall(r"(?s)<td[^>]*>(.*?)</td>", row_html)]


_TYLER_ROW = re.compile(r'(?s)<tr class="[^"]*(?:bills-tax-year-row|billsTaxYearRow)[^"]*">(.*?)</tr>')


def tyler_bill(page: str, account: str) -> tuple[Decimal, str] | None:
    """(total billed, tax year) of the latest bill on a Tyler property page
    (Multnomah, Washington, Josephine): the column headed TOTAL BILLED."""
    if not page or account.upper() not in page.upper():
        return None
    start = page.find('id="tblBills')
    if start < 0:
        return None
    body = re.sub(r"(?s)<div[^>]*spec-asmt-modal.*?</table>\s*</div>", "", page[start:])
    m = _TYLER_ROW.search(body)
    if m is None:
        return None
    heads = [html.unescape(re.sub(r"<[^>]+>", "", h)).strip().upper()
             # the header row just above the first bill
             for h in re.findall(r"(?s)<th[^>]*>(.*?)</th>", body[body.rfind("<tr", 0, m.start()):m.start()])]
    if "TOTAL BILLED" not in heads or "TAXYEAR" not in heads:
        return None
    cells = _cells(m.group(1))
    if len(cells) < len(heads):
        return None
    year = re.search(r"\b(20\d\d)\b", cells[heads.index("TAXYEAR")])
    amount = _dec(cells[heads.index("TOTAL BILLED")])
    return (amount, _tax_year(year.group(1))) if amount and year else None


_MULTCO = "https://multcoproptax.com"


async def multnomah_tax(web: WebLike, account: str) -> TaxBill | None:
    """multcoproptax.com: the search gives the account's party id, the
    detail page (asked with the site as referrer) its bills."""
    search = await web.text(f"{_MULTCO}/Property-Search-Subscribed", params={"searchtext": account})
    m = re.search(r'SearchResultJson"[^>]*value="([^"]*)"', search or "")
    if m is None:
        return None
    try:
        results = json.loads(html.unescape(m.group(1))).get("ResultList") or []
    except ValueError:
        return None
    party = next((r.get("PartyQuickRefID") for r in results
                  if str(r.get("PropertyQuickRefID") or "").upper() == account.upper()), None)
    if not party or not re.fullmatch(r"[A-Za-z0-9]{2,20}", str(party)):
        return None
    page = await web.text(f"{_MULTCO}/Property-Detail/PropertyQuickRefID/{account}/PartyQuickRefID/{party}",
                          headers={"Referer": f"{_MULTCO}/"})
    got = tyler_bill(page or "", account)
    link = f"{_MULTCO}/Property-Search-Subscribed?searchtext={account}"
    return TaxBill(got[0], got[1], link) if got else None


async def washington_tax(web: WebLike, account: str) -> TaxBill | None:
    url = f"https://washcotax.co.washington.or.us/Property-Detail/PropertyQuickRefID/{account}"
    got = tyler_bill(await web.text(url) or "", account)
    return TaxBill(got[0], got[1], url) if got else None


async def josephine_tax(web: WebLike, account: str) -> TaxBill | None:
    url = f"https://jcpa.josephinecounty.gov/Property-Detail/PropertyQuickRefID/{account}"
    got = tyler_bill(await web.text(url, headers={"Referer": "https://jcpa.josephinecounty.gov/"}) or "",
                     account)
    return TaxBill(got[0], got[1], url) if got else None


def deschutes_bill(page: str) -> tuple[Decimal, str] | None:
    """The latest certified tax in DIAL's "Original Tax Amounts" table."""
    i = (page or "").find("Original Tax Amounts")
    if i < 0:
        return None
    table = page[i:page.find("</table>", i)]
    years = re.findall(r"<th>\s*Tax Year (20\d\d)\s*</th>", table)
    amounts = [_dec(html.unescape(re.sub(r"<[^>]+>", "", v)))
               for v in re.findall(r'(?s)<td class="centered">\s*(\$[\d,]+\.\d\d)\s*</td>', table)]
    if not years or len(amounts) < len(years) or amounts[len(years) - 1] is None:
        return None
    return amounts[len(years) - 1], _tax_year(years[-1])


async def deschutes_tax(web: WebLike, account: str) -> TaxBill | None:
    url = f"https://dial.deschutes.org/Real/TaxInformation/{account}"
    got = deschutes_bill(await web.text(url) or "")
    return TaxBill(got[0], got[1], url) if got else None


_BEFORE_DISCOUNT = re.compile(r"(20\d\d)\s*-\s*20\d\d\s+TAX BEFORE DISCOUNT\s+([\d,]+\.\d\d)")


def statement_bill(text: str, account: str) -> tuple[Decimal, str] | None:
    """The full-year tax on a county's statement PDF (Clackamas, Yamhill):
    "2026 - 2027 TAX BEFORE DISCOUNT 6,134.58", for this account."""
    if not re.search(rf"ACCOUNT NO:\s*{re.escape(account)}\b", text or ""):
        return None
    m = _BEFORE_DISCOUNT.search(text)
    amount = _dec(m.group(2)) if m else None
    return (amount, _tax_year(m.group(1))) if m and amount else None


def _recent_years(today: date | None = None) -> list[int]:
    """Tax years to ask, newest first: a year's bills are out from October."""
    today = today or date.today()
    newest = today.year if today.month >= 10 else today.year - 1
    return [newest, newest - 1]


async def clackamas_tax(web: WebLike, account: str) -> TaxBill | None:
    for year in _recent_years():
        found = await web.text("https://apps.clackamas.us/taxstatements/search/results",
                               data={"tax_year": str(year), "parcel_number": account, "situs": ""})
        try:
            rows = json.loads(found or "{}").get("list") or []
        except ValueError:
            continue
        uuid = next((r.get("attributes", {}).get("doc_uuid") for r in rows
                     if str(r.get("attributes", {}).get("parcel")) == account), None)
        if not uuid or not re.fullmatch(r"[0-9a-fA-F-]{36}", str(uuid)):
            continue
        url = f"https://dochub.clackamas.us/documents/taxstatement/{uuid}"
        got = statement_bill(await web.pdf_text(url) or "", account)
        if got:
            return TaxBill(got[0], got[1], url)
    return None


async def yamhill_tax(web: WebLike, account: str) -> TaxBill | None:
    for year in _recent_years():
        url = f"https://ascendweb.co.yamhill.or.us/Info/taxhistory/{year}/tax{year}_{account}.pdf"
        got = statement_bill(await web.pdf_text(url) or "", account)
        if got:
            return TaxBill(got[0], got[1], url)
    return None


def lane_bill(page: str, account: str) -> tuple[Decimal, str] | None:
    """Lane's statement page: "2026 - 2027 TAXES BEFORE DISCOUNT 205,190.72"
    (not the discounted amount due), for this account."""
    def span(name: str) -> str:
        m = re.search(rf'<span id="{name}">([^<]*)</span>', page or "")
        return html.unescape(m.group(1)).strip() if m else ""

    if span("Account") != account:
        return None
    period = re.search(r'<span id="TaxPeriod">\s*(20\d\d)\s*-\s*20\d\d\s*</span>(?:&nbsp;|\s)*TAXES BEFORE DISCOUNT',
                       page)
    amount = _dec(span("TotalDue"))
    return (amount, _tax_year(period.group(1))) if period and amount else None


_LANE = "https://apps.lanecounty.org/PropertyAccountInformation"


async def lane_tax(web: WebLike, account: str) -> TaxBill | None:
    for year in _recent_years():
        url = f"{_LANE}/ViewStatement/{account}/{year}"
        got = lane_bill(await web.text(url) or "", account)
        if got:
            return TaxBill(got[0], got[1], url)
    return None


def marion_bill(page: str, account: str) -> tuple[Decimal, str] | None:
    """Marion's property summary: "Taxes Levied 2026-27: $28,787.49", for this account."""
    def label(name: str) -> str:
        m = re.search(rf'<span id="ContentPlaceHolder1_lbl{name}">([^<]*)</span>', page or "")
        return html.unescape(m.group(1)).strip() if m else ""

    if account not in (label("TaxAccountID"), label("AccountID")):
        return None
    year = re.fullmatch(r"(20\d\d)-\d\d", label("TaxesLeviedYear"))
    amount = _dec(label("TaxesLevied"))
    return (amount, _tax_year(year.group(1))) if year and amount else None


def _hidden_inputs(page: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for tag in re.findall(r"<input[^>]*>", page or ""):
        if 'type="hidden"' in tag and (name := re.search(r'name="([^"]*)"', tag)):
            value = re.search(r'value="([^"]*)"', tag)
            out[name.group(1)] = html.unescape(value.group(1)) if value else ""
    return out


_MARION = "https://mcasr.co.marion.or.us"


async def marion_tax(web: WebLike, account: str) -> TaxBill | None:
    """Marion's assessor pages open after their disclaimer is accepted (a
    plain form post on the public page; the session cookie carries it)."""
    form = _hidden_inputs(await web.text(f"{_MARION}/Default.aspx") or "")
    if "__VIEWSTATE" not in form:
        return None
    form["ctl00$ContentPlaceHolder1$Accept"] = "Accept"
    if await web.text(f"{_MARION}/Default.aspx", data=form) is None:
        return None
    url = f"{_MARION}/PropertySummary.aspx?pid={account}"
    got = marion_bill(await web.text(url) or "", account)
    return TaxBill(got[0], got[1], url) if got else None


_JACKSON_IMPOSED = re.compile(
    r"(?m)^(20\d\d) .*?\bIMPOSED TAXROLL \d\d-\d\d-\d{4} \(?\$[\d,]+\.\d\d\)? (\(?)\$([\d,]+\.\d\d)\)?")


def jackson_bill(text: str, account: str) -> tuple[Decimal, str] | None:
    """The newest year's tax put on the roll, from Jackson's account history:
    its "IMPOSED TAXROLL" lines' Tax Due (a roll correction is one more such
    line). Not the county's tax calculator, which also projects years not
    yet billed."""
    if not re.search(rf"Tax Account #\s*{re.escape(account)}\b", text or ""):
        return None
    lines = [(int(m.group(1)), (-1 if m.group(2) else 1) * Decimal(m.group(3).replace(",", "")))
             for m in _JACKSON_IMPOSED.finditer(text)]
    if not lines:
        return None
    newest = max(y for y, _ in lines)
    total = sum((a for y, a in lines if y == newest), Decimal(0))
    return (total, _tax_year(str(newest))) if total > 0 else None


async def jackson_tax(web: WebLike, account: str) -> TaxBill | None:
    url = f"https://apps.jacksoncountyor.gov/OIS/taxhistory/R/{account}/{date.today().year}"
    got = jackson_bill(await web.pdf_text(url) or "", account)
    return TaxBill(got[0], got[1], url) if got else None


#: County -> (the tax actually billed for an account, what an account looks like).
#: Checked 2026-12-23. No free public page a server can read was found for
#: Linn, Benton, Polk, Douglas, Clatsop or Lincoln (browser-only apps or
#: bot checks).
TAX_SOURCES: dict[str, tuple[Callable[[WebLike, str], Awaitable[TaxBill | None]], re.Pattern[str]]] = {
    "Multnomah": (multnomah_tax, re.compile(r"^R\d{5,7}$")),
    "Washington": (washington_tax, re.compile(r"^R\d{5,8}$")),
    "Clackamas": (clackamas_tax, re.compile(r"^\d{8}$")),
    "Josephine": (josephine_tax, re.compile(r"^R\d{4,8}$")),
    "Deschutes": (deschutes_tax, re.compile(r"^\d{3,9}$")),
    "Yamhill": (yamhill_tax, re.compile(r"^\d{3,9}$")),
    "Lane": (lane_tax, re.compile(r"^\d{7}$")),
    "Marion": (marion_tax, re.compile(r"^\d{3,9}$")),
    "Jackson": (jackson_tax, re.compile(r"^\d{6,9}$")),
}


# --- the lookup ---------------------------------------------------------------


Geocode = Callable[[str], Awaitable[tuple[float, float] | None]]


async def _geocode(address: str) -> tuple[float, float] | None:
    from app.utils.geocoder import geocode_oregon_address  # noqa: PLC0415

    hit = await geocode_oregon_address(address, min_score=90, timeout=10.0, use_proxy=False)
    if hit and hit.get("addr_type") in ("PointAddress", "Subaddress") and hit.get("lat") and hit.get("lon"):
        return float(hit["lat"]), float(hit["lon"])
    return None


async def look_up(
    apn: str | None,
    om_text: str = "",
    *,
    address: str | None = None,
    web: WebLike,
    flats: FlatsReader | None = None,
    geocode: Geocode | None = _geocode,
    want: Sequence[str] = KEYS,
) -> Found | None:
    """The county's figures for the lot an OM names, or None when no record
    is found. ``want`` names the figures worth asking for (the tax pages are
    only read when the tax is wanted)."""
    found = Found()
    numbers = [x.strip() for x in re.split(r"[|,;&/]|\band\b", apn or "") if re.search(r"\d{3}", x)]
    if len(numbers) > 1:
        # Several lots: one lot's size or tax would understate the property.
        found.log.append(f"County records: the OM names {len(numbers)} tax lots; none looked up")
        return None
    printed = numbers[0] if numbers else ""
    key = om_taxlot.taxlot_key(printed)
    row: dict[str, Any] | None = None
    if key and om_taxlot._SAFE.match(key):
        row = await metro_lot(web, key, om_text)
        hit: tuple[str, str] | None = None
        asked = False
        # An account number is only a counter: the regional answer stands
        # when the OM names its street, city or ZIP code, or when the
        # address lookup (which weighs every county) settles on it too.
        if row is not None and _is_account(key) and not _hinted(_metro_address(row), om_text):
            hit, asked = await om_taxlot.site_address(printed, om_text, get=web.json), True
            if hit is None or hit[1] != om_taxlot.METRO[0]:
                found.log.append(f"County records: {printed!r} is also an account elsewhere; "
                                 "the Portland-area lot is not the one the OM names")
                row = None
        if row is None:
            if not asked:
                hit = await om_taxlot.site_address(printed, om_text, get=web.json)
            layer = LAYERS.get(hit[1]) if hit else None
            if hit and layer is None and hit[1] != om_taxlot.METRO[0]:
                found.log.append(f"County records: {printed!r} found in {hit[1]}, which carries no facts")
            if layer is not None:
                lrow = await layer_row(web, layer, key, printed, om_text)
                if lrow is not None:
                    _from_layer(found, layer, lrow)
                    if found.county and not found.account and found.county in ACCOUNT_LAYERS:
                        found.account = await own_account(web, found.county, found.tlid)
                        found.log.append(f"  {found.county} County's own tax lots: account "
                                         f"{found.account or '(none)'!r} for {found.tlid!r}")
    if row is None and not found.county and address and geocode is not None:
        point = await geocode(address)
        if point is not None:
            row = await metro_lot_at(web, *point)
            if row is not None:
                found.log.append(f"County records: the lot at {address!r} (no tax lot number in the OM)")
    if row is not None:
        await _from_metro(found, row, flats)
    if not found.county:
        found.log.append(f"County records: no record for {printed or address!r}")
        return None
    if "assessor_tax" in want:
        await _add_tax(found, web)
    found.facts = {k: v for k, v in found.facts.items() if k in want}
    return found


async def _from_metro(found: Found, row: dict[str, Any], flats: FlatsReader | None) -> None:
    county = METRO_COUNTIES[str(row.get("COUNTY")).strip()]
    found.county, found.account = county, metro_account(row)
    found.tlid = str(row.get("TLID") or "").strip() or str(row.get("STATE_ID") or "").strip()
    found.log.append(f"County records: {county} lot {found.tlid!r}, account {found.account!r}")
    # The lot size is the county's own recorded figure (the assessor's);
    # FLATS' mapped area only when the county gives none. The roll values
    # (year built, building size) come from FLATS' copy first.
    regional = f"{county} County's assessor records (Portland Maps regional tax lots)"
    lot = _lot_fact(_dec(row.get("A_T_SQFT")), _dec(row.get("A_T_ACRES")), regional)
    if lot is not None:
        found.facts["lot_size"] = lot
    stored = await flats(county, found.tlid) if flats is not None and found.tlid else None
    if stored:
        roll = stored.get("assessor") or {}
        as_of = stored.get("as_of")
        for f in (_lot_fact(_dec(stored.get("area_sqft")), None,
                            f"{county} County's tax-lot map, mapped area (FLATS' stored copy of {as_of})"),
                  _year_fact(roll.get("year_built"), f"{county} County's assessor roll (FLATS' stored copy of {as_of})"),
                  _bldg_fact(roll.get("building_sqft"), f"{county} County's assessor roll (FLATS' stored copy of {as_of})")):
            if f is not None:
                found.facts.setdefault(f.key, f)
        found.log.append(f"  FLATS copy {as_of}: area {stored.get('area_sqft')}, "
                         f"year {roll.get('year_built')}, building {roll.get('building_sqft')} SF")
    for f in (_year_fact(row.get("YEARBUILT"), regional), _bldg_fact(row.get("BLDGSQFT"), regional)):
        if f is not None:
            found.facts.setdefault(f.key, f)


def _from_layer(found: Found, layer: Layer, row: dict[str, Any]) -> None:
    county = layer.county or str(row.get("county_name") or "").strip().title()
    if not county:
        return
    found.county = county
    found.account = _account_text(row.get(layer.account)) if layer.account else ""
    found.tlid = str(row.get(layer.tlid) or "").strip() if layer.tlid else ""
    found.log.append(f"County records: {county}, account {found.account or '(none)'!r}")
    source = f"{county} County's tax-lot records"
    for f in (_lot_fact(_dec(row.get(layer.sqft)) if layer.sqft else None,
                        _dec(row.get(layer.acres)) if layer.acres else None, source),
              _year_fact(row.get(layer.year), source) if layer.year else None):
        if f is not None:
            found.facts[f.key] = f


async def _add_tax(found: Found, web: WebLike) -> None:
    source = TAX_SOURCES.get(found.county)
    if source is None:
        found.log.append(f"  {found.county} County: no tax page this lookup reads; tax left empty")
        return
    fetch, shape = source
    account = found.account.upper()
    if not shape.match(account):
        found.log.append(f"  {found.county} County: account {found.account!r} not one its tax pages take")
        return
    try:
        bill = await fetch(web, account)
    except Exception as exc:  # a county page changed: no tax, not a failed reading
        found.log.append(f"  {found.county} County tax page failed: {type(exc).__name__}")
        return
    if bill is None:
        found.log.append(f"  {found.county} County: no tax bill found for {account}")
        return
    found.facts["assessor_tax"] = Fact(
        "assessor_tax", bill.amount, _dollars(bill.amount),
        f"{found.county} County's tax records: the {bill.year} tax billed, account {account}", bill.url)
    found.log.append(f"  {found.county} County {bill.year} tax billed: {_dollars(bill.amount)}")


# --- into the reading -----------------------------------------------------------


def tax_who(fact: Fact) -> str:
    """"Multnomah County's 2026-27 tax bill", from the fact's source."""
    m = re.match(r"^(.*?)'s tax records: the (\S+) tax billed", fact.source)
    return f"{m.group(1)}'s {m.group(2)} tax bill" if m else "the county's tax bill"


TAX_CATEGORY = "Real Estate Taxes"

#: Where a county figure shown for information only is stored
#: (``county_info.assessor_tax``): never pre-filled, never in the deal.
INFO = "county_info."


def _has_value(reading: Any, key: str) -> bool:
    return any(x.key == key and x.normalized for x in reading.fields)


def _tax_lines(lines: Sequence[Any]) -> list[Any]:
    return [ln for ln in lines if ln.kind == "expense" and (v := ln.values()) and v["category"] == TAX_CATEGORY]


def om_prints_tax(reading: Any) -> bool:
    """The OM offers a property tax figure anywhere: the assessor's page or
    a tax line in any of its operating statements."""
    if _has_value(reading, "assessor_tax"):
        return True
    lines = list(getattr(reading, "lines", None) or [])
    for alt in getattr(reading, "models", None) or []:
        lines += list(getattr(alt, "lines", None) or [])
    return bool(_tax_lines(lines))


def missing(reading: Any) -> list[str]:
    """The figures the OM leaves out entirely: the only ones looked up
    (Steph 12-23: "trust the OM if they do")."""
    return [k for k in KEYS if not (om_prints_tax(reading) if k == "assessor_tax" else _has_value(reading, k))]


def _tax_line(fact: Fact) -> Any:
    from app.services.om_reader import OmLine  # noqa: PLC0415

    amount = fact.value.quantize(Decimal(1))
    return OmLine(kind="expense", parts=[TAX_CATEGORY, f"${amount:,}", TAX_CATEGORY], state=STATE,
                  amount_set=float(amount), basis=f"not in the OM: {tax_who(fact)}")


def apply(reading: Any, found: Found) -> list[str]:
    """Fill what the OM leaves out entirely with the county's figures,
    marked as the county's; the notes to add.

    Steph 12-23: "We only look up county figures if the OM doesn't offer
    them and trust the OM if they do." A figure the OM prints is never
    replaced or moved. A county tax bill beside an OM that prints any tax
    figure is kept on ``reading.county_info`` to show for information only.
    Only when the OM prints no tax at all does the county's bill go into the
    deal: a tax line beside the statement's other expenses.
    """
    from app.services.om_reader import OmField  # noqa: PLC0415

    notes: list[str] = []
    info: list[Fact] = []
    for key, fact in found.facts.items():
        if key == "assessor_tax" and om_prints_tax(reading):
            info.append(fact)
            continue
        f = next((x for x in reading.fields if x.key == key), None)
        if f is not None and f.normalized:
            continue
        new = OmField(key=key, printed=fact.shown, state=STATE, quote=fact.quote, normalized=fact.normalized)
        if f is not None:
            reading.fields[reading.fields.index(f)] = new
        else:
            reading.fields.append(new)
        if key != "assessor_tax":
            continue
        lines = getattr(reading, "lines", None)
        if lines is not None and any(ln.kind == "expense" for ln in lines):
            lines.append(_tax_line(fact))
            for alt in getattr(reading, "models", None) or []:
                if alt.n != 1 and any(ln.kind == "expense" for ln in alt.lines):
                    alt.lines.append(_tax_line(fact))
        else:
            notes.append(f"Property tax: the OM prints none and no operating statement; {tax_who(fact)} is "
                         f"${fact.value.quantize(Decimal(1)):,} a year. Add it to the deal's expenses by hand.")
    reading.county_info = info
    return notes


def reading_inputs(reading: Any) -> tuple[str | None, str, str | None]:
    """(printed tax lot number, the OM's address text, the address to place)."""
    def get(key: str) -> Any:
        return next((x for x in reading.fields if x.key == key and (x.normalized or x.printed)), None)

    apn, addr = get("apn"), get("address")
    text = " ".join(x for x in ((addr.printed if addr else ""), (addr.normalized if addr else "") or "") if x)
    return ((apn.normalized or apn.printed) if apn else None, text,
            (addr.normalized or addr.printed) if addr else None)
