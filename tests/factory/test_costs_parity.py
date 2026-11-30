"""The Factory tab's running costs are the old page's, to the last bit (DECISIONS O-pages parity proof).

The old Running Costs page, frozen on 2026-11-28 (``tests/fixtures/factory/running-costs-page-
live.html``), carries its own sums (``page_calc.js``, which mirrors Factory-Sim's costs/calc.py)
and the inputs Factory-Sim built for it, with the calculator's own totals. Here:

* the inputs fixture the site loads is the page's own data, and the sums are the page's script;
* the plan in force, worked by ``app.factory.costs``, meets the calculator's totals (the old
  page's self-check), case by case and line by line;
* over a seeded spread of what-ifs (crew removed, added and regraded, steps and extras, staff
  off, forklift count, fuel and hours, machine counts and hours, every switch, pods a week, and
  edge cases such as an empty payroll), every line, every person's and machine's figures, the
  forklift, the totals and the fair range agree exactly with the old script run under node;
* the page's what-if chips (``changesList``) and its money and share formatting, taken from the
  old page's own script, read the same.

Needs node on the PATH for the node comparisons; those skip without it.
"""

from __future__ import annotations

import copy
import json
import math
import random
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from app.factory import costs as rc
from app.factory.costs_view import Whatif, changes_list, page

pytestmark = pytest.mark.unit

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "factory"
LIVE = FIX / "running-costs-page-live.html"
INPUTS = FIX / "running-costs-inputs.json"
NODE = shutil.which("node")
CASES_N = 400


def _live() -> str:
    return LIVE.read_text(encoding="utf-8").replace("\r\n", "\n")


def _scripts() -> tuple[str, str]:
    calc, ui = re.findall(r"<script>(.*?)</script>", _live(), re.S)
    return calc.replace("<\\/", "</"), ui.replace("<\\/", "</")


def _data() -> dict:
    return json.loads(INPUTS.read_text(encoding="utf-8"))


