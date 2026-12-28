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

from sqlalchemy import Numeric, and_, case, cast, func, literal, or_
from sqlalchemy.sql.elements import ColumnElement

from app.models.flats import FlatsLotPrice, FlatsLotVacant
from flats.rules.fields import SQFT_PER_ACRE
from flats.score.price import PriceSettings

_NUM = Numeric(20, 6)


def homes_column(cfg: PriceSettings, colour_rank: ColumnElement[Any]) -> ColumnElement[Any]:
    """Homes to price the lot over. ``colour_rank`` is the lot's best colour as
    0..3 (green, yellow, unknown, red); the screen placed the building on a
    green or yellow lot, so those always count it."""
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
        (colour_rank <= 1, cfg.homes_shown),
        (or_(area.is_(None), area < literal(cfg.pod_sqft, _NUM), homes_cap < cfg.homes_shown), 0),
        else_=cfg.homes_shown,
    )


def amount_column() -> ColumnElement[Any]:
    """The price the page uses: the county's, except on a vacant parking lot
    with a nearby-sales figure (:data:`flats.score.price.NEARBY_LAND_SALES`).
    The caller outer-joins ``flats.lot_vacant``."""
    return case(
        (and_(FlatsLotVacant.parking.is_(True), FlatsLotVacant.near_amount > 0), FlatsLotVacant.near_amount),
        else_=FlatsLotPrice.amount,
    )


def per_home_column(
    homes: ColumnElement[Any], amount: ColumnElement[Any] | None = None
) -> ColumnElement[Any]:
    """Price per home; NULL when there is no price or no home count."""
    price = FlatsLotPrice.amount if amount is None else amount
    return case((homes > 0, price / homes), else_=None)


def within(
    per_home: ColumnElement[Any],
    homes: ColumnElement[Any],
    ceiling: Decimal,
    amount: ColumnElement[Any] | None = None,
) -> ColumnElement[Any]:
    """The filter: at or under ``ceiling`` per home. A lot with no price is
    kept (never hidden by the default); a lot with no home count is not."""
    price = FlatsLotPrice.amount if amount is None else amount
    return or_(per_home <= ceiling, and_(price.is_(None), homes > 0))
