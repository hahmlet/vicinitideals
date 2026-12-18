"""CashFlow, CashFlowLineItem, OperationalOutputs models (Scenario-level)."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class PeriodType(str, enum.Enum):
    acquisition = "acquisition"
    hold = "hold"
    pre_construction = "pre_construction"
    minor_renovation = "minor_renovation"
    major_renovation = "major_renovation"
    conversion = "conversion"
    construction = "construction"
    lease_up = "lease_up"
    stabilized = "stabilized"
    exit = "exit"


class LineItemCategory(str, enum.Enum):
    income = "income"
    expense = "expense"
    debt_service = "debt_service"
    capex_reserve = "capex_reserve"
    capital_event = "capital_event"


class CashFlow(Base):
    __tablename__ = "cash_flows"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scenarios.id"), nullable=False
    )
    # Per-project output routing (added in migration 0050). Nullable during
    # the backfill window; the engine populates it on every new row so the
    # Underwriting rollup can sum per-project CF rows.
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
    )
    period: Mapped[int] = mapped_column(Integer, nullable=False)
    period_type: Mapped[PeriodType] = mapped_column(String(60), nullable=False)
    gross_revenue: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    vacancy_loss: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    effective_gross_income: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    operating_expenses: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    capex_reserve: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    noi: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    debt_service: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    net_cash_flow: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    cumulative_cash_flow: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)

    # Relationships
    scenario: Mapped["Scenario"] = relationship(  # type: ignore[name-defined]
        "Scenario", back_populates="cash_flows"
    )


class CashFlowLineItem(Base):
    __tablename__ = "cash_flow_line_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scenarios.id"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
    )
    period: Mapped[int] = mapped_column(Integer, nullable=False)
    income_stream_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("income_streams.id"), nullable=True
    )
    category: Mapped[LineItemCategory] = mapped_column(String(60), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    base_amount: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    adjustments: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    net_amount: Mapped[object] = mapped_column(Numeric(18, 6), nullable=False, default=0)

    # Relationships
    scenario: Mapped["Scenario"] = relationship(  # type: ignore[name-defined]
        "Scenario", back_populates="cash_flow_line_items"
    )
    income_stream: Mapped["IncomeStream | None"] = relationship(  # type: ignore[name-defined]
        "IncomeStream", back_populates="cash_flow_line_items"
    )


class OperationalOutputs(Base):
    __tablename__ = "operational_outputs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("scenarios.id"),
        nullable=False,
    )
    # Per-project output routing (added in migration 0050). Phase 2b
    # (migration 0051) swapped UNIQUE(scenario_id) for
    # UNIQUE(scenario_id, project_id) — see __table_args__ below — so a
    # scenario may now have N rows, one per project.
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
    )
    total_project_cost: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    equity_required: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    total_timeline_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    noi_stabilized: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    cap_rate_on_cost_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    dscr: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    project_irr_levered: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    project_irr_unlevered: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    debt_yield_pct: Mapped[object | None] = mapped_column(Numeric(18, 6), nullable=True)
    # 5x5 sensitivity matrix: {param_x, param_y, values: [[...]]}
    sensitivity_matrix: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Most recent bank-account proof result (from compute_cash_flows).
    # Shape: {opening_cash, min_balance, min_balance_date, max_shortfall,
    # max_shortfall_date, is_solvent, co_period, stabilized_period,
    # months_simulated, use_line_action?}.
    bank_account_proof: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Float-earnings (T-bond yield on Day-1 draws) per-source results.
    # Shape: {"sources": [{float_source_id, parent_module_id, total_earnings,
    # paydown_amount, dev_fee_topup_amount, paydown_debt_module_id,
    # paydown_milestone_id, schedule: [{period, opening_balance,
    # monthly_earnings, closing_balance}], warnings}], "warnings": [...]}.
    # Always written (None when no float_earnings sources exist) so stale
    # data clears when the user removes the last float source.
    float_earnings_series: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Deferred Dev Fee balance series (Phase B float-earnings). Shape:
    # {"opening_at_close": Decimal, "periods": [{"period": int,
    # "opening_balance": Decimal, "paydown_amount": Decimal,
    # "paydown_sources": {"waterfall": Decimal, "float_topup": Decimal},
    # "closing_balance": Decimal}], "fully_paid_period": int | None}.
    # None when scenario has no deferred Dev Fee balance > 0.
    dev_fee_balance_series: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Affordable units for a property tax exemption (FOLLOWUPS 273): the
    # engine's per-unit-type answer (app/engines/affordable.analyse) plus
    # "applied" (the deal's toggle). None when the project has no unit mix
    # or rent lines to decide on.
    affordable_analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # What the sponsor's side receives at closing and each year, by source,
    # and what it put in (FOLLOWUPS 285; app/engines/sponsor_earnings.py).
    # Written by the waterfall engine; None when there is nothing to show.
    sponsor_earnings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Where each projection year's cash goes, from NOI down to who was paid
    # (FOLLOWUPS 285; app/engines/yearly_cash.py). Written by the waterfall.
    yearly_cash: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # The replacement reserve account by year: paid in, spent on capital
    # items, paid beyond the reserve, returned at the sale (FOLLOWUPS 290;
    # app/engines/reserve_account.py). Written by the cash flow engine when
    # the property's plan has capital items; None otherwise.
    replacement_reserve_account: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    computed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "scenario_id", "project_id", name="uq_operational_outputs_scenario_project"
        ),
    )

    # Relationships
    scenario: Mapped["Scenario"] = relationship(  # type: ignore[name-defined]
        "Scenario", back_populates="operational_outputs"
    )
