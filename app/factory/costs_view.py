"""What the Running Costs page drew, as data for the Factory tab's template, and its what-ifs.

The old page (Factory-Sim ``costs/page.html``) kept one what-if state in the browser -- the crew,
the staff, the forklift, the machines, the switches on the optional lines and the pods a week --
plus the case on view and how many people had been added. Nothing was saved. Here the same state
rides in the page as JSON (``#rc-state``) and comes back with every HTMX swap; the server applies
the one change the click or field made (``apply``) and renders the page again (``page``). Nothing
is written anywhere, so anyone who may see the tab may try what-ifs, as on the old page.

Every label, note and sentence below is the old page's own text; every figure is worked by
``app.factory.costs`` from the published inputs.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

from app.factory import costs as rc
from app.factory.costs import num, pct, round_str, usd, usd2, whole_locale

CASE_LABELS = {"low": "Low", "likely": "Likely", "high": "High"}

GROUPS = (
    ("people", "People: pay, payroll taxes, health plan, workers' compensation"),
    ("insurance", "Business insurance"),
    ("energy", "Energy and fuel"),
    ("building", "Building bills"),
    ("equipment", "Equipment upkeep and tax"),
    ("services", "Supplies and services"),
)
GROUP_SHORT = {
    "people": "People", "insurance": "Insurance", "energy": "Energy and fuel",
    "building": "Building bills", "equipment": "Equipment", "services": "Supplies, services",
}
# key: (group, label, tags, note, switch)
LINES: dict[str, tuple[str, str, str, str, str | None]] = {
    "floor_wages": ("people", "Floor wages", "[Steph]", "Your pay: builders $27, loader-operators $30, QC and working lead $45 an hour, about 20% over the Portland median.", None),
    "staff_pay": ("people", "Plant manager and swing person pay", "[agency] [est] [Steph]", "Plant manager between a production supervisor's and a production manager's published pay; the swing person at $30.", None),
    "ss_medicare": ("people", "Social Security and Medicare", "[code]", "The employer's share.", None),
    "oregon_ui": ("people", "Oregon unemployment tax", "[agency]", "The new-employer rate, on each person's pay up to the state's limit.", None),
    "trimet": ("people", "TriMet payroll tax", "[agency]", "Applies if the factory is inside the TriMet district.", None),
    "futa_wbf": ("people", "Federal unemployment and Workers' Benefit Fund", "[agency]", "", None),
    "paid_leave": ("people", "Paid Leave Oregon", "[agency]", "Nothing under 25 people on the payroll; a share of pay from 25.", None),
    "health": ("people", "Health plan, the company's 75%", "[Steph] [est]", "Your 75% share; the premium is an estimate, and everyone is taken to enrol.", None),
    "workers_comp": ("people", "Workers' compensation", "[agency] [est]", "Published Oregon rates; which class a panel plant falls in is not confirmed.", None),
    "business_insurance": ("insurance", "Liability, equipment cover, umbrella", "[est]", "The weakest line: no published figure for a plant like this.", None),
    "electricity": ("energy", "Electricity: machines, lights, base load", "[vendor] [est]", "The utility's published rate; running hours and add-on charges are estimates.", None),
    "forklift_fuel": ("energy", "Forklift propane", "[est]", "Zero when the forklift is electric; its charging is in the electricity line.", None),
    "forklift_loan": ("equipment", "Forklift loan payment", "[vendor] [Steph] [est]", "An electric side-loader, used, 20% down over five years, as the van; one payment for each forklift.", "forklift_loan"),
    "saw_loan": ("equipment", "Component saw loan payment", "[Steph]", "20% down over five years; the MatchPoint Blade II at $110,000, your figure.", "component_saw_loan"),
    "van_loan": ("equipment", "Van loan payment", "[vendor] [est]", "A recent used gas panel van, 20% down; the payment runs for the five-year loan only.", "van"),
    "van_fuel": ("energy", "Van gas", "[Steph] [est]", "About 50 miles a working day.", "van"),
    "van_running": ("equipment", "Van insurance, registration, upkeep", "[survey] [est]", "Commercial van insurance, Oregon plates, tyres and servicing.", "van"),
    "heating": ("energy", "Heating, gas", "[est]", "A tall building whose doors open for every trailer.", None),
    "water": ("building", "Water and sewer", "[calc]", "A fixed part plus a part for each person.", None),
    "trash": ("building", "Trash", "[est]", "Offcut and sawdust volume is not sized yet.", None),
    "internet": ("building", "Internet", "[vendor]", "", None),
    "cleaning": ("building", "Break-room cleaning service", "[est]", "Break room and restrooms; the crew cleans the floor and machines in paid time.", None),
    "forklift_upkeep": ("equipment", "Forklift upkeep", "[vendor]", "By the running hour.", "forklift_upkeep"),
    "forklift_battery": ("equipment", "Forklift battery set-aside", "[est]", "Electric only: a replacement battery spread over its life.", "forklift_battery"),
    "upkeep": ("equipment", "Upkeep and wear parts", "[est]", "Blades, nailer and compressor service, gantry and sling inspections, repairs.", "upkeep"),
    "equipment_tax": ("equipment", "Tax on business equipment", "[est]", "The county's tax on equipment; the rule and rate are not yet read.", "equipment_tax"),
    "supplies": ("services", "Break-room and office supplies", "[est]", "So much a person a week, plus the office.", None),
    "safety": ("services", "Safety supplies", "[est]", "Gloves, ear plugs, dust masks, glasses.", "safety"),
    "office_services": ("services", "Payroll, bookkeeping, phones, software", "[est]", "", "office_services"),
    "people_extras": ("services", "Training, certificates, hiring", "[est]", "Certificates and renewals, and replacing a share of the crew each year.", "people_extras"),
}

MAX_PEOPLE = 200
_NAME = 80
_FLOAT = re.compile(r"^[\t\n\v\f\r  ﻿]*([+-]?(?:Infinity|\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?))")


def parse_float(raw: Any) -> float:
    """``parseFloat``: the longest number at the start of the text, else NaN."""
    m = _FLOAT.match("" if raw is None else str(raw))
    if not m:
        return math.nan
    return float(m.group(1).replace("Infinity", "inf"))


def number(raw: Any, floor: float) -> float | None:
    """The page's ``number(el, floor)``: a finite number, at least ``floor``, or None."""
    v = parse_float(raw)
    return max(floor, v) if math.isfinite(v) else None


