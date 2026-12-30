"""Fill ``flats.lot_prices``: each lot's price inputs as plain numbers.

The Lots page filters and sorts on price per home across the whole county
copy. Reading the price out of each lot's JSON and matching its zone against
a few hundred rules on every request hung production (2026-10-10), so the
slow inputs are worked out once, here, and stored one narrow row per lot:

* the price (the first positive source in :data:`flats.score.price.PRICE_SOURCES`),
  with the name of the source and its as-of date;
* where one home stands on the lot and the one next door, the county's value of both
  in its place (:func:`both_lots_sql`, FOLLOWUPS 632);
* what the lot itself sold for in the two years before the copy, its month, and
  how many lots went in the one deal (:func:`sales_sql`, FOLLOWUPS 620);
* the lot's area, copied beside it so the page never has to read the wide lot row;
* the zone's density limits, including a per-lot maximum and whether the
  homes-per-acre limit is measured on net area; and
* an optional top-level ``facts.net_area_sqft`` value from the lot.

Price per home then stays plain arithmetic on these numbers.

The loader calls :func:`refresh` after it writes a bundle's lots, and
``scripts/flats_backfill_lot_prices.py`` fills a copy that was loaded earlier.
A paid price feed slots in by adding a :class:`~flats.score.price.PriceSource`
ahead of the county roll; nothing here changes.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from flats.encode.load import load_trusted
from flats.ingest import building_across
from flats.rules.resolver import RuleSet
from flats.score.price import (
    BOTH_LOTS,
    MIN_SALE,
    PRICE_SOURCES,
    SALE_DATE_PATH,
    SALE_PRICE_PATH,
    PriceSource,
    ZoneCap,
    sale_since,
    settings,
    zone_caps,
)

#: A number as the facts spell it: digits with an optional fraction.
_NUMBER = r"^[0-9]+(\.[0-9]+)?$"


def _quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _path(path: Sequence[str]) -> str:
    return _quote("{" + ",".join(path) + "}")


def current_caps() -> dict[tuple[str, str], ZoneCap]:
    """Every (layer, zone) with an encoded unit or density cap, read through
    the screen's trusted rules and resolver."""
    from flats.rules.loader import law_on

    layers = load_trusted(strict=False, on=law_on()).layers
    return zone_caps(RuleSet(layers), layers)


def county_as_of(rlis_release: str | None, snapshot_date: Any) -> str:
    """The as-of a county-roll price carries: the RLIS release and the copy's date."""
    release = f"RLIS {rlis_release} release, " if rlis_release else ""
    return f"{release}county copy of {snapshot_date.isoformat()}"


#: The county's value of a lot, by which a joint sale is shared out.
_VALUE_PATH = ("assessor", "total_value")


def sales_sql() -> str:
    """Each lot's recent sale into ``tmp_recent_sales``. Parameters: $1 snapshot
    id, $2 the oldest month (YYYYMM) that counts.

    The roll writes the whole price on every lot of a deal, so lots on one tax map
    (the lot number, the last five characters, dropped) with the same price in the
    same month are one deal, shared out by the county's value of each. A deal whose
    lots the county values at nothing is not shared: each keeps the whole price."""
    price, sold, value = (f"(l.facts #>> {_path(p)})" for p in (SALE_PRICE_PATH, SALE_DATE_PATH, _VALUE_PATH))
    return f"""
        INSERT INTO tmp_recent_sales (lot_id, amount, month, lots)
        SELECT id, round(CASE WHEN lots > 1 AND together > 0 THEN price * value / together ELSE price END, 2),
               left(month, 4) || '-' || right(month, 2), lots
        FROM (
            SELECT id, price, month, value, count(*) OVER deal AS lots, sum(value) OVER deal AS together
            FROM (
                SELECT l.id, l.county, left(l.tlid, -5) AS map, left({sold}, 6) AS month,
                       CASE WHEN {price} ~ {_quote(_NUMBER)} THEN {price}::numeric END AS price,
                       CASE WHEN {value} ~ {_quote(_NUMBER)} THEN {value}::numeric ELSE 0 END AS value
                FROM flats.lots l
                WHERE l.snapshot_id = $1 AND {sold} ~ '^[0-9]{{6}}([0-9]{{2}})?$' AND left({sold}, 6) >= $2::text
            ) sold
            WHERE price >= {MIN_SALE}
            WINDOW deal AS (PARTITION BY county, map, month, price)
        ) dealt
    """


