"""Every county account on a lot's ground, and its last sale (FOLLOWUPS 636).

The tax roll in a county copy carries ONE account per lot, as it stood when the
copy was made. A price read off it is too low where the ground has a second
account (the house on leased or land-trust land, an apartment block apart from
its lot, a spare record beside the real one), where the county has revalued since,
or where the lot has sold since. This module turns four free, login-free public
map layers into one plain row per lot (``flats.county_accounts``):

* ``multnomah``: Multnomah County's own tax lots, newest values and sales;
* ``clackamas``: Clackamas County's own tax lots, the same;
* ``washington``: Metro's tax lots, Washington County only (its own layer holds
  no sale price); and
* ``extra``: Metro's "additional records", the OTHER accounts on the same ground
  in all three counties.

:mod:`flats.ingest.lot_prices` reads the table; nothing that screens does, so it
never moves a colour. No owner's name is asked for, read or kept.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Iterable, Mapping

#: Below this a recorded amount is a transfer on paper, not a price (as
#: ``flats.score.price.MIN_SALE``).
MIN_SALE = 1000

_METRO = "https://services2.arcgis.com/McQ0OlIABe29rJJy/arcgis/rest/services/"


@dataclass(frozen=True)
class Layer:
    """One public map layer: where it is, which rows, and the fields asked for."""

    name: str
    url: str
    fields: tuple[str, ...]
    #: The layer's row number, which pages the download.
    oid: str
    where: str = "1=1"
    publisher: str = ""


LAYERS: tuple[Layer, ...] = (
    Layer(
        "multnomah",
        "https://www3.multco.us/gisagspublic/rest/services/DART/Taxlots_Orion_Public/MapServer/0",
        ("MAPTAXLOT", "PROPCLASS", "EXEMPTION", "ROLLLAND", "ROLLIMP", "SALE_PRICE", "SALE_DATE", "INST_NUM"),
        "OBJECTID",
        publisher="Multnomah County tax lots",
    ),
    Layer(
        "clackamas",
        "https://services3.arcgis.com/I2eWXOndpF9m8oKC/arcgis/rest/services/Taxlots_CMap/FeatureServer/0",
        ("TLNO", "LANDCLASS", "LANDVAL", "BLDGVAL", "SALE_PRICE", "DOC_DATE", "DOC_NUMBER"),
        "OBJECTID",
        publisher="Clackamas County tax lots",
    ),
    Layer(
        "washington",
        _METRO + "Taxlots_(Public)/FeatureServer/3",
        ("TLID", "STATECLASS", "LANDVAL", "BLDGVAL", "SALEPRICE", "SALEDATE"),
        "FID",
        where="COUNTY='W'",
        publisher="Metro RLIS tax lots (Washington County)",
    ),
    Layer(
        "extra",
        _METRO + "Taxlot_additional_records_public/FeatureServer/2",
        ("COUNTY", "TLID", "PRIMACCNUM", "LANDVAL", "BLDGVAL", "SALEPRICE", "SALEDATE"),
        "FID",
        publisher="Metro RLIS additional tax lot records",
    ),
)

_COUNTY = {"M": "multnomah", "C": "clackamas", "W": "washington"}

#: The columns of the file ``fetch`` writes and of ``flats.county_accounts``.
COLUMNS = (
    "county", "tlid", "land_value", "building_value", "accounts", "exempt",
    "sale_price", "sale_month", "sale_deal", "as_of",
)


@dataclass
class Account:
    """One lot's accounts added together."""

    county: str
    tlid: str
    land: float = 0.0
    building: float = 0.0
    #: Accounts the county values at more than nothing.
    accounts: int = 0
    exempt: bool = False
    sale_price: float | None = None
    sale_month: str | None = None
    #: The recording number of that sale, so one deal for several lots is one deal.
    sale_deal: str | None = None

    def main(self, land: float, building: float) -> None:
        """The lot's own account. A layer that draws one lot in several pieces lists
        it several times: the highest, never the sum."""
        if land + building > self.land + self.building:
            self.land, self.building, self.accounts = land, building, 1

    def add(self, land: float, building: float) -> None:
        """A second account on the same ground."""
        self.land += land
        self.building += building
        self.accounts += 1 if land + building > 0 else 0

    def sold(self, price: float, month: str | None, deal: str | None) -> None:
        """Keep the newest real sale; of two in one month, the dearer."""
        if price < MIN_SALE or not month:
            return
        if self.sale_month is None or (month, price) > (self.sale_month, self.sale_price or 0):
            self.sale_price, self.sale_month, self.sale_deal = price, month, deal or None

    def row(self, as_of: str) -> dict[str, Any]:
        return {
            "county": self.county, "tlid": self.tlid, "land_value": self.land, "building_value": self.building,
            "accounts": self.accounts, "exempt": self.exempt, "sale_price": self.sale_price,
            "sale_month": self.sale_month, "sale_deal": self.sale_deal, "as_of": as_of,
        }