# --- the what-if state ----------------------------------------------------------------------


class Whatif:
    """The page's ``state``, ``view`` and ``added``."""

    def __init__(self, state: dict, view: str = "likely", added: int = 0, add_grade: str = "") -> None:
        self.state = state
        self.view = view if view in rc.CASES else "likely"
        self.added = added
        #: The grade the "Add a person as" list shows; it keeps its choice across a redraw.
        self.add_grade = add_grade

    @classmethod
    def plan(cls, data: dict) -> Whatif:
        return cls(rc.plan_state(data))

    @classmethod
    def read(cls, data: dict, form: Any) -> Whatif:
        """The state a request carries; the plan in force when it is missing or does not fit."""
        view = str(form.get("view") or "likely")
        try:
            added = max(0, min(10_000, int(str(form.get("added") or "0"))))
        except ValueError:
            added = 0
        add_grade = str(form.get("add_grade") or "")
        if add_grade not in data["grade_labels"]:
            add_grade = ""
        raw = form.get("state")
        state = None
        if raw:
            try:
                state = _clean(data, json.loads(str(raw)))
            except (ValueError, TypeError, KeyError, AttributeError):
                state = None
        if state is None:
            return cls(rc.plan_state(data), view, 0, add_grade)
        return cls(state, view, added, add_grade)

    def json(self) -> str:
        return json.dumps(self.state, separators=(",", ":"))


