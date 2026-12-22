"""Affordable units for a property tax exemption (FOLLOWUPS 273).

Steph's method ("Affordable Unit Selection Method -- 60% AMI Tax
Exemption", 2026-12-13), unit type by unit type, on the test year
(operating year 3):

    M = gross rent limit(beds) - utility allowance(beds) - required fees
    O = planned rent - M                      (overage; <= 0 already qualifies)
    T = property tax x sf / RSF / 12          (what staying taxable costs)
    R = RAMP water/sewer credit x sf / RSF / 12
    gain = T + R - max(O, 0) x (1 - vacancy)  ($ per unit per month)

A type goes affordable when its gain beats the organization's bar ($ per
unit per month); its rent is cut to M when O > 0. The RAMP tier depends on
the low-income share of floor area (tier A at 70%+): when the plan lands
below the line, units are added cheapest-first until it clears, and the
topped-up plan is kept only when it beats the plan at tier B.

Pure functions; ``app/engines/cashflow.py`` gathers the deal's numbers,
calls ``analyse`` and, when the deal's toggle is on, applies the returned
``AffordablePlan`` in ``_compute_period`` (capped rents, the exempt share of
property tax off, the RAMP credit as a negative expense).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
TWELVE = Decimal("12")
_CENT = Decimal("0.01")


def _d(value: Any, default: Decimal = ZERO) -> Decimal:
    if value is None or value == "":
        return default
    try:
        return Decimal(str(value))
    except (ArithmeticError, ValueError):
        return default


def _money(value: Decimal) -> Decimal:
    return value.quantize(_CENT)


# ── Labels ───────────────────────────────────────────────────────────────────

_TAX_RE = re.compile(r"\b(property|real estate|real-estate|ad valorem)\s+tax", re.I)


def is_property_tax_label(label: str | None) -> bool:
    """An expense line that is the property tax bill."""
    text = (label or "").strip().lower()
    return bool(_TAX_RE.search(text)) or text in {"taxes", "property taxes", "re taxes"}


_STUDIO_WORDS = ("studio", "micro", "efficiency", "sro", "0br", "0 br", "0-br", "0bd")
_BEDS_RE = re.compile(r"(\d+)\s*(?:br|bd|bed|bedroom|x\s*\d)", re.I)


def beds_for(row: dict) -> tuple[int | None, str]:
    """(bedroom count, source): "entered" from the row's beds, "label" read
    from its label ("Studio", "2BR", "2x1"), or None + "missing"."""
    raw = row.get("beds")
    try:
        if raw not in (None, "", "None"):
            return max(0, int(float(raw))), "entered"
    except (TypeError, ValueError):
        pass
    label = str(row.get("label") or "").lower()
    if any(w in label for w in _STUDIO_WORDS):
        return 0, "label"
    m = _BEDS_RE.search(label)
    if m:
        return int(m.group(1)), "label"
    return None, "missing"


def stream_matches_row(stream_label: str, row_label: str) -> bool:
    """The app's stream naming rule for a unit-mix row: "{label}",
    "{label} Rent" (case and spacing ignored); renovated streams excluded."""
    s = " ".join(str(stream_label or "").lower().split())
    r = " ".join(str(row_label or "").lower().split())
    return bool(r) and s in (r, f"{r} rent")


# ── Calendar and limits ──────────────────────────────────────────────────────


def period_date(anchor: date, period: int) -> date:
    """First day of the month ``period`` months after ``anchor``'s month."""
    months = anchor.year * 12 + (anchor.month - 1) + period
    return date(months // 12, months % 12 + 1, 1)


def rent_year(d: date, start_month: int) -> int:
    """The program year a date falls in (a year starts on ``start_month``)."""
    return d.year if d.month >= start_month else d.year - 1


def periods_between(anchor: date, d: date) -> int:
    return (d.year - anchor.year) * 12 + (d.month - anchor.month)


def application_deadline(anchor: date, rule: dict) -> date:
    """The first application deadline (Portland Jan 31, Eugene Nov 30) on or
    after the period-0 month."""
    dl_month = int(rule.get("application_deadline_month") or 1)
    dl_day = int(rule.get("application_deadline_day") or 31)
    deadline = date(anchor.year, dl_month, dl_day)
    return deadline if anchor <= deadline else date(anchor.year + 1, dl_month, dl_day)


def exemption_start(anchor: date, rule: dict) -> date:
    """The first exempt day: the first program-year start (July 1) after
    that application deadline (Portland: the same year; Eugene: the next)."""
    deadline = application_deadline(anchor, rule)
    start_month = int(rule.get("year_start_month") or 7)
    start = date(deadline.year, start_month, 1)
    return start if start > deadline else date(deadline.year + 1, start_month, 1)


def gross_limit(rule: dict, beds: int, d: date) -> Decimal | None:
    """The program's maximum gross rent for ``beds`` in the program year of
    ``d``, grown from the table year."""
    limits = rule.get("rent_limits") or {}
    if not limits:
        return None
    key = str(min(beds, max(int(k) for k in limits)))
    if key not in limits:
        return None
    base = _d(limits[key])
    years = rent_year(d, int(rule.get("year_start_month") or 7)) - int(rule.get("rent_limits_year") or d.year)
    growth = ONE + _d(rule.get("rent_limit_growth_pct")) / HUNDRED
    return _money(base * growth ** years)


def utility_allowance(
    rule: dict, beds: int, d: date, tenant_utilities: list[str] | None,
    override: dict | None = None,
) -> Decimal:
    """Monthly utility allowance for the end uses the tenant pays, in the
    program year of ``d``. ``override`` {beds: $} (a building-specific
    allowance, today's dollars) replaces the schedule."""
    start_month = int(rule.get("year_start_month") or 7)
    year = rent_year(d, start_month)
    base_year = int(rule.get("utility_allowance_year") or year)
    if override and str(beds) in override and override[str(beds)] not in (None, ""):
        base = _d(override[str(beds)])
    else:
        table = rule.get("utility_allowances") or {}
        base = ZERO
        for key in tenant_utilities or []:
            row = table.get(key)
            if not row:
                continue
            values = row.get("by_beds") or []
            if values:
                base += _d(values[min(beds, len(values) - 1)])
    g1 = _d(rule.get("utility_allowance_growth_pct")) / HUNDRED
    until = int(rule.get("utility_allowance_growth_until_year") or 0)
    g2 = _d(rule.get("utility_allowance_growth_after_pct"), g1 * HUNDRED) / HUNDRED
    factor = ONE
    if year > base_year:
        for y in range(base_year + 1, year + 1):
            factor *= ONE + (g1 if (not until or y <= until) else g2)
    elif year < base_year:
        factor = (ONE + g1) ** (year - base_year)
    return _money(base * factor)


def max_rent(
    rule: dict, beds: int, d: date, *, tenant_utilities: list[str] | None,
    ua_override: dict | None, fees_monthly: Decimal, fees_year: int,
) -> Decimal | None:
    """M: the most contract rent a qualifying unit may charge."""
    limit = gross_limit(rule, beds, d)
    if limit is None:
        return None
    year = rent_year(d, int(rule.get("year_start_month") or 7))
    fees = fees_monthly * (ONE + _d(rule.get("fee_growth_pct")) / HUNDRED) ** max(0, year - fees_year)
    ua = utility_allowance(rule, beds, d, tenant_utilities, ua_override)
    return _money(max(ZERO, limit - ua - fees))


# ── The decision ─────────────────────────────────────────────────────────────


@dataclass
class UnitType:
    """One unit-mix row with what the decision needs. ``rent`` = planned
    contract rent per unit per month in the test year; ``vacancy`` = the
    share of it not collected (vacancy + bad debt + concessions)."""

    key: str
    label: str
    beds: int | None
    beds_source: str
    sqft: Decimal
    count: int
    stream_id: UUID | None
    stream_units: int
    rent: Decimal
    vacancy: Decimal


@dataclass
class DealFacts:
    """Deal-level numbers in the test year (annual dollars)."""

    tax_annual: Decimal
    water_annual: Decimal | None
    sewer_annual: Decimal | None
    test_date: date
    anchor: date
    fees_monthly: Decimal
    tenant_utilities: list[str] | None
    ua_override: dict | None


@dataclass
class AffordablePlan:
    """What the cash flow applies when the deal's toggle is on."""

    rule: dict
    anchor: date
    exempt_start_period: int
    cap_start_period: int
    # stream id -> (units capped, units on the stream, beds)
    caps: dict = field(default_factory=dict)
    taxable_share: Decimal = ONE
    low_income_share: Decimal = ZERO
    ramp_water_pct: Decimal = ZERO
    ramp_sewer_pct: Decimal = ZERO
    water_annual: Decimal = ZERO
    sewer_annual: Decimal = ZERO
    fees_monthly: Decimal = ZERO
    fees_year: int = 0
    tenant_utilities: list = field(default_factory=list)
    ua_override: dict | None = None
    end_period: int | None = None

    def max_rent_at(self, period: int, beds: int) -> Decimal | None:
        return max_rent(
            self.rule, beds, period_date(self.anchor, period),
            tenant_utilities=self.tenant_utilities, ua_override=self.ua_override,
            fees_monthly=self.fees_monthly, fees_year=self.fees_year,
        )

    def exempt_at(self, period: int) -> bool:
        return period >= self.exempt_start_period and (
            self.end_period is None or period < self.end_period)

    def ramp_annual(self) -> Decimal:
        return (self.water_annual * self.ramp_water_pct
                + self.sewer_annual * self.ramp_sewer_pct) / HUNDRED * self.low_income_share


def _tier(rule: dict, name: str) -> tuple[Decimal, Decimal]:
    t = ((rule.get("ramp") or {}).get(name)) or {}
    return _d(t.get("water_pct")), _d(t.get("sewer_pct"))


def _evaluate(types: list[UnitType], facts: DealFacts, rule: dict, rsf: Decimal,
              tier: str | None, fees_year: int) -> list[dict]:
    """Per-type numbers at one RAMP tier (None = no RAMP)."""
    water_pct, sewer_pct = _tier(rule, tier) if tier else (ZERO, ZERO)
    ramp_full = ZERO
    if tier and facts.water_annual is not None and facts.sewer_annual is not None:
        ramp_full = (facts.water_annual * water_pct + facts.sewer_annual * sewer_pct) / HUNDRED
    rows = []
    for t in types:
        row: dict[str, Any] = {"key": t.key, "label": t.label, "beds": t.beds,
                               "beds_source": t.beds_source, "sqft": t.sqft,
                               "count": t.count, "rent": t.rent, "vacancy": t.vacancy,
                               "stream_id": t.stream_id}
        share = (t.sqft / rsf) if rsf > ZERO else ZERO
        row["tax_mo"] = _money(facts.tax_annual * share / TWELVE)
        row["ramp_mo"] = _money(ramp_full * share / TWELVE)
        if t.beds is None or t.stream_id is None or t.count <= 0:
            row.update(max_rent=None, overage=None, gain=None, eligible=False)
            rows.append(row)
            continue
        m = max_rent(rule, t.beds, facts.test_date, tenant_utilities=facts.tenant_utilities,
                     ua_override=facts.ua_override, fees_monthly=facts.fees_monthly,
                     fees_year=fees_year)
        if m is None:
            row.update(max_rent=None, overage=None, gain=None, eligible=False)
            rows.append(row)
            continue
        overage = _money(t.rent - m)
        lost = max(overage, ZERO) * (ONE - t.vacancy)
        row.update(max_rent=m, overage=overage, eligible=True,
                   gain=_money(row["tax_mo"] + row["ramp_mo"] - lost),
                   rent_lost_mo=_money(lost))
        rows.append(row)
    return rows


def _pick(rows: list[dict], bar: Decimal) -> dict[str, int]:
    return {r["key"]: r["count"] for r in rows if r["eligible"] and r["gain"] > bar}


def _share(chosen: dict[str, int], types: dict[str, UnitType], rsf: Decimal) -> Decimal:
    if rsf <= ZERO:
        return ZERO
    return sum((types[k].sqft * n for k, n in chosen.items()), ZERO) / rsf


def _total(rows: list[dict], chosen: dict[str, int]) -> Decimal:
    by_key = {r["key"]: r for r in rows}
    return sum((by_key[k]["gain"] * n for k, n in chosen.items()), ZERO) * TWELVE


def analyse(types: list[UnitType], facts: DealFacts, rule: dict, bar: Decimal) -> dict:
    """The best mix for the deal, with every per-type number, as JSON-ready
    data (``OperationalOutputs.affordable_analysis``)."""
    warnings: list[str] = []
    if any(t.sqft <= ZERO for t in types):
        warnings.append("Square feet missing on a unit type: tax and floor-area "
                        "shares are split by unit count instead.")
        types = [UnitType(**{**t.__dict__, "sqft": ONE}) for t in types]
    rsf = sum((t.sqft * t.count for t in types), ZERO)
    unit_types = types
    unit_by_key = {t.key: t for t in unit_types}
    fees_year = rent_year(facts.anchor, int(rule.get("year_start_month") or 7))
    ramp_ok = facts.water_annual is not None and facts.sewer_annual is not None
    if not ramp_ok and rule.get("ramp"):
        warnings.append("Water and sewer costs not entered: the RAMP water/sewer "
                        "credit is left out.")
    if facts.tenant_utilities is None and not facts.ua_override:
        warnings.append("Utilities paid by tenants not set: no utility allowance is "
                        "taken off the rent limit (owner pays all utilities).")

    a_min = _d(((rule.get("ramp") or {}).get("tier_a_min_share_pct")), Decimal("70")) / HUNDRED
    rows_b = _evaluate(unit_types, facts, rule, rsf, "tier_b" if ramp_ok else None, fees_year)
    rows_a = _evaluate(unit_types, facts, rule, rsf, "tier_a" if ramp_ok else None, fees_year)
    plan_b = _pick(rows_b, bar)
    plan_a = _pick(rows_a, bar)
    share_a = _share(plan_a, unit_by_key, rsf)
    topped: dict[str, int] = {}
    if not ramp_ok:
        tier, rows, chosen = None, rows_b, plan_b
    elif share_a >= a_min:
        tier, rows, chosen = "tier_a", rows_a, plan_a
    else:
        # Top up to the tier A line, cheapest gain per square foot first.
        chosen_a = dict(plan_a)
        need = a_min * rsf - share_a * rsf
        cands = sorted(
            (r for r in rows_a if r["eligible"] and chosen_a.get(r["key"], 0) < r["count"]),
            key=lambda r: r["gain"] / (unit_by_key[r["key"]].sqft or ONE), reverse=True)
        for r in cands:
            if need <= ZERO:
                break
            unit_sf = unit_by_key[r["key"]].sqft or ONE
            room = r["count"] - chosen_a.get(r["key"], 0)
            take = min(room, math.ceil(need / unit_sf))
            chosen_a[r["key"]] = chosen_a.get(r["key"], 0) + take
            topped[r["key"]] = take
            need -= unit_sf * take
        # Take the top-up only when it is net positive for NOI: its total
        # gain at tier A must beat the tier B plan (0 when nothing pays at B).
        if need <= ZERO and _total(rows_a, chosen_a) > _total(rows_b, plan_b):
            tier, rows, chosen = "tier_a", rows_a, chosen_a
        else:
            tier, rows, chosen, topped = ("tier_b" if plan_b else None), rows_b, plan_b, {}
    if tier is not None and not chosen:
        tier = None
    share = _share(chosen, unit_by_key, rsf)

    out_types = []
    tax_saved = rent_lost = ramp_credit = ZERO
    for r in rows:
        n = chosen.get(r["key"], 0)
        if not r["eligible"]:
            verdict = "unknown"
            note = ("Bedroom count needed" if r["beds"] is None
                    else "No rent line for this unit type" if r["stream_id"] is None
                    else "No rent limit for this bedroom count")
        elif n == 0:
            verdict = "taxable"
            if r["overage"] <= ZERO:
                note = (f"Stays taxable: already under the ${r['max_rent']:,.0f} limit, but the "
                        f"tax and water/sewer saved (${r['gain']:,.0f}/unit/mo) is under the "
                        f"${bar:,.0f} bar")
            else:
                note = (f"Stays taxable: cutting rent ${r['overage']:,.0f} to ${r['max_rent']:,.0f} "
                        f"nets ${r['gain']:,.0f}/unit/mo, under the ${bar:,.0f} bar")
        elif r["overage"] <= ZERO:
            verdict = "exempt_as_is"
            note = f"Affordable at its planned rent (limit ${r['max_rent']:,.0f})"
        else:
            verdict = "exempt_cut"
            note = f"Affordable: rent capped at ${r['max_rent']:,.0f} (was ${r['rent']:,.0f})"
        if n and r["key"] in topped and topped[r["key"]] == n and r["gain"] <= bar:
            verdict = "topup"
            note = (f"Affordable to reach the {a_min * HUNDRED:.0f}% RAMP tier: "
                    f"rent capped at ${r['max_rent']:,.0f}")
        if 0 < n < r["count"]:
            note += f" ({n} of {r['count']} units)"
        if n:
            tax_saved += r["tax_mo"] * n * TWELVE
            ramp_credit += r["ramp_mo"] * n * TWELVE
            rent_lost += r.get("rent_lost_mo", ZERO) * n * TWELVE
        out_types.append({
            "key": r["key"], "label": r["label"], "beds": r["beds"],
            "beds_source": r["beds_source"], "count": r["count"], "exempt_units": n,
            "sqft": float(unit_by_key[r["key"]].sqft), "planned_rent": float(r["rent"]),
            "max_rent": float(r["max_rent"]) if r["max_rent"] is not None else None,
            "overage": float(r["overage"]) if r["overage"] is not None else None,
            "tax_per_unit_mo": float(r["tax_mo"]), "ramp_per_unit_mo": float(r["ramp_mo"]),
            "gain_per_unit_mo": float(r["gain"]) if r["gain"] is not None else None,
            "vacancy_pct": float(r["vacancy"] * HUNDRED), "verdict": verdict, "note": note,
            "stream_id": str(r["stream_id"]) if r["stream_id"] else None,
        })
    water_pct, sewer_pct = _tier(rule, tier) if tier else (ZERO, ZERO)
    return {
        "rule_set": rule.get("key"), "rule_name": rule.get("name"),
        "bar_per_unit_mo": float(bar), "test_date": facts.test_date.isoformat(),
        "tier": tier, "low_income_share_pct": float(_money(share * HUNDRED)),
        "ramp_water_pct": float(water_pct), "ramp_sewer_pct": float(sewer_pct),
        "rsf": float(rsf), "tax_annual_test_year": float(_money(facts.tax_annual)),
        "exempt_units": sum(chosen.values()), "total_units": sum(t.count for t in types),
        "annual_gain": float(_money(tax_saved + ramp_credit - rent_lost)),
        "tax_saved": float(_money(tax_saved)), "ramp_credit": float(_money(ramp_credit)),
        "rent_given_up": float(_money(rent_lost)),
        "types": out_types, "warnings": warnings,
    }


_PLACE_IN_ADDRESS = re.compile(r"([A-Za-z][A-Za-z .'-]*?)\s*,\s*(?:OR|Oregon)\b", re.IGNORECASE)


def place_of(city: str | None, address: str | None) -> str | None:
    """The property's city: the one recorded, else the one an address names
    before its state ("..., Eugene, OR 97402"). None when neither says."""
    if city and city.strip():
        return city.strip()
    found = _PLACE_IN_ADDRESS.findall(address or "")
    return found[-1].strip() if found else None


def covers(rule: dict, place: str | None) -> bool:
    """False only when the rule set names the places its program runs in
    (``places``) and the property's city is known and not one of them.
    A rule set without places, or a property whose city is unknown, is
    taken as covered (the behaviour before places were recorded)."""
    places = [str(p).strip().lower() for p in (rule.get("places") or []) if str(p).strip()]
    if not places or not place:
        return True
    return place.strip().lower() in places


def pick_rule(rule_sets: dict[str, dict], chosen: str | None, place: str | None) -> dict:
    """The rule set a property is judged by: the deal's choice when it covers
    the property's city, else the first rule set that names that city among
    its places, else the deal's choice (judged outside its program). The
    deal's choice falls back to the first rule set."""
    first = rule_sets.get(chosen or "") or next(iter(rule_sets.values()))
    if covers(first, place):
        return first
    for rule in rule_sets.values():
        if rule.get("places") and covers(rule, place):
            return rule
    return first


def outside_program(analysis: dict, rule: dict, place: str, keep: list[str] | tuple = ()) -> dict:
    """The analysis for a property outside the rule set's program (FOLLOWUPS
    304): its rent limits are another place's, so no unit counts as
    affordable under it and nothing is saved. The rents and limits stay
    shown, for reference. The program's own warnings (its water and sewer
    credit, utility allowance, end date, deadline) are dropped: they say
    nothing about this property. ``keep`` are the deal's general warnings."""
    where = ", ".join(str(p) for p in rule.get("places") or [])
    note = f"Not in {where}: this program's limits do not apply"
    for t in analysis.get("types") or []:
        t.update({"exempt_units": 0, "verdict": "outside_program", "note": note})
    analysis.update({
        "exempt_units": 0, "annual_gain": 0.0, "tax_saved": 0.0, "ramp_credit": 0.0,
        "rent_given_up": 0.0, "low_income_share_pct": 0.0, "tier": None,
        "outside_program": place,
    })
    analysis["warnings"] = [
        f"This property is in {place}. {rule.get('name') or 'This program'} runs in {where} only, so "
        "its rent limits and exemption are not applied here, and no home counts as set aside "
        "for low-income residents under it.",
        *keep,
    ]
    return analysis


def plan_from_analysis(
    analysis: dict, rule: dict, *, anchor: date, cap_start_period: int,
    facts: DealFacts, stream_units: dict,
) -> AffordablePlan:
    """The cash-flow overlay for an analysis' chosen units."""
    start = exemption_start(anchor, rule)
    end_year = rule.get("program_end_year")
    end_period = None
    if end_year:
        end_period = periods_between(anchor, date(int(end_year), int(rule.get("year_start_month") or 7), 1))
    plan = AffordablePlan(
        rule=rule, anchor=anchor,
        exempt_start_period=max(0, periods_between(anchor, start)),
        cap_start_period=cap_start_period,
        low_income_share=_d(analysis.get("low_income_share_pct")) / HUNDRED,
        ramp_water_pct=_d(analysis.get("ramp_water_pct")),
        ramp_sewer_pct=_d(analysis.get("ramp_sewer_pct")),
        water_annual=facts.water_annual or ZERO, sewer_annual=facts.sewer_annual or ZERO,
        fees_monthly=facts.fees_monthly,
        fees_year=rent_year(anchor, int(rule.get("year_start_month") or 7)),
        tenant_utilities=list(facts.tenant_utilities or []), ua_override=facts.ua_override,
        end_period=end_period,
    )
    rsf = _d(analysis.get("rsf"))
    exempt_sf = ZERO
    for t in analysis.get("types") or []:
        n = int(t.get("exempt_units") or 0)
        if n <= 0:
            continue
        exempt_sf += _d(t.get("sqft")) * n
        sid = t.get("stream_id")
        if sid is None:
            continue
        key = str(sid)
        prev = plan.caps.get(key)
        plan.caps[key] = ((prev[0] if prev else 0) + n, stream_units.get(key, n), int(t["beds"]))
    plan.taxable_share = max(ZERO, ONE - (exempt_sf / rsf if rsf > ZERO else ZERO))
    return plan
