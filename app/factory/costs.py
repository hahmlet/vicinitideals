"""The Running Costs page's sums: a port of the old page's ``page_calc.js``, line for line.

The Running Costs page (Factory-Sim, DECISIONS P-opex) worked the factory's costs in the
browser from the inputs Factory-Sim built (``factory_sim.costs.page.page_data``: the settings
for the low, likely and high cases, the machines, the building's base load, the plan in force,
and the calculator's own totals for it). That script mirrored Factory-Sim's ``costs/calc.py``;
this module mirrors that script, so the Factory tab gives the same figures to the last bit.

It holds no figure of its own: every number comes from the published inputs. The sums keep the
script's order of operations, and add left to right from zero (``js_sum``), because Python's own
``sum()`` of floats is compensated and would not give the browser's result.

``tests/factory/test_costs_parity.py`` runs the old script under node against this module over
a spread of what-ifs, and checks the plan in force against the calculator's totals.
"""

from __future__ import annotations

import copy
import math
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable

from app.factory.materials import js_number, js_round, js_str

CASES = ("low", "likely", "high")

WAGE_BLOCK = (
    "floor_wages", "staff_pay", "ss_medicare", "oregon_ui", "trimet", "futa_wbf", "paid_leave",
)
LINE_ORDER = (
    *WAGE_BLOCK, "health", "workers_comp", "business_insurance", "electricity",
    "forklift_fuel", "forklift_upkeep", "forklift_battery", "forklift_loan", "saw_loan", "van_loan",
    "van_fuel", "van_running", "heating", "water", "trash",
    "internet", "cleaning", "supplies", "upkeep", "safety", "equipment_tax", "office_services",
    "people_extras",
)


def js_sum(values: Iterable[float]) -> float:
    """``reduce((a, b) => a + b, 0)``: plain left-to-right addition from zero."""
    a: float = 0
    for v in values:
        a = a + v
    return a


def js_div(a: float, b: float) -> float:
    """JavaScript division: a zero divisor gives Infinity or NaN rather than an error."""
    if b == 0:
        if a == 0 or (isinstance(a, float) and math.isnan(a)):
            return math.nan
        neg = (a < 0) != (math.copysign(1.0, b) < 0)
        return -math.inf if neg else math.inf
    return a / b


def js_or0(v: Any) -> float:
    """``Number(v) || 0``."""
    x = js_number(v)
    return 0 if math.isnan(x) or x == 0 else x


def pay_cost(k: dict, per_hour: float, paid_share: float, wc_rate: float, headcount: int) -> dict:
    """One person's wage and every cost on it, a year (``payCost``; calc.pay_cost)."""
    t = k["taxes"]
    hours = k["hours"]["paid"] * paid_share
    wage = per_hour * hours
    lines = {
        "social_security": t["ss_rate"] * min(wage, t["ss_base"]),
        "medicare": t["medicare_rate"] * wage,
        "federal_unemployment": t["futa_rate"] * min(wage, t["futa_base"]),
        "oregon_unemployment": t["ui_rate"] * min(wage, t["ui_base"]),
        "workers_benefit_fund": t["wbf_per_hour"] * hours,
        "paid_leave_oregon": t["paid_leave_rate"] * wage if headcount >= t["paid_leave_from"] else 0,
        "trimet": t["trimet_rate"] * wage,
        "health": k["health_person_year"],
        "workers_comp": wage * wc_rate,
    }
    all_in = wage + js_sum(lines.values())
    worked = hours - k["hours"]["time_off"] * paid_share
    return {
        "per_hour": per_hour, "paid_hours": hours, "wage": wage, **lines, "all_in": all_in,
        "per_paid_hour": js_div(all_in, hours), "per_hour_worked": js_div(all_in, worked),
    }


def floor_rate(k: dict, person: dict) -> float:
    """A floor person's hourly rate (``floorRate``): grade plus steps, or the pay in force."""
    if k.get("pay"):
        return k["pay"][person["grade"]] + js_or0(person.get("extra"))
    rate = k["grades"][person["grade"]]
    if person.get("cert") and person["grade"] == k["steps"]["gantry_grade"]:
        rate += k["steps"]["gantry"]
    if person.get("lead"):
        rate += k["steps"]["lead"]
    return rate + js_or0(person.get("extra"))


def forklift_year(k: dict, hours_year: float, fuel: str) -> dict:
    """One forklift's running cost a year at the given running hours (``forkliftYear``)."""
    f = k["forklift"]
    battery: float = 0
    kwh: float = 0
    if fuel == "propane":
        energy = hours_year * f["propane"]["gallons_per_hour"] * f["propane"]["price_gallon"]
        upkeep = hours_year * f["propane"]["upkeep_per_hour"]
    else:
        e = f["electric"]
        kwh = hours_year * e["kwh_per_running_hour"] / e["charge_efficiency"]
        energy = kwh * k["price_kwh"]
        upkeep = hours_year * e["upkeep_per_hour"]
        battery = e["battery_price"] / e["battery_years"]
    return {
        "fuel": fuel, "hours_year": hours_year, "kwh": kwh, "energy": energy, "upkeep": upkeep,
        "battery_set_aside": battery, "total": energy + upkeep + battery,
    }