def _finite_or_none(x: Any) -> Any:
    """Python's result in JSON.stringify's terms: NaN and Infinity become null."""
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if isinstance(x, dict):
        return {k: _finite_or_none(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_finite_or_none(v) for v in x]
    return x


class Diff:
    def __init__(self) -> None:
        self.largest = 0.0
        self.where: list[str] = []
        self.numbers = 0

    def walk(self, a: Any, b: Any, path: str) -> None:
        if isinstance(a, bool) or isinstance(b, bool):
            if a != b:
                self.where.append(f"{path}: {a!r} != {b!r}")
            return
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            self.numbers += 1
            d = abs(a - b)
            self.largest = max(self.largest, d)
            if a != b:
                self.where.append(f"{path}: {a!r} != {b!r}")
            return
        if isinstance(a, dict) and isinstance(b, dict):
            if set(a) != set(b):
                self.where.append(f"{path}: keys {sorted(set(a) ^ set(b))}")
            for k in a.keys() & b.keys():
                self.walk(a[k], b[k], f"{path}.{k}")
            return
        if isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                self.where.append(f"{path}: length {len(a)} != {len(b)}")
            for i, (x, y) in enumerate(zip(a, b)):
                self.walk(x, y, f"{path}[{i}]")
            return
        if a != b:
            self.where.append(f"{path}: {a!r} != {b!r}")


# --- the what-ifs ---------------------------------------------------------------------------


def whatifs(data: dict, n: int = CASES_N, seed: int = 20261128) -> list[dict]:
    """The plan, hand-picked edge cases, then ``n`` seeded random states."""
    rnd = random.Random(seed)
    plan = data["plan"]
    grades = list(data["grade_labels"])
    out = [copy.deepcopy(plan)]

    def edit(fn) -> None:
        s = copy.deepcopy(plan)
        fn(s)
        out.append(s)

    edit(lambda s: s.update(people=[]))
    edit(lambda s: s.update(people=[], staff={k: False for k in s["staff"]}))  # no wages at all
    edit(lambda s: s["forklift"].update(fuel="propane"))
    edit(lambda s: s["forklift"].update(count=0))
    edit(lambda s: s["forklift"].update(count=3, hours=0))
    edit(lambda s: s.update(switches={k: False for k in s["switches"]}))
    edit(lambda s: s.update(pods=22 / 24))
    edit(lambda s: s.update(pods=0.1))
    edit(lambda s: [m.update(count=0) for m in s["machines"].values()])
    # 25 or more on the payroll brings in Paid Leave Oregon
    edit(lambda s: s["people"].extend(
        {"name": f"New {i}", "where": "Added on this page", "grade": grades[i % len(grades)],
         "cert": i % 2 == 0, "lead": i % 3 == 0, "extra": 0} for i in range(1, 20)))
    edit(lambda s: s["people"][0].update(extra=1e6))  # pay over the Social Security base

    for _ in range(n):
        s = copy.deepcopy(plan)
        people = [p for p in s["people"] if rnd.random() > 0.2]
        for p in people:
            if rnd.random() < 0.3:
                p["grade"] = rnd.choice(grades)
            if rnd.random() < 0.2:
                p["cert"] = not p["cert"]
            if rnd.random() < 0.2:
                p["lead"] = not p["lead"]
            if rnd.random() < 0.2:
                p["extra"] = rnd.choice([0, 0.25, 1.5, 2.75, -1, 3.1, 10])
        for i in range(rnd.randint(0, 6)):
            people.append({"name": f"New {i + 1}", "where": "Added on this page",
                           "grade": rnd.choice(grades), "cert": False, "lead": False, "extra": 0})
        rnd.shuffle(people)
        s["people"] = people
        s["staff"] = {k: rnd.random() > 0.25 for k in s["staff"]}
        s["forklift"] = {"count": rnd.randint(0, 3), "fuel": rnd.choice(["propane", "electric"]),
                         "hours": rnd.choice([0, 5, 12.5, 15, 22, 40, rnd.uniform(0, 60)])}
        for m in data["machines"]:
            mine = s["machines"][m["key"]]
            if rnd.random() < 0.4:
                mine["count"] = rnd.randint(0, 4)
            if rnd.random() < 0.4 and not m["follows"]:
                mine["hours"] = rnd.choice([0, 2.5, 7, 10, 19.5, rnd.uniform(0, 40)])
                for f in data["machines"]:
                    if f["follows"] == m["key"]:
                        s["machines"][f["key"]]["hours"] = mine["hours"]
        s["switches"] = {k: rnd.random() > 0.3 for k in s["switches"]}
        s["pods"] = rnd.choice([1, 24 / 24, 22 / 24, 20 / 24, 18 / 24, 0.1, 1.5, 2, rnd.uniform(0.1, 3)])
        out.append(s)
    return out


def _node(script: str) -> Any:
    run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert run.returncode == 0, run.stderr[-2000:]
    return json.loads(run.stdout)


# --- the inputs are the old page's ----------------------------------------------------------


def test_inputs_fixture_is_the_old_pages_own_data():
    _calc, ui = _scripts()
    m = re.search(r"const DATA = (\{.*?\});\n", ui, re.S)
    assert m, "the frozen page carries its data as const DATA"
    assert json.loads(m.group(1)) == _data()


def test_plan_meets_the_calculators_totals_line_by_line():
    """The old page's self-check: the plan in force against costs/calc.py's own figures."""
    data = _data()
    plan = rc.all_cases(data, rc.plan_state(data))
    largest = 0.0
    for c in rc.CASES:
        got = plan["cases"][c]
        largest = max(largest, abs(got["totals"]["year"] - data["check"]["year"][c]))
        for key, want in data["check"]["lines"][c].items():
            largest = max(largest, abs(got["lines"][key] - want))
        assert set(data["check"]["lines"][c]) == set(rc.LINE_ORDER)
    for side in ("low", "likely", "high"):
        largest = max(largest, abs(plan["range"][side] - data["check"]["range"][side]))
    assert rc.check_failures(data, plan) == []
    # the calculator rounds nothing either; the two agree to float noise
    assert largest < 1e-6, largest
    print(f"plan against calc.py: 3 cases x {len(rc.LINE_ORDER)} lines + totals + range, largest diff {largest!r}")
    assert plan["cases"]["likely"]["totals"]["year"] == pytest.approx(875483.6645571203, abs=1e-6)


def test_a_wrong_calculator_total_is_caught():
    data = _data()
    data["check"]["year"]["high"] += 2
    assert rc.check_failures(data) == ["high"]
    html = page(data, Whatif.plan(data))["selfcheck"]
    assert "disagree with the factory's calculator (high case)" in html


# --- against the old script under node -------------------------------------------------------


@pytest.mark.skipif(NODE is None, reason="node is not on the PATH")
def test_sums_match_the_old_script_over_a_spread_of_whatifs(tmp_path: Path):
    calc, _ui = _scripts()
    data = _data()
    states = whatifs(data)
    js = tmp_path / "page_calc.js"
    js.write_text(calc, encoding="utf-8")
    inp = tmp_path / "in.json"
    inp.write_text(json.dumps({"data": data, "states": states}), encoding="utf-8")
    got_js = _node(
        f"const RC = require({json.dumps(str(js))}); const fs = require('fs');"
        f"const I = JSON.parse(fs.readFileSync({json.dumps(str(inp))}, 'utf8'));"
        "const out = I.states.map(s => RC.allCases(I.data, s));"
        "out.push(RC.planState(I.data));"
        "out.push(['low','likely','high'].map(c => [0, 900, 2040.5, 5000].map(h =>"
        "  ['electric','propane'].map(f => RC.forkliftYear(I.data.cases[c], h, f)))));"
        "process.stdout.write(JSON.stringify(out));"
    )
    ours = [rc.all_cases(data, copy.deepcopy(s)) for s in states]
    ours.append(rc.plan_state(data))
    ours.append([[[rc.forklift_year(data["cases"][c], h, f) for f in ("electric", "propane")]
                  for h in (0, 900, 2040.5, 5000)] for c in rc.CASES])
    diff = Diff()
    diff.walk(_finite_or_none(ours), got_js, "out")
    print(f"what-if cases {len(states)}, numbers compared {diff.numbers}, largest difference {diff.largest!r}")
    assert diff.where == [], diff.where[:20]
    assert diff.largest == 0.0
    assert len(states) >= CASES_N + 10 and diff.numbers > 100_000


@pytest.mark.skipif(NODE is None, reason="node is not on the PATH")
def test_a_changed_sum_would_be_caught(tmp_path: Path):
    """The comparison can fail: one cent on one line in the old script shows up."""
    calc, _ui = _scripts()
    data = _data()
    bent = calc.replace("trash: k.trash_year,", "trash: k.trash_year + 0.01,")
    assert bent != calc
    js = tmp_path / "bent.js"
    js.write_text(bent, encoding="utf-8")
    inp = tmp_path / "in.json"
    inp.write_text(json.dumps({"data": data, "states": whatifs(data, n=5)}), encoding="utf-8")
    got_js = _node(
        f"const RC = require({json.dumps(str(js))}); const fs = require('fs');"
        f"const I = JSON.parse(fs.readFileSync({json.dumps(str(inp))}, 'utf8'));"
        "process.stdout.write(JSON.stringify(I.states.map(s => RC.allCases(I.data, s))));"
    )
    ours = [rc.all_cases(data, s) for s in whatifs(data, n=5)]
    diff = Diff()
    diff.walk(_finite_or_none(ours), got_js, "out")
    assert diff.where and any(".lines.trash" in w for w in diff.where)


def _ui_snippets() -> str:
    """The old page's formatters, line table and changesList, cut from its own script."""
    _calc, ui = _scripts()
    head = ui[ui.index("  const esc ="): ui.index("  let state = ")]
    head = head.replace("const usd =", "usd =").replace("const usd2 =", "usd2 =").replace("const pct =", "pct =")
    fn = ui[ui.index("  function changesList()"): ui.index("  function deltaHtml(")]
    return "let DATA, state, usd, usd2, pct;\n" + head + fn


@pytest.mark.skipif(NODE is None, reason="node is not on the PATH")
def test_changes_and_formatting_read_as_the_old_page(tmp_path: Path):
    data = _data()
    states = whatifs(data, n=150)
    values = [0, -0.0, 0.4, 0.5, 1.5, 2.5, -0.4, -0.5, -2.5, -1234.5, 999.5, 1e6 + 0.5, 875483.6645571203,
              12345678.49, 0.004999, 0.005, 0.0995, 0.1, 0.0999999, 0.125, 1.005, 2.675, 27.0, 49.115,
              0.3333333, 0.6666666, 22 / 24, 1 / 3, 123.456, -7.125, 0.045, 0.055]
    inp = tmp_path / "in.json"
    inp.write_text(json.dumps({"data": data, "states": states, "values": values}), encoding="utf-8")
    got_js = _node(
        _ui_snippets()
        + f"const fs = require('fs'); const I = JSON.parse(fs.readFileSync({json.dumps(str(inp))}, 'utf8'));"
        "DATA = I.data; const out = {changes: I.states.map(s => { state = s; return changesList(); }),"
        " usd: I.values.map(v => usd(v)), usd2: I.values.map(v => usd2(v)), pct: I.values.map(v => pct(v)),"
        " round2: I.values.map(v => String(+Number(v).toFixed(2))), round3: I.values.map(v => String(+Number(v).toFixed(3))),"
        " whole: I.values.map(v => Math.round(v).toLocaleString('en-US'))};"
        "process.stdout.write(JSON.stringify(out));"
    )
    ours = {
        "changes": [changes_list(data, s) for s in states],
        "usd": [rc.usd(v) for v in values], "usd2": [rc.usd2(v) for v in values],
        "pct": [rc.pct(v) for v in values],
        "round2": [rc.round_str(v, 2) for v in values], "round3": [rc.round_str(v, 3) for v in values],
        "whole": [rc.whole_locale(v) for v in values],
    }
    for k in ours:
        assert ours[k] == got_js[k], k
    assert sum(1 for c in got_js["changes"] if c) > 100
