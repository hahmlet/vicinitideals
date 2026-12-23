"""Does a change move any answer? The proof panel, screened under two commits on the pool (FOLLOWUPS 300, step 0).

Run on 137, the pool's driver, with the scan's Python, from any checkout that holds this file:

    cd /root/wt/<sha8> && /root/code/vicinitideals/.venv/bin/python scripts/pool/panel_proof.py OLD NEW

Both commits must be pushed. Each is checked out under ``/root/wt`` (made if it is not there), sent to the pool's
machines, and screens every lot of the panel afresh: no answer is taken from a cache. Then every column is compared
(``flats/ingest/answers_diff.py``). Exit 0: no answer moved. Exit 1: something did, listed by column and lot. Any other
exit: no proof was made.

OLD's answers are kept, so a refactor's second step onward screens only NEW. They are used again only for the same
commit, list, law date, inputs and packages; ``--fresh`` screens OLD again. ``OLD OLD`` screens one commit twice, which
is what shows that the pool gives one answer to one question.

``--trace`` records what each lot ran (``FLATS_TRACE=1``), which ``flats.ingest.panel build`` reads.

It waits its turn as ``/root/pool_trial.sh`` does: none starts while ``/root/scan_wants`` exists or a scan holds
``/root/heavy.lock`` whole, the shortest waiting list goes first, and each screen takes that lock shared with one of the
two trial slots, half the machines each. A trial may hold 1,000 lots at most, so a longer list is screened in parts, each
in its own turn, and the answers joined. The machines come from the pool's own ``machines.json``; no address is written
here. The scan's inputs are the ones the last full release read
(``Inputs``): change them there when a release moves to a new snapshot.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TextIO
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PANEL = REPO / "data" / "flats" / "panel" / "panel.csv"
CHECKOUT = Path("/root/code/vicinitideals")
PYTHON = CHECKOUT / ".venv" / "bin" / "python"
WORKTREES = Path("/root/wt")
POOL_DIR = Path(os.environ.get("POOL_DASH_DIR", "/root/pool"))
#: A scan takes this lock whole, a trial shares it. While the second file exists a scan is waiting: no trial starts.
LOCK, SCAN_WANTS = Path("/root/heavy.lock"), Path("/root/scan_wants")
#: One file a waiting trial, named for its process: its lots and when it began to wait (pool_trial.sh reads them too).
WAITING = Path("/root/pool_wait")
#: Seconds after which a waiting trial goes ahead of any shorter list.
PATIENCE = 5400
#: The most lots one trial may hold.
MOST_LOTS = 1000
KEEP = Path("/root/panel_proof")
#: The two trial slots: the lock file of each and the workers it may start, by hostname, as pool_trial.sh deals them.
TRIAL_SLOTS = (
    (Path("/root/pool_slot.1"), {"lot-analysis": 2, "pool-laptop": 7, "pool-laptop2": 1, "treehouse": 3}),
    (Path("/root/pool_slot.2"), {"lot-analysis": 2, "pool-laptop": 1, "pool-laptop2": 7, "treehouse": 3}),
)
#: Workers on a machine the table does not name: a new one is not offered whole before someone deals it.
UNNAMED_SLOTS = 1
CHUNK = 4


@dataclass(frozen=True)
class Inputs:
    """What the bridge reads, as the last full release read it."""

    quadfit: Path = CHECKOUT / "data" / "quadfit_rel20full"
    release: Path = Path("/root/rel20_full")
    transit: Path = CHECKOUT / "data" / "flats" / "transit" / "rel7" / "distances.parquet"
    institutional: Path = CHECKOUT / "data" / "flats" / "institutional" / "rel7"

    @property
    def s4(self) -> Path:
        return self.quadfit / "s4_lots.parquet"

    @property
    def sources(self) -> Path:
        return self.release / "SRC20"

    @property
    def dem(self) -> Path:
        return self.quadfit / "raw"

    @property
    def classes(self) -> Path:
        return self.release / "classes_full.parquet"

    def all(self) -> list[Path]:
        return [self.s4, self.quadfit / "s5o_lots.parquet", self.quadfit / "lots_results.csv", self.sources, self.dem,
                self.quadfit / "s1_streets.parquet", self.quadfit / "s1_lots.parquet", self.transit,
                self.institutional, self.classes]


class NoProof(SystemExit):
    """The proof could not be made; never exit code 0 or 1, which are its two answers."""

    def __init__(self, why: str) -> None:
        print(f"NO PROOF: {why}", file=sys.stderr, flush=True)
        super().__init__(3)


def say(text: str) -> None:
    print(f"{datetime.now():%H:%M:%S} {text}", flush=True)


def machines(path: Path) -> tuple[str, dict[str, str]]:
    """The driver's hostname, and each other machine's hostname and address, from the pool's config."""
    listed = json.loads(Path(path).read_text(encoding="utf-8"))["machines"]
    driver = [m["host"] for m in listed if m["address"] == "local"]
    if len(driver) != 1:
        raise NoProof(f"{path} names {len(driver)} local machines, not one")
    return driver[0], {m["host"]: m["address"] for m in listed if m["address"] != "local"}


