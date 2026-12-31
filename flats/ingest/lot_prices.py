"""Fill ``flats.lot_prices``: each lot's price inputs as plain numbers.

The Lots page filters and sorts on price per home across the whole county
copy. Reading the price out of each lot's JSON and matching its zone against
a few hundred rules on every request hung production (2026-10-10), so the
slow inputs are worked out once, here, and stored one narrow row per lot:

* the price (the first positive source in :data:`flats.score.price.PRICE_SOURCES`),
  with the name of the source and its as-of date;
* where one home stands on the lot and the one next door, the county's value of both
  in its place (:func:`both_lots_sql`, FOLLOWUPS 632);
* what the lot itself last sold for, its month, and how many lots went in the one
  deal (:func:`sales_sql`): ``recent_sale`` from two years before the copy on
  (FOLLOWUPS 620), ``older_sale`` before that, a note only (636);
* the county's newest figure, every account on the ground added together, off
  ``flats.county_accounts`` (:mod:`flats.ingest.county_accounts`, 636);
* why the price is NOT known where the county's figure is only part of it, and a
  caution beside one that stands (:func:`unknown_sql`, :func:`note_sql`, 636);
* the lot's area, copied beside it so the page never has to read the wide lot row;
* the zone's density limits, including a per-lot maximum and whether the
  homes-per-acre limit is measured on net area; and
* an optional top-level ``facts.net_area_sqft`` value from the lot.

Price per home then stays plain arithmetic on these numbers.

The loader calls :func:`refresh` after it writes a bundle's lots, and
``scripts/flats_backfill_lot_prices.py`` fills a copy that was loaded earlier. Run
that script again after ``flats_county_accounts.py``, ``flats_lot_occupancy.py`` or
``flats_new_home_permits.py`` loads: this reads all three.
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
    PriceSettings,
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


def _digits(path: Sequence[str]) -> str:
    """A number in the lot's facts as SQL, NULL where it is not one."""
    at = f"(l.facts #>> {_path(path)})"
    return f"CASE WHEN {at} ~ {_quote(_NUMBER)} THEN {at}::numeric END"


#: One plain row per lot of the copy: the copy's own roll beside the county's newest
#: accounts (``flats.county_accounts``), read once, so nothing below opens the JSON again.
TMP_ROLL = """CREATE TEMP TABLE tmp_roll (
    lot_id bigint PRIMARY KEY, county text, map text, area numeric, house boolean, land numeric, building numeric,
    value numeric, details boolean, now_value numeric, accounts integer, exempt boolean, as_of date,
    price numeric, month text, deal text) ON COMMIT DROP"""


def roll_sql() -> str:
    """Fill ``tmp_roll``. Parameter: $1 snapshot id. The newer of the two records of
    a sale is kept, the county's where both are of one month."""
    sold = f"(l.facts #>> {_path(SALE_DATE_PATH)})"
    return f"""
        INSERT INTO tmp_roll
        SELECT id, county, left(tlid, -5), area_sqft, state_class = '101',
               CASE WHEN valued THEN now_land ELSE land END, CASE WHEN valued THEN now_building ELSE building END,
               GREATEST(NULLIF(now_land + now_building, 0), value), COALESCE(size, 0) > 0 OR COALESCE(year, 0) > 0,
               NULLIF(now_land + now_building, 0), accounts, COALESCE(exempt, false), as_of,
               CASE WHEN newer THEN now_price ELSE price END,
               CASE WHEN newer THEN now_month ELSE month END,
               CASE WHEN newer THEN sale_deal END
        FROM (
            SELECT l.*, l.now_price >= {MIN_SALE} AND (l.price IS NULL OR l.now_month >= l.month) AS newer,
                   COALESCE(l.now_land + l.now_building, 0) > 0 AS valued
            FROM (
                SELECT l.id, l.county, l.tlid, l.area_sqft, l.facts #>> '{{assessor,state_class}}' AS state_class,
                       {_digits(("assessor", "land_value"))} AS land,
                       {_digits(("assessor", "building_value"))} AS building,
                       {_digits(("assessor", "total_value"))} AS value,
                       {_digits(("assessor", "building_sqft"))} AS size,
                       {_digits(("assessor", "year_built"))} AS year,
                       CASE WHEN {sold} ~ '^[0-9]{{6}}([0-9]{{2}})?$' AND {_digits(SALE_PRICE_PATH)} >= {MIN_SALE}
                            THEN {_digits(SALE_PRICE_PATH)} END AS price,
                       CASE WHEN {sold} ~ '^[0-9]{{6}}([0-9]{{2}})?$'
                            THEN left({sold}, 4) || '-' || substr({sold}, 5, 2) END AS month,
                       c.land_value AS now_land, c.building_value AS now_building, c.accounts, c.exempt, c.as_of,
                       c.sale_price AS now_price, c.sale_month AS now_month, c.sale_deal
                FROM flats.lots l
                LEFT JOIN flats.county_accounts c ON c.county = l.county AND c.tlid = l.tlid
                WHERE l.snapshot_id = $1
            ) l
        ) l
    """


