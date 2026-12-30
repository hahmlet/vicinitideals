"""Partial re-screen: re-run only the lots a change can move, splice them into the last run.

A full re-screen of every lot takes about seven hours; most changes touch one
city or a few zones. So a change declares its **scope** -- jurisdictions,
``<jurisdiction>:<zone>`` pairs, or a list of TLIDs -- the bridge screens only
those lots (``python -m flats.ingest.quadfit --jurisdiction/--zone/--tlid``),
and :func:`splice` writes a whole bridge directory: every lot the partial run
screened takes its new rows, every other lot keeps the base run's. assign,
export, load, drift and promote then run unchanged on the result, and the
drift report reads only the moves inside the scope.

A declared scope is a claim, and a claim can be wrong: a Wood Village change
also moved a Troutdale lot. So partial runs never replace full ones (Steph,
2026-09-25). Each spliced directory records its lineage -- the last FULL
bridge it descends from and every splice since -- and :func:`due` says when a
full re-screen is owed. When one runs, :func:`audit` compares it with the
spliced run it replaces:

* a move on a lot some splice re-screened is **in scope** -- the full run and
  that splice disagree on a lot the splice claimed, which only a later change
  (or a bug) explains;
* a move on a lot no splice touched is **out of scope**: some change in the
  batch reached further than it declared. It is ACCEPTED as a known unknown,
  attributed to the batch of splices since the last full run as a whole --
  not rejected, and not blamed on one change nobody can name.

A run that left the sleeping and on-hold lots out (``quadfit --asleep``,
FOLLOWUPS 293, :mod:`flats.ingest.sleep`) is spliced the same way. With no
other scope it is an **awake full** scan: every lot it did not leave out is
the run's, a lot of the base it neither screened nor left out is gone (as a
full run would drop it), and the lots it left out keep the base's rows. An
awake full scan counts as the two-weekly full re-screen; the sweep of every
lot is a true full run, owed every :data:`flats.ingest.sleep.SWEEP_DAYS` days.

Beside the rows it writes which run last screened each lot
(:mod:`flats.ingest.last_screened`), so a carried answer is not read as this
run's.

Nothing here screens or measures; the rows pass through as the bridge wrote
them.

Runs on the analysis host::

    python -m flats.ingest.quadfit --zone "Wood Village:TC" --out /root/bridge_wv ...
    python -m flats.ingest.splice splice --base /root/bridge_env_full \\
        --partial /root/bridge_wv --out /root/bridge_spliced_wv --change "WV TC front 10"
    python -m flats.ingest.splice audit --spliced /root/bridge_spliced_wv \\
        --full /root/bridge_full_next --out /root/audit_next
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flats.ingest import last_screened

#: A full re-screen is owed after this many splices on one full run...
MAX_SPLICES = 10
#: ...or once the full run it descends from is this old. Steph, 2026-10-29:
#: a full re-screen every two weeks, not every week (FOLLOWUPS 124).
MAX_AGE_DAYS = 14

#: The two answers a move is read on: as screened, and if the rules were signed.
VERDICTS = ("triage", "if_signed")


def _meta(bridge: Path) -> dict[str, Any]:
    return json.loads((bridge / "meta.json").read_text(encoding="utf-8"))


def _is_partial(meta: dict[str, Any]) -> bool:
    return bool(meta.get("jurisdictions") or meta.get("zones") or meta.get("tlids") or _is_awake(meta))


def _is_awake(meta: dict[str, Any]) -> bool:
    """The run left sleeping or on-hold lots out (``quadfit --asleep``)."""
    return bool(meta.get("asleep"))


def _awake_full(meta: dict[str, Any]) -> bool:
    """Every lot but the ones left asleep: no other scope."""
    return _is_awake(meta) and not (meta.get("jurisdictions") or meta.get("zones") or meta.get("tlids"))


def _law(bm: dict[str, Any], pm: dict[str, Any]) -> dict[str, Any]:
    """The later law of the two runs. The base's own date would hide that some
    lots were screened under a law not yet in force, and the promotion reads
    this one to refuse such a run before its day (FOLLOWUPS 249)."""
    dated = [m for m in (bm, pm) if m.get("law_on")]
    if not dated:
        return {}
    late = max(dated, key=lambda m: str(m["law_on"]))
    return {k: late[k] for k in ("law_on", "law_in_force") if k in late}


def _full_of(bridge: Path, meta: dict[str, Any]) -> dict[str, Any]:
    """The full run a bridge directory descends from: itself, or its lineage's root."""
    if "lineage" in meta:
        return meta["lineage"]["full"]
    return {"bridge": str(bridge.resolve()), "finished_at": meta.get("finished_at")}


