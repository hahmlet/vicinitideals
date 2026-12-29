"""Fill ``flats.lot_flags``: the few flags the Lots page filters by, one short row each.

The "State waiver", "Windows" and "Only tight fits" filters looked inside every
result's ``checks`` JSON on each request: the whole 7 GB table read to find 40
lots, 12 to 38 s, past the page's clock (FOLLOWUPS 594). The answer is worked out
once per run here, as ``flats.lot_works_as`` is for "Works as".

``flats.runs.lot_flag_codes`` says which codes a run's rows were filled for. The
page reads the table only for a run whose list holds every code the filter asks
about, and the JSON otherwise: a run not yet filled, or filled before a code was
added to :data:`CODES`, answers slowly and never wrongly. A filter on a new flag
adds its code here, and ``scripts/flats_backfill_lot_flags.py`` fills the kept runs.

The loader calls :func:`refresh` once the run's results are in. Imports nothing,
so the loader can read it without the app's settings.
"""

from __future__ import annotations

from typing import Any

#: Not a flag of the register: a fit inside 6 inches either way (``checks.fit.tight``).
TIGHT = "fit.tight"

#: What the filters ask about, and so what is stored.
CODES: tuple[str, ...] = (
    TIGHT,
    "WINDOWS-SHORT",
    "WINDOWS-HELD",
    "WINDOWS-NEAR",
    "STATE-WAIVER",
    "STATE-WAIVER-UNCLEAR",
)

#: Replaces a run's rows. Parameter: $1 the run id.
DELETE_SQL = "DELETE FROM flats.lot_flags WHERE run_id = $1"

#: One set-based statement for a run. Parameters: $1 the run id, $2 the codes.
#: ``reason`` is the flag's ``by``, '' where it carries none.
FILL_SQL = f"""
    INSERT INTO flats.lot_flags (run_id, code, reason, lot_id, design_key)
    SELECT DISTINCT r.run_id, f.code, f.reason, r.lot_id, r.design_key
    FROM flats.lot_results r
    CROSS JOIN LATERAL (
        SELECT x->>'code' AS code, COALESCE(x->>'by', '') AS reason
        FROM jsonb_array_elements(
            CASE WHEN jsonb_typeof(r.checks->'flags') = 'array' THEN r.checks->'flags' ELSE '[]'::jsonb END
        ) x
        UNION ALL
        SELECT '{TIGHT}', '' WHERE r.checks #>> '{{fit,tight}}' = 'true'
    ) f
    WHERE r.run_id = $1 AND f.code = ANY($2::text[])
"""

#: Says what the run's rows were filled for. Parameters: $1 the run id, $2 the codes.
MARK_SQL = "UPDATE flats.runs SET lot_flag_codes = $2::text[] WHERE id = $1"


async def refresh(conn: Any, run_id: int) -> int:
    """Replace the run's rows. ``conn`` is an asyncpg connection inside a
    transaction. Returns the number of rows written."""
    await conn.execute(DELETE_SQL, run_id)
    status = await conn.execute(FILL_SQL, run_id, list(CODES))
    await conn.execute(MARK_SQL, run_id, list(CODES))
    return int(status.rsplit(" ", 1)[-1])
