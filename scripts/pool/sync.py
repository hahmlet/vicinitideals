"""Mirror what a pool run reads onto the pool's machines (FOLLOWUPS 65).

Run on 137, the driver. Every machine of the pool holds the same files at the
same absolute paths as 137, so a slot's stamp (the digests the answer cache
keys on) comes out the same as the driver's or the slot is refused. Three
things are mirrored:

- ``--base``: the files git tracks in 137's checkout, without its data (the project the venv installs)
  plus the exact package list of 137's venv (``.pool-requirements.txt``); nothing untracked and
  Ray's sign-in token. Once per node, and again when packages change.
- ``--code DIR``: the code a run screens with -- the ``flats`` package of the
  worktree the bound runs from (``/root/wt/<sha>``). Every run.
- the run's worker inputs: ``--sources``, ``--dem``, ``--curbs``, ``--roads``
  (each defaulted as the bridge defaults it from ``--s4``), symlinks kept as
  symlinks and every file they point at mirrored too. Once per snapshot;
  rsync sends only what changed.

    python scripts/pool/sync.py --node 192.168.1.60 --base
    python scripts/pool/sync.py --node 192.168.1.60 --code /root/wt/49b0f680 \\
        --s4 /root/code/vicinitideals/data/quadfit_rel16/s4_lots.parquet \\
        --sources /root/rel16_bound/SRC16 --dem /root/code/vicinitideals/data/quadfit_rel11/raw

Nothing is deleted on a node except inside the code tree it is sent.
"""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path

CHECKOUT = Path("/root/code/vicinitideals")
TOKEN = Path.home() / ".ray" / "auth_token"
SSH_KEY = Path.home() / ".ssh" / "flats_pool"
POOL_EXTRAS = ("ray==2.60.1", "msgpack", "filelock")


def ssh_cmd() -> str:
    key = f"-i {SSH_KEY} " if SSH_KEY.exists() else ""
    return f"ssh {key}-o BatchMode=yes -o StrictHostKeyChecking=accept-new"


def run(cmd: list[str], *, dry: bool) -> None:
    print("+", " ".join(shlex.quote(c) for c in cmd), flush=True)
    if not dry:
        subprocess.run(cmd, check=True)


def closure(paths: Iterable[Path]) -> list[str]:
    """Every path a mirror of ``paths`` needs: each file, each symlink and,
    for a symlink, everything it points at -- absolute, as rsync -R takes them."""
    out: set[str] = set()
    todo = [Path(os.path.abspath(p)) for p in paths if p is not None]
    seen: set[Path] = set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        if p.is_symlink():
            out.add(str(p))
            target = Path(os.readlink(p))
            todo.append(target if target.is_absolute() else Path(os.path.abspath(p.parent / target)))
        elif p.is_dir():
            out.add(str(p))
            todo.extend(p.iterdir())
        elif p.exists():
            out.add(str(p))
        # a missing path is left for the stamp to report
    return sorted(out)


def push_list(node: str, files: list[str], *, dry: bool) -> None:
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".list") as fh:
        fh.write("\n".join(files) + "\n")
        listing = fh.name
    try:
        run(["rsync", "-aR", "--no-implied-dirs", "--info=stats1", "-e", ssh_cmd(),
             f"--files-from={listing}", "/", f"root@{node}:/"], dry=dry)
    finally:
        os.unlink(listing)


def base(node: str, *, dry: bool) -> None:
    req = CHECKOUT / ".pool-requirements.txt"
    frozen = subprocess.run(
        ["uv", "pip", "freeze", "--python", str(CHECKOUT / ".venv" / "bin" / "python")],
        check=True, capture_output=True, text=True,
    ).stdout
    if not dry:
        req.write_text(frozen, encoding="utf-8")
    print(f"{len(frozen.splitlines())} packages frozen from 137's venv -> {req}")
    run(["ssh", *ssh_cmd().split()[1:], f"root@{node}", f"mkdir -p {CHECKOUT}"], dry=dry)
    # Only what git tracks, plus the package list: nothing untracked or ignored on
    # 137 (an .env, a key, a local config) ever leaves it.
    tracked = subprocess.run(["git", "-C", str(CHECKOUT), "ls-files", "-z"],
                             check=True, capture_output=True).stdout.decode("utf-8").split("\0")
    listing = [f for f in tracked if f and not f.startswith("data/")] + [req.name]
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".list", encoding="utf-8") as fh:
        fh.write("\n".join(listing) + "\n")
        files_from = fh.name
    try:
        run(["rsync", "-a", "-e", ssh_cmd(), f"--files-from={files_from}",
             f"{CHECKOUT}/", f"root@{node}:{CHECKOUT}/"], dry=dry)
    finally:
        os.unlink(files_from)
    if TOKEN.exists():
        run(["ssh", *ssh_cmd().split()[1:], f"root@{node}", "mkdir -p /root/.ray && chmod 700 /root/.ray"], dry=dry)
        run(["rsync", "-a", "--chmod=F600", "-e", ssh_cmd(), str(TOKEN), f"root@{node}:/root/.ray/auth_token"], dry=dry)
    else:
        print(f"WARNING: no Ray token at {TOKEN}; make one with `ray get-auth-token --generate` on the head")


def code(node: str, root: Path, *, dry: bool) -> None:
    flats = Path(root) / "flats"
    if not flats.is_dir():
        raise SystemExit(f"{flats} is not a flats package")
    run(["ssh", *ssh_cmd().split()[1:], f"root@{node}", f"mkdir -p {shlex.quote(str(flats))}"], dry=dry)
    run(["rsync", "-a", "--delete", "-e", ssh_cmd(), "--exclude=__pycache__/", "--exclude=*.pyc",
         f"{flats}/", f"root@{node}:{flats}/"], dry=dry)


def worker_inputs(args: argparse.Namespace) -> list[Path]:
    paths = [args.sources, args.dem, args.curbs, args.roads]
    if args.s4 is not None:
        s4 = Path(args.s4)
        if args.roads is None:
            paths.append(s4.parent / "s1_streets.parquet")
        if args.dem is None:
            sys.path.insert(0, str(args.code or CHECKOUT))
            from flats.ingest.quadfit import _default_dem

            paths.append(_default_dem(s4))
    return [Path(p) for p in paths if p is not None]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--node", action="append", required=True, help="a pool machine's address (repeatable)")
    ap.add_argument("--base", action="store_true", help="mirror 137's checkout, package list and Ray token")
    ap.add_argument("--code", type=Path, help="the worktree a run screens with (its flats/ is sent)")
    ap.add_argument("--s4", type=Path)
    ap.add_argument("--sources", type=Path)
    ap.add_argument("--dem", type=Path)
    ap.add_argument("--curbs", type=Path)
    ap.add_argument("--roads", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    inputs = worker_inputs(args)
    files = closure(inputs) if inputs else []
    if inputs:
        print(f"{len(files):,} paths to mirror for {', '.join(map(str, inputs))}")
    for node in args.node:
        if args.base:
            base(node, dry=args.dry_run)
        if args.code is not None:
            code(node, args.code, dry=args.dry_run)
        if files:
            push_list(node, files, dry=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