def _only_added(
    base_file: Path, partial_file: Path, scope: set[str], added_columns: tuple[str, ...] = (),
    screened: set[str] | None = None, allowed: set[str] | None = None, counts: dict[str, int] | None = None,
) -> str | None:
    """Why ``partial_file`` is not ``base_file`` plus new lots; None when it is.

    A partial run may measure from a re-run of quadfit that kept lots the old
    one dropped (a zone it newly screens). That is the same county only when
    every lot the base measured is still there with every column unchanged,
    and every added lot is one the partial run screened -- a lot measured and
    never screened would reach assign with no rows. The spliced run then
    names the larger files, so the next splice compares against them.

    A new measurement column (``added_columns``) is the same county only when
    it is DECLARED: nothing here can tell which lots the new column moves, so
    the person splicing names it and answers for the scope covering every lot
    it can change (the item 50 ``ovl_*_site`` twins, FOLLOWUPS 49(k)). Every
    old column must still match on every old lot the partial run did not
    screen.

    A lot the partial run screened (``screened``) may be RE-MEASURED: its row
    in the new files may differ, because the partial run replaces every row
    that lot has (a quadfit fix re-run on a copy of its inputs -- the s4
    wide-road street line, the FEMA layer that gained Portland's study --
    rel10b, 2026-11-18). A change on any lot outside it is still another
    county. ``screened`` defaults to ``scope``.

    ``allowed`` names further lots that may be re-measured without being
    screened: lots whose base answer is RED on every design and verdict, and
    institutional lots (RED in assign). Keeping their base answers can only
    miss a gain, never make a GREEN (rel16, 2026-12-04: a quadfit re-run
    filled 79,000 missing widths county-wide). ``counts`` receives, per column,
    how many allowed lots changed, for the lineage record.
    """
    import pandas as pd

    if not base_file.is_file() or not partial_file.is_file():
        return "the measurement files cannot be compared"
    a, b = pd.read_parquet(base_file), pd.read_parquet(partial_file)
    extra = [c for c in b.columns if c not in a.columns]
    if [c for c in b.columns if c in a.columns] != list(a.columns) or set(extra) != set(added_columns):
        return f"different columns (added {extra}, declared {list(added_columns)})"
    b = b[list(a.columns)]
    lost = set(a["TLID"]) - set(b["TLID"])
    if lost:
        return f"{len(lost):,} lots the base measured are missing"
    added = set(b["TLID"]) - set(a["TLID"])
    if added - scope:
        return f"{len(added - scope):,} added lots are outside the partial run's scope"
    a = a.set_index("TLID").sort_index()
    b = b[~b["TLID"].isin(added)].set_index("TLID").sort_index()
    remeasured = pd.Index(sorted(screened if screened is not None else scope))
    outside = ~a.index.isin(remeasured)
    let = a.index.isin(pd.Index(sorted(allowed))) if allowed else None
    for col in a.columns:
        x, y = a[col], b[col]
        try:
            same = ((x == y) | (x.isna() & y.isna())).astype(bool)
        except (TypeError, ValueError):
            same = x.astype(str) == y.astype(str)
        changed = ~same.to_numpy() & outside
        if let is not None:
            if counts is not None and (changed & let).any():
                counts[col] = int((changed & let).sum())
            changed = changed & ~let
        if changed.any():
            return f"{int(changed.sum()):,} measured lots changed {col!r} outside the partial run's scope"
    return None


