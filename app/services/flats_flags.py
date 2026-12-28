"""Flag history and the review queue (FOLLOWUPS 37 item 4).

Steph's flag plan keeps two records the run itself cannot: a flag instance
per lot that says when it opened and when it cleared -- *"cleared flags are
kept, not deleted; their history shows which checks rarely block"* -- and a
queue of questions an agent could not answer alone, put to a person for the
next review session.

The screen raises flags and the run carries them
(``lot_results.checks -> 'flags'``); runs are pruned, so the history lives in
``flats.flag_instances``, written here and nowhere else:

* :func:`sync_instances` -- the run in use against the open rows: a flag the
  run raises that no open row holds opens one, an open row it no longer
  raises is cleared with the run and what the lot became. Idempotent, so the
  nightly task runs it whether or not anything was promoted, and a rollback
  is followed the same way as a promotion.
* :func:`ask` / :func:`answer` -- the one write path into
  ``flats.flag_questions``: a question must name a registered flag type and
  a key that fills its parts. An answer is a note for whoever encodes the
  confirmed value; the flag closes when the screen, reading that value, stops
  raising it.
* :func:`work_queue` -- open resolution keys by priority, then yield (item 5).
* :func:`nightly_check` -- every ruled row recoloured under today's rule set,
  incomplete flags, and the design sensitivity report, as one
  ``flats.flag_reports`` row (item 5). The sensitivity reads the room each
  passing standard had to spare (``checks -> 'margins'``, FOLLOWUPS 37(ii)),
  so a bigger pod is charged on coverage and floor area too, not only the fit.
"""

from __future__ import annotations

import datetime as dt
import json
import uuid
from dataclasses import dataclass, replace
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flats import FlatsDesign, FlatsFlagInstance, FlatsFlagQuestion, FlatsFlagReport, FlatsRun
from app.services.flats_refresh import current_snapshot, run_in_use
from flats.score import flags as fp
from flats.score import margins as mg


class FlagWriteError(ValueError):
    """A write the flag plan's schema refuses."""


@dataclass(frozen=True)
class Synced:
    run_id: int | None
    opened: int = 0
    updated: int = 0
    cleared: int = 0
    #: Why nothing was synced, when nothing was.
    skipped: str = ""


# One row per lot, design, kind and key, as the history keeps it. A screen can
# raise one kind twice under one key -- two minimum floor area rules on one lot,
# a house on two historic lists -- so those are joined: every source named, the
# bounds from the lowest to the highest, the greatest severity (the kind's own
# when either twin leaves it out). Run 144 was the
# first with such twins, and the second one broke the unique index of the open
# rows, so nothing synced (2026-12-16).
_NOW = text(
    """
    CREATE TEMP TABLE _flag_now AS
    SELECT l.county, l.tlid, r.design_key,
           f->>'code' AS code,
           f->>'key' AS key,
           string_agg(DISTINCT COALESCE(f->>'by', ''), '; ') AS raised_by,
           min((f->'bounds'->>0)::numeric) AS bounds_low,
           max((f->'bounds'->>1)::numeric) AS bounds_high,
           string_agg(DISTINCT COALESCE(f->>'source', ''), '; ') AS source,
           CASE WHEN bool_and(f->>'severity' IS NOT NULL) THEN max((f->>'severity')::int) END AS severity,
           min(r.checks->>'colour') AS colour
    FROM flats.lot_results r
    JOIN flats.lots l ON l.id = r.lot_id
    CROSS JOIN LATERAL jsonb_array_elements(COALESCE(r.checks->'flags', '[]'::jsonb)) f
    WHERE r.run_id = :run AND r.checks ? 'colour'
    GROUP BY l.county, l.tlid, r.design_key, f->>'code', f->>'key'
    """
)

_CLEAR = text(
    """
    WITH gone AS (
        SELECT i.id,
               CASE WHEN i.design_key = ANY(:designs) THEN
               (SELECT r.checks->>'colour'
                  FROM flats.lot_results r JOIN flats.lots l ON l.id = r.lot_id
                 WHERE r.run_id = :run AND l.county = i.county AND l.tlid = i.tlid
                   AND r.design_key = i.design_key
                 LIMIT 1) END AS colour
          FROM flats.flag_instances i
         WHERE i.status = 'open'
           AND NOT EXISTS (
               SELECT 1 FROM _flag_now n
                WHERE n.county = i.county AND n.tlid = i.tlid AND n.design_key = i.design_key
                  AND n.code = i.code AND n.key = i.key)
    )
    UPDATE flats.flag_instances i
       SET status = 'cleared', cleared_run_id = :run, cleared_at = :now,
           resolution_note = CASE
               WHEN NOT (i.design_key = ANY(:designs)) THEN :said || ' does not screen design ' || i.design_key
               WHEN gone.colour IS NULL THEN :said || ' did not screen this lot with this design'
               ELSE :said || ' no longer raises it; the lot is ' || gone.colour
           END
      FROM gone
     WHERE i.id = gone.id
    """
)

