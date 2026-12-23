"""A property's site address from the tax lot number its OM prints (FOLLOWUPS 268).

Some OMs give no street address -- "Bailey Hill Road between West 18th Avenue
& Village Avenue" -- but print the tax lot (map-taxlot) number. Steph 12-14:
pull the real address from county records.

There is no statewide tax-lot service that can be searched (the Forestry
layer covers all 36 counties but is display-only; the state's address points
carry no tax lot number), so this asks, at once:

- Portland Maps' Regional Taxlots: Multnomah, Washington and Clackamas, by
  the "R number" those counties print (Multnomah's PROPERTYID R508369,
  Washington's RNO R589651) or the map-taxlot (Multnomah
  ``1N1E08AC  -04401``, Washington ``1N1070000100``),
- Lane County's address points (one per unit, by map-taxlot),
- Marion County's parcels (a SITUS field, by taxlot),
- the Water Resources Department's tax lots, which carry a site address for
  13 counties: Baker, Benton, Clackamas, Curry, Grant, Harney, Jackson,
  Jefferson, Klamath, Lake, Lincoln, Tillamook and Wheeler,
- each of these counties' own records, by map-taxlot or the county's
  account number (FOLLOWUPS 268, checked 12-22): Deschutes, Linn, Douglas,
  Yamhill, Polk, Josephine, Umatilla, Columbia, Clatsop, Malheur, Hood River
  and Crook.

That is 29 of the 36 counties. No public searchable record with a site
address was found for Coos, Union, Wasco, Morrow, Wallowa, Sherman and
Gilliam (Gilliam's sits only in another county's account); they are added
when one appears.

Counties print the same lot many ways (``17-12-29DC-04501``,
``11S04W12DA09700``, ``27-06W-25AB-00800``, ``7N2W16BB 3109``), so the
number is read into its township, range, section, quarter and lot
(``parse_maplot``) and spelled the way each county stores it. A map-taxlot
names one lot in a county, but the same digits can name a lot in another
county (Deschutes leaves out the E, Lane the W), and an account number is
only a counter. So when two counties' records answer, the one whose street,
city, ZIP code or county the OM names wins. Failing that, a map-taxlot takes
the first answer; an account or R number takes the first of the services
this lookup always had (so a Portland-area R number answers as it did), and
none when only counties added 12-22 answer (a wrong county's address is
worse than none).

A complex can have many addresses (Churchill Village: 127 unit points on three
streets). The one chosen is on the street the OM names, the most common house
number there; failing that, the most common overall.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

GetJson = Callable[[str, dict[str, str]], Awaitable[dict[str, Any] | None]]

METRO = ("Portland Maps regional taxlots (Multnomah, Washington, Clackamas)",
         "https://www.portlandmaps.com/arcgis/rest/services/Public/Taxlots/MapServer/0/query")
LANE = ("Lane", "https://lcmaps.lanecounty.org/arcgis/rest/services/LaneCountyMaps/AddressParcel/MapServer/0/query")
MARION = ("Marion", "https://gis.co.marion.or.us/arcgis/rest/services/Public/Parcels/MapServer/0/query")
#: Marion County's own published copy of the same parcels (the one its
#: assessor's map app reads; same fields, plus the tax account). Asked
#: alongside the main server, which was down on 12-23.
MARION_PARCELS = "https://services1.arcgis.com/sYGZnQPdJ0azuLyn/arcgis/rest/services/Parcels/FeatureServer/0/query"
OWRD = ("OWRD tax lots",
        "https://gis.wrd.state.or.us/server/rest/services/tax/Tax_Lots_Public_View_WGS84/FeatureServer/2/query")

_UNIT = re.compile(r"\s+(APT|UNIT|STE|SUITE|BLDG|#)\s*\S*$", re.IGNORECASE)
_SAFE = re.compile(r"^[A-Za-z0-9-]{4,40}$")


_MAPLOT = re.compile(r"^(\d{1,2}[NS]\d{1,2}[EW]\d{2}[A-D]{0,2})(\d{1,5})$")
_RNO = re.compile(r"^[RW]\d{4,10}$")


def metro_keys(key: str) -> tuple[list[str], list[str]]:
    """(R numbers, map-taxlot spellings) to ask the regional service for."""
    if _RNO.match(key):
        return [key], []
    spellings = {key}
    m = _MAPLOT.match(key)
    if m:
        mp, lot = m.group(1), int(m.group(2))
        spellings |= {f"{mp:<10}-{lot:05d}", f"{mp:<10}{lot}", f"{mp}{lot:05d}"}
    return [], sorted(spellings)


def taxlot_key(printed: str) -> str:
    """The number as the services store it: no spaces or dashes, upper case."""
    return re.sub(r"[\s\-.]", "", printed or "").upper()


def _params(where: str, fields: str) -> dict[str, str]:
    return {"where": where, "outFields": fields, "returnGeometry": "false", "f": "json"}


def _rows(payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    return [f.get("attributes") or {} for f in (payload or {}).get("features") or []]


def metro_where(key: str) -> str | None:
    """The regional service's query for an R number or map-taxlot."""
    rnos, lots = metro_keys(key)
    parts = [f"PROPERTYID='{r}' OR RNO='{r}'" for r in rnos]
    parts += [f"TLID='{t}' OR STATE_ID='{t}'" for t in lots]
    return " OR ".join(parts) or None