def _reading(meta: dict[str, Any]) -> Path | None:
    """The institutional reading a run's ``meta.json`` names, when the file is there."""
    from flats.ingest.institutional import INSTITUTIONAL

    path = Path(meta["institutional"]) if meta.get("institutional") else None
    if path is None:
        return None
    return path if (path.is_file() or (path / INSTITUTIONAL).is_file()) else None


def _skip(reading: Path | None) -> set[str]:
    from flats.ingest.institutional import skip_tlids

    return skip_tlids(reading) if reading is not None else set()


def _merge_readings(base: Path | None, partial: Path | None, touched: set[str], out: Path) -> Path | None:
    """The reading the spliced run answers RED from: the base's, with the
    partial's newer word on every lot it read.

    A lot the partial run read is decided by the partial's reading (a
    screened lot the base called institutional but the partial did not is
    not red now; one the partial left out of the scan is). Every other lot
    keeps the base's. Without this, an added institutional lot has no bridge
    rows AND no red answer, and silently vanishes from the loaded run.
    """
    import pandas as pd

    from flats.ingest.institutional import INSTITUTIONAL, read_file

    if partial is None or (base is not None and base.resolve() == partial.resolve()):
        return base
    new = read_file(partial)
    old = read_file(base) if base is not None else None
    if old is not None:
        old = old[~old["TLID"].isin(set(new["TLID"]) | touched)]
        new = pd.concat([old, new], ignore_index=True)
    path = out / INSTITUTIONAL
    new.to_parquet(path, index=False)
    return path


def _never_green(lots: Any, tlids: set[str]) -> set[str]:
    """Lots (not in ``tlids``) with no GREEN on any row or verdict.

    Kept rows can then never put a GREEN on the map, whatever assign makes of
    them (rel16, 2026-12-04: 76,507 such lots were RED in assign while their
    bridge rows read ``unknown`` / ``yellow``)."""
    rest = lots[~lots["TLID"].isin(tlids)]
    green = (rest[list(VERDICTS)].astype(str).apply(lambda c: c.str.lower()) == "green").any(axis=1)
    by = green.groupby(rest["TLID"]).any()
    return set(by[~by].index)