def fill_sql(sources: Sequence[PriceSource] = PRICE_SOURCES, *, only_run: bool = False) -> str:
    """The upsert for one snapshot's lots. Parameters: $1 snapshot id, $2 the
    county copy's as-of text, and (with ``only_run``) $3 the run whose lots to
    refresh. Reads the zone limits from ``tmp_zone_caps`` and the recent sales from
    ``tmp_recent_sales``."""
    lateral = ", ".join(
        f"CASE WHEN (l.facts #>> {_path(s.amount_path)}) ~ {_quote(_NUMBER)} "
        f"THEN (l.facts #>> {_path(s.amount_path)})::numeric END AS a{i}"
        for i, s in enumerate(sources)
    )
    amount = "CASE " + " ".join(f"WHEN a.a{i} > 0 THEN a.a{i}" for i in range(len(sources))) + " END"
    source = "CASE " + " ".join(f"WHEN a.a{i} > 0 THEN {_quote(s.name)}" for i, s in enumerate(sources)) + " END"
    as_of = "CASE " + " ".join(
        f"WHEN a.a{i} > 0 THEN "
        + (f"COALESCE(l.facts #>> {_path(s.as_of_path)}, $2::text)" if s.as_of_path else "$2::text")
        for i, s in enumerate(sources)
    ) + " END"
    scope = "AND l.updated_run_id = $3::bigint" if only_run else ""
    return f"""
        INSERT INTO flats.lot_prices
            (lot_id, snapshot_id, amount, source, as_of, area_sqft, net_area_sqft,
             cap_du_per_acre, cap_unit_lot_sqft, cap_max_units, cap_du_per_acre_net,
             recent_sale, recent_sale_month, recent_sale_lots)
        SELECT l.id, l.snapshot_id, {amount}, {source}, {as_of}, l.area_sqft,
               CASE WHEN (l.facts ->> 'net_area_sqft') ~ {_quote(_NUMBER)}
                    THEN (l.facts ->> 'net_area_sqft')::numeric END,
               c.du_per_acre, c.unit_lot_sqft, c.max_units, COALESCE(c.du_per_acre_net, false),
               s.amount, s.month, s.lots
        FROM flats.lots l
        CROSS JOIN LATERAL (SELECT {lateral}) a
        LEFT JOIN tmp_zone_caps c
          ON c.layer = COALESCE(
                 CASE WHEN jsonb_typeof(l.facts -> 'snapshot_zone') = 'object'
                      THEN l.facts -> 'snapshot_zone' ->> 'of' END,
                 l.jurisdiction)
         AND c.zone = l.zone
        LEFT JOIN tmp_recent_sales s ON s.lot_id = l.id AND s.amount > 0
        WHERE l.snapshot_id = $1 {scope}
        ON CONFLICT (lot_id) DO UPDATE SET
            snapshot_id = EXCLUDED.snapshot_id,
            amount = EXCLUDED.amount,
            source = EXCLUDED.source,
            as_of = EXCLUDED.as_of,
            area_sqft = EXCLUDED.area_sqft,
            net_area_sqft = EXCLUDED.net_area_sqft,
            cap_du_per_acre = EXCLUDED.cap_du_per_acre,
            cap_unit_lot_sqft = EXCLUDED.cap_unit_lot_sqft,
            cap_max_units = EXCLUDED.cap_max_units,
            cap_du_per_acre_net = EXCLUDED.cap_du_per_acre_net,
            recent_sale = EXCLUDED.recent_sale,
            recent_sale_month = EXCLUDED.recent_sale_month,
            recent_sale_lots = EXCLUDED.recent_sale_lots
    """