def lane_where(key: str, _printed: str = "") -> str:
    return f"maptaxlot='{key}'"


def marion_where(key: str, _printed: str = "") -> str:
    return f"TAXLOT='{key}'"


def owrd_where(key: str, printed: str) -> str | None:
    # Counties store the number their own way (Lincoln keeps its dashes).
    keys = sorted({key, printed.strip().upper()})
    return " OR ".join(f"maptaxlot='{k}'" for k in keys if _SAFE.match(k)) or None


async def _metro(get: GetJson, key: str, _printed: str) -> list[str]:
    where = metro_where(key)
    if where is None:
        return []
    rows = _rows(await get(METRO[1], _params(where, "SITEADDR,SITECITY,SITEZIP")))
    return [f"{str(r['SITEADDR']).strip()}, {str(r.get('SITECITY') or '').strip()}, OR "
            f"{str(r.get('SITEZIP') or '').strip()}"
            for r in rows if str(r.get("SITEADDR") or "").strip()]


async def _lane(get: GetJson, key: str, _printed: str) -> list[str]:
    rows = _rows(await get(LANE[1], _params(
        lane_where(key), "concat_address,city_name,five_digit_zip_code")))
    out = []
    for r in rows:
        street = _UNIT.sub("", str(r.get("concat_address") or "")).strip()
        if street:
            out.append(f"{street}, {r.get('city_name') or ''}, OR {r.get('five_digit_zip_code') or ''}".strip())
    return out


async def _marion(get: GetJson, key: str, _printed: str) -> list[str]:
    params = _params(marion_where(key), "SITUS,SITUSCSZ")
    main, copy = await asyncio.gather(get(MARION[1], params), get(MARION_PARCELS, params),
                                      return_exceptions=True)
    # The main server's answer when it gives one, else the county's copy.
    rows = next((r for r in (_rows(x) for x in (main, copy) if isinstance(x, dict)) if r), [])
    return [f"{r['SITUS']}, {r.get('SITUSCSZ') or ''}".strip(", ")
            for r in rows if str(r.get("SITUS") or "").strip()]


async def _owrd(get: GetJson, key: str, printed: str) -> list[str]:
    where = owrd_where(key, printed)
    if not where:
        return []
    rows = _rows(await get(OWRD[1], _params(where, "site_address,site_citystatezip")))
    return [f"{r['site_address']}, {r.get('site_citystatezip') or ''}".strip(", ")
            for r in rows if str(r.get("site_address") or "").strip() not in ("", "0")]


# --- The lot number read into its parts ------------------------------------


@dataclass(frozen=True)
class MapLot:
    """A map-taxlot: township, range, section, quarter(s), lot. A direction
    the OM leaves out is "" (each county knows its own)."""

    t: int
    td: str
    r: int
    rd: str
    s: int
    qq: str
    lot: int

    def q0(self) -> str:
        """The quarters padded with 0 to two places ("", "B", "BA" -> "00", "B0", "BA")."""
        return self.qq.ljust(2, "0")