def splice(
    base: Path, partial: Path, out: Path, *, change: str, added_columns: tuple[str, ...] = (),
    remeasure_red: bool = False,
) -> dict[str, Any]:
    """Write ``out`` = ``base`` with every lot ``partial`` screened replaced; returns its meta.

    Refuses to mix runs that measured different lots (other s4/s5o files,
    unless the partial's only ADD lots it screened -- :func:`_only_added`), a
    sampled or truncated run on either side, a base that is itself partial,
    or a partial run with no declared scope -- each would splice rows that do
    not describe the same county.
    """
    import pandas as pd

    bm, pm = _meta(base), _meta(partial)
    for m, name in ((bm, "base"), (pm, "partial")):
        if m.get("sample") is not None or m.get("limit") is not None:
            raise SystemExit(f"{name} run is a sample or truncated; a splice needs every lot in its scope")
    if _is_partial(bm):
        raise SystemExit("base run is itself partial; splice onto a full or spliced run")
    if not _is_partial(pm):
        raise SystemExit("partial run declares no scope (--jurisdiction/--zone/--tlid/--asleep); that is a full run")
    old = pd.read_parquet(base / "lots.parquet")
    new = pd.read_parquet(partial / "lots.parquet")
    if set(new["design"]) - set(old["design"]):
        raise SystemExit(f"partial run screened designs the base lacks: {sorted(set(new['design']) - set(old['design']))}")
    touched = set(new["TLID"])
    awake = _awake_full(pm)
    asleep: set[str] = set()
    if _is_awake(pm):
        from flats.ingest.sleep import read_list

        asleep = read_list(Path(pm["asleep"]))
    # Institutional land is left out of the bridge's scan and answered RED by
    # assign from the reading meta.json names (Steph 2026-10-06). An added lot
    # the partial's reading names is therefore accounted for, not missing: a
    # full run holds it the same way -- no bridge rows, RED in assign.
    reading = _reading(pm)
    left_out = set(_skip(reading))
    # --remeasure-red: a lot outside the scope that the base answers RED (or
    # institutional) may carry a new measurement; it keeps its RED answer, so
    # the splice can only miss a gain. Recorded, and a full re-screen is owed.
    allowed = None
    if remeasure_red:
        # A lot the base measured but holds no rows for (never screened) has no
        # answer to keep that could be GREEN either.
        unscreened = set(pd.read_parquet(bm["s4"], columns=["TLID"])["TLID"]) - set(old["TLID"])
        allowed = _never_green(old, touched) | left_out | set(_skip(_reading(bm))) | unscreened
    remeasured: dict[str, dict[str, int]] = {}

    grown: dict[str, str] = {}
    for key in ("s4", "s5o"):
        if Path(bm[key]).resolve() != Path(pm[key]).resolve():
            counts: dict[str, int] = {}
            why = _only_added(Path(bm[key]), Path(pm[key]), touched | left_out, added_columns if key == "s5o" else (),
                              screened=touched, allowed=allowed, counts=counts)
            if counts:
                remeasured[key] = counts
            if why:
                raise SystemExit(f"{key} differs: base {bm[key]} vs partial {pm[key]} ({why})")
            grown[key] = pm[key]
    if awake:
        # An awake full scan: the base keeps only the lots it left asleep.
        kept = old[old["TLID"].isin(asleep - touched)]
        touched_all = set(old["TLID"]) - set(kept["TLID"])
    else:
        kept = old[~old["TLID"].isin(touched)]
        touched_all = touched
    both = pd.concat([kept, new.reindex(columns=old.columns.union(new.columns, sort=False))], ignore_index=True)
    both = both[list(old.columns) + [c for c in new.columns if c not in old.columns]]

    out.mkdir(parents=True, exist_ok=True)
    both.to_parquet(out / "lots.parquet", index=False)
    merged = _merge_readings(_reading(bm), reading, touched, out)
    lineage = bm.get("lineage") or {"full": _full_of(base, bm), "splices": []}
    entry = {
        "change": change,
        "partial": str(partial.resolve()),
        "jurisdictions": pm.get("jurisdictions") or [],
        "zones": pm.get("zones") or [],
        "tlids": pm.get("tlids") or [],
        "lots": len(touched),
        "new_lots": len(touched - set(old["TLID"])),
        **({"awake_full": True, "dropped": len(touched_all - touched)} if awake else {}),
        **({"asleep": str(pm["asleep"]), "asleep_kept": len(set(kept["TLID"]) & asleep)}
           if _is_awake(pm) else {}),
        **({"institutional_added": len(left_out - set(old["TLID"]) - touched)} if left_out else {}),
        "finished_at": pm.get("finished_at"),
        **({"law_on": pm["law_on"]} if pm.get("law_on") else {}),
        **({"measured": grown} if grown else {}),
        **({"added_columns": list(added_columns)} if added_columns else {}),
        **({"remeasured_red": remeasured} if remeasured else {}),
    }
    meta = {
        **bm,
        **grown,
        **_law(bm, pm),
        "lots": int(both["TLID"].nunique()),
        "rows": len(both),
        **({"institutional": str(merged)} if merged is not None else {}),
        "seconds": pm.get("seconds"),
        "spliced_from": str(base.resolve()),
        "lineage": {"full": lineage["full"], "splices": [*lineage["splices"], entry]},
    }
    last_screened.after_splice(
        base, both["TLID"], touched, last_screened.run_of(partial.resolve(), pm.get("finished_at"), change)
    ).to_parquet(out / last_screened.FILE, index=False)
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def due(meta: dict[str, Any], *, now: datetime | None = None) -> list[str]:
    """Why a full re-screen is owed for this run, in plain English; empty when it is not.

    An awake full scan (every lot but the sleeping and on-hold ones, FOLLOWUPS
    293) counts as the full re-screen for the count and the two weeks; the
    sweep of every lot is owed :data:`flats.ingest.sleep.SWEEP_DAYS` days after
    the true full run the lineage descends from."""
    from flats.ingest.sleep import SWEEP_DAYS

    lineage = meta.get("lineage")
    if not lineage:
        return []
    why = []
    splices = lineage["splices"]
    last_awake = max((i for i, s in enumerate(splices) if s.get("awake_full")), default=None)
    since = splices if last_awake is None else splices[last_awake + 1:]
    n = len(since)
    if any(s.get("remeasured_red") for s in splices):
        why.append("a splice kept RED answers on lots whose measurements changed (--remeasure-red)")
    if n >= MAX_SPLICES:
        why.append(f"{n} partial re-screens since the last full one (limit {MAX_SPLICES})")
    finished = lineage["full"].get("finished_at")
    newest = splices[last_awake].get("finished_at") if last_awake is not None else None
    clock = newest or finished
    today = now or datetime.now(timezone.utc)
    if clock:
        age = (today - datetime.fromisoformat(clock)).days
        if age >= MAX_AGE_DAYS:
            why.append(f"the last full re-screen finished {age} days ago (limit {MAX_AGE_DAYS})")
    if finished and last_awake is not None:
        age = (today - datetime.fromisoformat(finished)).days
        if age >= SWEEP_DAYS:
            why.append(f"the last sweep of every lot (sleeping and on-hold lots included) finished {age} days ago "
                       f"(limit {SWEEP_DAYS})")
    return why