def both_lots_sql() -> str:
    """The county's value of a lot and of the lots its home also stands on, in place of
    the lot's own. Parameters: $1 snapshot id, $2 the lots, $3 the lot next door to each (one
    row a pair). Read from the facts, so a second run changes nothing. A pair with a lot the
    copy does not hold, or the county gives no value, keeps the lot's own price."""
    value = f"(l.facts #>> {_path(_VALUE_PATH)})"
    worth = f"CASE WHEN {value} ~ {_quote(_NUMBER)} AND {value}::numeric > 0 THEN {value}::numeric END"
    return f"""
        WITH pair AS (SELECT * FROM unnest($2::text[], $3::text[]) AS p(tlid, beside)),
        worth AS (
            SELECT rtrim(l.tlid) AS tlid, l.id, l.county, {worth} AS value
            FROM flats.lots l
            WHERE l.snapshot_id = $1 AND l.tlid = ANY ($2::text[] || $3::text[])
        ),
        summed AS (
            SELECT own.id, own.value + sum(other.value) AS amount
            FROM pair
            JOIN worth own ON own.tlid = pair.tlid
            LEFT JOIN worth other ON other.tlid = pair.beside AND other.county = own.county
            GROUP BY own.id, own.value
            HAVING count(other.value) = count(*)
        )
        UPDATE flats.lot_prices p SET amount = s.amount, source = {_quote(BOTH_LOTS.name)}
        FROM summed s
        WHERE p.lot_id = s.id AND s.amount IS NOT NULL
          AND p.source IN ({_quote(PRICE_SOURCES[-1].name)}, {_quote(BOTH_LOTS.name)})
    """


async def refresh(
    conn: Any,
    snapshot_id: int,
    caps: Mapping[tuple[str, str], ZoneCap],
    *,
    run_id: int | None = None,
    sources: Sequence[PriceSource] = PRICE_SOURCES,
) -> int:
    """Write the price row of every lot in the snapshot (or, with ``run_id``,
    only the lots that run just wrote). ``conn`` is an asyncpg connection inside
    a transaction. Returns the number of rows written."""
    snap = await conn.fetchrow(
        "SELECT snapshot_date, rlis_release FROM flats.snapshots WHERE id = $1", snapshot_id
    )
    if snap is None:
        raise SystemExit(f"no flats.snapshots row {snapshot_id}")
    as_of = county_as_of(snap["rlis_release"], snap["snapshot_date"])
    await conn.execute("DROP TABLE IF EXISTS pg_temp.tmp_zone_caps")
    await conn.execute(
        "CREATE TEMP TABLE tmp_zone_caps (layer text, zone text, du_per_acre numeric, unit_lot_sqft numeric, "
        "max_units numeric, du_per_acre_net boolean) "
        "ON COMMIT DROP"
    )
    await conn.executemany(
        "INSERT INTO tmp_zone_caps VALUES ($1, $2, $3, $4, $5, $6)",
        [
            (layer, zone, cap.du_per_acre, cap.unit_lot_sqft, cap.max_units, cap.density_on_net_area)
            for (layer, zone), cap in caps.items()
        ],
    )
    await conn.execute("DROP TABLE IF EXISTS pg_temp.tmp_recent_sales")
    await conn.execute(
        "CREATE TEMP TABLE tmp_recent_sales (lot_id bigint PRIMARY KEY, amount numeric, month text, lots integer) "
        "ON COMMIT DROP"
    )
    # Every lot of the copy, not only this run's: a deal may take in lots the run left alone.
    await conn.execute(sales_sql(), snapshot_id, sale_since(snap["snapshot_date"], settings().recent_sale_months))
    sql = fill_sql(sources, only_run=run_id is not None)
    args: list[Any] = [snapshot_id, as_of] + ([run_id] if run_id is not None else [])
    status = await conn.execute(sql, *args)
    beside = [(t, u) for t, others in building_across.one_home(building_across.load()).items() for u in others]
    await conn.execute(both_lots_sql(), snapshot_id, [t for t, _ in beside], [u for _, u in beside])
    return int(status.rsplit(" ", 1)[-1])