_UPDATE = text(
    """
    UPDATE flats.flag_instances i
       SET last_seen_run_id = :run, raised_by = n.raised_by, bounds_low = n.bounds_low,
           bounds_high = n.bounds_high, source = n.source, severity = n.severity, colour = n.colour
      FROM _flag_now n
     WHERE i.status = 'open' AND n.county = i.county AND n.tlid = i.tlid
       AND n.design_key = i.design_key AND n.code = i.code AND n.key = i.key
       AND (i.last_seen_run_id IS DISTINCT FROM :run
            OR i.severity IS DISTINCT FROM n.severity OR i.colour IS DISTINCT FROM n.colour)
    """
)

_OPEN = text(
    """
    INSERT INTO flats.flag_instances
        (county, tlid, design_key, code, key, raised_by, bounds_low, bounds_high, source,
         severity, colour, status, opened_run_id, opened_at, last_seen_run_id)
    SELECT n.county, n.tlid, n.design_key, n.code, n.key, n.raised_by, n.bounds_low, n.bounds_high,
           n.source, n.severity, n.colour, 'open', :run, :now, :run
      FROM _flag_now n
     WHERE NOT EXISTS (
           SELECT 1 FROM flats.flag_instances i
            WHERE i.status = 'open' AND i.county = n.county AND i.tlid = n.tlid
              AND i.design_key = n.design_key AND i.code = n.code AND i.key = n.key)
    """
)


async def sync_instances(
    session: AsyncSession, run_id: int | None = None, *, now: dt.datetime | None = None
) -> Synced:
    """Bring ``flats.flag_instances`` in line with a run; flushed, not committed.

    The run defaults to the one in use on the copy in use. A run screened
    before the colour rule carries no flags and is refused -- syncing it
    would clear every open flag on a run that never looked. A run that is not
    complete (a candidate, a retired one) is refused too: the history follows
    what the Lots pages show.
    """
    now = now or dt.datetime.now(dt.UTC)
    if run_id is None:
        snapshot = await current_snapshot(session)
        run = await run_in_use(session, snapshot.id if snapshot is not None else None)
        if run is None:
            return Synced(None, skipped="no run in use")
    else:
        run = await session.get(FlatsRun, run_id)
        if run is None:
            raise FlagWriteError(f"no run {run_id}")
    if run.status != "complete":
        return Synced(run.id, skipped=f"run {run.id} is {run.status}; only the run in use is synced")
    ruled = (
        await session.execute(
            text("SELECT bool_or(checks ? 'colour') FROM (SELECT checks FROM flats.lot_results WHERE run_id = :run LIMIT 200) s"),
            {"run": run.id},
        )
    ).scalar()
    if not ruled:
        return Synced(run.id, skipped=f"run {run.id} was screened before the colour rule and carries no flags")
    await session.execute(text("DROP TABLE IF EXISTS _flag_now"))
    await session.execute(_NOW, {"run": run.id})
    await session.execute(
        text("CREATE INDEX ON _flag_now (county, tlid, design_key, code, key)")
    )
    await session.execute(text("ANALYZE _flag_now"))
    # Every open row the run does not raise is cleared, whatever its design:
    # the history follows what the Lots pages show, and a design the run in
    # use does not screen is shown nowhere. (Clearing only the run's own
    # designs left every row of a retired design open for good -- FOLLOWUPS
    # 80 (e).) The designs only word the note.
    designs = list(run.design_keys or [])
    if not designs:
        designs = list(
            (
                await session.execute(
                    text("SELECT DISTINCT design_key FROM flats.lot_results WHERE run_id = :run"),
                    {"run": run.id},
                )
            ).scalars()
        )
    cleared = (await session.execute(_CLEAR, {"run": run.id, "now": now, "designs": designs, "said": f"run {run.id}"})).rowcount
    updated = (await session.execute(_UPDATE, {"run": run.id})).rowcount
    opened = (await session.execute(_OPEN, {"run": run.id, "now": now})).rowcount
    await session.execute(text("DROP TABLE IF EXISTS _flag_now"))
    await session.flush()
    return Synced(run.id, opened=int(opened or 0), updated=int(updated or 0), cleared=int(cleared or 0))


def _checked_key(code: str, key: str, reg: fp.Registry) -> fp.FlagType:
    if code not in reg:
        raise FlagWriteError(f"{code} is not a registered flag type")
    t = reg[code]
    parts = key.split(fp.SEP) if key else []
    if len(parts) != len(t.key) or not all(p.strip() for p in parts):
        raise FlagWriteError(f"{code}: key {key!r} does not fill {'/'.join(t.key)}")
    return t