@dataclass(frozen=True, slots=True)
class Audit:
    """A full re-screen read against the spliced run it replaces."""

    rows: int
    #: Lots some splice re-screened, and every change named in the batch.
    touched: frozenset[str]
    changes: tuple[str, ...]
    #: ``(verdict, before, after)`` -> count, split by whether a splice touched the lot.
    in_scope: Counter[tuple[str, str, str]]
    out_of_scope: Counter[tuple[str, str, str]]
    #: One row per moved lot x design: TLID, jurisdiction, zone, design, verdict, before, after, in_scope.
    moves: list[dict[str, Any]]


def audit(spliced: Path, full: Path) -> Audit:
    """Every verdict that differs between ``spliced`` and a later ``full`` re-screen."""
    import pandas as pd

    sm, fm = _meta(spliced), _meta(full)
    if _is_partial(fm) or "lineage" in fm or fm.get("sample") is not None or fm.get("limit") is not None:
        raise SystemExit(f"{full} is not a full re-screen")
    splices = (sm.get("lineage") or {}).get("splices", [])
    touched: set[str] = set()
    for s in splices:
        touched |= set(pd.read_parquet(Path(s["partial"]) / "lots.parquet", columns=["TLID"])["TLID"])

    cols = ["TLID", "jurisdiction", "zone", "design", *VERDICTS]
    a = pd.read_parquet(spliced / "lots.parquet", columns=cols)
    b = pd.read_parquet(full / "lots.parquet", columns=cols)
    m = a.merge(b, on=["TLID", "design"], how="outer", suffixes=("_was", "_now"), indicator=True)
    in_scope: Counter[tuple[str, str, str]] = Counter()
    out_of_scope: Counter[tuple[str, str, str]] = Counter()
    moves: list[dict[str, Any]] = []
    for r in m.to_dict("records"):
        for v in VERDICTS:
            was = r[f"{v}_was"] if r["_merge"] != "right_only" else "absent"
            now = r[f"{v}_now"] if r["_merge"] != "left_only" else "absent"
            if was == now:
                continue
            hit = r["TLID"] in touched
            (in_scope if hit else out_of_scope)[(v, str(was), str(now))] += 1
            moves.append(
                {
                    "TLID": r["TLID"],
                    "jurisdiction": r["jurisdiction_now"] if r["_merge"] != "left_only" else r["jurisdiction_was"],
                    "zone": r["zone_now"] if r["_merge"] != "left_only" else r["zone_was"],
                    "design": r["design"],
                    "verdict": v,
                    "before": str(was),
                    "after": str(now),
                    "in_scope": hit,
                }
            )
    return Audit(
        rows=len(m),
        touched=frozenset(touched),
        changes=tuple(s["change"] for s in splices),
        in_scope=in_scope,
        out_of_scope=out_of_scope,
        moves=moves,
    )


