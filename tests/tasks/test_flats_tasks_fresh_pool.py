"""The FLATS scheduled tasks survive a worker process another task has used.

Celery runs many tasks in one process, each with its own event loop. A pooled
connection left by an earlier task belongs to a closed loop, and the next task
to pick it up fails. These run each task twice in one process against the real
test database, with the service work replaced by one query.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.tasks import flats_flags, flats_probe, fresh_pool
from tests.conftest import TEST_DATABASE_URL

pytestmark = pytest.mark.integration


@pytest.fixture
def used_pool(monkeypatch):
    """A pooled engine (as in production) holding a connection from a closed loop."""
    engine = create_async_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(fresh_pool, "engine", engine)
    monkeypatch.setattr(flats_flags, "AsyncSessionLocal", factory)
    monkeypatch.setattr(flats_probe, "AsyncSessionLocal", factory)

    async def earlier_task() -> None:
        async with factory() as session:
            await session.execute(text("SELECT 1"))

    asyncio.run(earlier_task())
    assert engine.pool.checkedin() == 1
    return engine


def test_nightly_flags_after_another_task(used_pool, monkeypatch):
    async def sync(session):
        await session.execute(text("SELECT 1"))
        return SimpleNamespace(run_id=1, opened=0, updated=0, cleared=0, skipped=0)

    async def check(session):
        await session.execute(text("SELECT 1"))
        return SimpleNamespace(ok=True, report={"rows": 3})

    monkeypatch.setattr(flats_flags, "sync_instances", sync)
    monkeypatch.setattr(flats_flags, "nightly_check", check)
    for _ in range(2):
        assert flats_flags.flats_flags_nightly_task.run()["check_rows"] == 3
    assert used_pool.pool.checkedin() == 0


def test_source_probe_after_another_task(used_pool, monkeypatch):
    async def probe(session, log):
        await session.execute(text("SELECT 1"))
        return SimpleNamespace(id=7, status="ok", findings=[], seconds=None)

    async def due(session, today):
        await session.execute(text("SELECT 1"))
        return True

    monkeypatch.setattr(flats_probe, "run_probe", probe)
    monkeypatch.setattr(flats_probe, "probe_due", due)
    for _ in range(2):
        assert flats_probe.flats_probe_task.run()["probe_id"] == 7
    assert used_pool.pool.checkedin() == 0


def test_source_probe_does_nothing_when_the_month_s_is_done(used_pool, monkeypatch):
    async def due(session, today):
        return False

    async def probe(session, log):
        raise AssertionError("the counties were asked twice in a month")

    monkeypatch.setattr(flats_probe, "probe_due", due)
    monkeypatch.setattr(flats_probe, "run_probe", probe)
    assert flats_probe.flats_probe_task.run() == {"probe_id": None, "status": "not due"}


@pytest.mark.unit
def test_the_source_check_is_asked_for_every_morning():
    """Once a month, a check that died waited a month: none ran from 2026-09-20 to 12-28."""
    from app.tasks.celery_app import celery_app

    when = celery_app.conf.beat_schedule["flats-source-probe-monthly"]["schedule"]
    assert len(when.day_of_month) == 31 and when.hour == {9}