async def ask(
    session: AsyncSession,
    *,
    code: str,
    key: str,
    question: str,
    by: str,
    reg: fp.Registry | None = None,
) -> FlatsFlagQuestion:
    """Put a question on one flag's resolution key to the next review
    session; flushed, not committed. The type must be registered and the key
    must fill its parts; a key already waiting on an answer is not asked
    twice."""
    reg = reg or fp.registry()
    _checked_key(code, key, reg)
    question = (question or "").strip()
    if len(question) < 10:
        raise FlagWriteError("say what the question is (at least a sentence)")
    if not (by or "").strip():
        raise FlagWriteError("say who is asking")
    waiting = (
        await session.execute(
            select(FlatsFlagQuestion.id).where(
                FlatsFlagQuestion.code == code,
                FlatsFlagQuestion.key == key,
                FlatsFlagQuestion.answered_at.is_(None),
            )
        )
    ).scalar()
    if waiting is not None:
        raise FlagWriteError(f"question {waiting} on {code} {key} is still waiting for an answer")
    row = FlatsFlagQuestion(code=code, key=key, question=question[:4000], asked_by=by.strip()[:200])
    session.add(row)
    await session.flush()
    return row


async def answer(
    session: AsyncSession,
    question_id: int,
    *,
    text_: str,
    by: str,
    user_id: uuid.UUID | None = None,
    now: dt.datetime | None = None,
) -> FlatsFlagQuestion:
    """A person's answer to a waiting question; flushed, not committed."""
    row = await session.get(FlatsFlagQuestion, question_id)
    if row is None:
        raise FlagWriteError(f"no question {question_id}")
    if row.answered_at is not None:
        raise FlagWriteError(f"question {question_id} was answered by {row.answered_by}")
    said = (text_ or "").strip()
    if not said:
        raise FlagWriteError("write the answer")
    row.answer = said[:8000]
    row.answered_by = (by or "").strip()[:200] or "unknown"
    row.answered_user_id = user_id
    row.answered_at = now or dt.datetime.now(dt.UTC)
    session.add(row)
    await session.flush()
    return row


#: The last count of open flags, and the state of the table it was taken in.
_OPEN_COUNTS: dict[tuple[Any, ...], dict[str, dict[str, int]]] = {}

#: Moves whenever a row of the history is written: the database's own tallies
#: of rows added, changed and removed, and the newest row's id.
_HISTORY_STATE = text(
    """
    SELECT pg_stat_get_tuples_inserted(t), pg_stat_get_tuples_updated(t), pg_stat_get_tuples_deleted(t),
           (SELECT max(id) FROM flats.flag_instances)
      FROM (SELECT 'flats.flag_instances'::regclass::oid AS t) s
    """
)


async def open_counts(session: AsyncSession) -> dict[str, dict[str, int]]:
    """Open flags per type, as lots, split by the lot's colour -- the
    plan's population, counted from the history rather than stored.

    The history holds millions of rows and is written once a night, so the
    count is kept until a row of it changes (the approval page took 8 to 15 s
    an opening).
    """
    state = tuple((await session.execute(_HISTORY_STATE)).one())
    if state in _OPEN_COUNTS:
        return {code: dict(by) for code, by in _OPEN_COUNTS[state].items()}
    # One row per lot first, then the count: a distinct count over the joined
    # county and lot number took over twice as long.
    lots = (
        select(FlatsFlagInstance.code, FlatsFlagInstance.colour, FlatsFlagInstance.county, FlatsFlagInstance.tlid)
        .where(FlatsFlagInstance.status == "open")
        .distinct()
        .subquery()
    )
    colour = func.coalesce(lots.c.colour, "unknown").label("shown")
    rows = await session.execute(select(lots.c.code, colour, func.count()).group_by(lots.c.code, colour))
    out: dict[str, dict[str, int]] = {}
    for code, shown, n in rows:
        out.setdefault(code, {})[shown] = int(n)
    _OPEN_COUNTS.clear()
    _OPEN_COUNTS[state] = {code: dict(by) for code, by in out.items()}
    return out


async def waiting_count(session: AsyncSession) -> int:
    """How many questions wait for an answer, without counting each one's lots."""
    return int(
        (
            await session.execute(
                select(func.count()).select_from(FlatsFlagQuestion).where(FlatsFlagQuestion.answered_at.is_(None))
            )
        ).scalar_one()
    )


