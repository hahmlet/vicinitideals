"""Affordable units for a property tax exemption (FOLLOWUPS 273).

Steph's method (2026-12-13): per unit type, M = 60% MFI gross limit −
utility allowance − required fees; overage O = planned rent − M; staying
taxable costs T (tax share) + R (RAMP share); the type goes affordable when
T + R − max(O, 0)(1 − vacancy) beats the org's bar. The RAMP tier A line
(70% of floor area) is topped up cheapest-first when that beats tier B.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.affordable_rules import builtin_rule_sets
from app.engines.affordable import (
    DealFacts,
    UnitType,
    analyse,
    application_deadline,
    beds_for,
    covers,
    exemption_start,
    gross_limit,
    is_property_tax_label,
    max_rent,
    outside_program,
    pick_rule,
    place_of,
    stream_matches_row,
    utility_allowance,
)
from app.engines.cashflow import compute_cash_flows
from app.models.cashflow import CashFlowLineItem, OperationalOutputs
from app.models.deal import OperatingExpenseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

RULE = builtin_rule_sets()["portland_nplte"]


def test_max_rent_grows_limits_and_allowance_by_program_year() -> None:
    # Jan 2029 is in program year 2028 (years start July 1): two years of 3%.
    d = date(2029, 1, 1)
    ua = utility_allowance(RULE, 2, d, ["electric_service", "lights_refrig"])
    # (14 + 43) x 1.05 (2027) x 1.03 (2028)
    assert ua == (D("57") * D("1.05") * D("1.03")).quantize(D("0.01"))
    m = max_rent(RULE, 2, d, tenant_utilities=["electric_service", "lights_refrig"],
                 ua_override=None, fees_monthly=D("25"), fees_year=2026)
    limit = (D("1732") * D("1.03") ** 2).quantize(D("0.01"))
    assert m == limit - ua - D("25")
    # A building-specific allowance replaces the schedule.
    assert utility_allowance(RULE, 2, date(2026, 8, 1), ["electric_service"], {"2": 20}) == D("20.00")


def test_exemption_starts_july_after_the_next_january_deadline() -> None:
    assert exemption_start(date(2026, 12, 1), RULE) == date(2027, 7, 1)
    assert exemption_start(date(2027, 1, 1), RULE) == date(2027, 7, 1)
    assert exemption_start(date(2027, 3, 1), RULE) == date(2028, 7, 1)


def test_labels() -> None:
    assert beds_for({"beds": "2.0", "label": "x"}) == (2, "entered")
    assert beds_for({"beds": None, "label": "Studio"}) == (0, "label")
    assert beds_for({"beds": None, "label": "2x1.5"}) == (2, "label")
    assert beds_for({"beds": None, "label": "1BR Rent"}) == (1, "label")
    assert beds_for({"beds": None, "label": "Large High"}) == (None, "missing")
    assert stream_matches_row("1BR Rent", "1br") and stream_matches_row("Studio", "studio")
    assert not stream_matches_row("1BR Rent (Renovated)", "1BR")
    assert is_property_tax_label("Real Estate Taxes") and is_property_tax_label("Property Tax")
    assert not is_property_tax_label("Payroll Taxes & Benefits")


def _facts(tax: str, water: str | None = None, sewer: str | None = None) -> DealFacts:
    return DealFacts(
        tax_annual=D(tax), water_annual=D(water) if water else None,
        sewer_annual=D(sewer) if sewer else None, test_date=date(2026, 8, 1),
        anchor=date(2026, 8, 1), fees_monthly=D("0"), tenant_utilities=[], ua_override=None,
    )


def _t(key, beds, sqft, count, rent, vacancy="0.05") -> UnitType:
    return UnitType(key=key, label=key, beds=beds, beds_source="entered", sqft=D(sqft),
                    count=count, stream_id=uuid.uuid4(), stream_units=count, rent=D(rent),
                    vacancy=D(vacancy))


def test_each_verdict() -> None:
    # 2026 limits, no allowance, no fees: M = 1348 studio, 1444 1BR, 1732 2BR.
    types = [
        _t("under", 0, "400", 10, "1200"),      # O < 0 -> exempt as is
        _t("cut", 1, "600", 10, "1500"),        # O = 56 -> small cut, exempt
        _t("high", 2, "900", 10, "2600"),       # O = 868 -> stays taxable
        UnitType(key="nobeds", label="nobeds", beds=None, beds_source="missing",
                 sqft=D("500"), count=2, stream_id=uuid.uuid4(), stream_units=2,
                 rent=D("1000"), vacancy=D("0.05")),
    ]
    rsf = D("400") * 10 + D("600") * 10 + D("900") * 10 + D("500") * 2  # 20,000
    a = analyse(types, _facts("120000"), RULE, D("25"))
    by = {t["key"]: t for t in a["types"]}
    assert by["under"]["verdict"] == "exempt_as_is" and by["under"]["exempt_units"] == 10
    assert by["cut"]["verdict"] == "exempt_cut" and by["cut"]["max_rent"] == 1444.0
    assert by["high"]["verdict"] == "taxable" and by["high"]["exempt_units"] == 0
    assert by["nobeds"]["verdict"] == "unknown" and by["nobeds"]["note"] == "Bedroom count needed"
    # T for a 600 sf unit = 120,000 x 600 / 20,000 / 12 = 300; gain = 300 - 56 x 0.95.
    assert by["cut"]["tax_per_unit_mo"] == float((D("120000") * 600 / rsf / 12).quantize(D("0.01")))
    assert by["cut"]["gain_per_unit_mo"] == pytest.approx(300 - 56 * 0.95, abs=0.01)
    assert a["tier"] is None  # no water/sewer entered
    assert any("Water and sewer" in w for w in a["warnings"])
    # Tax saved = the exempt floor area's share.
    assert a["tax_saved"] == pytest.approx(120000 * (4000 + 6000) / 20000, abs=1)


def test_bar_keeps_marginal_units_taxable() -> None:
    types = [_t("cut", 1, "600", 10, "1600")]  # O = 156; T = 1000 x 1/12 = 83
    a = analyse(types, _facts("10000"), RULE, D("25"))
    assert a["types"][0]["verdict"] == "taxable"
    a = analyse(types, _facts("30000"), RULE, D("25"))  # T = 250, gain = 250 - 148.2
    assert a["types"][0]["verdict"] == "exempt_cut"
    a = analyse(types, _facts("30000"), RULE, D("150"))  # gain 101.8 < 150 bar
    assert a["types"][0]["verdict"] == "taxable"


def test_ramp_top_up_to_tier_a() -> None:
    # A: cheap studios (50% of floor area) exempt as is; B: 1BRs a little
    # over, gain below the bar at tier B and on their own at tier A; topping
    # up enough of B to reach 70% earns tier A on everything and wins.
    # Per unit: T = 5, RAMP 183.33 (tier A) / 128.33 (tier B); B gives up
    # (1655 - 1444) x 0.95 = 200.45, so B alone never pays; 8 of B reach 70%.
    types = [_t("A", 0, "500", 20, "1200"), _t("B", 1, "500", 20, "1655")]
    facts = _facts("2400", water="40000", sewer="160000")
    a = analyse(types, facts, RULE, D("25"))
    by = {t["key"]: t for t in a["types"]}
    assert a["tier"] == "tier_a"
    assert a["low_income_share_pct"] >= 70.0
    assert by["A"]["exempt_units"] == 20
    assert by["B"]["verdict"] == "topup" and by["B"]["exempt_units"] == 8
    # Without water/sewer there is no tier to chase: B stays taxable.
    a2 = analyse(types, _facts("2400"), RULE, D("25"))
    assert {t["key"]: t["exempt_units"] for t in a2["types"]}["B"] == 0


def test_one_more_unit_to_tier_a_only_when_net_positive() -> None:
    # 13 of 20 equal units (65% of floor area) pay at tier B; one more unit
    # crosses 70% and lifts every affordable unit's water/sewer credit to
    # tier A. Per unit: T = 20, RAMP 91.67 (A) / 64.17 (B).
    def build(high_rent: str) -> list[UnitType]:
        return [_t("ok", 0, "500", 13, "1200"), _t("hi", 1, "500", 7, high_rent)]
    facts = _facts("4800", water="10000", sewer="40000")
    # Cheap extra unit: gives up (1700 - 1444) x 0.95 = 243.2 a month for
    # 111.67 of tax + tier A credit, a loss of 131.5; the 13 others gain
    # 27.5 a month each at tier A (357.5) -> net positive, so it is taken.
    a = analyse(build("1700"), facts, RULE, D("25"))
    by = {t["key"]: t for t in a["types"]}
    assert a["tier"] == "tier_a" and by["hi"]["exempt_units"] == 1
    assert by["hi"]["verdict"] == "topup"
    assert a["low_income_share_pct"] == 70.0
    # Expensive extra unit: gives up (3000 - 1444) x 0.95 = 1478 a month,
    # more than the 13 units' 357.5 a month of extra credit -> tier B.
    a = analyse(build("3000"), facts, RULE, D("25"))
    by = {t["key"]: t for t in a["types"]}
    assert a["tier"] == "tier_b" and by["hi"]["exempt_units"] == 0
    assert by["ok"]["exempt_units"] == 13


@pytest.mark.asyncio
@pytest.mark.integration
async def test_toggle_caps_rent_and_removes_exempt_tax(session: AsyncSession) -> None:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Affordable units")
    dm, inputs, stream, _opex = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    project.unit_mix = [{"id": "u1", "label": "1BR Units", "beds": 1, "avg_sqft": 650,
                         "unit_count": 8, "market_rent_per_unit": 1450}]
    stream.amount_per_unit_monthly = D("1600")  # above the 1BR limit -> a cut
    session.add(OperatingExpenseLine(
        project_id=project.id, label="Real Estate Taxes", annual_amount=D("60000"),
        escalation_rate_pct_annual=D("3"), active_in_phases=["lease_up", "stabilized", "exit"]))
    await session.flush()
    dm_id = dm.id

    await compute_cash_flows(dm_id, session)
    await session.commit()
    out = (await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.scenario_id == dm_id))).scalar_one()
    a = out.affordable_analysis
    assert a is not None and a["applied"] is False
    assert a["types"][0]["verdict"] == "exempt_cut" and a["exempt_units"] == 8
    noi_off = D(str(out.noi_stabilized))
    start = a["exempt_start_period"]

    async def tax_at(period):
        return D(str((await session.execute(select(CashFlowLineItem.net_amount).where(
            CashFlowLineItem.scenario_id == dm_id, CashFlowLineItem.period == period,
            CashFlowLineItem.label == "Real Estate Taxes"))).scalar_one()))

    late = start + 6
    tax_off = await tax_at(late)
    assert tax_off > 0

    inputs.npl_enabled = True
    await session.flush()
    await compute_cash_flows(dm_id, session)
    await session.commit()
    out = (await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.scenario_id == dm_id))).scalar_one()
    assert out.affordable_analysis["applied"] is True
    assert await tax_at(late) == 0  # every unit exempt
    if start > 0:
        assert await tax_at(start - 1) > 0  # taxed until the exemption starts
    rent = (await session.execute(select(CashFlowLineItem.adjustments).where(
        CashFlowLineItem.scenario_id == dm_id, CashFlowLineItem.period == late,
        CashFlowLineItem.income_stream_id == stream.id))).scalar_one()
    assert rent["affordable"]["capped"] is True and rent["affordable"]["units"] == 8
    # The tax saved outweighs the rent given up.
    assert D(str(out.noi_stabilized)) >= noi_off or start > 0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_no_tax_deal_is_not_told_the_tax_returns_when_the_program_ends(
    session: AsyncSession, monkeypatch,
) -> None:
    """FOLLOWUPS 324 (P2, Roseland in Portland): a loan's no-tax escrow takes
    the property tax out of every month, but the exemption panel said "after
    that the model charges full property tax" for the program's end. The
    warning now says what the cash flow does: no tax in any year."""
    from app.data import affordable_rules
    from app.models.capital import CapitalModule, VehicleType

    # The program ends inside the hold (Portland's own runs to June 2033).
    monkeypatch.setitem(affordable_rules.BUILTIN_RULE_SETS["portland_nplte"], "program_end_year", 2027)

    async def run(no_tax: bool, share: float | None = None) -> tuple[list[str], list]:
        org, user = await seed_org(session)
        opp = await seed_opportunity(session, org, user, name="Roseland")
        opp.city = "Portland"
        dm, _inputs, _stream, _opex = await seed_deal_model_with_financials(session, opp, user)
        project = (await session.execute(select(Project).where(Project.scenario_id == dm.id))).scalar_one()
        project.unit_mix = [{"id": "u1", "label": "1BR Units", "beds": 1, "avg_sqft": 650,
                             "unit_count": 8, "market_rent_per_unit": 1450}]
        session.add(OperatingExpenseLine(
            project_id=project.id, label="Real Estate Taxes", annual_amount=D("60000"),
            escalation_rate_pct_annual=D("3"), active_in_phases=["lease_up", "stabilized", "exit"]))
        if no_tax:
            session.add(CapitalModule(
                scenario_id=dm.id, label="Senior", vehicle_type=VehicleType.debt.value, stack_position=1,
                source={"amount": "500000", "interest_rate_pct": 5.0, "amort_term_years": 30,
                        "hold_term_years": 10, "tax_escrow": {
                            "no_tax": True, **({"exempt_share_pct": share} if share else {})}},
                carry={"carry_type": "pi", "io_rate_pct": 5.0, "amort_term_years": 30},
                exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
                active_phase_start="acquisition", active_phase_end="exit",
            ))
        await session.flush()
        dm_id = dm.id
        await compute_cash_flows(dm_id, session)
        await session.commit()
        out = (await session.execute(select(OperationalOutputs).where(
            OperationalOutputs.scenario_id == dm_id))).scalar_one()
        taxed = [D(str(t)) for t in (await session.execute(select(CashFlowLineItem.net_amount).where(
            CashFlowLineItem.scenario_id == dm_id,
            CashFlowLineItem.label == "Real Estate Taxes"))).scalars()]
        return [w for w in out.affordable_analysis["warnings"] if "program runs to" in w], taxed

    words, taxed = await run(no_tax=False)
    assert words == ["The program runs to June 2027: after that the model charges full property "
                     "tax and lifts the rent caps. A renewal would extend it."]
    assert taxed and any(t > 0 for t in taxed)

    words, taxed = await run(no_tax=True)
    assert not any(t > 0 for t in taxed)                          # no tax in any month
    assert len(words) == 1 and "charges none in any year, after the program ends too" in words[0]
    assert "full property tax" not in words[0]

    # A partial exemption charges the rest of the tax, and says so.
    words, taxed = await run(no_tax=True, share=71.2)
    assert any(t > 0 for t in taxed)
    assert "charges only the 28.8% the exemption does not cover, in every year" in words[0]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_bond_rule_says_when_its_set_aside_rests_on_rent_cuts_not_made(
    session: AsyncSession,
) -> None:
    """FOLLOWUPS 324 (P1): with the plan off, homes that count as set aside
    only after a rent cut are still rented at today's rents. The bond rule
    check still passes (no verdict changes) and says so; with the plan on,
    the rents are cut and the caveat goes."""
    from app.models.capital import CapitalModule, VehicleType

    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Cut homes")
    dm, inputs, stream, _opex = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    project.unit_mix = [{"id": "u1", "label": "1BR Units", "beds": 1, "avg_sqft": 650,
                         "unit_count": 8, "market_rent_per_unit": 1450}]
    stream.amount_per_unit_monthly = D("1600")  # above the 1BR limit -> a cut
    session.add(OperatingExpenseLine(
        project_id=project.id, label="Real Estate Taxes", annual_amount=D("60000"),
        escalation_rate_pct_annual=D("3"), active_in_phases=["lease_up", "stabilized", "exit"]))
    session.add(CapitalModule(
        scenario_id=dm.id, label="Bonds", vehicle_type=VehicleType.debt.value, stack_position=1,
        source={"amount": "500000", "interest_rate_pct": 5.0, "amort_term_years": 30,
                "hold_term_years": 10, "tax_status": "tax_exempt"},
        carry={"carry_type": "pi", "io_rate_pct": 5.0, "amort_term_years": 30},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    ))
    await session.flush()
    dm_id = dm.id

    async def rental() -> tuple[dict, dict]:
        await compute_cash_flows(dm_id, session)
        await session.commit()
        bonds = (await session.execute(select(CapitalModule).where(
            CapitalModule.scenario_id == dm_id))).scalar_one()
        await session.refresh(bonds)
        result = bonds.source["tax_check_result"]
        return (next(c for c in result["checks"] if c["key"] == "residential_rental"),
                result["properties"][0])

    check, prop = await rental()
    assert check["ok"] is True and prop["ok"] is True and prop["rents_not_cut"] == 8
    assert "keeps their current rents" in prop["note"]
    assert "rent cuts the cash flow does not make" in check["note"]

    inputs.npl_enabled = True
    await session.flush()
    check, prop = await rental()
    assert check["ok"] is True and "rents_not_cut" not in prop
    assert check["note"] == "Every property is new, substantially rehabilitated or set aside."


# ── Another place's program (FOLLOWUPS 304) ──────────────────────────────────

@pytest.mark.unit
@pytest.mark.parametrize("city, address, place", [
    ("Eugene", None, "Eugene"),
    (None, "5811 SE Boise St, Portland, OR 97206", "Portland"),
    (None, "BAILEY HILL ROAD BETWEEN WEST 18TH AVENUE & VILLAGE AVENUE | EUGENE, OREGON 97402", "EUGENE"),
    (None, "19109 SE Yamhill St, Portland (Rockwood), OR 97233", None),
    (None, None, None),
    ("  ", "", None),
])
def test_the_property_city_from_its_record_or_address(city, address, place) -> None:
    assert place_of(city, address) == place


@pytest.mark.unit
def test_portlands_program_covers_portland_and_an_unknown_city_only() -> None:
    assert RULE["places"] == ["Portland"]
    assert covers(RULE, "Portland") and covers(RULE, "portland ") and covers(RULE, None)
    assert not covers(RULE, "Eugene")
    assert covers({**RULE, "places": []}, "Eugene")          # a program that names no places


@pytest.mark.unit
def test_outside_the_program_no_home_counts_and_nothing_is_saved() -> None:
    a = analyse([_t("ok", 1, 650, 8, "1300")], _facts("40000"), RULE, D("25"))
    assert a["exempt_units"] == 8
    out = outside_program(a, RULE, "Eugene")
    assert out["exempt_units"] == 0 and out["tax_saved"] == 0 and out["annual_gain"] == 0
    assert out["outside_program"] == "Eugene"
    assert out["types"][0]["exempt_units"] == 0 and out["types"][0]["verdict"] == "outside_program"
    assert out["warnings"][0].startswith("This property is in Eugene.")
    # Trymax (Gresham) memo 12-20: the program's own notes (its end date, its
    # water and sewer credit, its utility allowance) say nothing here.
    assert len(out["warnings"]) == 1
    kept = outside_program(analyse([_t("ok", 1, 650, 8, "1300")], _facts("40000"), RULE, D("25")),
                           RULE, "Eugene", keep=["No start date on the deal's milestones."])
    assert kept["warnings"][1:] == ["No start date on the deal's milestones."]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_property_outside_portland_is_not_judged_by_portlands_limits(session: AsyncSession) -> None:
    """Churchill Village (Eugene) was scored against Portland's 60% limits,
    and the bond tax check passed its set-aside on them. Recorded in a city
    with no program in the app (Salem), the program is not applied, even
    with the toggle on."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Outside Portland")
    opp.city = "Salem"
    dm, inputs, stream, _opex = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    project.unit_mix = [{"id": "u1", "label": "1BR Units", "beds": 1, "avg_sqft": 650,
                         "unit_count": 8, "market_rent_per_unit": 1450}]
    session.add(OperatingExpenseLine(
        project_id=project.id, label="Real Estate Taxes", annual_amount=D("60000"),
        escalation_rate_pct_annual=D("3"), active_in_phases=["lease_up", "stabilized", "exit"]))
    inputs.npl_enabled = True
    await session.flush()
    dm_id = dm.id

    await compute_cash_flows(dm_id, session)
    await session.commit()
    out = (await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.scenario_id == dm_id))).scalar_one()
    a = out.affordable_analysis
    assert a["outside_program"] == "Salem" and a["applied"] is False and a["exempt_units"] == 0
    assert "Salem" in a["warnings"][0]
    assert not any("program runs to" in w or "RAMP" in w or "utility allowance" in w
                   for w in a["warnings"])
    taxed = [D(str(t)) for t in (await session.execute(select(CashFlowLineItem.net_amount).where(
        CashFlowLineItem.scenario_id == dm_id, CashFlowLineItem.label == "Real Estate Taxes"))).scalars()]
    assert taxed and all(t > 0 for t in taxed[-12:])          # still pays its tax


