"""Pure-structure compile phase for the cashflow engine.

This module owns scenario "structure" — the parts of the engine that don't
depend on slider-controlled dollar inputs (Revenue, OpEx, Purchase Price).
Functions here are called once per scenario and produce data structures the
evaluate phase consumes to compute dollar flows.

PR1 scope (this module's initial slice):
    PhaseSpec dataclass, _MILESTONE_TYPE_TO_PHASE_KEY constant,
    _milestone_dates_from_orm, _build_phase_plan,
    _apply_milestone_phase_overrides, _phase_milestone_key,
    _coerce_milestone_date, _calendar_month_count.
    Plus the two small numeric parsers these functions rely on
    (_to_decimal, _positive_int) so the module is self-contained.

Subsequent PRs will move per-loan windowing (_loan_pre_op_months,
_PERIOD_TYPE_RANK), exit-vehicle pairing (_resolve_vehicle), per-period
revenue/opex factor pre-computation (currently inline in _compute_period),
and the bridge/closing-cost classification step.

Backward compat: ``app/engines/cashflow.py`` re-exports these names so any
caller that still does ``from app.engines.cashflow import PhaseSpec`` (e.g.
tests/engines/test_cashflow.py) continues to work.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.models.cashflow import PeriodType
from app.models.deal import IncomeStream, OperatingExpenseLine, OperationalInputs
from app.models.milestone import Milestone

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
MONEY_PLACES = Decimal("0.000001")

_MILESTONE_TYPE_TO_PHASE_KEY: dict[str, str] = {
    "construction": "construction_start",
    "operation_lease_up": "lease_up_start",
    "operation_stabilized": "stabilized_start",
    "divestment": "exit_date",
    "close": "acquisition_start",
    "pre_development": "pre_construction_start",
}


@dataclass(frozen=True)
class PhaseSpec:
    period_type: PeriodType
    months: int


def _to_decimal(value: Any, default: Decimal = ZERO) -> Decimal:
    if value is None:
        return default
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _positive_int(value: Any, fallback: int = 1) -> int:
    decimal_value = _to_decimal(value, Decimal(fallback))
    integer_value = int(decimal_value.to_integral_value(rounding=ROUND_HALF_UP))
    return max(fallback if fallback > 0 else 0, integer_value)


def _milestone_dates_from_orm(
    milestones: list[Milestone],
    milestone_map: dict[Any, Milestone],
) -> dict[str, Any]:
    """Derive milestone_dates dict from ORM Milestone records using trigger-chain resolution."""
    result: dict[str, Any] = {}
    for m in milestones:
        mtype = str(m.milestone_type).replace("MilestoneType.", "")
        phase_key = _MILESTONE_TYPE_TO_PHASE_KEY.get(mtype)
        if phase_key is None:
            continue
        start = m.computed_start(milestone_map)
        if start is not None:
            result[phase_key] = start.isoformat()
    return result


def _resolve_horizon_months(
    capital_modules: list | None,
    orm_milestones: list[Milestone] | None,
) -> tuple[int, str]:
    """Resolve modeled horizon (stabilized phase length, in months).

    Order:
      1. Exit (divestment) milestone with resolvable date → handled downstream
         by ``_apply_milestone_phase_overrides``. This helper still returns a
         sensible base in case the override path can't fire (e.g., broken
         trigger chain).
      2. Permanent debt present → MAX(perm_debt.source.hold_term_years) × 12.
      3. ``operation_stabilized`` milestone ``duration_days`` → months
         (``duration_days // 30``, min 1).
      4. Final fallback → 60 months.

    Returns ``(months, source_label)`` for diagnostics.

    Replaces the legacy ``inputs.hold_period_years × 12`` expression. Migration
    0060 dropped ``hold_period_years`` from ``operational_inputs``; perm-debt
    hold term now lives on ``CapitalModule.source.hold_term_years``.
    """
    max_hold_years = 0
    for cm in capital_modules or []:
        vt = str(getattr(cm, "vehicle_type", "") or "").replace("VehicleType.", "")
        if vt != "debt":
            continue
        src = getattr(cm, "source", None) or {}
        hold = src.get("hold_term_years") if isinstance(src, dict) else None
        try:
            hy = int(hold) if hold is not None else 0
        except (TypeError, ValueError):
            hy = 0
        if hy > max_hold_years:
            max_hold_years = hy

    if max_hold_years > 0:
        return (max_hold_years * 12, "perm_debt_hold_term")

    for m in orm_milestones or []:
        mtype = str(m.milestone_type).replace("MilestoneType.", "")
        if mtype == "operation_stabilized":
            d = int(getattr(m, "duration_days", 0) or 0)
            if d > 0:
                return (max(1, d // 30), "operation_stabilized_milestone")
            break

    return (60, "fallback_default_60mo")


def _build_phase_plan(
    project_type: str,
    inputs: OperationalInputs,
    milestone_dates: dict[str, Any] | None = None,
    has_lease_up_milestone: bool = False,
    has_pre_development_milestone: bool = False,
    has_construction_milestone: bool = False,
    capital_modules: list | None = None,
    orm_milestones: list[Milestone] | None = None,
) -> list[PhaseSpec]:
    phases: list[PhaseSpec] = [PhaseSpec(PeriodType.acquisition, 1)]

    if project_type in {
        "value_add",
        "conversion",
        "new_construction",
    } and bool(inputs.hold_phase_enabled):
        hold_months = _positive_int(inputs.hold_months, fallback=0)
        if hold_months > 0:
            phases.append(PhaseSpec(PeriodType.hold, hold_months))

    if project_type == "acquisition":
        # Post migration 0049 "acquisition" is a pure hold/stabilize strategy,
        # no renovation by default. Opt in by adding a construction milestone
        # or setting renovation_months > 0 — matches the lease_up pattern below.
        reno_months = _positive_int(inputs.renovation_months, fallback=0)
        if has_construction_milestone or reno_months > 0:
            phases.append(
                PhaseSpec(PeriodType.minor_renovation, max(reno_months, 1))
            )
    elif project_type == "value_add":
        # Optional pre-construction phase when user added a Pre Development milestone
        if has_pre_development_milestone or _positive_int(inputs.entitlement_months, fallback=0) > 0:
            phases.append(PhaseSpec(
                PeriodType.pre_construction,
                _positive_int(inputs.entitlement_months, fallback=1),
            ))
        phases.append(
            PhaseSpec(
                PeriodType.major_renovation,
                _positive_int(inputs.renovation_months, fallback=1),
            )
        )
    elif project_type == "conversion":
        phases.append(
            PhaseSpec(
                PeriodType.pre_construction,
                _positive_int(inputs.entitlement_months, fallback=1),
            )
        )
        phases.append(
            PhaseSpec(
                PeriodType.conversion,
                _positive_int(inputs.construction_months or inputs.renovation_months, fallback=1),
            )
        )
    elif project_type == "new_construction":
        phases.append(
            PhaseSpec(
                PeriodType.pre_construction,
                _positive_int(inputs.entitlement_months, fallback=1),
            )
        )
        phases.append(
            PhaseSpec(
                PeriodType.construction,
                _positive_int(inputs.construction_months, fallback=1),
            )
        )
    else:
        raise ValueError(f"Unsupported project_type: {project_type}")

    # Include lease_up phase only if explicitly configured:
    # - An operation_lease_up milestone exists, OR
    # - lease_up_months is explicitly set on OperationalInputs
    # If neither, assume immediate stabilization (no lease-up ramp needed).
    lease_up_months = _positive_int(inputs.lease_up_months, fallback=0)
    if has_lease_up_milestone or lease_up_months > 0:
        phases.append(PhaseSpec(PeriodType.lease_up, max(lease_up_months, 1)))

    stabilized_months, _horizon_src = _resolve_horizon_months(
        capital_modules, orm_milestones
    )
    phases.append(PhaseSpec(PeriodType.stabilized, stabilized_months))
    phases.append(PhaseSpec(PeriodType.exit, 1))
    effective_milestone_dates = milestone_dates if milestone_dates else inputs.milestone_dates
    return _sale_closes_the_hold(_apply_milestone_phase_overrides(phases, effective_milestone_dates))


def _sale_closes_the_hold(phases: list[PhaseSpec]) -> list[PhaseSpec]:
    """The sale happens at the end of the hold's last month (FOLLOWUPS 324
    ruling 2, Steph 12-22: a ten-year hold is exactly ten years). The exit
    period is that last month: it operates, pays and sells. It is carved out
    of the stabilized months, so the hold (hold_term_years, or stabilization
    to the divestment date) is the months that operate, with no month added
    after it. A stabilized phase of one month keeps its month."""
    out = list(phases)
    for i in range(1, len(out)):
        if out[i].period_type != PeriodType.exit:
            continue
        before = out[i - 1]
        if before.period_type == PeriodType.stabilized and before.months > 1:
            out[i - 1] = PhaseSpec(before.period_type, before.months - 1)
    return out


def _apply_milestone_phase_overrides(
    phases: list[PhaseSpec], milestone_dates: Any
) -> list[PhaseSpec]:
    if not isinstance(milestone_dates, dict) or not milestone_dates:
        return phases

    parsed_dates = {
        key: parsed
        for key, value in milestone_dates.items()
        if isinstance(key, str)
        and (parsed := _coerce_milestone_date(value)) is not None
    }
    if not parsed_dates:
        return phases

    overridden: list[PhaseSpec] = []
    for index, phase in enumerate(phases):
        start_key = _phase_milestone_key(phase.period_type)
        if start_key is None:
            overridden.append(phase)
            continue

        start_date = parsed_dates.get(start_key)
        end_date: date | None = None
        for later_phase in phases[index + 1 :]:
            boundary_key = _phase_milestone_key(later_phase.period_type)
            if boundary_key is None:
                continue
            end_date = parsed_dates.get(boundary_key)
            if end_date is not None:
                break

        if start_date is None or end_date is None:
            overridden.append(phase)
            continue

        month_count = _calendar_month_count(start_date, end_date)
        overridden.append(
            PhaseSpec(phase.period_type, month_count if month_count > 0 else phase.months)
        )

    return overridden


def _phase_milestone_key(period_type: PeriodType) -> str | None:
    if period_type == PeriodType.pre_construction:
        return "pre_construction_start"
    if period_type in {
        PeriodType.minor_renovation,
        PeriodType.major_renovation,
        PeriodType.conversion,
        PeriodType.construction,
    }:
        return "construction_start"
    if period_type == PeriodType.lease_up:
        return "lease_up_start"
    if period_type == PeriodType.stabilized:
        return "stabilized_start"
    if period_type == PeriodType.exit:
        return "exit_date"
    return None


def _coerce_milestone_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None:
        return None

    text = str(value).strip()
    if not text:
        return None

    normalized = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized).date()
    except ValueError:
        return None


def _calendar_month_count(start_date: date, end_date: date) -> int:
    if end_date <= start_date:
        return 0

    month_count = (end_date.year - start_date.year) * 12 + (end_date.month - start_date.month)
    if end_date.day > start_date.day:
        month_count += 1
    return max(1, month_count)


# ─── Per-loan windowing + Exit Vehicle pairing (PR1 slice 2) ────────────────
# Each loan's IR/CI interest accrues only during the phases within its
# [active_phase_start, active_phase_end) window. The rank constants below
# convert phase identifiers into ordinals so we can window-filter the phase
# list per loan. Rank semantics: a loan with [start_rank, end_rank) includes
# phases whose rank is >= start_rank AND < end_rank. End-exclusive because
# the loan is taken out at the START of the end phase.

_CONSTRUCTION_PERIOD_TYPES = {
    PeriodType.acquisition, PeriodType.hold, PeriodType.pre_construction,
    PeriodType.construction, PeriodType.minor_renovation, PeriodType.major_renovation,
    PeriodType.conversion,
}

# Active-phase rank map used for Exit Vehicle detection (§2.10) and per-loan
# carry windowing. A loan with active window [start_rank, end_rank) is active
# during phases whose rank ∈ [start_rank, end_rank).
_APS_TO_RANK: dict[str, int] = {
    "acquisition": 0, "close": 0,
    "pre_construction": 2,
    "construction": 3,
    "lease_up": 4, "operation_lease_up": 4,
    "stabilized": 5, "operation_stabilized": 5,
    "exit": 6, "divestment": 6,
}

# Period-type rank map used by _loan_pre_op_months. Same semantics as
# _APS_TO_RANK but keyed by PeriodType enum (not phase string).
_PERIOD_TYPE_RANK: dict[PeriodType, int] = {
    PeriodType.acquisition:       0,
    PeriodType.hold:              1,
    PeriodType.pre_construction:  2,
    PeriodType.minor_renovation:  3,
    PeriodType.major_renovation:  3,
    PeriodType.construction:      3,
    PeriodType.conversion:        3,
    PeriodType.lease_up:          4,
    PeriodType.stabilized:        5,
    PeriodType.exit:              6,
}

# Legacy funder-type set retained for backward compat imports only.
# The canonical check is vehicle_type == "debt".
_EXIT_VEHICLE_APPLIES: set[str] = set()


def _module_rank(module: object, side: str) -> int:
    """Rank of a module's active_phase_{start|end}.

    `start` missing → 0 (acquisition). `end` missing / "perpetuity" → 99.
    """
    raw = str(getattr(module, f"active_phase_{side}", "") or "")
    if side == "end":
        return _APS_TO_RANK.get(raw, 99)
    return _APS_TO_RANK.get(raw, 0)


def _resolve_active_end_rank(module: object, all_modules: list) -> int:
    """Derive a module's active-end rank from its Exit Vehicle.

    Supersedes reading ``active_phase_end`` directly — the user-editable field
    is deprecated (duplicates the Exit Vehicle intent).  Rules:

      * non-exit-vehicle funder types (equity, grants, etc.) → 99 (perpetuity;
        waterfall handles at exit)
      * ``exit_terms.vehicle == "maturity"`` / unset → 99 (balloon uses amort)
      * ``exit_terms.vehicle == "sale"`` → 6 (exit/divestment rank)
      * ``exit_terms.vehicle == <uuid>`` → retirer's start_rank (handoff point)

    Falls back to the legacy ``active_phase_end`` if vehicle is unset AND a
    legacy value is stored — this keeps old rows working until the DB cleanup.
    """
    vt = str(getattr(module, "vehicle_type", "") or "").replace("VehicleType.", "")
    if vt != "debt":
        return 99

    exit_terms = getattr(module, "exit_terms", None) or {}
    saved = (exit_terms.get("vehicle") or "").strip() if isinstance(exit_terms, dict) else ""

    if saved == "sale":
        return 6
    if saved == "maturity":
        return 99
    if saved:
        # UUID of a retirer — look it up and use its start rank.
        for r in all_modules:
            if r is module:
                continue
            if str(getattr(r, "id", "")) == saved:
                return _module_rank(r, "start")
        # Dangling reference — fall through to legacy / default.

    # Legacy fallback: honour stored active_phase_end if present.
    legacy = str(getattr(module, "active_phase_end", "") or "")
    if legacy:
        return _APS_TO_RANK.get(legacy, 99)
    return 99


def _eligible_retirers(module: object, all_modules: list) -> list:
    """Return modules whose active window covers `module`'s end point.

    A retirer R qualifies when:
      - R is not the same module
      - R.start_rank <= module.end_rank  (already active at the handoff)
      - R.end_rank   >  module.end_rank  (still active after module ends)

    Module end-rank is derived via `_resolve_active_end_rank` (Exit Vehicle
    supersedes the deprecated `active_phase_end` field).
    """
    e_rank = _resolve_active_end_rank(module, all_modules)
    if e_rank >= 99:
        return []  # perpetuity — nothing to retire
    out: list = []
    for r in all_modules:
        if r is module:
            continue
        r_end = _resolve_active_end_rank(r, all_modules)
        if _module_rank(r, "start") <= e_rank < r_end:
            out.append(r)
    return out


def _resolve_vehicle(module: object, all_modules: list) -> tuple[str, object | None]:
    """Resolve the Exit Vehicle for `module`.

    Reads `exit_terms.vehicle`. Returns:
      ("maturity", None) — balloon at amort end, no refi event
      ("sale",     None) — balloon at divestment, no refi event
      ("source",   R)    — retirer R absorbs the balance (§2.10 refi)

    Falls back to default-selection when vehicle is unset or points to a
    module that no longer qualifies.  Default selection:
      1. If ≥1 eligible source exists: prefer those with start_rank == end_rank
         (enter exactly at handoff); tie-break by lowest stack_position, then
         alphabetical label.
      2. Else if end_rank >= 6 (exit\\divestment): "sale".
      3. Else: "maturity".
    """
    exit_terms = getattr(module, "exit_terms", None) or {}
    saved = (exit_terms.get("vehicle") or "").strip() if isinstance(exit_terms, dict) else ""
    eligible = _eligible_retirers(module, all_modules)

    if saved == "maturity":
        return ("maturity", None)
    if saved == "sale":
        return ("sale", None)
    if saved and saved not in {"maturity", "sale"}:
        # Honour the user's explicit pick regardless of overlap — timing
        # semantics around "end" vs "start" make strict overlap checks too
        # brittle (new loan often starts the day the old one closes, which
        # may read as adjacent-not-overlapping depending on rank mapping).
        # Engine trusts the user; compute math handles the handoff via
        # construction_retirement regardless of exact date alignment.
        for r in all_modules:
            if r is module:
                continue
            if str(getattr(r, "id", "")) == saved:
                return ("source", r)
        # Stored vehicle points at a deleted/missing module → fall through.

    if eligible:
        e_rank = _resolve_active_end_rank(module, all_modules)
        exact = [r for r in eligible if _module_rank(r, "start") == e_rank]
        pool = exact or eligible

        def _sort_key(r: object) -> tuple:
            return (
                int(getattr(r, "stack_position", 0) or 0),
                str(getattr(r, "label", "") or ""),
            )

        return ("source", sorted(pool, key=_sort_key)[0])
    if _resolve_active_end_rank(module, all_modules) >= 6:
        return ("sale", None)
    return ("maturity", None)


def _q(value: Any) -> Decimal:
    return _to_decimal(value).quantize(MONEY_PLACES, rounding=ROUND_HALF_UP)


def _percent(value: Any, default: Decimal = ZERO) -> Decimal:
    return _q(_to_decimal(value, default) / HUNDRED)


def _clamp(value: Decimal, lower: Decimal, upper: Decimal) -> Decimal:
    return max(lower, min(upper, value))


# ─── Stream / phase / period structural helpers (PR1 slice 3) ───────────────
# Pure functions of (stream | expense_line | inputs, period_type, phase) that
# never see dollar inputs. The slider's evaluate phase will call these as the
# basis for per-period factor pre-computation.


# Milestone-key phase variants (e.g. "operation_lease_up") map to PeriodType
# values (e.g. "lease_up"). Proforma import and some legacy seeders wrote the
# milestone-key form; engine reasons in PeriodType. Normalize both forms here.
_PHASE_ALIAS = {
    "operation_lease_up": PeriodType.lease_up.value,
    "operation_stabilized": PeriodType.stabilized.value,
}


def _normalize_active_phases(phases) -> set[str]:
    out: set[str] = set()
    for p in (phases or []):
        s = str(p)
        out.add(_PHASE_ALIAS.get(s, s))
    return out


def _is_stream_active(stream: IncomeStream, period_type: PeriodType) -> bool:
    active_in_phases = _normalize_active_phases(stream.active_in_phases)
    phase_name = period_type.value
    if phase_name in active_in_phases:
        return True
    return phase_name == PeriodType.exit.value and PeriodType.stabilized.value in active_in_phases


def _is_expense_line_active(expense_line: OperatingExpenseLine, period_type: PeriodType) -> bool:
    active_in_phases = _normalize_active_phases(expense_line.active_in_phases)
    phase_name = period_type.value
    if phase_name in active_in_phases:
        return True
    return phase_name == PeriodType.exit.value and PeriodType.stabilized.value in active_in_phases


def lease_up_ramp_occupancy(
    *,
    initial_occ: Decimal,
    stabilized_occ: Decimal,
    month_index: int,
    months: int,
    curve: str,
    steepness: object,
) -> Decimal:
    """Shared lease-up ramp formula. Returns the occupancy fraction at
    ``month_index`` (0-based) of a ``months``-long lease-up window.

    Used by ``_stream_occupancy_pct`` (revenue side) AND by the OpEx
    scaling in ``_compute_period`` AND by ``_odr_pool`` (sizing). All
    three must walk the same curve or the operating-deficit math breaks:
    revenue and OpEx would ramp at different shapes during lease-up,
    and ODR sized off one curve would not match the cash-flow loop
    running the other.

    Curve modes:
      * ``"linear"``   — steady step from ``initial_occ`` to
        ``stabilized_occ`` over the window.
      * ``"s_curve"``  — logistic sigmoid; slow start, fast middle,
        slow finish. ``steepness`` (≈ 2..10, default 5) controls how
        pronounced the S is.
    """
    if months <= 1:
        return stabilized_occ
    if curve == "s_curve":
        import math
        k = float(steepness or 5)
        t_norm = float(month_index) / float(months - 1)
        raw = 1.0 / (1.0 + math.exp(-k * (t_norm - 0.5)))
        low = 1.0 / (1.0 + math.exp(-k * (-0.5)))
        high = 1.0 / (1.0 + math.exp(-k * 0.5))
        normalized = (raw - low) / (high - low) if high > low else t_norm
        occ = initial_occ + (stabilized_occ - initial_occ) * Decimal(str(normalized))
        return _q(_clamp(occ, ZERO, stabilized_occ))
    # Default: linear ramp.
    step = (stabilized_occ - initial_occ) / Decimal(months - 1)
    return _q(_clamp(initial_occ + (step * Decimal(month_index)), ZERO, stabilized_occ))


def _stream_occupancy_pct(
    stream: IncomeStream,
    phase: PhaseSpec,
    month_index: int,
    inputs: OperationalInputs,
) -> Decimal:
    stabilized_occupancy = _percent(stream.stabilized_occupancy_pct, default=Decimal("95"))

    if phase.period_type == PeriodType.hold:
        return _q(stabilized_occupancy * (ONE - _percent(inputs.hold_vacancy_rate_pct)))

    if phase.period_type in {
        PeriodType.minor_renovation,
        PeriodType.major_renovation,
        PeriodType.conversion,
    }:
        return _q(stabilized_occupancy * (ONE - _percent(inputs.income_reduction_pct_during_reno)))

    if phase.period_type == PeriodType.lease_up:
        # NULL initial_occupancy_pct → 0% (new construction). Matches the
        # wizard slider default and the label "0% = new construction (no
        # pre-leasing)". The old 50% default produced a silent mismatch
        # where the slider showed 0 and the engine ran as 50.
        initial_occupancy = _percent(inputs.initial_occupancy_pct, default=ZERO)
        return lease_up_ramp_occupancy(
            initial_occ=initial_occupancy,
            stabilized_occ=stabilized_occupancy,
            month_index=month_index,
            months=phase.months,
            curve=str(getattr(inputs, "lease_up_curve", None) or "linear"),
            steepness=getattr(inputs, "lease_up_curve_steepness", None),
        )

    if phase.period_type in {PeriodType.stabilized, PeriodType.exit}:
        return stabilized_occupancy

    return ZERO


def _operating_unit_count(inputs: OperationalInputs, period_type: PeriodType) -> Decimal:
    if period_type in {PeriodType.hold, PeriodType.minor_renovation, PeriodType.major_renovation}:
        return _to_decimal(inputs.unit_count_existing or inputs.unit_count_new)
    if period_type == PeriodType.conversion:
        return _to_decimal(inputs.unit_count_after_conversion or inputs.unit_count_new)
    if period_type in {PeriodType.lease_up, PeriodType.stabilized, PeriodType.exit}:
        return _to_decimal(inputs.unit_count_after_conversion or inputs.unit_count_new)
    return ZERO


def _phase_is_operational(period_type: PeriodType) -> bool:
    return period_type in {
        PeriodType.hold,
        PeriodType.minor_renovation,
        PeriodType.major_renovation,
        PeriodType.conversion,
        PeriodType.lease_up,
        PeriodType.stabilized,
        PeriodType.exit,
    }


def _growth_months(period: int) -> int:
    """Months of yearly growth in calendar month ``period`` (0 = the closing
    month). The closing month and month 1 carry today's prices, the
    offering memorandum's; growth starts after the first month, so month 2
    is one month grown and month 13 a full year (FOLLOWUPS 324 ruling 4,
    Steph 12-22: "month 1 equals the OM")."""
    return max(0, int(period) - 1)


def _growth_factor(rate_pct_annual: Any, period: int) -> Decimal:
    rate = _percent(rate_pct_annual)
    if rate <= ZERO or period <= 0:
        return ONE
    return _q((ONE + rate) ** (Decimal(period) / Decimal("12")))


def _manifest_unit_count(inputs: OperationalInputs) -> int:
    return int(
        _to_decimal(
            inputs.unit_count_after_conversion or inputs.unit_count_existing or inputs.unit_count_new or 0
        )
    )


def _loan_pre_op_months(module: object, capital_modules: list, phases: list) -> int:
    """Compute the number of pre-op months within this loan's active window.

    Only counts construction-type phases (acquisition, hold, pre_construction,
    construction, renovation, conversion) that fall within the module's
    [active_phase_start, _resolve_active_end_rank) rank window. Replaces the
    global ``constr_months_total`` so each loan uses its own N for the IR/CI
    carry formula.

    Promoted from an inner function inside ``_auto_size_debt_modules`` to a
    free function in PR1 slice 2 of the compile/evaluate split. ``capital_modules``
    and ``phases`` are now explicit parameters (formerly closure references).
    """
    start = str(getattr(module, "active_phase_start", "") or "")
    start_rank = _APS_TO_RANK.get(start, 0)
    # End-exclusive: derived from Exit Vehicle (supersedes active_phase_end).
    end_rank = _resolve_active_end_rank(module, capital_modules)
    months = sum(
        p.months for p in phases
        if p.period_type in _CONSTRUCTION_PERIOD_TYPES
        and start_rank <= _PERIOD_TYPE_RANK.get(p.period_type, 99) < end_rank
    )
    # The closing month carries no loan payment (FOLLOWUPS 324 ruling 1), so
    # it is not a month of interest to pre-fund either.
    return max(0, months - _closing_months(module, phases))


def _loan_fund_abs_month(module: object, phases: list) -> int:
    """Absolute cashflow month index when this loan funds.

    Mirrors _loan_pre_op_months: sums months for all phases whose rank is
    strictly below the module's active_phase_start rank. A tax escrow's
    release month counts from here; the payment calendar (and the pre-funded
    interest sized to it) starts at _loan_start_abs_month.
    """
    start = str(getattr(module, "active_phase_start", "") or "")
    start_rank = _APS_TO_RANK.get(start, 0)
    return sum(
        p.months for p in phases
        if _PERIOD_TYPE_RANK.get(p.period_type, 99) < start_rank
    )


def _loan_start_abs_month(module: object, phases: list) -> int:
    """Absolute cashflow month of the loan's first loan month: the offset
    that converts an absolute cashflow month to a loan-relative month for
    the payment calendar (carry schedule, payments, yearly fees, payoff).

    A loan that funds at closing makes its first payment one month later
    (FOLLOWUPS 324 ruling 1, Steph 12-22): the closing month earns no rent
    and pays no loan, so such a loan's month 0 is the month after closing.
    A loan that funds later (a takeout at stabilization) funds at the start
    of a month that operates, and pays at its end, as before.
    """
    fund = _loan_fund_abs_month(module, phases)
    if fund == 0 and phases and phases[0].period_type == PeriodType.acquisition:
        return int(phases[0].months)
    return fund


def _closing_months(module: object, phases: list) -> int:
    """The months between a loan's funding and its first loan month: the
    closing month, for a loan that funds at closing (FOLLOWUPS 324 ruling
    1); zero for a loan that funds later."""
    return _loan_start_abs_month(module, phases) - _loan_fund_abs_month(module, phases)
