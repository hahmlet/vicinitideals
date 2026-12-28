"""The monthly county-source check -- the one automated piece of the county copy.

Steph's condition on keeping the screen's copy of the county map in this
database (HUMAN_TODO 20, 2026-09-19): no automated connection unless there
is a failure-state warning. This task is that connection, and it can only
warn. It wakes every morning and does nothing unless the month's check is
still owed (``flats_refresh.probe_due``: due on the 3rd). Until 2026-12-28 it
woke on the 3rd alone, and a run that died there -- a reused worker's old
database connection, the fault fixed on 12-15 -- left no row and no second
try for a month. Once a month it asks each source in ``flats/config/pipeline.yaml``
whether it is still what the copy in use was taken from and writes one
``flats.probes`` row; the Lots pages turn the newest row into a banner.
It downloads nothing and changes nothing in the copy. There is no refresh
task, and none is planned: a refresh is a person running the runbook.
"""

from __future__ import annotations

import asyncio
import datetime as dt
from typing import Any

from celery.utils.log import get_task_logger

from app.db import AsyncSessionLocal
from app.services.flats_refresh import probe_due, run_probe
from app.tasks.celery_app import celery_app
from app.tasks.fresh_pool import with_fresh_pool

logger = get_task_logger(__name__)


@celery_app.task(name="app.tasks.flats_probe.flats_probe_task", bind=True)
def flats_probe_task(self) -> dict[str, Any]:
    """Daily: if this month's check is owed, probe every county source against the copy in use and write one row."""
    del self
    return asyncio.run(with_fresh_pool(_probe()))


async def _probe() -> dict[str, Any]:
    async with AsyncSessionLocal() as session:
        if not await probe_due(session, dt.datetime.now(dt.UTC).date()):
            return {"probe_id": None, "status": "not due"}
        row = await run_probe(session, log=logger.info)
        await session.commit()
        summary = {
            "probe_id": row.id,
            "status": row.status,
            "findings": len(row.findings),
            "not_ok": [f for f in row.findings if f["finding"] != "ok"],
            "seconds": float(row.seconds) if row.seconds is not None else None,
        }
    logger.info("flats_probe: %s (%s findings, %s not ok)", row.status, len(row.findings), len(summary["not_ok"]))
    return summary
