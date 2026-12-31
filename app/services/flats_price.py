"""Price per home as SQL, for the Lots page filter, count and sort.

The arithmetic is :mod:`flats.score.price`'s, written a second time as one SQL
expression over ``flats.lot_prices`` -- plain numbers stored per lot (price,
area, optional net area, and the zone's unit and density caps) -- so a filter
can run over the whole county copy (about 1.2 million lots) without reading the
wide lot row or its JSON. ``tests/api/test_ui_flats_price.py`` holds this and
the Python version to the same answer on edge lots; change them together.

A lot with no ``lot_prices`` row reads as "no price" and unknown area.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Numeric, and_, case, cast, func, literal, not_, or_, select
from sqlalchemy.sql.elements import ColumnElement

from app.models.flats import FlatsLotHomes, FlatsLotMark, FlatsLotPrice, FlatsLotVacant
from flats.rules.fields import SQFT_PER_ACRE
from flats.score.price import PriceSettings

_NUM = Numeric(20, 6)


def proven_homes(row: FlatsLotHomes | None, area_sqft: Any, *, green: bool) -> int | None:
    """The homes shown to fit on a lot together, or None where nobody looked or
    the answer no longer stands: the lot must be GREEN today with no open tree
    mark (``green``), and the size it was when looked at."""
    if row is None or not green or row.area_sqft is None or area_sqft is None:
        return None
    return row.homes if Decimal(str(row.area_sqft)) == Decimal(str(area_sqft)) else None


def _proven(colour_rank: ColumnElement[Any]) -> ColumnElement[Any]:
    """:func:`proven_homes` as SQL: whether the lot's ``lot_homes`` row stands.
    The caller outer-joins ``flats.lot_homes``."""
    marked = (
        select(FlatsLotMark.id)
        .where(
            FlatsLotMark.lot_id == FlatsLotHomes.lot_id,
            FlatsLotMark.kind == "trees",
            FlatsLotMark.cleared_at.is_(None),
        )
        .exists()
    )
    return and_(colour_rank == 0, FlatsLotHomes.area_sqft == FlatsLotPrice.area_sqft, ~marked)


def homes_column(cfg: PriceSettings, colour_rank: ColumnElement[Any]) -> ColumnElement[Any]:
    """Homes to price the lot over. ``colour_rank`` is the lot's best colour as
    0..3 (green, yellow, unknown, red); the screen placed the building on a
    green or yellow lot, so those always count it, and a green one counts a
    second building where one was shown to fit."""
    price = FlatsLotPrice
    area = cast(price.area_sqft, _NUM)
    density_area = case(
        (
            and_(price.cap_du_per_acre_net.is_(True), price.net_area_sqft >= 0),
            func.least(cast(price.net_area_sqft, _NUM), area),
        ),
        else_=area,
    )
    # LEAST ignores NULL, so a zone with only one limit is held by that one.
    homes_cap = func.least(
        cast(price.cap_du_per_acre, _NUM) * density_area / literal(Decimal(SQFT_PER_ACRE), _NUM),
        area / cast(price.cap_unit_lot_sqft, _NUM),
        cast(price.cap_max_units, _NUM),
    )
    return case(
        (and_(FlatsLotHomes.homes > cfg.homes_shown, _proven(colour_rank)), FlatsLotHomes.homes),
        (colour_rank <= 1, cfg.homes_shown),
        (or_(area.is_(None), area < literal(cfg.pod_sqft, _NUM), homes_cap < cfg.homes_shown), 0),
        else_=cfg.homes_shown,
    )


def _near() -> ColumnElement[Any]:
    """A vacant parking lot that land sales nearby put a price on; never NULL."""
    return and_(FlatsLotVacant.parking.is_not_distinct_from(True), func.coalesce(FlatsLotVacant.near_amount, 0) > 0)


def unknown_reason(row: FlatsLotPrice | None, *, near: bool) -> str | None:
    """Why the lot's price is not known (a key of
    :data:`flats.score.price.UNKNOWN_WORDS`), or None where it is. ``near``: a
    vacant parking lot that land sales nearby put a price on, whatever the county's
    figure is (ruling 2026-12-27-vacant-means-no-economic-value)."""
    return None if row is None or near else row.unknown_why


def unknown_column() -> ColumnElement[Any]:
    """:func:`unknown_reason` as SQL: whether the price is not known. Never NULL."""
    return and_(FlatsLotPrice.unknown_why.is_not(None), not_(_near()))


def amount_column() -> ColumnElement[Any]:
    """The price the page uses: the largest of the county's in this copy, the
    county's newest with every account on the lot
    (:data:`flats.score.price.COUNTY_NOW`), a vacant parking lot's nearby-sales
    figure (:data:`flats.score.price.NEARBY_LAND_SALES`) and the lot's own recent
    sale (:data:`flats.score.price.RECENT_SALE`), as
    :func:`flats.score.price.quote_for` has it. GREATEST ignores NULL.
    The caller outer-joins ``flats.lot_vacant``."""
    return func.greatest(
        FlatsLotPrice.amount,
        FlatsLotPrice.county_now,
        case((_near(), FlatsLotVacant.near_amount), else_=None),
        FlatsLotPrice.recent_sale,
    )


def per_home_column(
    homes: ColumnElement[Any], amount: ColumnElement[Any] | None = None
) -> ColumnElement[Any]:
    """Price per home; NULL when the price is not known or there is no home count."""
    price = FlatsLotPrice.amount if amount is None else amount
    return case((and_(homes > 0, not_(unknown_column())), price / homes), else_=None)


def within(
    per_home: ColumnElement[Any],
    homes: ColumnElement[Any],
    ceiling: Decimal,
    amount: ColumnElement[Any] | None = None,
) -> ColumnElement[Any]:
    """The filter: at or under ``ceiling`` per home. A lot whose price is known to be
    unknown is left out (FOLLOWUPS 636), and so is one with no home count; one whose
    prices were never worked out (no ``lot_prices`` row) is kept."""
    price = FlatsLotPrice.amount if amount is None else amount
    return or_(per_home <= ceiling, and_(price.is_(None), homes > 0, not_(unknown_column())))


def sold_within(
    per_home: ColumnElement[Any], homes: ColumnElement[Any], ceiling: Decimal, this_month: str
) -> ColumnElement[Any]:
    """Shown at over ``ceiling`` per home, though the lot's own recent sale was at or
    under it (Steph 2026-12-31, FOLLOWUPS 652): the price shown stays the larger. A
    lot whose price is not known is not shown at any figure, so it is left out.
    ``this_month``: ``YYYY-MM``; a sale recorded for a later one is a slip."""
    return and_(
        per_home > ceiling,
        FlatsLotPrice.recent_sale / func.nullif(homes, 0) <= ceiling,
        FlatsLotPrice.recent_sale_month <= this_month,
    )