# Compact, every part fixed-width ("171229DC04501", "11S04W12DA09700",
# "2706W25AB00800", "2N3202DC02001"). Without a direction letter the parts
# can only be told apart by width, so then township and range must be two
# digits and the lot five.
_COMPACT = re.compile(r"^(\d{1,2})([NS]?)(\d{1,2})([EW]?)(\d{2})([A-D]{1,2}|00)?(\d{1,5})$")
# Separated ("17-12-29DC-04501", "8-9-8CA-1200", "T7S R5W 28CC TL 2001").
_SEPARATED = re.compile(
    r"^T?(\d{1,2})\s?([NS]?)[\s\-.]+R?(\d{1,2})\s?([EW]?)[\s\-.]+(\d{1,2})[\s\-.]*"
    r"([A-D]{1,2})?[\s\-.]*(?:TL|TAX\s?LOT)?[\s\-.#]*?(\d{1,5})$")
# One-digit township and range run together, the lot set apart ("7528CC 2001",
# "752900  500": Polk, Yamhill, Columbia).
_SHORT = re.compile(r"^(\d)([NS]?)(\d)([EW]?)(\d{2})([A-D]{1,2}|00)?[\s\-.]+(\d{1,5})$")


def parse_maplot(printed: str) -> MapLot | None:
    """The parts of a printed map-taxlot, or None when it is not one (an
    account number, an R number, a county's own code)."""
    text = re.sub(r"^(MAP\s*(AND|&)?\s*TAX\s*LOT|MAP|TAX\s*LOT|TL|APN)[\s:#.]*", "",
                  (printed or "").strip().upper())
    text = re.sub(r"\s*-\s*", "-", text).strip(" -.")
    squeezed = re.sub(r"[\s\-.]", "", text)
    parts = None
    m = _COMPACT.match(squeezed)
    if m:
        t, td, r, rd, sec, qq, lot = m.groups()
        dirs = bool(td or rd)
        if dirs or (len(t) == 2 and len(r) == 2 and len(lot) == 5):
            parts = m.groups()
    if parts is None:
        m = _SEPARATED.match(text) or _SHORT.match(text)
        parts = m.groups() if m else None
    if parts is None:
        return None
    t, td, r, rd, sec, qq, lot = parts
    qq = "" if qq in (None, "00") else qq
    ml = MapLot(int(t), td or "", int(r), rd or "", int(sec), qq, int(lot))
    if not (1 <= ml.t <= 41 and 1 <= ml.r <= 47 and ml.s <= 36 and ml.lot > 0):
        return None
    return ml


def _dirs(ml: MapLot, tdirs: str, rdirs: str) -> list[tuple[str, str]]:
    """(township, range) directions to try in a county whose lots lie in
    ``tdirs`` x ``rdirs``; none when the OM's own direction rules it out."""
    ts = [ml.td] if ml.td else list(tdirs)
    rs = [ml.rd] if ml.rd else list(rdirs)
    return [(a, b) for a in ts if a in tdirs for b in rs if b in rdirs]


def _ortaxlot(county: str, ml: MapLot, tdirs: str, rdirs: str) -> list[str]:
    """The statewide ORMAP taxlot id (``2707.00S05.00W28CC--000002001``)."""
    return [f"{county}{ml.t:02}.00{a}{ml.r:02}.00{b}{ml.s:02}{ml.q0()}--0000{ml.lot:05}"
            for a, b in _dirs(ml, tdirs, rdirs)]


_ACCOUNT = re.compile(r"^\d{4,9}$")
_R_ACCOUNT = re.compile(r"^R\d{4,7}$")


def is_account(key: str) -> bool:
    """An account or R number: a counter, not a place, so it can name a lot
    in more than one county."""
    return bool(_ACCOUNT.match(key) or _R_ACCOUNT.match(key) or _RNO.match(key))


def _quote(values: Sequence[str]) -> str:
    return ",".join(f"'{v}'" for v in values if _SAFE_SPELLING.match(v))


_SAFE_SPELLING = re.compile(r"^[A-Za-z0-9 .\-]{4,40}$")


def _street_ok(street: str) -> bool:
    """A usable site address starts with a real house number (not 0, *, or
    "Data Not Available")."""
    return bool(re.match(r"^[1-9]\d*", street))