@pytest.mark.unit
def test_a_property_is_judged_by_its_own_citys_program() -> None:
    eugene = {**RULE, "key": "eugene_test", "name": "Eugene test program", "places": ["Eugene"]}
    sets = {"portland_nplte": RULE, "eugene_test": eugene}
    assert pick_rule(sets, "portland_nplte", "Portland") is RULE
    assert pick_rule(sets, "portland_nplte", "Eugene") is eugene
    assert pick_rule(sets, "portland_nplte", None) is RULE          # unknown city: the deal's choice
    assert pick_rule(sets, "portland_nplte", "Salem") is RULE       # no program there: judged outside
    assert pick_rule(sets, "", "Eugene") is eugene and pick_rule(sets, "missing", "Portland") is RULE


# ── Eugene's program (FOLLOWUPS 305) ────────────────────────────────────────

EUGENE = builtin_rule_sets()["eugene_lirhpte"]


@pytest.mark.unit
def test_eugenes_limits_allowances_and_timing() -> None:
    """City of Eugene FAQ 2026 (60% AMI rent limits), Homes for Good 2026
    allowances (Eugene, multi-family), apply before December 1, exempt from
    the next July 1."""
    july = date(2026, 7, 1)
    assert gross_limit(EUGENE, 2, july) == D("1329") and gross_limit(EUGENE, 3, july) == D("1535")
    assert gross_limit(EUGENE, 5, july) == D("1713")        # the misprinted 5-bedroom: the 4-bedroom limit
    all_electric = ["electric_service", "lights_refrig", "electric_heat", "electric_hot_water", "electric_cooking"]
    assert utility_allowance(EUGENE, 2, july, all_electric) == D("30") + 27 + 25 + 17 + 8
    assert utility_allowance(EUGENE, 2, july, ["water_eugene", "sewer_multifamily", "garbage"]) == 35 + 68 + 29
    assert application_deadline(date(2027, 1, 15), EUGENE) == date(2027, 11, 30)
    assert exemption_start(date(2027, 1, 15), EUGENE) == date(2028, 7, 1)
    assert exemption_start(date(2027, 12, 15), EUGENE) == date(2029, 7, 1)
    # Portland's timing is unchanged: the July after the January deadline.
    assert exemption_start(date(2027, 1, 1), RULE) == date(2027, 7, 1)