def _finite(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _clean(data: dict, s: Any) -> dict | None:
    """A state from the browser, checked against the inputs' own shape; None when it does not fit."""
    plan = data["plan"]
    if not isinstance(s, dict) or not isinstance(s.get("people"), list) or len(s["people"]) > MAX_PEOPLE:
        return None
    grades = data["grade_labels"]
    people = []
    for p in s["people"]:
        if not isinstance(p, dict) or p.get("grade") not in grades:
            return None
        extra = p.get("extra", 0)
        if not (_finite(extra) or extra in (math.inf, -math.inf)):
            return None
        people.append({
            "name": str(p.get("name") or "")[:_NAME], "where": str(p.get("where") or "")[:_NAME],
            "grade": p["grade"], "cert": p.get("cert") is True, "lead": p.get("lead") is True,
            "extra": extra,
        })
    staff_in = s.get("staff") if isinstance(s.get("staff"), dict) else {}
    staff = {key: staff_in.get(key) is not False for key in plan["staff"]}
    machines_in = s.get("machines") if isinstance(s.get("machines"), dict) else {}
    machines = {}
    for key, was in plan["machines"].items():
        m = machines_in.get(key)
        if not isinstance(m, dict) or not _finite(m.get("count")) or not _finite(m.get("hours")):
            return None
        if m["count"] < 0 or m["hours"] < 0 or m["count"] != int(m["count"]):
            return None
        machines[key] = {"count": int(m["count"]), "hours": m["hours"]}
    f = s.get("forklift")
    if not isinstance(f, dict) or f.get("fuel") not in ("propane", "electric"):
        return None
    if not _finite(f.get("count")) or f["count"] < 0 or f["count"] != int(f["count"]):
        return None
    if not _finite(f.get("hours")) or f["hours"] < 0:
        return None
    sw_in = s.get("switches") if isinstance(s.get("switches"), dict) else {}
    switches = {key: sw_in.get(key, on) is True for key, on in plan["switches"].items()}
    pods = s.get("pods")
    if not _finite(pods):
        return None
    return {
        "people": people, "staff": staff, "machines": machines,
        "forklift": {"count": int(f["count"]), "fuel": f["fuel"], "hours": f["hours"]},
        "switches": switches, "pods": pods,
    }


def apply(data: dict, w: Whatif, form: Any) -> None:
    """One change, as the old page's change and click handlers made it."""
    act = str(form.get("act") or "")
    value = form.get("value")
    st = w.state
    if act == "person":
        try:
            i = int(str(form.get("i")))
        except ValueError:
            return
        if not 0 <= i < len(st["people"]):
            return
        p, field = st["people"][i], form.get("field")
        if field == "grade":
            if value in data["grade_labels"]:
                p["grade"] = value
        elif field == "extra":
            v = parse_float(value)
            p["extra"] = 0 if math.isnan(v) or v == 0 else v
        elif field in ("cert", "lead"):
            p[field] = value is not None
    elif act == "staff":
        key = form.get("key")
        if key in st["staff"]:
            st["staff"][key] = value is not None
    elif act == "fork_fuel":
        if value in ("propane", "electric"):
            st["forklift"]["fuel"] = value
    elif act == "fork_hours":
        v = number(value, 0)
        if v is not None:
            st["forklift"]["hours"] = v
    elif act == "machine_hours":
        key = form.get("key")
        v = number(value, 0)
        if key in st["machines"] and v is not None:
            st["machines"][key]["hours"] = v
            for m in data["machines"]:
                if m.get("follows") == key:
                    st["machines"][m["key"]]["hours"] = v
    elif act == "switch":
        key = form.get("key")
        if key in st["switches"]:
            st["switches"][key] = value is not None
    elif act == "pods":
        v = number(value, 0.1)
        if v is not None:
            st["pods"] = v
    elif act == "case":
        if form.get("case") in rc.CASES:
            w.view = str(form.get("case"))
    elif act == "remove":
        try:
            i = int(str(form.get("i")))
        except ValueError:
            return
        if 0 <= i < len(st["people"]):
            st["people"].pop(i)
    elif act == "add":
        grade = form.get("add_grade")
        if grade in data["grade_labels"] and len(st["people"]) < MAX_PEOPLE:
            w.added += 1
            st["people"].append({
                "name": f"New {w.added}", "where": "Added on this page", "grade": grade,
                "cert": False, "lead": False, "extra": 0,
            })
    elif act == "fork_count":
        st["forklift"]["count"] = max(0, st["forklift"]["count"] + _by(form))
    elif act == "count":
        key = form.get("key")
        if key in st["machines"]:
            st["machines"][key]["count"] = max(0, st["machines"][key]["count"] + _by(form))
    elif act == "pods_chip":
        try:
            n = int(str(form.get("n")))
        except ValueError:
            return
        if n in (24, 22, 20, 18):
            st["pods"] = n / 24
    elif act == "reset":
        w.state = rc.plan_state(data)
        w.added = 0


def _by(form: Any) -> int:
    return -1 if str(form.get("by")) == "-1" else 1 if str(form.get("by")) == "1" else 0


# --- what the page draws --------------------------------------------------------------------


def changes_list(data: dict, st: dict) -> list[str]:
    """The what-if chips (``changesList``)."""
    out: list[str] = []
    labels = data["grade_labels"]
    before = {p["name"]: p for p in data["plan"]["people"]}
    now: dict[str, dict] = {}
    for p in st["people"]:
        now[p["name"]] = p  # a Map keeps the last person of a name, in first-seen order
    for name in before:
        if name not in now:
            out.append("Removed " + name)
    for name, p in now.items():
        was = before.get(name)
        if was is None:
            out.append("Added " + name + ", " + labels[p["grade"]].lower())
            continue
        if was["grade"] != p["grade"]:
            out.append(name + " now " + labels[p["grade"]].lower())
        if was["lead"] != p["lead"]:
            out.append(name + (" made working lead" if p["lead"] else " no longer lead"))
        if was["cert"] != p["cert"]:
            out.append(name + (" gains" if p["cert"] else " loses") + " the gantry certificate")
        if _num_ne(was.get("extra"), p.get("extra")):
            out.append(name + " extra " + usd2(rc.js_or0(p.get("extra"))) + " an hour")
    for key in data["plan"]["staff"]:
        if st["staff"].get(key) is False:
            title = next(s["title"] for s in data["cases"]["likely"]["staff"] if s["key"] == key)
            out.append("No " + title.lower())
    f, f0 = st["forklift"], data["plan"]["forklift"]
    if f["count"] != f0["count"]:
        out.append("Forklifts " + num(f0["count"]) + " to " + num(f["count"]))
    if f["fuel"] != f0["fuel"]:
        out.append("Forklift " + f["fuel"])
    if f["hours"] != f0["hours"]:
        out.append("Forklift " + num(f["hours"]) + " hours a week")
    for m in data["machines"]:
        a, b = st["machines"][m["key"]], data["plan"]["machines"][m["key"]]
        if a["count"] != b["count"]:
            out.append(m["label"] + " " + num(b["count"]) + " to " + num(a["count"]))
        if a["hours"] != b["hours"] and not m.get("follows"):
            out.append(m["label"] + " " + num(a["hours"]) + " hours a week")
    for key, on in st["switches"].items():
        if on != data["plan"]["switches"].get(key):
            if key == "van":
                label = "The van"
            elif key == "forklift_loan":
                label = "The forklift loan"
            elif key == "component_saw_loan":
                label = "The saw loan"
            else:
                label = next(v[1] for v in LINES.values() if v[4] == key)
            out.append(label + (" counted" if on else " left out"))
    return out


def _num_ne(a: Any, b: Any) -> bool:
    x, y = rc.js_number(a), rc.js_number(b)
    return not (x == y)  # NaN differs from itself, as with !==


def _delta(now: float, was: float, unit: str = "") -> dict | None:
    """``deltaHtml``: None for the empty span, else its class and text."""
    d = now - was
    if abs(d) < 0.5:
        return None
    return {"cls": "more" if d > 0 else "less",
            "text": ("+" if d > 0 else "") + usd(d).replace("-$", "−$") + " against the plan" + unit}


def _group_total(res: dict, g: str) -> float:
    return rc.js_sum(res["lines"][key] for key in rc.LINE_ORDER if LINES[key][0] == g)


def page(data: dict, w: Whatif, plan: dict | None = None) -> dict[str, Any]:
    """Everything the workspace template draws, for this state and the case on view."""
    plan = plan or rc.all_cases(data, rc.plan_state(data))
    st, view = w.state, w.view
    every = rc.all_cases(data, st)
    r, p = every["cases"][view], plan["cases"][view]
    k = data["cases"][view]
    weeks = k["hours"]["weeks"]

    # totals
    figures = [
        ("A week", r["totals"]["week"], p["totals"]["week"], True),
        ("A pod, at " + round_str(r["totals"]["pods_a_week"], 2) + " a week", r["totals"]["pod"], p["totals"]["pod"], False),
        ("A month", r["totals"]["month"], p["totals"]["month"], False),
        ("A year", r["totals"]["year"], p["totals"]["year"], False),
    ]
    figures_out = [
        {"what": what, "amount": usd(now), "delta": _delta(now, was), "lead": lead}
        for what, now, was, lead in figures
    ]
    notes = [
        "View: " + CASE_LABELS[view].lower(),
        "Fair range a year: " + usd(every["range"]["low"]) + " to " + usd(every["range"]["high"]),
        num(r["headcount"]) + " on the payroll; people are " + pct(r["totals"]["labour_share"]) + " of the cost",
        "Costs on top of pay: " + pct(r["totals"]["add_on_share_of_wages"]) + " of wages",
    ]
    changes = changes_list(data, st)
    if rc.js_number(st["pods"]) != rc.js_number(data["plan"]["pods"]):
        changes.append("Pods a week " + num(data["plan"]["pods"]) + " to " + round_str(st["pods"], 2))

    # crew
    before = {x["name"]: x for x in data["plan"]["people"]}

    def grade_options(chosen: str) -> list[dict]:
        return [
            {"value": g, "label": label + " " + usd2(k["pay"][g] if k.get("pay") else k["grades"][g]),
             "selected": g == chosen}
            for g, label in data["grade_labels"].items()
        ]

    people = []
    for i, x in enumerate(r["people"]):
        was = before.get(x["name"])
        changed = (
            was is None or was["grade"] != x["grade"] or was["lead"] != x["lead"]
            or was["cert"] != x["cert"] or _num_ne(was.get("extra"), x.get("extra"))
        )
        if k.get("pay"):
            cert_note, cert_muted = "(inside your pay)", True
            lead_note, lead_muted = "(inside the $45)", True
        else:
            works = x["grade"] == k["steps"]["gantry_grade"]
            cert_note = "+" + usd2(k["steps"]["gantry"]) if works else "(no step in this grade)"
            cert_muted = not works
            lead_note, lead_muted = "+" + usd2(k["steps"]["lead"]), False
        people.append({
            "i": i, "name": x["name"], "where": x["where"], "changed": changed,
            "all_in": usd(x["all_in"]), "per_hour": usd2(x["per_hour"]),
            "per_hour_worked": usd2(x["per_hour_worked"]), "grades": grade_options(x["grade"]),
            "cert": bool(x["cert"]), "lead": bool(x["lead"]), "extra": num(rc.js_or0(x.get("extra"))),
            "cert_note": cert_note, "cert_muted": cert_muted, "lead_note": lead_note, "lead_muted": lead_muted,
        })
    staff = []
    for s in k["staff"]:
        on = st["staff"].get(s["key"]) is not False
        row = next((y for y in r["staff"] if y["key"] == s["key"]), None)
        staff.append({
            "key": s["key"], "title": s["title"], "on": on,
            "all_in": usd(row["all_in"]) if on and row else "", "per_hour": usd2(row["per_hour"]) if on and row else "",
        })
    crew_count = (
        num(len(r["people"])) + " on the floor, " + num(r["headcount"]) + " on the payroll (plan: "
        + num(len(data["plan"]["people"])) + " on the floor)"
    )

    # forklift
    f = st["forklift"]
    c = r["forklift"]
    if f["count"] == 0:
        fork_note = "No forklift: nothing counted."
    else:
        fork_note = (
            "In all a year: " + ("propane " if f["fuel"] == "propane" else "charging ") + usd(c["energy"])
            + ", upkeep " + usd(c["upkeep"])
            + (", battery set-aside " + usd(c["battery_set_aside"])
               + ("" if st["switches"].get("forklift_battery") else " (not in the total; switch it on in the table)")
               if f["fuel"] == "electric" else "")
            + ". The hours are an estimate until the simulated week feeds them in."
        )

    # machines
    labels = {m["key"]: m["label"] for m in data["machines"]}
    machines = []
    for i, m in enumerate(r["machines"]):
        meta = data["machines"][i]
        machines.append({
            "key": m["key"], "label": m["label"], "count": num(m["count"]), "hours": num(m["hours_week"]),
            "follows": labels[meta["follows"]].lower() if meta.get("follows") else None,
            "shared": meta["hours_per"] == "all", "dollars": usd(m["dollars_year"]),
        })

    # where the money goes
    totals_g = [_group_total(r, g) for g, _ in GROUPS]
    top = max(totals_g)
    year = r["totals"]["year"]
    bars = []
    for (g, _), v in zip(GROUPS, totals_g):
        bars.append({
            "label": GROUP_SHORT[g], "value": usd(v), "share": pct(rc.js_div(v, year)),
            "width": rc.to_fixed(rc.js_div(v, top) * 100, 2),
            "tip": GROUP_SHORT[g] + ": " + usd(v) + " a year, " + usd(rc.js_div(v, weeks)) + " a week, "
            + pct(rc.js_div(v, year)) + " of the total",
        })
    groups = []
    for (g, title), now in zip(GROUPS, totals_g):
        rows = []
        for key in (x for x in rc.LINE_ORDER if LINES[x][0] == g):
            _g, named, tag, note, sw = LINES[key]
            label = (r["staff"][0]["title"] + " pay" if len(r["staff"]) == 1 else named) if key == "staff_pay" else named
            v, was = r["lines"][key], p["lines"][key]
            if key == "forklift_battery" and f["fuel"] != "electric" and not st["switches"].get("forklift_battery"):
                continue
            change = None
            if abs(v - was) >= 0.5:
                change = {"cls": "more" if v > was else "less",
                          "text": ("+" if v > was else "−") + usd(abs(v - was))}
            rows.append({
                "key": key, "label": label, "tag": tag, "note": note, "switch": sw,
                "on": bool(st["switches"].get(sw)) if sw else True, "off": bool(sw) and not st["switches"].get(sw),
                "year": usd(v), "week": usd(rc.js_div(v, weeks)), "change": change,
            })
        groups.append({"title": title, "year": usd(now), "week": usd(rc.js_div(now, weeks)), "rows": rows})

    # forklift: electric against propane
    compare = []
    for hours, title in ((f["hours"] * weeks, "At this page's hours"),
                         (k["forklift"]["comparison_hours_year"], "If it ran more")):
        e = rc.forklift_year(k, hours, "electric")
        pr = rc.forklift_year(k, hours, "propane")
        top_f = max(e["total"], pr["total"]) or 1
        compare.append({
            "title": title + ": " + whole_locale(hours) + " running hours a year",
            "rows": [
                {"name": name, "width": rc.to_fixed(rc.js_div(x["total"], top_f) * 100, 2),
                 "energy": usd(x["energy"]), "upkeep": usd(x["upkeep"]),
                 "battery": usd(x["battery_set_aside"]) if x["battery_set_aside"] else "–",
                 "total": usd(x["total"])}
                for name, x in (("Electric", e), ("Propane", pr))
            ],
        })

    bad = rc.check_failures(data, plan)
    return {
        "view": view, "cases": [(c, CASE_LABELS[c]) for c in rc.CASES],
        "selfcheck": (
            "The sums on this page disagree with the factory's calculator (" + ", ".join(bad)
            + " case). Do not use these figures; tell Claude."
        ) if bad else "",
        "figures": figures_out, "notes": notes, "changes": changes,
        "people": people, "staff": staff, "crew_count": crew_count,
        "add_grades": grade_options(w.add_grade or "assembler"),
        "fork": {"count": num(f["count"]), "fuel": f["fuel"], "hours": num(f["hours"])},
        "fork_note": fork_note, "machines": machines,
        "pods": round_str(st["pods"], 3), "pod_chips": (24, 22, 20, 18),
        "bars": bars, "groups": groups, "total_year": usd(year), "total_week": usd(r["totals"]["week"]),
        "compare": compare, "state_json": w.json(), "added": w.added,
    }