def _fmt(street: Any, city: Any = "", zipcode: Any = "") -> str | None:
    street = re.sub(r"\s{2,}\S+$", "", str(street or "").strip())  # "310 OAK ST  P-9"
    street = _UNIT.sub("", street).strip()
    if not _street_ok(street):
        return None
    city = str(city or "").strip()
    zipcode = str(zipcode or "").strip()
    tail = f"OR {zipcode}".strip() if (city or zipcode) else ""
    return ", ".join(x for x in (street, city, tail) if x)


@dataclass(frozen=True)
class County:
    """One county's own records: where they are, the field that holds the
    map-taxlot and the account, and how it writes both."""

    name: str
    url: str
    lot_field: str
    spell: Callable[[MapLot], list[str]]
    out_fields: str
    address: Callable[[dict[str, Any]], str | None]
    # The number as printed, spelled the county's way, asked too (None: not
    # at all); in ``raw_field`` when the county keeps its own key elsewhere.
    raw: Callable[[str], list[str]] | None = lambda key: [key]
    raw_field: str | None = None
    acct_field: str | None = None
    acct_numeric: bool = False  # a number field (no quotes)
    acct_r: bool = False        # accounts are "R" + digits

    def where(self, key: str, printed: str) -> str | None:
        parts = []
        lots: list[str] = []
        ml = parse_maplot(printed) or parse_maplot(key)
        if ml is not None:
            lots += self.spell(ml)
        raw = self.raw(key) if self.raw and not is_account(key) else []
        if self.raw_field and raw:
            parts.append(f"{self.raw_field} IN ({_quote(raw)})")
        else:
            lots += raw
        if lots:
            parts.append(f"{self.lot_field} IN ({_quote(sorted(set(lots)))})")
        if self.acct_field and (_R_ACCOUNT.match(key) if self.acct_r else _ACCOUNT.match(key)):
            value = key if not self.acct_numeric else str(int(key))
            parts.append(f"{self.acct_field}={value}" if self.acct_numeric
                         else f"{self.acct_field}='{value}'")
        return " OR ".join(parts) or None

    async def __call__(self, get: GetJson, key: str, printed: str) -> list[str]:
        where = self.where(key, printed)
        if where is None:
            return []
        rows = _rows(await get(self.url, _params(where, self.out_fields)))
        return [a for r in rows if (a := self.address(r))]


def _deschutes(ml: MapLot) -> list[str]:
    return [f"{ml.t:02}{ml.r:02}{ml.s:02}{ml.q0()}{ml.lot:05}"] if _dirs(ml, "S", "E") else []


def _linn(ml: MapLot) -> list[str]:
    return [f"{ml.t:02}{a}{ml.r:02}{b}{ml.s:02}{ml.qq:<2}{ml.lot:05}" for a, b in _dirs(ml, "S", "EW")]


def _douglas(ml: MapLot) -> list[str]:
    # Douglas writes E ranges with the E and W ranges bare (3102E0000100, 270625AB00800).
    return [f"{ml.t:02}{ml.r:02}{'E' if b == 'E' else ''}{ml.s:02}{ml.qq}{ml.lot:05}"
            for _a, b in _dirs(ml, "S", "EW")]


def _josephine(ml: MapLot) -> list[str]:
    return [f"{ml.t:02}{ml.r:02}{ml.s:02}{ml.q0()}{ml.lot:06}"] if _dirs(ml, "S", "W") else []


def _yamhill(ml: MapLot) -> list[str]:
    if not _dirs(ml, "S", "W") or ml.t > 9 or ml.r > 9:
        return []
    return [f"{'R' + f'{ml.t}{ml.r}{ml.s:02}{ml.qq}':<7} {ml.lot:05}"]


def _yamhill_raw(key: str) -> list[str]:
    # The county's own spelling run together: R4421AC02111 -> "R4421AC 02111".
    m = re.match(r"^([RMP]\d{4}[A-D]{0,2})(\d{5})$", key)
    return [f"{m.group(1):<7} {m.group(2)}"] if m else []


def _polk(ml: MapLot) -> list[str]:
    return _ortaxlot("27", ml, "S", "W")


def _clatsop(ml: MapLot) -> list[str]:
    return _ortaxlot("04", ml, "N", "W")


def _crook(ml: MapLot) -> list[str]:
    return [f"{ml.t:02}{ml.r:02}{ml.s:02}{ml.q0()}{ml.lot:05}"] if _dirs(ml, "S", "E") else []