@pytest.mark.unit
def test_a_eugene_property_gets_eugenes_program() -> None:
    sets = builtin_rule_sets()
    assert pick_rule(sets, "portland_nplte", "Eugene")["key"] == "eugene_lirhpte"
    assert pick_rule(sets, "portland_nplte", "EUGENE")["key"] == "eugene_lirhpte"
    assert pick_rule(sets, "portland_nplte", "Portland")["key"] == "portland_nplte"


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_eugene_property_is_judged_by_eugenes_limits_and_its_capped_homes_pay_no_tax(
    session: AsyncSession,
) -> None:
    """Steph 12-20 ("Like Portland"): a Eugene property's homes at or under
    Eugene's limits are exempt, and the deal keeps the tax saved."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Eugene property")
    opp.address_raw = "1 Main St, Eugene, OR 97402"
    dm, inputs, stream, _opex = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    project.unit_mix = [{"id": "u1", "label": "1BR Units", "beds": 1, "avg_sqft": 650,
                         "unit_count": 8, "market_rent_per_unit": 1000}]
    stream.amount_per_unit_monthly = D("1000")   # under Eugene's 1-bedroom $1,107
    session.add(OperatingExpenseLine(
        project_id=project.id, label="Real Estate Taxes", annual_amount=D("60000"),
        escalation_rate_pct_annual=D("3"), active_in_phases=["lease_up", "stabilized", "exit"]))
    inputs.npl_enabled = True
    await session.flush()
    dm_id = dm.id

    await compute_cash_flows(dm_id, session)
    await session.commit()
    out = (await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.scenario_id == dm_id))).scalar_one()
    a = out.affordable_analysis
    assert a["rule_set"] == "eugene_lirhpte" and "outside_program" not in a
    assert a["applied"] is True and a["exempt_units"] == 8
    assert a["types"][0]["verdict"] == "exempt_as_is"
    assert not any("RAMP" in w for w in a["warnings"])        # no water discount in Eugene
    late = a["exempt_start_period"] + 6
    tax = (await session.execute(select(CashFlowLineItem.net_amount).where(
        CashFlowLineItem.scenario_id == dm_id, CashFlowLineItem.period == late,
        CashFlowLineItem.label == "Real Estate Taxes"))).scalar_one()
    assert D(str(tax)) == 0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_two_unit_types_sharing_a_name_each_count_their_own_homes(
    session: AsyncSession,
) -> None:
    """An OM's rent roll can list one name twice ("Studio 1 Bath" at two
    rents), each row with its own "{label} Rent" line. Each row counts its
    own line's homes: matched by name alone, both rows took the first line
    and were capped at its 5 homes, so 17 studios read as 10 (the Topanga
    deal's 35 homes read as 24 in the bond tax check)."""
    import uuid as _uuid

    from app.models.capital import CapitalModule, VehicleType
    from app.models.deal import IncomeStream, IncomeStreamType

    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Two studio lines")
    dm, _inputs, stream, _opex = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    project.unit_mix = [
        {"id": "u1", "label": "Studio 1 Bath", "beds": 0, "avg_sqft": 400, "unit_count": 12},
        {"id": "u2", "label": "Studio 1 Bath", "beds": 0, "avg_sqft": 400, "unit_count": 5},
    ]
    # The smaller line first: the order that lost homes.
    stream.label, stream.unit_count = "Studio 1 Bath Rent", 5
    stream.amount_per_unit_monthly = D("995")
    second_id = _uuid.uuid4()
    session.add(IncomeStream(
        id=second_id, project_id=project.id, stream_type=IncomeStreamType.residential_rent,
        label="Studio 1 Bath Rent", unit_count=12, amount_per_unit_monthly=D("965"),
        stabilized_occupancy_pct=D("95"), escalation_rate_pct_annual=D("3"),
        active_in_phases=list(stream.active_in_phases)))
    session.add(OperatingExpenseLine(
        project_id=project.id, label="Real Estate Taxes", annual_amount=D("30000"),
        escalation_rate_pct_annual=D("3"), active_in_phases=["lease_up", "stabilized", "exit"]))
    session.add(CapitalModule(
        scenario_id=dm.id, label="Bonds", vehicle_type=VehicleType.debt.value, stack_position=1,
        source={"amount": "500000", "interest_rate_pct": 5.0, "amort_term_years": 30,
                "hold_term_years": 10, "tax_status": "tax_exempt"},
        carry={"carry_type": "pi", "io_rate_pct": 5.0, "amort_term_years": 30},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    ))
    await session.flush()
    dm_id, first_id = dm.id, stream.id

    await compute_cash_flows(dm_id, session)
    await session.commit()
    out = (await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.scenario_id == dm_id))).scalar_one()
    a = out.affordable_analysis
    assert a["total_units"] == 17
    by_row = {t["key"]: t for t in a["types"]}
    assert by_row["u1"]["count"] == 12 and by_row["u1"]["stream_id"] == str(second_id)
    assert by_row["u2"]["count"] == 5 and by_row["u2"]["stream_id"] == str(first_id)
    assert a["exempt_units"] <= 17

    bonds = (await session.execute(select(CapitalModule).where(
        CapitalModule.scenario_id == dm_id))).scalar_one()
    await session.refresh(bonds)
    prop = bonds.source["tax_check_result"]["properties"][0]
    assert prop["units"] == 17
    assert prop["restricted_units"] == a["exempt_units"]