def running_costs(data: dict, state: dict, case: str) -> dict:
    """The running costs for one case and one state of the factory (``runningCosts``)."""
    k = data["cases"][case]
    weeks = k["hours"]["weeks"]
    staff_on = [s for s in k["staff"] if state["staff"].get(s["key"]) is not False]
    headcount = len(state["people"]) + len(staff_on)

    people = [
        {**p, **pay_cost(k, floor_rate(k, p), 1, k["wc_floor"], headcount)} for p in state["people"]
    ]
    staff = [
        {**s, "name": s["title"], **pay_cost(k, s["per_hour"], s["paid_share"], s["wc_rate"], headcount)}
        for s in staff_on
    ]
    payroll = people + staff

    def total(field: str, rows: list[dict] | None = None) -> float:
        return js_sum(r[field] for r in (payroll if rows is None else rows))

    machines = []
    for m in data["machines"]:
        mine = state["machines"][m["key"]]
        each = m["hours_per"] == "each"
        kwh_week = (mine["count"] if each else 1) * m["kw"] * mine["hours"] * k["use_factor"]
        if not each and mine["count"] == 0:
            kwh_week = 0
        machines.append({
            "key": m["key"], "label": m["label"], "count": mine["count"], "hours_week": mine["hours"],
            "kwh_week": kwh_week, "dollars_year": kwh_week * weeks * k["price_kwh"],
        })
    b = data["building_kwh"]
    loads = {
        "lighting": b["lighting_week"] * k["use_factor"],
        "break_room": b["break_room_year"] / weeks * k["use_factor"],
        "office": b["office_year"] / weeks * k["use_factor"],
        "water_heater": b["water_heater_week"] * k["use_factor"],
    }
    before = js_sum(m["kwh_week"] for m in machines) + js_sum(loads.values())
    loads["other"] = b["other_share"] * before
    building_kwh_week = js_sum(loads.values())

    fork = state["forklift"]
    each_fork = data["forklift_hours_per"] == "each"
    fork_hours = (fork["count"] if each_fork else 1) * fork["hours"] * weeks
    fork_cost = forklift_year(k, fork_hours, fork["fuel"])
    sw = state["switches"]

    def on(name: str, amount: float) -> float:
        return amount if sw.get(name) else 0

    loans = k.get("loans") or {}
    lines = {
        "floor_wages": total("wage", people),
        "staff_pay": total("wage", staff),
        "ss_medicare": total("social_security") + total("medicare"),
        "oregon_ui": total("oregon_unemployment"),
        "trimet": total("trimet"),
        "futa_wbf": total("federal_unemployment") + total("workers_benefit_fund"),
        "paid_leave": total("paid_leave_oregon"),
        "health": total("health"),
        "workers_comp": total("workers_comp"),
        "business_insurance": k["business_insurance"],
        "electricity": js_sum(m["dollars_year"] for m in machines)
        + building_kwh_week * weeks * k["price_kwh"] + k["electricity_fixed_year"]
        + (fork_cost["energy"] if fork["fuel"] == "electric" else 0),
        "forklift_fuel": fork_cost["energy"] if fork["fuel"] == "propane" else 0,
        "forklift_upkeep": on("forklift_upkeep", fork_cost["upkeep"]),
        "forklift_battery": on("forklift_battery", fork_cost["battery_set_aside"]),
        "forklift_loan": on("forklift_loan", fork["count"] * (loans.get("forklift") or 0)),
        "saw_loan": on(
            "component_saw_loan",
            state["machines"]["component_saw"]["count"] * (loans.get("component_saw") or 0),
        ),
        "van_loan": on("van", k["van"]["loan"]),
        "van_fuel": on("van", k["van"]["fuel"]),
        "van_running": on("van", k["van"]["running"]),
        "heating": k["heating_year"],
        "water": k["water_fixed_year"] + k["water_person_year"] * headcount,
        "trash": k["trash_year"],
        "internet": k["internet_year"],
        "cleaning": k["cleaning_year"],
        "supplies": k["supplies_person_week"] * headcount * weeks + k["supplies_office_year"],
        "upkeep": on("upkeep", k["upkeep_year"]),
        "safety": on("safety", k["safety_person_week"] * headcount * weeks),
        "equipment_tax": on("equipment_tax", k["equipment_tax_year"]),
        "office_services": on(
            "office_services", k["office_fixed_year"] + k["office_person_year"] * headcount
        ),
        "people_extras": on("people_extras", k["people_extras_person_year"] * headcount),
    }
    year = js_sum(lines[key] for key in LINE_ORDER)
    pods_n = js_number(state.get("pods"))
    pods = pods_n if pods_n > 0 else 1
    wages = total("wage")
    people_cost = total("all_in")
    return {
        "case": case, "headcount": headcount, "people": people, "staff": staff,
        "machines": machines, "forklift": fork_cost, "lines": lines,
        "totals": {
            "year": year, "month": year / 12, "week": js_div(year, weeks), "pods_a_week": pods,
            "pod": js_div(js_div(year, weeks), pods), "wages": wages, "people": people_cost,
            "labour_share": js_div(people_cost, year),
            "add_on_share_of_wages": js_div(people_cost - wages, wages),
        },
    }