def _umatilla(ml: MapLot) -> list[str]:
    return [f"{ml.t}{a}{ml.r:02}{ml.s:02}{ml.q0()}{ml.lot:05}" for a, _b in _dirs(ml, "NS", "E")]


def _hood_river(ml: MapLot) -> list[str]:
    # A lone quarter's spelling is not certain; both are asked (the widths differ).
    return sorted({f"{ml.t:02}{a}{ml.r:02}E{ml.s:02}{q}{ml.lot:05}"
                   for a, _b in _dirs(ml, "NS", "E") for q in (ml.qq, ml.q0() if ml.qq else "")})


def _malheur(ml: MapLot) -> list[str]:
    return [f"{ml.t:02}S{ml.r:02}E{ml.s:02}{ml.qq}{ml.lot:05}"] if _dirs(ml, "S", "E") else []


def _columbia(ml: MapLot) -> list[str]:
    if not _dirs(ml, "N", "W") or ml.t > 9 or ml.r > 9:
        return []
    return [f"{ml.t}{ml.r}{ml.s:02}-{ml.q0()}-{ml.lot:05}"]


def _umatilla_address(r: dict[str, Any]) -> str | None:
    street = " ".join(str(r.get(k) or "").strip() for k in
                      ("SITUS_HOUS", "SITUS_PRE_", "SITUS_STRE", "SITUS_ST_1", "SITUS_DIRE"))
    return _fmt(" ".join(street.split()), r.get("SITUS_CITY"), r.get("SITUS_ZIP"))


def _columbia_address(r: dict[str, Any]) -> str | None:
    # One string, street and city run together: "909 KING DR RAINIER OR 97048".
    m = re.match(r"^(.*?)\s+OR\s+(\d{5})\s*$", str(r.get("PRIMARY_SI") or "").strip())
    return _fmt(m.group(1), "", m.group(2)) if m else _fmt(r.get("PRIMARY_SI"))


def _hood_river_address(r: dict[str, Any]) -> str | None:
    return _fmt(str(r.get("SITUS") or "").split(",")[0], r.get("CITY"))


DESCHUTES = County(
    "Deschutes", "https://maps.deschutes.org/arcgis/rest/services/Dial2_Taxlots/MapServer/0/query",
    "Taxlot_Assessor_Account.TAXLOT", _deschutes,
    "Taxlot_Assessor_Account.Address,Taxlot_Assessor_Account.City,Taxlot_Assessor_Account.Zip",
    lambda r: _fmt(r.get("Taxlot_Assessor_Account.Address"), r.get("Taxlot_Assessor_Account.City"),
                   r.get("Taxlot_Assessor_Account.Zip")),
    acct_field="dbo_GIS_MAILING.ACCOUNT_ID")
LINN = County(
    "Linn", "https://gis.co.linn.or.us/arcgis/rest/services/baselayers/Pub_address/MapServer/0/query",
    "MAP_PIN", _linn, "SITUS_1,CITY,ZIP",
    lambda r: _fmt(r.get("SITUS_1"), r.get("CITY"), r.get("ZIP")),
    acct_field="ACT_NUM", acct_numeric=True)
DOUGLAS = County(
    "Douglas", "https://gis.co.douglas.or.us/server/rest/services/Parcel/PlanParcels/MapServer/5/query",
    "TAXID", _douglas, "SITEADDRESS,SITECITY,SITEZIP",
    lambda r: _fmt(r.get("SITEADDRESS"), r.get("SITECITY"), r.get("SITEZIP")),
    acct_field="PROP_ID", acct_r=True)
YAMHILL = County(
    "Yamhill", "https://services6.arcgis.com/toubSXwoan3LMhOW/arcgis/rest/services/AT_Taxlots/FeatureServer/1/query",
    "maptaxlot", _yamhill, "situs1,situscity,situszip",
    lambda r: _fmt(r.get("situs1"), r.get("situscity"), r.get("situszip")),
    raw=_yamhill_raw, acct_field="acctnbr")