def report(result: Audit) -> str:
    """The audit in plain English, for the promotion record."""
    lines = [
        "# Full re-screen vs the spliced run it replaces",
        "",
        f"{result.rows:,} lot x design rows; {len(result.touched):,} lots re-screened by "
        f"{len(result.changes)} partial run(s) since the last full one:",
        "",
        *[f"- {c}" for c in result.changes],
        "",
        "## Moves on lots a partial run re-screened (in scope)",
        "",
        "The full run and the partial run disagree on a lot the partial claimed. "
        "Only a later change or a bug explains one; read each.",
        "",
        *_table(result.in_scope),
        "## Moves on lots no partial run touched (out of scope)",
        "",
        "Some change in the batch reached further than it declared. Accepted as "
        "known unknowns, attributed to the batch above as a whole (Steph, 2026-09-25).",
        "",
        *_table(result.out_of_scope),
    ]
    out = [m for m in result.moves if not m["in_scope"] and m["verdict"] == "if_signed"]
    if out:
        by = Counter((m["jurisdiction"], m["zone"]) for m in out)
        lines += ["Out-of-scope if-signed moves by jurisdiction and zone:", ""]
        lines += [f"- {j} {z}: {n}" for (j, z), n in by.most_common(30)]
        lines.append("")
    return "\n".join(lines)


def _table(counts: Counter[tuple[str, str, str]]) -> list[str]:
    if not counts:
        return ["None.", ""]
    rows = ["| answer | before | after | rows |", "|---|---|---|---|"]
    rows += [f"| {v} | {a} | {b} | {n:,} |" for (v, a, b), n in sorted(counts.items(), key=lambda kv: -kv[1])]
    return [*rows, ""]


def main(argv: list[str] | None = None) -> int:
    import argparse

    import pandas as pd

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("splice", help="base run + partial run -> a whole bridge directory")
    sp.add_argument("--base", type=Path, required=True)
    sp.add_argument("--partial", type=Path, required=True)
    sp.add_argument("--out", type=Path, required=True)
    sp.add_argument("--change", required=True, help="what changed, in a line (the commit and its scope)")
    sp.add_argument("--added-columns", default="", help="comma-separated s5o columns the partial run's measurement "
                    "adds; you answer for the scope covering every lot they can move")
    sp.add_argument("--remeasure-red", action="store_true", help="let lots outside the scope whose base answer is "
                    "RED (or institutional) carry new measurements; they keep RED, so only a gain can be missed; "
                    "recorded, and a full re-screen is owed")
    au = sub.add_parser("audit", help="a full re-screen vs the spliced run it replaces")
    au.add_argument("--spliced", type=Path, required=True)
    au.add_argument("--full", type=Path, required=True)
    au.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    if args.cmd == "splice":
        added = tuple(c for c in args.added_columns.split(",") if c)
        meta = splice(args.base, args.partial, args.out, change=args.change, added_columns=added,
                      remeasure_red=args.remeasure_red)
        last = meta["lineage"]["splices"][-1]
        print(f"spliced {last['lots']:,} lots ({last['new_lots']:,} new) into {meta['lots']:,}; "
              f"{len(meta['lineage']['splices'])} partial run(s) since the full run "
              f"{meta['lineage']['full']['bridge']}")
        for why in due(meta):
            print(f"FULL RE-SCREEN DUE: {why}")
        return 0

    result = audit(args.spliced, args.full)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "audit.md").write_text(report(result), encoding="utf-8")
    pd.DataFrame(result.moves).to_csv(args.out / "moves.csv", index=False)
    print(f"in scope {sum(result.in_scope.values()):,}, out of scope {sum(result.out_of_scope.values()):,} "
          f"-> {args.out / 'audit.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