async def questions(session: AsyncSession, *, answered: bool) -> list[dict[str, Any]]:
    """The queue (waiting, oldest first) or the answered (newest first), each
    with how many lots the key holds open now and their colours."""
    q = select(FlatsFlagQuestion)
    if answered:
        q = q.where(FlatsFlagQuestion.answered_at.is_not(None)).order_by(
            FlatsFlagQuestion.answered_at.desc()
        ).limit(50)
    else:
        q = q.where(FlatsFlagQuestion.answered_at.is_(None)).order_by(FlatsFlagQuestion.asked_at)
    rows = list((await session.execute(q)).scalars())
    if not rows:
        return []
    held = await session.execute(
        select(
            FlatsFlagInstance.code,
            FlatsFlagInstance.key,
            func.coalesce(FlatsFlagInstance.colour, "unknown"),
            func.count(func.distinct(FlatsFlagInstance.county + "/" + FlatsFlagInstance.tlid)),
        )
        .where(
            FlatsFlagInstance.status == "open",
            func.concat(FlatsFlagInstance.code, " ", FlatsFlagInstance.key).in_(
                [f"{r.code} {r.key}" for r in rows]
            ),
        )
        .group_by(FlatsFlagInstance.code, FlatsFlagInstance.key, FlatsFlagInstance.colour)
    )
    lots: dict[tuple[str, str], dict[str, int]] = {}
    for code, key, colour, n in held:
        lots.setdefault((code, key), {})[colour] = int(n)
    return [{"row": r, "lots": lots.get((r.code, r.key), {})} for r in rows]


async def lot_history(session: AsyncSession, county: str, tlid: str) -> list[FlatsFlagInstance]:
    """Every flag this lot has carried since history began, newest first."""
    return list(
        (
            await session.execute(
                select(FlatsFlagInstance)
                .where(FlatsFlagInstance.county == county, FlatsFlagInstance.tlid == tlid)
                .order_by(FlatsFlagInstance.opened_at.desc(), FlatsFlagInstance.id.desc())
            )
        ).scalars()
    )


# ---------------------------------------------------------------------------
# Item 5: the work queue, the nightly check and the design sensitivity report
# ---------------------------------------------------------------------------

#: Priority order on the work queue (a person's call, stored on the type).
PRIORITY_RANK = {p.value: i for i, p in enumerate(fp.Priority)}

_QUEUE = text(
    """
    WITH kinds AS (
        SELECT * FROM unnest(CAST(:codes AS text[]), CAST(:sevs AS int[]), CAST(:per_lot AS bool[]))
            AS k(code, sev, per_lot)
    ), o AS (
        SELECT i.county, i.tlid, i.design_key, i.code,
               CASE WHEN COALESCE(k.per_lot, false) THEN '' ELSE i.key END AS key,
               COALESCE(i.colour, 'unknown') AS colour,
               COALESCE(i.severity, k.sev, 10) >= :line AS holds
          FROM flats.flag_instances i
          LEFT JOIN kinds k ON k.code = i.code
         WHERE i.status = 'open'
    ), h AS (
        SELECT county, tlid, design_key, count(*) FILTER (WHERE holds) AS n_hold
          FROM o WHERE colour = 'yellow' GROUP BY 1, 2, 3
    )
    SELECT o.code, o.key,
           count(DISTINCT (o.county, o.tlid)) AS lots,
           count(DISTINCT (o.county, o.tlid)) FILTER (WHERE o.colour = 'green') AS green,
           count(DISTINCT (o.county, o.tlid)) FILTER (WHERE o.colour = 'yellow') AS yellow,
           count(DISTINCT (o.county, o.tlid)) FILTER (WHERE o.colour = 'red') AS red,
           count(DISTINCT (o.county, o.tlid)) FILTER (WHERE o.colour = 'yellow' AND o.holds) AS held,
           count(DISTINCT (o.county, o.tlid)) FILTER (
               WHERE o.colour = 'yellow' AND o.holds AND h.n_hold = 1) AS last
      FROM o LEFT JOIN h USING (county, tlid, design_key)
     GROUP BY o.code, o.key
    """
)


