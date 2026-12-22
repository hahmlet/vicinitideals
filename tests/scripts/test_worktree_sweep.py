"""scripts/worktree_sweep.py: only clean, pushed, idle worktrees are removed."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "worktree_sweep", Path(__file__).resolve().parents[2] / "scripts" / "worktree_sweep.py"
)
ws = importlib.util.module_from_spec(_spec)
sys.modules["worktree_sweep"] = ws  # dataclasses look their module up
_spec.loader.exec_module(ws)

NOW = 1_800_000_000.0
DAY = 86400.0


def tree(*, dirty=0, pushed=True, idle_days=10.0):
    return ws.Tree(Path("x"), "abc", dirty, pushed, NOW - idle_days * DAY)


def test_clean_pushed_idle_is_removed():
    assert ws.verdict(tree(), NOW, 3, False) == "remove"


def test_recent_is_kept_even_if_clean():
    assert ws.verdict(tree(idle_days=1), NOW, 3, False) == "keep:recent"
    assert ws.verdict(tree(idle_days=1, dirty=2), NOW, 3, True) == "keep:recent"


def test_unpushed_is_kept_whatever_else():
    assert ws.verdict(tree(pushed=False), NOW, 3, True) == "keep:not-pushed"


def test_dirty_is_kept_unless_archiving():
    assert ws.verdict(tree(dirty=1), NOW, 3, False) == "keep:dirty"
    assert ws.verdict(tree(dirty=1), NOW, 3, True) == "archive"