def tlids(panel: Path) -> list[str]:
    import csv

    lines = Path(panel).read_text(encoding="utf-8").splitlines()
    if lines and lines[0].split(",")[0] == "TLID":
        return [row["TLID"] for row in csv.DictReader(lines)]
    return [line.strip() for line in lines if line.strip()]


def bridge(code: Path, out: Path, lots: Path, cache: Path, times: Path, hosts: Sequence[str],
           share: Mapping[str, int], inputs: Inputs) -> list[str]:
    """The screen's command line: the release's own, on a list of lots, with an answer cache that starts empty."""
    slots = [f"--pool-slots={host}={share.get(host, UNNAMED_SLOTS)}" for host in hosts]
    return [
        "nice", "-n", "10", str(PYTHON), "-m", "flats.ingest.quadfit",
        "--s4", str(inputs.s4), "--s5o", str(inputs.quadfit / "s5o_lots.parquet"),
        "--results", str(inputs.quadfit / "lots_results.csv"), "--out", str(out), "--pool", "auto", *slots,
        "--lot-times", str(times), "--chunk-size", str(CHUNK), "--sources", str(inputs.sources),
        "--dem", str(inputs.dem), "--transit", str(inputs.transit), "--institutional", str(inputs.institutional),
        "--foundation-classes", str(inputs.classes), "--cache", str(cache), "--tlid-file", str(lots),
    ]


def stamp(paths: Sequence[Path], lots: Sequence[str], law: str, packages: str) -> str:
    """What stored answers were made from besides the commit: any of it moved, they are not used again."""
    h = hashlib.sha256(json.dumps([list(lots), law, packages]).encode("utf-8"))
    for path in paths:
        # The snapshots are folders of links into older ones, so links are followed.
        inside = [path] if path.is_file() else sorted(
            Path(at) / name for at, _, names in os.walk(path, followlinks=True) for name in names)
        for p in inside:
            st = p.stat()
            h.update(f"{p}\0{st.st_size}\0{st.st_mtime_ns}\n".encode("utf-8"))
    return h.hexdigest()[:12]


