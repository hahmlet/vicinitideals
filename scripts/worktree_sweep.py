"""Remove finished worktrees under ../vicinitideals-worktrees/ (disk hygiene).

Each worktree is a full copy of the project; 513 of them reached ~500 GB on
2026-12-21, almost all for lanes long merged. A worktree is removed only when
all three hold, so no work can be lost:

- clean: nothing changed or untracked beyond ``.venv/`` (``git status``);
- pushed: its HEAD is on some ``origin/*`` branch (``git branch -r --contains``);
- idle: neither its HEAD commit nor its folder changed for ``--days`` days.

Anything else is listed and left. With ``--archive-dirty`` an idle, pushed
worktree whose only leftovers are uncommitted edits is kept as a patch and a
tarball of its untracked files in ``_archived-dirty/<name>/`` and then removed.

Dry run by default; ``--apply`` removes. Run from the primary checkout:

    uv run python scripts/worktree_sweep.py            # report
    uv run python scripts/worktree_sweep.py --apply    # remove
"""
from __future__ import annotations

import argparse
import subprocess
import tarfile
import time
from dataclasses import dataclass
from pathlib import Path

def _primary() -> Path:
    """The primary checkout, also when this file runs from a worktree."""
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=Path(__file__).resolve().parent, check=True, capture_output=True, text=True,
    ).stdout.strip()
    return Path(common).parent


REPO = _primary()
DEFAULT_ROOT = REPO.parent / "vicinitideals-worktrees"


@dataclass(frozen=True)
class Tree:
    path: Path
    head: str
    dirty: int  # changed or untracked entries, .venv excluded
    pushed: bool
    last_touch: float  # epoch seconds: newest of HEAD commit and folder mtime


def verdict(t: Tree, now: float, days: float, archive_dirty: bool) -> str:
    """``remove``, ``archive`` (save leftovers, then remove) or ``keep:<why>``."""
    if (now - t.last_touch) < days * 86400:
        return "keep:recent"
    if not t.pushed:
        return "keep:not-pushed"
    if t.dirty:
        return "archive" if archive_dirty else "keep:dirty"
    return "remove"


def _git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


def _status_lines(p: Path) -> list[str]:
    out = _git("-C", str(p), "status", "--porcelain")
    return [ln for ln in out.splitlines() if ln and not ln[3:].startswith(".venv")]


def trees(root: Path) -> list[Tree]:
    found: list[Tree] = []
    path = head = None
    for line in _git("worktree", "list", "--porcelain", cwd=REPO).splitlines() + [""]:
        if line.startswith("worktree "):
            path = Path(line[9:])
        elif line.startswith("HEAD "):
            head = line[5:]
        elif not line and path is not None and head is not None:
            if path.resolve().parent == root.resolve() and path.is_dir():
                try:
                    pushed = bool(_git("branch", "-r", "--contains", head, cwd=REPO).strip())
                    ct = float(_git("log", "-1", "--format=%ct", head, cwd=REPO).strip() or 0)
                    found.append(Tree(path, head, len(_status_lines(path)), pushed,
                                      max(ct, path.stat().st_mtime)))
                except (subprocess.CalledProcessError, OSError):
                    print(f"skip     {path.name} (git cannot read it)")
            path = head = None
    return found


def archive(t: Tree, root: Path) -> None:
    d = root / "_archived-dirty" / t.path.name
    d.mkdir(parents=True, exist_ok=True)
    (d / "HEAD.txt").write_text(t.head + "\n", encoding="utf-8")
    (d / "changes.patch").write_text(_git("-C", str(t.path), "diff", "HEAD"), encoding="utf-8")
    (d / "status.txt").write_text("\n".join(_status_lines(t.path)) + "\n", encoding="utf-8")
    others = _git("-C", str(t.path), "ls-files", "--others", "--exclude-standard").splitlines()
    with tarfile.open(d / "untracked.tgz", "w:gz") as tf:
        for rel in others:
            if not rel.startswith(".venv"):
                tf.add(t.path / rel, arcname=rel)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--days", type=float, default=3.0, help="idle days before removal (default 3)")
    ap.add_argument("--archive-dirty", action="store_true")
    ap.add_argument("--apply", action="store_true", help="remove (default: report only)")
    a = ap.parse_args(argv)

    now = time.time()
    counts: dict[str, int] = {}
    for t in trees(a.root):
        v = verdict(t, now, a.days, a.archive_dirty)
        counts[v] = counts.get(v, 0) + 1
        if v.startswith("keep"):
            continue
        print(f"{v:8} {t.path.name}")
        if a.apply:
            if v == "archive":
                archive(t, a.root)
            _git("worktree", "remove", *(["--force"] if v == "archive" else []), str(t.path), cwd=REPO)
    if a.apply:
        _git("worktree", "prune", cwd=REPO)
    print(" ".join(f"{k}={n}" for k, n in sorted(counts.items())) or "no worktrees")
    if not a.apply and (counts.get("remove") or counts.get("archive")):
        print("dry run: add --apply to remove")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
