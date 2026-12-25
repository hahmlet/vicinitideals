"""A save is committed before its response leaves the server.

The daily CI of 2026-12-24 computed a deal, got its 200, opened the builder
and still saw "has edits since last compute": FastAPI runs a dependency's exit
code (our commit) after the response is sent unless it is function-scoped, so
the next page could read the rows from before the compute. The same order let
a save that failed at the commit answer 200.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI

import app.db as app_db
from app.api.deps import DBSession


class _FakeSession:
    def __init__(self, events: list[str], fail: bool = False) -> None:
        self.events = events
        self.fail = fail

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def commit(self) -> None:
        self.events.append("commit")
        if self.fail:
            raise RuntimeError("commit refused")

    async def rollback(self) -> None:
        self.events.append("rollback")

    async def close(self) -> None:
        return None


async def _post_save(events: list[str]) -> None:
    api = FastAPI()

    @api.post("/save")
    async def save(session: DBSession) -> dict[str, bool]:
        events.append("route")
        return {"ok": True}

    async def receive() -> dict:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict) -> None:
        if message["type"] == "http.response.start":
            events.append(f"response {message['status']}")

    await api(
        {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": "POST", "scheme": "http", "path": "/save", "raw_path": b"/save",
            "query_string": b"", "root_path": "", "headers": [],
            "client": ("test", 1), "server": ("test", 80),
        },
        receive,
        send,
    )


@pytest.mark.asyncio
async def test_commit_runs_before_the_response(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []
    monkeypatch.setattr(app_db, "AsyncSessionLocal", lambda: _FakeSession(events))
    await _post_save(events)
    assert events == ["route", "commit", "response 200"]


@pytest.mark.asyncio
async def test_a_failed_commit_is_not_a_200(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []
    monkeypatch.setattr(app_db, "AsyncSessionLocal", lambda: _FakeSession(events, fail=True))
    with pytest.raises(RuntimeError, match="commit refused"):
        await _post_save(events)
    assert "response 200" not in events
    assert "response 500" in events