POLK = County(
    "Polk", "https://maps.co.polk.or.us/arcserv2/rest/services/Klop_core/Acct_35/FeatureServer/0/query",
    "TaxlotTemp_ORTaxlot", _polk, "AcctTable_SiteAddNam,AcctTable_SiteAddCty,AcctTable_SiteZip",
    lambda r: _fmt(r.get("AcctTable_SiteAddNam"), r.get("AcctTable_SiteAddCty"), r.get("AcctTable_SiteZip")),
    raw=None, acct_field="AcctTable_PrimAccNum")
JOSEPHINE = County(
    "Josephine", "https://gis.co.josephine.or.us/arcgis/rest/services/Assessor/Assessor_Taxlots/MapServer/0/query",
    "MapNum", _josephine, "SITUS,SITUS_CITY,SITUS_ZIP",
    lambda r: _fmt(r.get("SITUS"), r.get("SITUS_CITY"), r.get("SITUS_ZIP")),
    acct_field="ACCOUNT", acct_r=True)
UMATILLA = County(
    "Umatilla", "https://services3.arcgis.com/tNPgIZWOB0Efvm0g/arcgis/rest/services/Tax_Lots/FeatureServer/0/query",
    "TLID", _umatilla, "SITUS_HOUS,SITUS_PRE_,SITUS_STRE,SITUS_ST_1,SITUS_DIRE,SITUS_CITY,SITUS_ZIP",
    _umatilla_address, acct_field="account_id", acct_numeric=True)
COLUMBIA = County(
    "Columbia", "https://gis.columbiacountymaps.com/server/rest/services/BaseData/Tax_Map/MapServer/0/query",
    "ACCELA_MT", _columbia, "PRIMARY_SI",
    _columbia_address,
    raw=None, acct_field="ACCOUNT_ID", acct_numeric=True)
CLATSOP = County(
    "Clatsop", "https://delta.co.clatsop.or.us/server/rest/services/Taxlots/FeatureServer/1/query",
    "ORTaxlot", _clatsop, "SITUS_ADDR,SITUS_CITY",
    lambda r: _fmt(r.get("SITUS_ADDR"), r.get("SITUS_CITY")),
    raw_field="TAXLOTKEY", acct_field="ACCOUNT_ID", acct_numeric=True)
MALHEUR = County(
    # The layer is named for its month ("TL Jun2026"); if the county
    # republishes under a new layer number this stops answering, not lies.
    "Malheur", "https://services5.arcgis.com/ZfBm5CKxbEBYLP3J/arcgis/rest/services/County_GIS_Portal_WFL1/FeatureServer/16/query",
    "MapTaxlot", _malheur, "SITUSADD,CITY",
    lambda r: _fmt(r.get("SITUSADD"), r.get("CITY")))
HOOD_RIVER = County(
    "Hood River", "https://services7.arcgis.com/xtfQPw7zwSRPkcfN/arcgis/rest/services/Tax_Lot_Parcels_Public/FeatureServer/54/query",
    "MAPTAXLOT", _hood_river, "SITUS,CITY", _hood_river_address,
    acct_field="ACCOUNT")
CROOK = County(
    "Crook", "https://gis.crookcountyor.gov/server/rest/services/CC_Current_Address_Points/FeatureServer/0/query",
    "maptaxlot", _crook, "full_address,city,zip",
    lambda r: _fmt(r.get("full_address"), r.get("city"), r.get("zip")),
    acct_field="account")

COUNTIES: tuple[County, ...] = (
    DESCHUTES, LINN, DOUGLAS, YAMHILL, POLK, JOSEPHINE, UMATILLA, COLUMBIA,
    CLATSOP, MALHEUR, HOOD_RIVER, CROOK,
)


ADAPTERS: tuple[tuple[str, Callable[[GetJson, str, str], Awaitable[list[str]]]], ...] = (
    (METRO[0], _metro), (LANE[0], _lane), (MARION[0], _marion), (OWRD[0], _owrd),
    *((c.name, c) for c in COUNTIES),
)

_GENERIC = {"ROAD", "AVENUE", "STREET", "WEST", "EAST", "NORTH", "SOUTH", "AVE", "STREET"}


def _street_mention(address: str, text: str) -> int | None:
    """Where in the OM's text the address's street is first named, if it is."""
    street = re.sub(r"^\d+\S*\s+", "", address.split(",")[0]).upper()
    spots = [m.start() for w in re.findall(r"[A-Z0-9]+", street)
             if len(w) > 2 and w not in _GENERIC and (m := re.search(rf"\b{w}\b", text))]
    return min(spots) if spots else None