def git(*args: str, at: Path = CHECKOUT) -> str:
    done = subprocess.run(["git", "-C", str(at), *args], capture_output=True, text=True)
    if done.returncode:
        raise NoProof(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout.strip()


def checked_out(name: str) -> tuple[str, Path]:
    """The full commit and a clean worktree of it."""
    sha = git("rev-parse", "--verify", f"{name}^{{commit}}")
    where = WORKTREES / sha[:8]
    if not where.exists():
        git("worktree", "add", "--detach", str(where), sha)
    if git("rev-parse", "HEAD", at=where) != sha or git("status", "--porcelain", at=where):
        raise NoProof(f"{where} is not a clean checkout of {sha[:8]}")
    return sha, where


def _locked(path: Path, how: int) -> TextIO | None:
    """The file, open and locked, or None where another holds it. Closing it gives the lock back."""
    import fcntl

    fh = open(path, "a")
    try:
        fcntl.flock(fh, how | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        return None
    return fh


def _first(waiting: Path, mine: Path) -> bool:
    """Whether no waiting trial goes before this one: the shortest list first, a long wait before any list."""
    ranks = {}
    for path in waiting.iterdir():
        if path != mine and not Path("/proc", path.name).exists():
            path.unlink(missing_ok=True)
            continue
        try:
            lots, since = map(int, path.read_text().split())
        except (OSError, ValueError):  # taken away, or only half written
            continue
        ranks[path] = 0 if time.time() - since > PATIENCE else lots
    return ranks.get(mine, 0) <= min(ranks.values(), default=0)


@contextlib.contextmanager
def pool_turn(lots: int, lock: Path = LOCK, scan_wants: Path = SCAN_WANTS,
              slots: Sequence[tuple[Path, Mapping[str, int]]] = TRIAL_SLOTS, waiting: Path = WAITING,
              pause: float = 10.0) -> Iterator[Mapping[str, int]]:
    """Wait in line with a list of ``lots``, hold one trial slot of the pool, and yield the workers it may start on
    each machine."""
    waiting.mkdir(parents=True, exist_ok=True)
    mine = waiting / str(os.getpid())
    mine.write_text(f"{lots} {int(time.time())}\n")
    try:
        shared, slot, share = _turn(mine, lock, scan_wants, slots, pause)
    finally:
        mine.unlink(missing_ok=True)
    with shared, slot:
        yield share


def _turn(mine: Path, lock: Path, scan_wants: Path, slots: Sequence[tuple[Path, Mapping[str, int]]],
          pause: float) -> tuple[TextIO, TextIO, Mapping[str, int]]:
    import fcntl

    told = False
    while True:
        may = not scan_wants.exists() and _first(mine.parent, mine)
        shared = _locked(lock, fcntl.LOCK_SH) if may else None
        if shared is not None:
            got = next(((fh, share) for path, share in slots if (fh := _locked(path, fcntl.LOCK_EX))), None)
            if got is not None:
                return shared, *got
            shared.close()
        if not told:
            say("the pool is taken: waiting for a turn")
            told = True
        time.sleep(pause)


def screen(code: Path, out: Path, lots: Sequence[str], law: str, inputs: Inputs, share: Mapping[str, int], *,
           trace: bool, fresh_roads: bool) -> None:
    """Screen ``lots`` with the checkout ``code`` on the workers of ``share``, into ``out``."""
    driver, others = machines(POOL_DIR / "machines.json")
    work = out.with_name(f"{out.name}.part{os.getpid()}")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    listing, times, cache = work / "lots.txt", work / "lot_times.parquet", work / "cache"
    listing.write_text("\n".join(lots) + "\n", encoding="utf-8")
    # A copy: a proof's timings under old or odd code are not what the next scan should plan by.
    shutil.copyfile(POOL_DIR / "lot_times.parquet", times)
    # The answer cache starts empty. The truck roads take four minutes to build and are kept under the inputs and
    # the code that builds them, so they alone are shared.
    cache.mkdir()
    if not fresh_roads:
        (KEEP / "fire_roads").mkdir(parents=True, exist_ok=True)
        (cache / "fire_roads").symlink_to(KEEP / "fire_roads")
    env = {**os.environ, "PYTHONPATH": str(code), "PYTHONIOENCODING": "utf-8", "LC_ALL": "C",
           "RAY_AUTH_MODE": "token", "FLATS_LAW_ON": law}
    env.pop("FLATS_TRACE", None)
    env.pop("FLATS_LOT_TIMES", None)
    if trace:
        env["FLATS_TRACE"] = "1"
    with open(work / "run.log", "w", encoding="utf-8") as log:
        syncs = {
            host: subprocess.Popen(
                [str(PYTHON), str(HERE.with_name("sync.py")), "--node", address, "--code", str(code),
                 "--s4", str(inputs.s4), "--sources", str(inputs.sources), "--dem", str(inputs.dem)],
                stdout=log, stderr=subprocess.STDOUT)
            for host, address in others.items()}
        for host, sync in syncs.items():
            if sync.wait():
                # A machine left with other code is refused by its stamp: time lost, never an answer.
                say(f"  {host} could not be sent the code; going on without it")
        command = bridge(code, work / "run", listing, cache, times, [driver, *others], share, inputs)
        if subprocess.run(command, cwd=code, env=env, stdout=log, stderr=subprocess.STDOUT).returncode:
            tail = (work / "run.log").read_text(encoding="utf-8", errors="replace").splitlines()[-8:]
            raise NoProof(f"screening with {code.name} failed; log {work / 'run.log'}\n" + "\n".join(tail))
    meta = json.loads((work / "run" / "meta.json").read_text(encoding="utf-8"))
    if meta["batch"].get("cached_lots"):
        raise NoProof(f"{meta['batch']['cached_lots']} answers came from a cache")
    kept = work / "answers"
    kept.mkdir()
    for name in ("lots.parquet", "timings.parquet", "meta.json"):
        shutil.move(str(work / "run" / name), str(kept / name))
    shutil.move(str(work / "run.log"), str(kept / "run.log"))
    if trace:
        # The recorder writes beside the parts, a file a chunk.
        shutil.move(str(work / "run" / "parts" / "trace"), str(kept / "trace"))
    # Whole or not there: a run stopped half way leaves nothing a later proof could take for answers.
    shutil.rmtree(out, ignore_errors=True)
    kept.rename(out)
    shutil.rmtree(work)


def parts_of(lots: Sequence[str]) -> list[list[str]]:
    """``lots`` in as few trials as the cap allows, dealt out in turn so that each costs about the same."""
    n = -(-len(lots) // MOST_LOTS)
    return [list(lots[i::n]) for i in range(n)]


def screen_all(name: str, out: Path, lots: Sequence[str], law: str, inputs: Inputs, *, trace: bool,
               fresh_roads: bool) -> None:
    """Screen ``lots`` with the commit ``name`` in as many turns as the cap asks, and join the answers in ``out``."""
    import pandas as pd

    if not lots:
        raise NoProof("no lots to screen: an empty list would screen the whole county")
    parts = parts_of(lots)
    done = [out.with_name(f"{out.name}.{i}of{len(parts)}") for i in range(1, len(parts) + 1)]
    for at, listed in zip(done, parts):
        with pool_turn(len(listed)) as share:
            # Asked again at each turn, and once the turn is over: with its copy gone, a screen can fall back
            # silently on the code of the main checkout.
            code = checked_out(name)[1]
            made = code.stat()
            t1 = time.time()
            screen(code, at, listed, law, inputs, share, trace=trace, fresh_roads=fresh_roads)
            if not code.exists() or code.stat().st_ino != made.st_ino:
                raise NoProof(f"{code} was removed while it screened; {at} is not to be used")
            checked_out(name)
            say(f"{code.name}: {len(listed):,} lots screened in {(time.time() - t1) / 60:.1f} min")
    whole = out.with_name(f"{out.name}.part{os.getpid()}")
    shutil.rmtree(whole, ignore_errors=True)
    whole.mkdir()
    for table in ("lots.parquet", "timings.parquet"):
        pd.concat([pd.read_parquet(at / table) for at in done], ignore_index=True).to_parquet(whole / table)
    got = pd.read_parquet(whole / "lots.parquet", columns=["TLID"])["TLID"]
    if sorted(got) != sorted(lots):
        raise NoProof(f"{len(lots):,} lots were asked and {len(got):,} answered; {done[0].parent}")
    for i, at in enumerate(done, 1):
        for name_ in ("meta.json", "run.log"):
            shutil.move(str(at / name_), str(whole / f"{i}.{name_}"))
        if trace:
            (whole / "trace").mkdir(exist_ok=True)
            for path in sorted((at / "trace").iterdir()):
                shutil.move(str(path), str(whole / "trace" / f"{i}.{path.name}"))
    shutil.rmtree(out, ignore_errors=True)
    whole.rename(out)
    for at in done:
        shutil.rmtree(at)


def packages() -> str:
    code = "from importlib.metadata import distributions as d; print(sorted(f'{x.name}={x.version}' for x in d()))"
    return subprocess.run([str(PYTHON), "-c", code], capture_output=True, text=True, check=True).stdout


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old", help="the commit before the change")
    ap.add_argument("new", help="the commit after it")
    ap.add_argument("--panel", type=Path, default=PANEL, help="another list: TLID,why or one TLID a line")
    ap.add_argument("--fresh", action="store_true", help="screen OLD again and build the truck roads again")
    ap.add_argument("--law-on", default=f"{datetime.now(ZoneInfo('America/Los_Angeles')):%Y-%m-%d}",
                    help="the day whose law both sides apply (default today)")
    ap.add_argument("--trace", action="store_true", help="record what each lot ran; twice the time")
    args = ap.parse_args(argv)
    t0 = time.time()
    lots = tlids(args.panel)
    if not lots or len(set(lots)) != len(lots):
        raise NoProof(f"{args.panel} is empty or lists a lot twice")
    git("fetch", "-q", "origin")
    old, new = (checked_out(name)[0] for name in (args.old, args.new))
    inputs = Inputs()
    made_from = stamp(inputs.all(), lots, args.law_on, packages()) + (".trace" if args.trace else "")
    KEEP.mkdir(parents=True, exist_ok=True)
    before = KEEP / f"{old[:8]}.{made_from}"
    after = KEEP / f"{new[:8]}.{made_from}{'.again' if new == old else ''}"
    say(f"{len(lots):,} lots, {old[:8]} against {new[:8]}, the law of {args.law_on}")
    for sha, out, keep in ((old, before, not args.fresh), (new, after, False)):
        if keep and (out / "lots.parquet").is_file():
            say(f"{sha[:8]}: its answers are kept from before ({out})")
            continue
        screen_all(sha, out, lots, args.law_on, inputs, trace=args.trace, fresh_roads=args.fresh)
    differences = after / f"against_{old[:8]}.csv"
    done = subprocess.run(
        [str(PYTHON), "-m", "flats.ingest.answers_diff", str(before), str(after), "--panel", str(args.panel.resolve()),
         "--out", str(differences)], cwd=REPO, env={**os.environ, "PYTHONPATH": str(REPO)})
    if done.returncode not in (0, 1):
        raise NoProof("the answers could not be compared")
    say(f"{'NO ANSWER MOVED' if done.returncode == 0 else 'ANSWERS MOVED: ' + str(differences)} "
        f"({(time.time() - t0) / 60:.1f} min in all)")
    return done.returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # a crash exits 1 by itself, which would read as "answers moved"
        import traceback

        traceback.print_exc()
        raise NoProof(f"{type(exc).__name__}: {exc}") from exc