def _number(value: Any) -> float:
    try:
        return max(float(value or 0), 0.0)
    except (TypeError, ValueError):
        return 0.0


def _month(value: Any) -> str | None:
    """``YYYY-MM`` of a sale date as the four layers spell it: milliseconds since
    1970, ``YYYY-MM-DD 00:00``, or ``YYYYMM``."""
    if value is None:
        return None
    if isinstance(value, (int, float)) and abs(value) > 1_000_000:
        return (date(1970, 1, 1) + timedelta(milliseconds=value)).strftime("%Y-%m")
    text = str(value).strip()
    if match := re.match(r"^(\d{4})-(\d{2})", text):
        return f"{match[1]}-{match[2]}"
    if re.fullmatch(r"\d{6}(\d{2})?", text) and "01" <= text[4:6] <= "12":
        return f"{text[:4]}-{text[4:6]}"
    return None


def is_exempt(codes: Any) -> bool:
    """Whether Multnomah County lists a numbered exemption from property tax (public,
    church, charity, housing authority, veteran). ``SA`` in the same field is a special
    assessment, a charge and not an exemption."""
    return any(part.strip().isdigit() for part in str(codes or "").split(","))


def combine(rows: Mapping[str, Iterable[Mapping[str, Any]]]) -> dict[tuple[str, str], Account]:
    """The four layers' rows (by layer name) as one account per lot. A second
    account whose lot no main layer names is dropped: it has no ground to add to.
    Multnomah's own layer lists some second accounts too, as the lot number with a
    suffix (``-A1``); those are read from ``extra``, once."""
    out: dict[tuple[str, str], Account] = {}

    def lot(county: str, tlid: Any) -> Account | None:
        key = str(tlid or "").rstrip()
        return out.setdefault((county, key), Account(county, key)) if key else None

    for r in rows.get("multnomah", ()):
        if not re.fullmatch(r".{10}-\d{5}", str(r.get("MAPTAXLOT") or "").rstrip()):
            continue
        if (a := lot("multnomah", r["MAPTAXLOT"])) is not None:
            a.main(_number(r.get("ROLLLAND")), _number(r.get("ROLLIMP")))
            a.exempt = a.exempt or is_exempt(r.get("EXEMPTION"))
            a.sold(_number(r.get("SALE_PRICE")), _month(r.get("SALE_DATE")), str(r.get("INST_NUM") or "").strip())
    for r in rows.get("clackamas", ()):
        if (a := lot("clackamas", r.get("TLNO"))) is not None:
            a.main(_number(r.get("LANDVAL")), _number(r.get("BLDGVAL")))
            a.sold(_number(r.get("SALE_PRICE")), _month(r.get("DOC_DATE")), str(r.get("DOC_NUMBER") or "").strip())
    for r in rows.get("washington", ()):
        if (a := lot("washington", r.get("TLID"))) is not None:
            a.main(_number(r.get("LANDVAL")), _number(r.get("BLDGVAL")))
            a.sold(_number(r.get("SALEPRICE")), _month(r.get("SALEDATE")), None)
    extra: dict[tuple[str, str], dict[str, Mapping[str, Any]]] = defaultdict(dict)
    for r in rows.get("extra", ()):
        county = _COUNTY.get(str(r.get("COUNTY") or "").strip().upper()[:1])
        key = (county or "", str(r.get("TLID") or "").rstrip())
        if key in out:
            extra[key][str(r.get("PRIMACCNUM") or len(extra[key]))] = r
    for key, accounts in extra.items():
        for r in accounts.values():
            out[key].add(_number(r.get("LANDVAL")), _number(r.get("BLDGVAL")))
            out[key].sold(_number(r.get("SALEPRICE")), _month(r.get("SALEDATE")), None)
    return out
