"""Recompute every active deal through the normal compute endpoint and
report how the headline returns moved.

Written for the 2026-12-10 returns fix (levered / unlevered IRR series and
the waterfall's loan tiers): stored outputs only change when a deal is
recomputed, so after deploying an engine change that moves the returns, run
this once so every deal shows the new numbers. It calls
``POST /api/models/{id}/compute`` — exactly what the Compute button does —
so nothing is written that a click would not write.

Run inside the api container (needs VICINITIDEALS_API_KEY):
    python scripts/recompute_all_returns.py              # dry run: list deals
    python scripts/recompute_all_returns.py --apply      # recompute + report
    python scripts/recompute_all_returns.py --apply --scenario-id <uuid>
"""

from __future__ import annotations

import argparse
import asyncio
import os
import uuid

import httpx
from sqlalchemy import func, not_, select

from app.db import AsyncSessionLocal
from app.models.cashflow import OperationalOutputs
from app.models.deal import Scenario
from app.models.project import Project

BASE_URL = os.environ.get("POST_DEPLOY_BASE_URL", "http://127.0.0.1:8000")
API_KEY = os.environ.get("VICINITIDEALS_API_KEY", "")
_TEST_NAME_REGEX = r"phase\s+\w+\s+test\s+\w+"  # mirrors backfill_bank_account_proof.py


async def _targets(scenario_id: uuid.UUID | None) -> list[tuple[uuid.UUID, str]]:
    async with AsyncSessionLocal() as session:
        hn = func.coalesce(Scenario.name, "")
        stmt = (
            select(Scenario.id, hn)
            .where(Scenario.is_active.is_(True))
            .where(not_(hn.ilike("%e2e%")) & not_(hn.op("~*")(_TEST_NAME_REGEX)))
            .order_by(Scenario.id)
        )
        if scenario_id is not None:
            stmt = stmt.where(Scenario.id == scenario_id)
        return [(r[0], r[1]) for r in (await session.execute(stmt)).all()]


async def _returns(scenario_id: uuid.UUID) -> tuple:
    """(levered, unlevered) IRR % of the deal's first project."""
    async with AsyncSessionLocal() as session:
        row = (
            await session.execute(
                select(OperationalOutputs.project_irr_levered, OperationalOutputs.project_irr_unlevered)
                .join(Project, Project.id == OperationalOutputs.project_id)
                .where(OperationalOutputs.scenario_id == scenario_id)
                .order_by(Project.created_at.asc())
                .limit(1)
            )
        ).first()
        return (row[0], row[1]) if row else (None, None)


def _fmt(v) -> str:
    return "—" if v is None else f"{float(v):6.2f}%"


async def run(apply: bool, scenario_id: uuid.UUID | None) -> None:
    targets = await _targets(scenario_id)
    print(f"{len(targets)} active deal(s). Mode: {'APPLY' if apply else 'DRY-RUN'}")
    if not apply:
        for sid, name in targets:
            print(f"  {sid}  {name}")
        return
    if not API_KEY:
        raise SystemExit("VICINITIDEALS_API_KEY is not set")
    print(f"{'deal':40}  {'levered before':>14} {'after':>8}   {'unlevered before':>16} {'after':>8}")
    failed = 0
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=600) as client:
        for sid, name in targets:
            lev0, unl0 = await _returns(sid)
            resp = await client.post(f"/api/models/{sid}/compute", headers={"X-API-Key": API_KEY})
            if resp.status_code >= 400:
                failed += 1
                print(f"{name[:40]:40}  COMPUTE FAILED {resp.status_code}: {resp.text[:120]}")
                continue
            lev1, unl1 = await _returns(sid)
            print(f"{name[:40]:40}  {_fmt(lev0):>14} {_fmt(lev1):>8}   {_fmt(unl0):>16} {_fmt(unl1):>8}")
    print(f"done: {len(targets) - failed} recomputed, {failed} failed")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--scenario-id", type=uuid.UUID, default=None)
    a = p.parse_args()
    asyncio.run(run(a.apply, a.scenario_id))


if __name__ == "__main__":
    main()
