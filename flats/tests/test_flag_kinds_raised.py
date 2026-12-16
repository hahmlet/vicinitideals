"""Every flag the screen raises matches its registered kind.

A parametric type carries bounds and a categorical one does not
(flags.validate, the write gate). The gate only runs when a lot is
stored, so a mismatch slips past unit tests that read flags off a
screen result and first shows up as a crash in a full re-screen
(road-width-range in rel17; DRIVE-CROSS-SLOPE in rel19, 2026-12-12).
This reads every ``flag("CODE", ..., bounds=...)`` call in flats/ and
checks the code against the registry without running a lot."""

from __future__ import annotations

import ast
from pathlib import Path

from flats.score.flags import Kind, registry

ROOT = Path(__file__).resolve().parents[1]


def _raised() -> list[tuple[str, bool, str]]:
    """(code, bounds given?, where) for each flag("CODE", ...) call that
    names its keywords outright (no **kwargs)."""
    out: list[tuple[str, bool, str]] = []
    for path in ROOT.rglob("*.py"):
        if "tests" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            if name != "flag" or not node.args:
                continue
            first = node.args[0]
            if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                continue
            if any(k.arg is None for k in node.keywords):
                continue
            bounds = [k for k in node.keywords if k.arg == "bounds"]
            given = bool(bounds) and not (
                isinstance(bounds[0].value, ast.Constant) and bounds[0].value.value is None
            )
            out.append((first.value, given, f"{path.relative_to(ROOT)}:{node.lineno}"))
    return out


def test_the_scan_finds_the_screen_flags() -> None:
    raised = _raised()
    assert {"DRIVE-CROSS-SLOPE", "SLOPE-GRADE"} <= {c for c, _, _ in raised}
    reg = registry()
    assert not [c for c, _, _ in raised if c not in reg]


def test_bounds_are_given_exactly_for_parametric_types() -> None:
    reg = registry()
    wrong = [
        f"{where} {code}: bounds given={given}, kind={reg[code].kind.value}"
        for code, given, where in _raised()
        if code in reg and given != (reg[code].kind is Kind.parametric)
    ]
    assert not wrong, "\n".join(wrong)