def likely_range(by_case: dict) -> dict:
    """The fair range (``likelyRange``): the wage block moves together, the rest as a root of squares."""

    def blocks(r: dict) -> list[float]:
        return [
            js_sum(r["lines"][key] for key in WAGE_BLOCK),
            *(r["lines"][key] for key in LINE_ORDER if key not in WAGE_BLOCK),
        ]

    low, likely, high = (blocks(by_case[c]) for c in CASES)
    year = js_sum(likely)

    def gap(a: list[float], b: list[float]) -> float:
        acc: float = 0
        for v, w in zip(a, b):
            d = w - v
            acc = acc + d * d
        return math.sqrt(acc)

    return {"low": year - gap(low, likely), "likely": year, "high": year + gap(likely, high)}


def all_cases(data: dict, state: dict) -> dict:
    cases = {c: running_costs(data, state, c) for c in CASES}
    return {"cases": cases, "range": likely_range(cases)}


def plan_state(data: dict) -> dict:
    """The plan in force as a state the page can change: a deep copy (``planState``)."""
    return copy.deepcopy(data["plan"])


def check_failures(data: dict, plan: dict | None = None) -> list[str]:
    """The cases whose year differs from the calculator's own total by more than $1 (``selfCheck``)."""
    plan = plan or all_cases(data, plan_state(data))
    want = (data.get("check") or {}).get("year") or {}
    bad = []
    for c in CASES:
        got, ref = plan["cases"][c]["totals"]["year"], want.get(c)
        if not isinstance(ref, (int, float)) or isinstance(ref, bool) or not abs(got - ref) <= 1:
            bad.append(c)
    return bad


# --- the page's number formatting --------------------------------------------------------


def to_fixed(v: float, digits: int) -> str:
    """``Number.prototype.toFixed``: the exact value, halves away from zero, no grouping."""
    if math.isnan(v):
        return "NaN"
    if math.isinf(v):
        return "Infinity" if v > 0 else "-Infinity"
    if abs(v) >= 1e21:
        return js_str(float(v))
    q = Decimal(v).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    s = f"{q:.{digits}f}"
    # toFixed writes "-0.00" only for a negative that rounds to zero; Decimal agrees, but
    # JS gives "0.00" for -0 itself.
    if v == 0:
        s = s.lstrip("-")
    return s


def usd(v: float) -> str:
    """``(v < 0 ? "-$" : "$") + Math.abs(Math.round(v)).toLocaleString("en-US")``."""
    sign = "-$" if v < 0 else "$"
    if math.isnan(v):
        return sign + "NaN"
    if math.isinf(v):
        return sign + "∞"
    return sign + f"{abs(int(js_round(v))):,}"


def usd2(v: float) -> str:
    """``"$" + v.toFixed(2)``."""
    return "$" + to_fixed(v, 2)


def pct(v: float) -> str:
    """``(v * 100).toFixed(v < 0.1 ? 1 : 0) + "%"``."""
    return to_fixed(v * 100, 1 if v < 0.1 else 0) + "%"


def num(v: Any) -> str:
    """A number as string concatenation writes it (``"" + v``)."""
    return js_str(v)


def round_str(v: Any, digits: int) -> str:
    """``+Number(v).toFixed(digits)`` written out: rounded, then without trailing zeros."""
    x = js_number(v)
    s = to_fixed(x, digits)
    try:
        return js_str(float(s))
    except ValueError:
        return s


def whole_locale(v: float) -> str:
    """``Math.round(v).toLocaleString("en-US")``."""
    if math.isnan(v):
        return "NaN"
    if math.isinf(v):
        return "∞" if v > 0 else "-∞"
    r = int(js_round(v))
    if r == 0 and math.copysign(1.0, v) < 0:
        return "-0"  # Math.round(-0.4) is -0, which en-US writes with its sign
    return f"{r:,}"
