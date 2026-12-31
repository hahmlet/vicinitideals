"""Price per home: what a lot costs for each home FLATS has shown fits on it.

**A label, not a screen.** The number never moves a lot's green / yellow / red
(Steph, FOLLOWUPS 66, 2026-10-10): land price is passed on to the buyer and
flexes with the market, so the page shows it and lets a person filter on it.

    per home = price / homes shown to fit

"Price per home should show the largest unit count that fits [per lot] as
green" (Steph 2026-12-27, FOLLOWUPS 561). FLATS places one building of
``homes_shown`` homes, so that is the count on every lot, however large, except a
GREEN one on which two buildings were placed together and passed every check
(``flats.lot_homes``): then it is both buildings' homes. "Our current best
estimate". The filter, the sort and
the count use this price alone. The most a lot's size could hold, "the
theoretical maximum", is worked out in :mod:`flats.score.homes_per_lot` and shown
beside it.

On a GREEN lot the homes are shown to fit; on a YELLOW one the price holds only
if they do. A RED or unknown lot is priced over the same homes for comparison,
unless it is smaller than ``pod_sqft`` or its zone's encoded limits hold it to
fewer homes; then it has no price per home.

**Price sources are an ordered list** (:data:`PRICE_SOURCES`); the first with a
positive amount wins, and every quote carries its source and as-of date. A paid
feed slots in ahead of the county roll by adding one entry that reads where the
feed writes its value -- nothing else changes.

**Three figures can only raise it** (FOLLOWUPS 620 and 632, the ``floors`` of
:func:`quote_for`), so nothing makes a lot look cheaper than the best evidence
held: land sales near a parking lot, what the lot itself sold for in the last
``recent_sale_months``, and, where one home stands on this lot and the one next door,
the county's value of both. The largest of them and the first source is the price.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

from flats.rules.fields import SQFT_PER_ACRE

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "price.yaml"


def as_decimal(value: Any) -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        out = Decimal(str(value).strip().replace(",", "").lstrip("$"))
    except InvalidOperation:
        return None
    return out if out.is_finite() else None


@dataclass(frozen=True)
class PriceSettings:
    homes_shown: int
    pod_sqft: Decimal
    road_share_pct: Decimal
    road_from_pods: int
    pod_floor_sqft: Decimal
    default_per_home_max: Decimal
    recent_sale_months: int
    unknown_land_share: Decimal
    unknown_land_area_share: Decimal
    unknown_land_min_lots: int
    unknown_roof_sqft: Decimal
    unknown_big_roof_sqft: Decimal
    unknown_big_roof_value: Decimal


@lru_cache(maxsize=1)
def settings() -> PriceSettings:
    raw = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
    return PriceSettings(
        homes_shown=int(raw["homes_shown"]),
        pod_sqft=Decimal(str(raw["pod_sqft"])),
        road_share_pct=Decimal(str(raw["road_share_pct"])),
        road_from_pods=int(raw["road_from_pods"]),
        pod_floor_sqft=Decimal(str(raw["pod_floor_sqft"])),
        default_per_home_max=Decimal(str(raw["default_per_home_max"])),
        recent_sale_months=int(raw["recent_sale_months"]),
        unknown_land_share=Decimal(str(raw["unknown_land_share"])),
        unknown_land_area_share=Decimal(str(raw["unknown_land_area_share"])),
        unknown_land_min_lots=int(raw["unknown_land_min_lots"]),
        unknown_roof_sqft=Decimal(str(raw["unknown_roof_sqft"])),
        unknown_big_roof_sqft=Decimal(str(raw["unknown_big_roof_sqft"])),
        unknown_big_roof_value=Decimal(str(raw["unknown_big_roof_value"])),
    )


# --- price sources ---------------------------------------------------------------


@dataclass(frozen=True)
class PriceSource:
    """Where a lot's price is read from: a path into the lot's facts."""

    name: str
    #: Path of the amount inside ``lot.facts`` -- e.g. ``("assessor", "total_value")``.
    amount_path: tuple[str, ...]
    #: Path of the as-of date inside ``lot.facts``; ``None`` when the source's
    #: date is the county copy's (the roll comes with the RLIS release).
    as_of_path: tuple[str, ...] | None = None
    basis: str = ""


#: Ordered: the first source with a positive amount wins. A paid feed goes in
#: FRONT of the county roll.
PRICE_SOURCES: tuple[PriceSource, ...] = (
    PriceSource(
        name="County real market value",
        amount_path=("assessor", "total_value"),
        as_of_path=None,
        basis="land + building, county assessor roll",
    ),
)


#: Vacant parking lots only (FOLLOWUPS 550): the county values many a parking lot
#: far under what it would sell for, so land sales near it stand in where they say
#: more (620: never where they say less). The caller puts the figure under
#: ``nearby_sales`` and passes this as a floor.
NEARBY_LAND_SALES = PriceSource(
    name="Nearby land sales",
    amount_path=("nearby_sales", "amount"),
    as_of_path=("nearby_sales", "as_of"),
    basis="empty lots and teardowns sold near this parking lot",
)

#: The county's newest figures, every account on the lot added together (FOLLOWUPS
#: 636, :mod:`flats.ingest.county_accounts`). The caller puts the stored figure under
#: ``county_now`` and passes this as a floor.
COUNTY_NOW = PriceSource(
    name="County real market value, newest",
    amount_path=("county_now", "amount"),
    as_of_path=("county_now", "as_of"),
    basis="land + building, the county's newest figures",
)

#: Why a lot's price is not known (FOLLOWUPS 636), by the code
#: :mod:`flats.ingest.lot_prices` stores. The figure on file is a part of it at best.
UNKNOWN_WORDS = {
    "no_value": "The county has no value on file for this lot, and it has not sold lately.",
    "no_land": "The county puts no value on the land (farm tax deferral, or land held on another account), "
    "so its figure is not the price.",
    "new_homes": "City permits show homes finished here that the county has not valued yet.",
    "spread": "A building here stands across several lots, and the county keeps its value on another lot's account.",
    "exempt": "The county lists the lot as free of property tax and puts no value on the building standing here.",
    "low_land": "The county values this lot, building and all, at far less than the land alone under an ordinary "
    "house lot next door. That is common on church land, and lots like it have sold for several times the figure.",
    "no_details": "A large building stands here, but the county has no size or year for it and values it at next "
    "to nothing.",
}
#: The one of those with no figure at all, so "likely higher" would say more than is known.
NO_VALUE = "no_value"

#: A caution beside a price that stands (FOLLOWUPS 636), by the stored code.
NOTE_WORDS = {
    "roof_unlisted": "The county lists no building here, but our building map shows one. If it is still standing, "
    "the price is likely higher; if it is gone, this is the land's price.",
    "no_details": "The county has no size or year for the building here. Lots like that have sold for about 15 "
    "percent more than the county's figure.",
}

#: What the lot itself sold for lately (FOLLOWUPS 620). The caller puts the stored
#: figure (:mod:`flats.ingest.lot_prices`) under ``recent_sale`` and passes this as a floor.
RECENT_SALE = PriceSource(
    name="Recent sale of this lot",
    amount_path=("recent_sale", "amount"),
    as_of_path=("recent_sale", "month"),
    basis="more than the county's value",
)
#: One home stands on this lot and the next (FOLLOWUPS 632, ``flats/config/building_across.csv``),
#: so a buyer pays for both. The stored figure (:mod:`flats.ingest.lot_prices`) carries this name;
#: the caller puts it under ``both_lots`` and passes this as a floor.
BOTH_LOTS = PriceSource(
    name="County value of both lots",
    amount_path=("both_lots", "amount"),
    as_of_path=None,
    basis="one home stands on this lot and the lot next door, so both are bought together",
)
#: Where the county roll puts a lot's last sale: its price, and its month as YYYYMM(DD).
SALE_PRICE_PATH = ("assessor", "sale_price")
SALE_DATE_PATH = ("assessor", "sale_date")
#: A recorded amount under this is a transfer on paper ($0, $1), not a price.
MIN_SALE = Decimal(1000)


def sale_since(copy_date: date, months: int) -> str:
    """The oldest month (YYYYMM) a sale may carry and still be recent, for a
    county copy of ``copy_date``."""
    last = copy_date.year * 12 + copy_date.month - 1 - months
    return f"{last // 12:04d}{last % 12 + 1:02d}"


@dataclass(frozen=True)
class PriceQuote:
    amount: Decimal
    source: str
    as_of: str
    basis: str = ""


def _dig(facts: Mapping[str, Any], path: Sequence[str]) -> Any:
    node: Any = facts
    for key in path:
        if not isinstance(node, Mapping):
            return None
        node = node.get(key)
    return node


def quote_for(
    facts: Mapping[str, Any] | None,
    *,
    county_as_of: str = "",
    sources: Sequence[PriceSource] = PRICE_SOURCES,
    floors: Sequence[PriceSource] = (),
) -> PriceQuote | None:
    """The first source that holds a positive price for this lot, with its
    source name and as-of date, unless one of ``floors`` holds a higher one: then
    the highest of those. ``None`` when nothing holds a price."""

    def read(source: PriceSource) -> PriceQuote | None:
        amount = as_decimal(_dig(facts or {}, source.amount_path))
        if amount is None or amount <= 0:
            return None
        stated = _dig(facts or {}, source.as_of_path) if source.as_of_path else None
        return PriceQuote(amount, source.name, str(stated) if stated else county_as_of, source.basis)

    best = next((quote for source in sources if (quote := read(source)) is not None), None)
    for source in floors:
        quote = read(source)
        if quote is not None and (best is None or quote.amount > best.amount):
            best = quote
    return best


# --- the zone's unit and density ceilings ----------------------------------------


@dataclass(frozen=True)
class ZoneCap:
    """What the zone's encoded rules say about how many homes a lot may hold.
    Each may be absent; absent limits mean no cap is stated."""

    du_per_acre: Decimal | None = None
    #: Smallest townhouse lot the zone allows (a unit-lots variant), sqft.
    unit_lot_sqft: Decimal | None = None
    max_units: Decimal | None = None
    density_on_net_area: bool = False

    def density_homes(self, area_sqft: Decimal, net_area_sqft: Decimal | None = None) -> Decimal | None:
        if self.du_per_acre is None:
            return None
        density_area = area_sqft
        if self.density_on_net_area and net_area_sqft is not None and net_area_sqft >= 0:
            density_area = min(area_sqft, net_area_sqft)
        return self.du_per_acre * density_area / Decimal(SQFT_PER_ACRE)

    def unit_lot_homes(self, area_sqft: Decimal) -> Decimal | None:
        if self.unit_lot_sqft is None:
            return None
        return area_sqft / self.unit_lot_sqft


def zone_caps(ruleset: Any, layers: Mapping[str, Any]) -> dict[tuple[str, str], ZoneCap]:
    """Every (layer, zone) that states a cap, read through the screen's own
    resolver under the ``unit_lots`` condition (four townhouse lots, the shape
    a pod is built as). A density marked exempt for a one-lot pod resolves to
    the unit-lots number here, which is the point."""
    out: dict[tuple[str, str], ZoneCap] = {}
    for layer_id, layer in layers.items():
        for zone in layer.zones:
            try:
                got = ruleset.resolve(layer_id, zone, ("unit_lots",), lot={"lot_sqft": 15_000.0})
            except Exception:  # noqa: BLE001 -- a zone the resolver cannot read states no cap
                continue
            density = got.values.get("max_density_du_per_acre")
            du = as_decimal(density.value) if density is not None else None
            density_on_net = density is not None and density.measured_on == "net_developable_area"
            minimum = got.values.get("min_lot_sqft")
            unit_lot = None
            if minimum is not None and not minimum.whole_project and "unit_lots" in (minimum.when or ()):
                unit_lot = as_decimal(minimum.value)
            maximum = got.values.get("max_units")
            max_units = as_decimal(maximum.value) if maximum is not None else None
            du = du if du is not None and du > 0 else None
            unit_lot = unit_lot if unit_lot is not None and unit_lot > 0 else None
            max_units = max_units if max_units is not None and max_units >= 0 else None
            if du is not None or unit_lot is not None or max_units is not None:
                out[(layer_id, zone)] = ZoneCap(
                    du_per_acre=du,
                    unit_lot_sqft=unit_lot,
                    max_units=max_units,
                    density_on_net_area=density_on_net,
                )
    return out


# --- the calculation -------------------------------------------------------------


@dataclass(frozen=True)
class HomePrice:
    #: Homes the price is divided by: one building's, two buildings', or 0.
    homes: int
    #: ``None`` when there is no price or no home count.
    per_home: Decimal | None
    quote: PriceQuote | None


def homes_on(
    area_sqft: Any,
    cfg: PriceSettings,
    *,
    cap: ZoneCap | None = None,
    net_area_sqft: Any = None,
    placed: bool = False,
    proven: int | None = None,
) -> int:
    """Homes to price the lot over. ``placed``: the lot is green or yellow, so
    the screen put the building on it and no size or zone limit is asked again.
    ``proven``: the homes shown to fit together, where a second building was
    looked for on a lot that is GREEN today."""
    if placed:
        return max(cfg.homes_shown, proven or 0)
    area = as_decimal(area_sqft)
    if area is None or area < cfg.pod_sqft:
        return 0
    if cap is not None:
        limits = (cap.density_homes(area, as_decimal(net_area_sqft)), cap.unit_lot_homes(area), cap.max_units)
        if any(limit is not None and limit < cfg.homes_shown for limit in limits):
            return 0
    return cfg.homes_shown


def price_per_home(
    area_sqft: Any,
    facts: Mapping[str, Any] | None,
    cfg: PriceSettings,
    *,
    cap: ZoneCap | None = None,
    placed: bool = False,
    proven: int | None = None,
    county_as_of: str = "",
    sources: Sequence[PriceSource] = PRICE_SOURCES,
    floors: Sequence[PriceSource] = (),
) -> HomePrice:
    homes = homes_on(
        area_sqft, cfg, cap=cap, net_area_sqft=(facts or {}).get("net_area_sqft"), placed=placed, proven=proven
    )
    quote = quote_for(facts, county_as_of=county_as_of, sources=sources, floors=floors)
    per_home = quote.amount / homes if quote is not None and homes > 0 else None
    return HomePrice(homes, per_home, quote)
