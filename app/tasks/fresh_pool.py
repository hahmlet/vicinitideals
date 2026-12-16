"""Run one Celery task body with the shared DB pool emptied around it.

Celery's prefork worker reuses a process, and each task's ``asyncio.run()``
makes a new event loop, but a pooled asyncpg connection stays bound to the
loop it was opened on. A task that picks one up from an earlier task dies with
"got Future attached to a different loop". The FLATS nightly flag task failed
this way on 2026-12-15, after another task had run in the same process. Emptying
the pool before the body drops what earlier tasks left; emptying it after
leaves nothing for the next one.
"""

from __future__ import annotations

from collections.abc import Awaitable
from typing import TypeVar

from app.db import engine

T = TypeVar("T")


async def with_fresh_pool(body: Awaitable[T]) -> T:
    """Await ``body`` with ``app.db.engine``'s pool disposed before and after."""
    try:
        await engine.dispose()
        return await body
    finally:
        await engine.dispose()