def _city_named(address: str, text: str) -> bool:
    parts = address.split(",")
    return len(parts) > 1 and bool(parts[1].strip()) and parts[1].strip().upper() in text


def pick(addresses: Sequence[str], om_text: str) -> str | None:
    """The address to use: on the street the OM names first, the most common
    house number there; failing any named street, the most common overall."""
    if not addresses:
        return None
    text = (om_text or "").upper()
    counts = Counter(addresses)
    named = [(_street_mention(a, text), -n, a) for a, n in counts.items()]
    named = [t for t in named if t[0] is not None]
    if named:
        return min(named)[2]
    # No street named: the city the OM names (an R number can mean a lot in
    # Multnomah and another in Washington).
    in_city = [a for a in counts if _city_named(a, text)]
    if in_city:
        return max(in_city, key=lambda a: counts[a])
    return counts.most_common(1)[0][0]


async def http_get_json(url: str, params: dict[str, str]) -> dict[str, Any] | None:
    import httpx

    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, dict) and "error" not in data else None
    except Exception:
        return None


#: The services this lookup had before the counties' own records were added
#: (12-22). An account or R number they answer keeps its answer.
FIRST_SERVICES = (METRO[0], LANE[0], MARION[0], OWRD[0])

#: The counties each service's records cover, for "X County" in the OM.
SERVICE_COUNTIES: dict[str, tuple[str, ...]] = {
    METRO[0]: ("Multnomah", "Washington", "Clackamas"),
    LANE[0]: ("Lane",),
    MARION[0]: ("Marion",),
    OWRD[0]: ("Baker", "Benton", "Clackamas", "Curry", "Grant", "Harney", "Jackson",
              "Jefferson", "Klamath", "Lake", "Lincoln", "Tillamook", "Wheeler"),
    **{c.name: (c.name,) for c in COUNTIES},
}


def _zip_named(address: str, text: str) -> bool:
    """The answer's ZIP code is one the OM prints."""
    m = re.search(r"\b(97\d{3})\s*$", address)
    return bool(m) and re.search(rf"\b{m.group(1)}\b", text) is not None


def _county_named(service: str, text: str) -> bool:
    """The OM prints "<name> County" for a county these records cover (the
    bare name is not enough: Washington, Lincoln and Jackson are streets too)."""
    return any(re.search(rf"\b{c.upper()}\s+(COUNTY|CO\.)", text)
               for c in SERVICE_COUNTIES.get(service, ()))


async def site_address(
    printed_taxlot: str, om_text: str = "", *, get: GetJson = http_get_json,
) -> tuple[str, str] | None:
    """(address, which records) for a printed tax lot number, or None.

    One county's records answering: its address. Several: the one whose
    street the OM names, then its city, its ZIP code, its county. Failing
    every hint, a map-taxlot takes the first answer; an account or R number
    takes the first of the services this lookup always had (Portland Maps,
    Lane, Marion, the water-records lots), and none when only the counties'
    own records added 12-22 answer (a wrong county's address is worse than
    none).
    """
    key = taxlot_key(printed_taxlot)
    if not _SAFE.match(key):
        return None
    found = await asyncio.gather(*(fn(get, key, printed_taxlot) for _n, fn in ADAPTERS),
                                 return_exceptions=True)
    answers = [(name, a) for (name, _fn), a in zip(ADAPTERS, found) if isinstance(a, list) and a]
    if len(answers) > 1:
        text = (om_text or "").upper()
        hints = (
            lambda n, addrs: any(_street_mention(a, text) is not None for a in addrs),
            lambda n, addrs: any(_city_named(a, text) for a in addrs),
            lambda n, addrs: any(_zip_named(a, text) for a in addrs),
            lambda n, addrs: _county_named(n, text),
        )
        for hint in hints:
            hinted = [x for x in answers if hint(*x)]
            if hinted:
                answers = hinted[:1]
                break
        else:
            if is_account(key):
                first = [x for x in answers if x[0] in FIRST_SERVICES]
                if not first:
                    return None
                answers = first[:1]
    for name, addresses in answers:
        chosen = pick(addresses, om_text)
        if chosen:
            return chosen, name
    return None