async def work_queue(
    session: AsyncSession,
    *,
    reg: fp.Registry | None = None,
    rules: fp.ColourRules | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Open resolution keys sorted by priority, then yield (the flag plan's
    work queue).

    Yield is weighted toward lots where the key is the *last* thing holding
    the lot yellow: answering it turns those lots green on its own. So the
    sort is priority, then those lots, then every yellow lot it holds. A
    per-lot type is one row (each lot is its own key); a shared type is one
    row per key. Population is counted live from the open instances, as
    lots split by colour."""
    reg = reg or fp.registry()
    rules = rules or fp.colour_rules()
    types = list(reg)
    rows = await session.execute(
        _QUEUE,
        {
            "codes": [t.code for t in types],
            "sevs": [t.severity for t in types],
            "per_lot": [t.scope is fp.Scope.per_lot for t in types],
            "line": rules.yellow_at_severity,
        },
    )
    out = []
    for code, key, lots, green, yellow, red, held, last in rows:
        t = reg.types.get(code)
        out.append(
            {
                "code": code,
                "key": key.replace(fp.SEP, " · "),
                "what": t.description if t is not None else code,
                "priority": t.priority.value if t is not None else "now",
                "resolution": t.resolution.value if t is not None else "",
                "scope": t.scope.value if t is not None else "",
                "risk": t.risk.value if t is not None else "",
                "severity": t.severity if t is not None else None,
                "pending": t is not None and t.status is fp.TypeStatus.pending,
                "registered": t is not None,
                "lots": int(lots),
                "colours": {"green": int(green), "yellow": int(yellow), "red": int(red)},
                "held": int(held),
                "last": int(last),
            }
        )
    out.sort(
        key=lambda r: (
            PRIORITY_RANK.get(r["priority"], 0), -r["last"], -r["held"], -r["lots"], r["code"], r["key"]
        )
    )
    return out[:limit]


#: The flag types an untrusted rule set raises (``screen._VERDICT_FLAG`` and
#: RULE-AMBIGUOUS): the screen emits no bind under them, so a width the lot
#: misses is not a bind there either. ``tests/services`` holds this to the
#: screen.
UNTRUSTED_FLAGS = frozenset(
    {
        "RULE-AMBIGUOUS",
        "RULE-UNSIGNED",
        "ZONE-NOT-ENCODED",
        "ZONE-REFERENCE-MISSING",
        "ZONE-REFERENCE-CYCLE",
        "JURISDICTION-NOT-ENCODED",
    }
)
#: Pod size changes the sensitivity report tries, in feet: each of the
#: pod's width, its depth, and both at once (:data:`flats.score.margins.SIDES`).
WIDTH_STEPS = (-4, -2, -1, 1, 2, 4)
#: The report key each side's table is written under ("sensitivity" is the
#: width's, its name before the depth and both ways were measured).
SIZE_KEYS = {"width": "sensitivity", "depth": "depth", "both": "both"}
#: Pod height changes it tries, in feet: the 26 ft pod across Steph's 25 to
#: 30 ft band ("height is a dial").
HEIGHT_STEPS = (-2, -1, 1, 2, 4)
#: How many example lots each finding keeps.
EXAMPLES = 8

_ROWS = text(
    """
    SELECT l.county, l.tlid, r.design_key, r.slack_ft,
           r.checks->>'colour' AS colour, r.checks->'flags' AS flags, r.checks->'binds' AS binds,
           r.checks->'margins' AS margins, r.checks->'fit'->'room' AS room,
           r.checks->'fit'->>'orientation' AS orientation, l.area_sqft
      FROM flats.lot_results r
      JOIN flats.lots l ON l.id = r.lot_id
     WHERE r.run_id = :run AND r.checks ? 'colour'
    """
)

#: How much room the green lots of each design had on each standard they
#: pass: how many, the median room in the standard's own units, and how many
#: came within ten and within five percent of the limit.
_ROOM = text(
    """
    SELECT r.design_key, m.key AS check,
           count(*) AS lots,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY (m.value->>2)::float8) AS median,
           count(*) FILTER (WHERE (m.value->>2)::float8 < 0.10 * abs((m.value->>1)::float8)) AS within_10,
           count(*) FILTER (WHERE (m.value->>2)::float8 < 0.05 * abs((m.value->>1)::float8)) AS within_5
      FROM flats.lot_results r
      CROSS JOIN LATERAL jsonb_each(r.checks->'margins') m
     WHERE r.run_id = :run AND r.checks->>'colour' = 'green'
       AND jsonb_typeof(r.checks->'margins') = 'object'
     GROUP BY 1, 2
    """
)

#: Green rows per design, and how many of them carry the room record.
_GREEN = text(
    """
    SELECT r.design_key, count(*) AS green,
           count(*) FILTER (WHERE r.checks ? 'margins') AS measured
      FROM flats.lot_results r
     WHERE r.run_id = :run AND r.checks->>'colour' = 'green'
     GROUP BY 1
    """
)

#: How much bigger the pod could be on the green lots of each design, on
#: each lot's own shape (:class:`flats.score.room.Room`): the median room
#: wider, deeper and both ways at once, how many have under 2 ft each way,
#: and how many are a tight shape -- room to grow each way alone, at least
#: a foot less to grow both ways at once.
_SIZE = text(
    """
    WITH g AS (
      SELECT r.design_key,
             (r.checks->'fit'->'room'->>'width')::float8 AS w,
             (r.checks->'fit'->'room'->>'depth')::float8 AS d,
             (r.checks->'fit'->'room'->>'both')::float8 AS b
        FROM flats.lot_results r
       WHERE r.run_id = :run AND r.checks->>'colour' = 'green'
         AND jsonb_typeof(r.checks->'fit'->'room') = 'object'
    )
    SELECT design_key, count(*) AS lots,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY w) AS width,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY d) AS depth,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY b) AS both,
           count(*) FILTER (WHERE w < 2) AS width_2,
           count(*) FILTER (WHERE d < 2) AS depth_2,
           count(*) FILTER (WHERE b < 2) AS both_2,
           count(*) FILTER (WHERE b <= least(w, d) - 1) AS tight
      FROM g
     GROUP BY 1
    """
)


def _json(v: Any) -> list[dict[str, Any]]:
    if v is None or v == "":
        return []
    if isinstance(v, str):
        v = json.loads(v)
    return list(v or [])


def _moved(b: fp.Bind, change: mg.Change) -> fp.Bind | None | bool:
    """A miss after ``change``: the bind with its new measurement, None
    when the lot now clears the standard, False when the change does not
    move this standard."""
    if b.observed is None or b.threshold is None:
        return False
    now = mg.after(b.check, float(b.observed), change)
    if now is None:
        return False
    short = mg.shortfall(b.check, now, float(b.threshold))
    return replace(b, observed=now, shortfall=short) if short > 0 else None


def _resized(
    binds: list[fp.Bind],
    flags: list[fp.Flag],
    margins: dict[str, mg.Margin] | None,
    change: mg.Change,
) -> list[fp.Bind]:
    """``binds`` with every miss ``change`` moves re-measured, and a bind
    added for every standard the lot passed with less room than the change
    takes -- never under a rule set the screen does not trust, which binds
    nothing."""
    kept: list[fp.Bind] = []
    for b in binds:
        got = _moved(b, change)
        if got is False:
            kept.append(b)
        elif got is not None:
            kept.append(got)
    if margins and not any(f.code in UNTRUSTED_FLAGS for f in flags):
        for m in margins.values():
            now = mg.after(m.check, m.observed, change)
            if now is None:
                continue
            short = mg.shortfall(m.check, now, m.threshold)
            if short > 0:
                kept.append(fp.Bind(m.check, now, m.threshold, short, source="the pod size"))
    return kept


def widened(
    binds: list[fp.Bind],
    flags: list[fp.Flag],
    slack: float | None,
    step: float,
    *,
    margins: dict[str, mg.Margin] | None = None,
    change: mg.Change | None = None,
    along: bool = True,
) -> list[fp.Bind]:
    """The binds this lot would carry with a pod ``step`` feet bigger
    (negative: smaller) on one side.

    ``slack`` is the room the lot had that way (:func:`size_reading`): a
    lot that fits gains a fit bind when it is smaller than the step. A fit
    miss moves by the step and goes when it no longer misses -- where the
    side grown is the one the fit measured along the lot (``along``); the
    other way the search was never run at the new size and the miss stays
    as it was. Under a rule set the screen does not trust it emits no bind
    at all, so none is added there. ``change`` is the same step as
    footprint (:func:`flats.score.margins.grown`): coverage, floor area,
    paving and open space move with it, from the misses and from the room
    the lot had on each standard it passed (``margins``). Without them the
    fit alone is read, as on a run written before the bridge kept that
    room."""
    out: list[fp.Bind] = []
    fit_bound = False
    for b in binds:
        if b.check == "fit_ft" and b.shortfall is not None:
            fit_bound = True
            if not along:
                out.append(b)
                continue
            short = float(b.shortfall) + step
            if short > 0:
                threshold = float(b.threshold) + step if b.threshold is not None else None
                out.append(replace(b, shortfall=short, threshold=threshold))
            continue
        out.append(b)
    if (
        not fit_bound
        and slack is not None
        and slack >= 0
        and slack - step < 0
        and not any(f.code in UNTRUSTED_FLAGS for f in flags)
    ):
        out.append(fp.Bind("fit_ft", None, None, step - slack, source="the pod size"))
    if change is not None:
        out = _resized(out, flags, margins, change)
    return out


def size_reading(
    side: str,
    room: dict[str, Any] | None,
    orientation: str | None,
    slack: float | None,
) -> tuple[float | None, bool]:
    """The room a lot had to grow the pod's ``side`` (one of
    :data:`flats.score.margins.SIDES`), and whether that side is the one the
    fit measured along the lot.

    The room the bridge kept on the lot's own shape (``room``, FOLLOWUPS
    37(ii)) where there is one. Else the fit's own room, front to back, for
    the side that ran that way (the depth, broadside; the width, end-on;
    and both ways, which grows it too); the other side was never measured
    and reads as no change to the fit."""
    along = side == "both" or (orientation == "depth_facing") == (side == "width")
    got = _float(room.get(side)) if isinstance(room, dict) else None
    if got is not None:
        return got, along
    return (slack if along else None), along


def heightened(
    binds: list[fp.Bind],
    flags: list[fp.Flag],
    margins: dict[str, mg.Margin] | None,
    step: float,
) -> list[fp.Bind]:
    """The binds this lot would carry with a pod ``step`` feet taller
    (negative: lower): the height limit, and a district's minimum height,
    move foot for foot; nothing else does."""
    return _resized(list(binds), flags, margins, mg.Change(taller_ft=step))


def _example(county: str, tlid: str, design: str, **more: Any) -> dict[str, Any]:
    return {"county": county, "tlid": tlid, "design": design, **more}


def _float(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _misses(binds: list[fp.Bind]) -> dict[str, float | None]:
    return {b.check: None if b.shortfall is None else round(float(b.shortfall), 3) for b in binds}


def _tally(
    per: dict[str, dict[str, Any]],
    step: float,
    before: list[fp.Bind],
    after: list[fp.Bind],
    flags: list[fp.Flag],
    *,
    today: str,
    where: tuple[str, str, str],
    reg: fp.Registry,
    rules: fp.ColourRules,
) -> None:
    """Count one lot under one pod change, where its colour moves: the move,
    an example, the limits whose miss changed (``limits``), and the open
    questions it carries."""
    if after == before:
        return
    colour = fp.colour(after, flags, reg=reg, rules=rules).value
    if colour == today:
        return
    s = per.setdefault(str(step), {"moves": {}, "examples": [], "keys": {}, "limits": {}})
    k = f"{today}->{colour}"
    s["moves"][k] = s["moves"].get(k, 0) + 1
    if len(s["examples"]) < EXAMPLES:
        s["examples"].append(_example(*where, move=k))
    was, now = _misses(before), _misses(after)
    for check in sorted(set(was) | set(now)):
        if was.get(check, "none") != now.get(check, "none"):
            s["limits"][check] = s["limits"].get(check, 0) + 1
    for f in flags:
        if f.code in reg and fp.severity_of(f, reg) >= rules.yellow_at_severity:
            key = "" if reg[f.code].scope is fp.Scope.per_lot else f.key
            name = f"{f.code}{fp.SEP}{key}"
            s["keys"][name] = s["keys"].get(name, 0) + 1


async def nightly_check(
    session: AsyncSession,
    *,
    reg: fp.Registry | None = None,
    rules: fp.ColourRules | None = None,
    steps: tuple[float, ...] = WIDTH_STEPS,
    height_steps: tuple[float, ...] = HEIGHT_STEPS,
    now: dt.datetime | None = None,
) -> FlatsFlagReport:
    """The flag plan's nightly check and design sensitivity report, written
    as one ``flats.flag_reports`` row; flushed, not committed.

    Every ruled row of the run in use is recoloured from its own binds and
    flags under today's registry and rule set. A row whose colour differs
    from the one the run wrote fails the check (a rule changed since the
    run, or the screen and the rule disagree); so does a flag the write
    gate refuses, or an open instance of a kind nobody registered. Pending
    kinds are counted, never failed: there is no deadline on them (Steph
    2026-10-03). The same pass tries each step in ``steps`` on the pod's
    width, its depth and both at once (:data:`SIZE_KEYS`), each read off
    the room the lot had that way on its own shape where the run kept it
    (:func:`size_reading`), and each pod height in ``height_steps``, and
    counts the colours that move, per design, with example lots, the limits
    that moved them and the open questions the moving lots carry; and
    ``room`` says how close the green lots came to each limit they pass,
    and how much bigger the pod could be each way (FOLLOWUPS 37(ii))."""
    reg = reg or fp.registry()
    rules = rules or fp.colour_rules()
    now = now or dt.datetime.now(dt.UTC)
    snapshot = await current_snapshot(session)
    run = await run_in_use(session, snapshot.id if snapshot is not None else None)
    report: dict[str, Any] = {
        "pending_kinds": sorted(t.code for t in reg if t.status is fp.TypeStatus.pending),
        "kinds": len(reg),
        "rule_line": rules.yellow_at_severity,
        "steps": list(steps),
        "height_steps": list(height_steps),
    }
    rows = 0
    moved: dict[str, int] = {}
    moved_examples: list[dict[str, Any]] = []
    bad: dict[str, int] = {}
    bad_examples: list[dict[str, Any]] = []
    stored: dict[str, dict[str, int]] = {}
    sens: dict[str, dict[str, dict[str, dict[str, Any]]]] = {side: {} for side in mg.SIDES}
    sized: dict[str, int] = {}
    tall: dict[str, dict[str, dict[str, Any]]] = {}
    room: dict[str, dict[str, Any]] = {}
    if run is None:
        report["skipped"] = "no run in use"
    else:
        sizes = {
            d.key: (float(d.width_ft), float(d.depth_ft))
            for d in (await session.execute(select(FlatsDesign))).scalars()
        }
        result = await session.stream(_ROWS.execution_options(yield_per=5000), {"run": run.id})
        async for county, tlid, design, slack, was, flags_raw, binds_raw, margins_raw, room_raw, facing, area in result:
            rows += 1
            was = was or "unknown"
            mine = stored.setdefault(design, {})
            mine[was] = mine.get(was, 0) + 1
            try:
                flags = [fp.Flag.from_json(f) for f in _json(flags_raw)]
                binds = [fp.Bind.from_json(b) for b in _json(binds_raw)]
                margins = mg.loads(margins_raw)
                fp.validate(flags, reg)
            except (KeyError, ValueError, TypeError) as exc:
                why = str(exc).split(":", 1)[0].strip("'\" ") or type(exc).__name__
                bad[why] = bad.get(why, 0) + 1
                if len(bad_examples) < EXAMPLES:
                    bad_examples.append(_example(county, tlid, design, why=str(exc)[:300]))
                continue
            today = fp.colour(binds, flags, reg=reg, rules=rules).value
            if today != was:
                k = f"{was}->{today}"
                moved[k] = moved.get(k, 0) + 1
                if len(moved_examples) < EXAMPLES:
                    moved_examples.append(_example(county, tlid, design, stored=was, today=today))
            slack_ft = float(slack) if slack is not None else None
            size = sizes.get(design)
            lot_sqft = _float(area)
            room_got = json.loads(room_raw) if isinstance(room_raw, str) else room_raw
            if isinstance(room_got, dict):
                sized[design] = sized.get(design, 0) + 1
            where = (county, tlid, design)
            for side in mg.SIDES:
                per = sens[side].setdefault(design, {})
                spare, along = size_reading(side, room_got, facing, slack_ft)
                for step in steps:
                    change = (
                        None
                        if size is None
                        else mg.Change(
                            extra_sqft=mg.grown(step, side, *size),
                            ground_sqft=size[0] * size[1],
                            lot_sqft=lot_sqft,
                        )
                    )
                    after = widened(binds, flags, spare, step, margins=margins, change=change, along=along)
                    _tally(per, step, binds, after, flags, today=today, where=where, reg=reg, rules=rules)
            per = tall.setdefault(design, {})
            for step in height_steps:
                after = heightened(binds, flags, margins, step)
                _tally(per, step, binds, after, flags, today=today, where=where, reg=reg, rules=rules)
        for table in (*sens.values(), tall):
            for per in table.values():
                for s in per.values():
                    s["keys"] = dict(sorted(s["keys"].items(), key=lambda kv: -kv[1])[:10])
                    s["limits"] = dict(sorted(s["limits"].items(), key=lambda kv: -kv[1]))
        for design, green, measured in (await session.execute(_GREEN, {"run": run.id})).all():
            room[design] = {"green": int(green), "measured": int(measured), "checks": {}}
        for design, check, lots, median, within_10, within_5 in (
            await session.execute(_ROOM, {"run": run.id})
        ).all():
            mine = room.setdefault(design, {"green": 0, "measured": 0, "checks": {}})
            mine["checks"][check] = {
                "lots": int(lots),
                "median": round(float(median), 3),
                "within_10": int(within_10),
                "within_5": int(within_5),
            }
        for design, lots, *cols in (await session.execute(_SIZE, {"run": run.id})).all():
            width, depth, both, width_2, depth_2, both_2, tight = cols
            mine = room.setdefault(design, {"green": 0, "measured": 0, "checks": {}})
            mine["size"] = {
                "lots": int(lots),
                "width": {"median": round(float(width), 2), "under_2": int(width_2)},
                "depth": {"median": round(float(depth), 2), "under_2": int(depth_2)},
                "both": {"median": round(float(both), 2), "under_2": int(both_2)},
                "tight": int(tight),
            }
        if rows == 0:
            report["skipped"] = f"run {run.id} was screened before the colour rule and carries no flags"
    unregistered = (
        await session.execute(
            select(FlatsFlagInstance.code, func.count())
            .where(
                FlatsFlagInstance.status == "open",
                FlatsFlagInstance.code.not_in([t.code for t in reg]),
            )
            .group_by(FlatsFlagInstance.code)
        )
    ).all()
    report |= {
        "rows": rows,
        "colours": stored,
        "moved": moved,
        "moved_examples": moved_examples,
        "incomplete": bad,
        "incomplete_examples": bad_examples,
        "unregistered_instances": {code: int(n) for code, n in unregistered},
        **{SIZE_KEYS[side]: sens[side] for side in mg.SIDES},
        # Rows whose room each way was measured on the lot's own shape: none
        # on a run screened before the bridge kept it.
        "sized": sized,
        "height": tall,
        "room": room,
    }
    ok = rows > 0 and not moved and not bad and not unregistered
    row = FlatsFlagReport(made_at=now, run_id=run.id if run is not None else None, ok=ok, report=report)
    session.add(row)
    await session.flush()
    return row


async def latest_report(session: AsyncSession) -> FlatsFlagReport | None:
    """The newest nightly check, or None before the first night."""
    return (
        await session.execute(
            select(FlatsFlagReport).order_by(FlatsFlagReport.made_at.desc()).limit(1)
        )
    ).scalar()
