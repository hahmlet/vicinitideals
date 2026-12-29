"""No test may wait on a DNS lookup for the compose network's Redis host.

The daily GitHub run of 2026-12-29 failed on that wait: see tests/conftest.py.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from app.api import rate_limit
from app.config import settings


def test_every_redis_address_is_a_closed_local_port():
    for url in (settings.redis_url, settings.celery_broker_url, settings.celery_result_backend):
        assert (urlsplit(url).hostname, urlsplit(url).port) == ("127.0.0.1", 1)


async def test_the_rate_limiter_allows_without_dialling(caplog):
    assert await rate_limit.check_rate_limit("k", 0, 60) is True
    assert "Rate limit check failed" not in caplog.text