def sales_sql() -> str:
    """Each lot's last real sale into ``tmp_sales``, from ``tmp_roll``.

    The roll writes the whole price on every lot of a deal. Lots with one recording
    number and one price are one deal; where no number is held, lots on one tax map
    (the lot number, the last five characters, dropped) with the same price in the
    same month are. It is shared out by the county's value of each. A deal whose
    lots the county values at nothing is not shared: each keeps the whole price."""
    return f"""
        INSERT INTO tmp_sales (lot_id, amount, month, lots)
        SELECT lot_id, round(CASE WHEN lots > 1 AND together > 0 THEN price * COALESCE(value, 0) / together
                                  ELSE price END, 2), month, lots
        FROM (
            SELECT lot_id, price, month, value, count(*) OVER deal AS lots, sum(value) OVER deal AS together
            FROM tmp_roll
            WHERE price >= {MIN_SALE} AND month IS NOT NULL
            WINDOW deal AS (PARTITION BY county, COALESCE(deal, map), deal IS NULL, month, price)
        ) dealt
    """


#: What the county puts on the land of the middle house lot of each tax map, and
#: that lot's size.
HOUSE_LAND_SQL = """
    INSERT INTO tmp_house_land
    SELECT county, map, percentile_cont(0.5) WITHIN GROUP (ORDER BY land),
           percentile_cont(0.5) WITHIN GROUP (ORDER BY area), count(*)
    FROM tmp_roll WHERE house AND land > 0 AND area >= 2500 GROUP BY county, map
"""


def unknown_sql(cfg: PriceSettings) -> str:
    """Why the lot's price is not known (:data:`flats.score.price.UNKNOWN_WORDS`), or
    NULL. A sale of the lot by itself in the last two years IS its price, whatever
    the county says, unless homes were finished there since."""
    alone = "(s.month >= $3::text AND s.lots = 1)"
    best = "GREATEST(r.value, CASE WHEN s.month >= $3::text THEN s.amount END)"
    roof = f"o.largest_sqft >= {cfg.unknown_roof_sqft} AND COALESCE(r.building, 0) = 0"
    # The county values a lot as it stood on January 1 of the roll year, out in October.
    valued = "make_date(extract(year FROM r.as_of - 273)::int, 1, 1)"
    return f"""CASE
        WHEN COALESCE({best}, 0) = 0 THEN 'no_value'
        WHEN n.stage = 'built' AND n.kind = 'homes' AND (s.month >= to_char(n.stage_on, 'YYYY-MM')) IS NOT TRUE
             AND (COALESCE(r.building, 0) = 0 OR n.stage_on > {valued}) THEN 'new_homes'
        WHEN {alone} THEN NULL
        WHEN r.land = 0 THEN 'no_land'
        WHEN {roof} AND l.site_address ~ '\\mWI/' THEN 'spread'
        WHEN {roof} AND r.exempt THEN 'exempt'
        WHEN h.lots >= {cfg.unknown_land_min_lots} AND r.area >= {cfg.pod_sqft}
             AND r.area >= {cfg.unknown_land_area_share} * h.area AND {best} < {cfg.unknown_land_share} * h.land
             THEN 'low_land'
        WHEN r.building > 0 AND NOT r.details AND o.largest_sqft >= {cfg.unknown_big_roof_sqft}
             AND r.building < {cfg.unknown_big_roof_value} * o.largest_sqft THEN 'no_details'
        END"""


def note_sql(cfg: PriceSettings) -> str:
    """The caution beside a price that stands (:data:`flats.score.price.NOTE_WORDS`), or NULL."""
    return f"""CASE
        WHEN (s.month >= $3::text AND s.lots = 1) OR o.largest_sqft IS NULL
             OR o.largest_sqft < {cfg.unknown_roof_sqft} THEN NULL
        WHEN COALESCE(r.building, 0) = 0 THEN 'roof_unlisted'
        WHEN NOT r.details THEN 'no_details'
        END"""


