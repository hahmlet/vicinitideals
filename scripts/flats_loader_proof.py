"""Is what the FLATS run loads the same, field for field, before and after a change?

The bridge (``flats.ingest.quadfit.run``) reads some hundred facts onto every
lot before it screens the first one. A change meant only to make that loading
faster must not move any of them. This script runs the loading part of the
bridge of ANY checkout, stops where the screening would begin, and keeps a
digest of every field of every lot; ``compare`` then says whether two captures
hold the same thing (FOLLOWUPS 244).

    # a sample of both stage files, so a capture loads fast and small
    python scripts/flats_loader_proof.py sample --stage STAGE --out DIR --per-county 8000

    # once with the old code on the path, once with the new
    PYTHONPATH=/root/wt/OLD python scripts/flats_loader_proof.py capture --out old.parquet -- BRIDGE ARGS
    PYTHONPATH=/root/wt/NEW python scripts/flats_loader_proof.py capture --out new.parquet -- BRIDGE ARGS
    python scripts/flats_loader_proof.py compare old.parquet new.parquet

    # every lot of a finished run, off the answer cache it kept
    python scripts/flats_loader_proof.py cached new.parquet RUN_CACHE/DIGEST

``BRIDGE ARGS`` are the bridge's own (``--s4 ... --s5o ... --sources ...``).
A value is digested by its type and its exact content: a float by its full
``repr``, bytes by every byte, ``1`` and ``1.0`` and ``"1"`` apart, a key that
is missing apart from one that holds None, and the order of the keys too.

``capture`` prints what each step took and the process's memory at its end,
and writes the same beside its output (``.steps.json``). It screens nothing
and writes no answers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

ROW_KEY = "__row_digest__"
ORDER_KEY = "__key_order__"
ABSENT = ""


def exact(value: Any) -> str:
    """A value as text that two different values never share."""
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"bytes:{bytes(value).hex()}"
    if isinstance(value, dict):
        return "dict:{" + ",".join(f"{exact(k)}={exact(v)}" for k, v in value.items()) + "}"
    if isinstance(value, (list, tuple)):
        return type(value).__name__ + ":[" + ",".join(exact(v) for v in value) + "]"
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        return f"{type(value).__name__}:{exact(tolist())}"
    return f"{type(value).__name__}:{value!r}"


def digest(value: Any) -> str:
    return hashlib.blake2b(exact(value).encode("utf-8", "surrogatepass"), digest_size=8).hexdigest()


class _Loaded(Exception):
    """Everything is loaded: the capture stops here."""


def _rss_gb() -> float | None:
    try:
        for line in Path("/proc/self/status").read_text(encoding="ascii").splitlines():
            if line.startswith("VmRSS"):
                return round(int(line.split()[1]) / 1024 / 1024, 2)
    except OSError:
        pass
    return None


#: The steps ``quadfit.run`` calls by name, timed one by one.
STEPS = (
    "with_local_street", "_durham_apron_clearance_column", "with_driveway_spacing", "with_owner_hold",
    "with_public_beside", "with_row_gaps", "with_private_street", "with_street_names", "with_street_transit",
    "with_major_transit", "with_sidewalk_easement", "with_split_zones", "build_fire_roads",
    "street_end_column", "ends_long_column", "dead_end_only_column", "stub_end_column", "stub_street_column",
    "named_street_column", "avenue_column", "one_street_column", "beyond_reach_column",
)


def capture(out: Path, bridge_args: list[str], profile: Path | None = None) -> None:
    import pandas as pd

    from flats.ingest import batch, quadfit

    steps: list[dict[str, Any]] = []

    def timed(name: str, fn: Any) -> Any:
        def call(*a: Any, **k: Any) -> Any:
            t = time.time()
            got = fn(*a, **k)
            step = {"step": name, "seconds": round(time.time() - t, 2), "rss_gb": _rss_gb()}
            steps.append(step)
            print(f"  [{name}] {step['seconds']:,.1f}s  rss {step['rss_gb']} GB", flush=True)
            return got
        return call

    for name in STEPS:
        if hasattr(quadfit, name):
            setattr(quadfit, name, timed(name, getattr(quadfit, name)))
    for holder, name in ((quadfit.pdx, "with_overlays"), (quadfit.sewer, "with_sewer"),
                         (quadfit.foundation_cap, "with_classes"), (quadfit.historic_lists, "write_report")):
        setattr(holder, name, timed(name, getattr(holder, name)))
    plain_rows = quadfit.iter_rows
    quadfit.iter_rows = timed("iter_rows (all)", lambda *a, **k: list(plain_rows(*a, **k)))

    began = time.time()

    def stop(rows: Any, parts_dir: Path, **k: Any) -> Any:
        total = round(time.time() - began, 1)
        print(f"loaded {len(rows):,} lots in {total:,.1f}s", flush=True)
        fields: dict[str, list[str]] = {}
        names = sorted({n for r in rows for n in r})
        for n in names:
            fields[n] = [digest(r[n]) if n in r else ABSENT for r in rows]
        frame = pd.DataFrame({f"f:{n}": v for n, v in fields.items()})
        frame.insert(0, "TLID", [str(r["TLID"]) for r in rows])
        frame.insert(1, "jurisdiction", [str(r.get("jurisdiction")) for r in rows])
        frame[ORDER_KEY] = [digest(list(r)) for r in rows]
        frame[ROW_KEY] = [batch.row_digest(r) for r in rows]
        out.parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(out, index=False)
        # What the workers are handed beside the rows: the fire roads file.
        sent = {
            str(i): hashlib.sha256(Path(a).read_bytes()).hexdigest()
            for i, a in enumerate(k.get("initargs") or ()) if isinstance(a, Path) and a.is_file()
            and a.suffix == ".parquet" and a.name == "fire_roads.parquet"
        }
        out.with_suffix(".steps.json").write_text(
            json.dumps({"lots": len(rows), "seconds": total, "steps": steps, "sent": sent}, indent=2),
            encoding="utf-8",
        )
        raise _Loaded

    batch.screen_rows = stop
    work = out.with_suffix(".run")
    args = ["--out", str(work), "--results", str(work / "none.csv"), *bridge_args]
    profiler = None
    if profile is not None:
        import cProfile

        profiler = cProfile.Profile()
        profiler.enable()
    try:
        quadfit.main(args)
    except _Loaded:
        pass
    finally:
        if profiler is not None:
            profiler.disable()
            profiler.dump_stats(profile)


def compare(a: Path, b: Path) -> int:
    import pandas as pd

    old, new = pd.read_parquet(a), pd.read_parquet(b)
    bad = 0
    if old["TLID"].tolist() != new["TLID"].tolist():
        print(f"DIFFERENT lots or order: {len(old):,} before, {len(new):,} after")
        return 1
    cols = sorted((set(old.columns) | set(new.columns)) - {"TLID", "jurisdiction"})
    for c in cols:
        left = old[c] if c in old else pd.Series([ABSENT] * len(old))
        right = new[c] if c in new else pd.Series([ABSENT] * len(new))
        off = (left != right).to_numpy()
        if off.any():
            bad += 1
            print(f"DIFFERENT {c}: {int(off.sum()):,} lots, first {old['TLID'][off].head(5).tolist()}")
    sent = [json.loads(p.with_suffix(".steps.json").read_text(encoding="utf-8")).get("sent") for p in (a, b)]
    if sent[0] != sent[1]:
        bad += 1
        print("DIFFERENT fire roads file")
    by = old["jurisdiction"].value_counts()
    print(f"{len(old):,} lots in {len(by)} places, {len(cols) - 2} fields each")
    print("SAME" if not bad else f"{bad} fields differ")
    return 1 if bad else 0


def cached(captured: Path, cache: Path) -> int:
    """Every lot of ``captured`` against the answers a finished run of the OLD
    code kept in ``cache`` (``<cache>/<digest>``): an answer is kept under its
    lot's whole row, so a lot found there was loaded identically."""
    import pandas as pd
    import pyarrow.parquet as pq

    key = json.loads((cache / "key.json").read_text(encoding="utf-8"))
    run = hashlib.sha256(json.dumps(key, sort_keys=True).encode("utf-8")).hexdigest()
    if not run.startswith(cache.name):
        raise SystemExit(f"{cache}: key.json does not give this directory's name")
    held: set[str] = set()
    for p in cache.glob("*.parquet"):
        held.update(pq.read_table(p, columns=["_key"]).column("_key").to_pylist())
    rows = pd.read_parquet(captured, columns=["TLID", "jurisdiction", ROW_KEY])
    keys = [hashlib.sha256(f"{run}:{d}".encode("ascii")).hexdigest() for d in rows[ROW_KEY]]
    hit = pd.Series([k in held for k in keys])
    print(f"{int(hit.sum()):,} of {len(rows):,} lots loaded exactly as the cached run loaded them")
    if not hit.all():
        print("not held:", rows["jurisdiction"][~hit].value_counts().to_dict(), rows["TLID"][~hit].head(10).tolist())
    return 0 if hit.all() else 1