def fill_sql(sources: Sequence[PriceSource] = PRICE_SOURCES, *, only_run: bool = False) -> str:
    """The upsert for one snapshot's lots. Parameters: $1 snapshot id, $2 the
    county copy's as-of text, $3 the oldest month (YYYY-MM) a recent sale may carry,
    and (with ``only_run``) $4 the run whose lots to refresh. Reads the zone limits
    from ``tmp_zone_caps``, the roll from ``tmp_roll``, the sales from ``tmp_sales``
    and house land from ``tmp_house_land``; what stands on the lot and new homes from
    ``flats.lot_occupancy`` and ``flats.lot_new_homes``, where those are loaded."""
    cfg = settings()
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
    scope = "AND l.updated_run_id = $4::bigint" if only_run else ""
    return f"""
        INSERT INTO flats.lot_prices
            (lot_id, snapshot_id, amount, source, as_of, area_sqft, net_area_sqft,
             cap_du_per_acre, cap_unit_lot_sqft, cap_max_units, cap_du_per_acre_net,
             recent_sale, recent_sale_month, recent_sale_lots,
             older_sale, older_sale_month, older_sale_lots,
             county_now, county_now_as_of, county_accounts, unknown_why, price_note)
        SELECT l.id, l.snapshot_id, {amount}, {source}, {as_of}, l.area_sqft,
               CASE WHEN (l.facts ->> 'net_area_sqft') ~ {_quote(_NUMBER)}
                    THEN (l.facts ->> 'net_area_sqft')::numeric END,
               c.du_per_acre, c.unit_lot_sqft, c.max_units, COALESCE(c.du_per_acre_net, false),
               CASE WHEN s.month >= $3::text THEN s.amount END,
               CASE WHEN s.month >= $3::text THEN s.month END, CASE WHEN s.month >= $3::text THEN s.lots END,
               CASE WHEN s.month < $3::text THEN s.amount END,
               CASE WHEN s.month < $3::text THEN s.month END, CASE WHEN s.month < $3::text THEN s.lots END,
               r.now_value, r.as_of, r.accounts, {unknown_sql(cfg)}, {note_sql(cfg)}
        FROM flats.lots l
        CROSS JOIN LATERAL (SELECT {lateral}) a
        LEFT JOIN tmp_zone_caps c
          ON c.layer = COALESCE(
                 CASE WHEN jsonb_typeof(l.facts -> 'snapshot_zone') = 'object'
                      THEN l.facts -> 'snapshot_zone' ->> 'of' END,
                 l.jurisdiction)
         AND c.zone = l.zone
        JOIN tmp_roll r ON r.lot_id = l.id
        LEFT JOIN tmp_house_land h ON h.county = r.county AND h.map = r.map
        LEFT JOIN tmp_sales s ON s.lot_id = l.id AND s.amount > 0
        LEFT JOIN flats.lot_occupancy o ON o.lot_id = l.id
        LEFT JOIN flats.lot_new_homes n ON n.lot_id = l.id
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
            recent_sale_lots = EXCLUDED.recent_sale_lots,
            older_sale = EXCLUDED.older_sale,
            older_sale_month = EXCLUDED.older_sale_month,
            older_sale_lots = EXCLUDED.older_sale_lots,
            county_now = EXCLUDED.county_now,
            county_now_as_of = EXCLUDED.county_now_as_of,
            county_accounts = EXCLUDED.county_accounts,
            unknown_why = EXCLUDED.unknown_why,
            price_note = EXCLUDED.price_note
    """


def both_lots_sql() -> str:
    """The county's value of a lot and of the lots its home also stands on, in place of
    the lot's own. Parameters: $1 snapshot id, $2 the lots, $3 the lot next door to each (one
    row a pair). Read from ``tmp_roll`` (the county's newest figure over every account), so a
    second run changes nothing. A pair with a lot the copy does not hold, or the county gives no
    value, keeps the lot's own price. The sum is the whole price of the home that stands on
    both, so a lot whose own account lacks that home is no longer "price unknown" for it."""
    return f"""
        WITH pair AS (SELECT * FROM unnest($2::text[], $3::text[]) AS p(tlid, beside)),
        worth AS (
            SELECT rtrim(l.tlid) AS tlid, l.id, l.county, NULLIF(r.value, 0) AS value
            FROM flats.lots l JOIN tmp_roll r ON r.lot_id = l.id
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
        UPDATE flats.lot_prices p SET amount = s.amount, source = {_quote(BOTH_LOTS.name)}, price_note = NULL,
               unknown_why = CASE WHEN p.unknown_why IN ('new_homes', 'exempt') THEN p.unknown_why END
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
    for table in ("tmp_roll", "tmp_sales", "tmp_house_land"):
        await conn.execute(f"DROP TABLE IF EXISTS pg_temp.{table}")
    await conn.execute(TMP_ROLL)
    await conn.execute(
        "CREATE TEMP TABLE tmp_sales (lot_id bigint PRIMARY KEY, amount numeric, month text, lots integer) "
        "ON COMMIT DROP"
    )
    await conn.execute(
        "CREATE TEMP TABLE tmp_house_land (county text, map text, land numeric, area numeric, lots integer, "
        "PRIMARY KEY (county, map)) ON COMMIT DROP"
    )
    # Every lot of the copy, not only this run's: a deal, and a tax map's house land,
    # take in lots the run left alone.
    await conn.execute(roll_sql(), snapshot_id)
    await conn.execute("ANALYZE pg_temp.tmp_roll")
    await conn.execute(sales_sql())
    await conn.execute(HOUSE_LAND_SQL)
    since = sale_since(snap["snapshot_date"], settings().recent_sale_months)
    sql = fill_sql(sources, only_run=run_id is not None)
    args: list[Any] = [snapshot_id, as_of, f"{since[:4]}-{since[4:]}"] + ([run_id] if run_id is not None else [])
    status = await conn.execute(sql, *args)
    beside = [(t, u) for t, others in building_across.one_home(building_across.load()).items() for u in others]
    await conn.execute(both_lots_sql(), snapshot_id, [t for t, _ in beside], [u for _, u in beside])
    return int(status.rsplit(" ", 1)[-1])