def sample(stage: Path, out: Path, per_county: int, per_place: int, seed: int) -> None:
    """``s4_lots`` and ``s5o_lots`` cut to a random sample: ``per_county`` lots
    of each county, and at least ``per_place`` of every place (all, where it
    holds fewer), in the file's own order."""
    import pandas as pd
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    from flats.ingest.quadfit import _layer_id

    who = pd.read_parquet(stage / "s4_lots.parquet", columns=["TLID", "jurisdiction"])
    layers = {j: (_layer_id({"jurisdiction": j}) or "//") for j in who["jurisdiction"].unique()}
    who["county"] = who["jurisdiction"].map({j: v.split("/")[1] for j, v in layers.items()})
    take = set()
    for _, g in who.groupby("county"):
        take.update(g.sample(n=min(per_county, len(g)), random_state=seed)["TLID"])
    for _, g in who.groupby("jurisdiction"):
        take.update(g.sample(n=min(per_place, len(g)), random_state=seed)["TLID"])
    out.mkdir(parents=True, exist_ok=True)
    ids = pa.array(sorted(take))
    for name in ("s4_lots.parquet", "s5o_lots.parquet"):
        with pq.ParquetWriter(out / name, pq.read_schema(stage / name)) as w:
            for piece in pq.ParquetFile(stage / name).iter_batches(batch_size=20_000):
                t = pa.Table.from_batches([piece])
                w.write_table(t.filter(pc.is_in(t["TLID"], value_set=ids.cast(t.schema.field("TLID").type))))
    kept = who[who["TLID"].isin(take)]
    print(f"{len(kept):,} lots: {kept['county'].value_counts().to_dict()}, {kept['jurisdiction'].nunique()} places")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    rest: list[str] = []
    if "--" in argv:
        at = argv.index("--")
        argv, rest = argv[:at], argv[at + 1:]
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sample")
    p.add_argument("--stage", type=Path, required=True, help="quadfit's stage directory")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--per-county", type=int, default=8000)
    p.add_argument("--per-place", type=int, default=300)
    p.add_argument("--seed", type=int, default=0)
    p = sub.add_parser("capture")
    p.add_argument("--out", type=Path, required=True, help="the digests (.parquet)")
    p.add_argument("--profile", type=Path, help="write a cProfile of the loading here")
    p = sub.add_parser("compare")
    p.add_argument("a", type=Path)
    p.add_argument("b", type=Path)
    p = sub.add_parser("cached")
    p.add_argument("captured", type=Path)
    p.add_argument("cache", type=Path)
    args = ap.parse_args(argv)
    if args.cmd == "sample":
        sample(args.stage, args.out, args.per_county, args.per_place, args.seed)
        return 0
    if args.cmd == "capture":
        capture(args.out, rest, args.profile)
        return 0
    if args.cmd == "compare":
        return compare(args.a, args.b)
    return cached(args.captured, args.cache)


if __name__ == "__main__":
    raise SystemExit(main())
