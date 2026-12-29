"""Work needed once per process is done once, however many threads ask (FOLLOWUPS 581)."""

from __future__ import annotations

import threading
import time

import pytest

from app.services.once import once, once_per_key

pytestmark = pytest.mark.unit


def _together(n: int, ask) -> list:
    got: list = []
    threads = [threading.Thread(target=lambda: got.append(ask())) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    return got


def test_threads_that_ask_together_share_one_answer():
    made: list[int] = []

    @once
    def slow() -> object:
        made.append(1)
        time.sleep(0.05)
        return object()

    got = _together(6, slow)
    assert len(made) == 1 and len(got) == 6 and len({id(g) for g in got}) == 1
    slow.cache_clear()
    slow()
    assert len(made) == 2


def test_one_can_ask_another_and_a_failure_is_tried_again():
    tries: list[int] = []

    @once
    def inner() -> int:
        tries.append(1)
        if len(tries) == 1:
            raise RuntimeError("first time")
        return 7

    @once
    def outer() -> int:
        return inner() + 1

    with pytest.raises(RuntimeError):
        outer()
    assert outer() == 8 and outer() == 8 and len(tries) == 2


def test_one_answer_a_key_and_another_key_does_not_wait():
    made: list[str] = []
    hold = threading.Event()

    @once_per_key
    def slow(key: str) -> str:
        made.append(key)
        if key == "a":
            assert hold.wait(10)
        return key * 2

    waiting = [threading.Thread(target=slow, args=("a",)) for _ in range(3)]
    for t in waiting:
        t.start()
    assert slow("b") == "bb"  # answered while "a" is still being worked out
    hold.set()
    for t in waiting:
        t.join(10)
    assert slow("a") == "aa" and sorted(made) == ["a", "b"]
    slow.cache_clear()
    slow("a")
    assert sorted(made) == ["a", "a", "b"]


def test_a_page_opened_during_the_warming_shares_its_reading(monkeypatch):
    """The page check's first opening and the warming read the same documents."""
    from types import SimpleNamespace

    from app.api.routers import ui_flats_check as check

    at_once, most = 0, 0
    guard = threading.Lock()

    def read(layer, signed):
        nonlocal at_once, most
        with guard:
            at_once += 1
            most = max(most, at_once)
        time.sleep(0.02)
        with guard:
            at_once -= 1
        return []

    monkeypatch.setattr(check, "_read_rows", read)
    layer = SimpleNamespace(layer="or/nowhere/once")
    _together(4, lambda: check._rows(layer, set()))
    assert most == 1


def test_the_start_up_warming_is_one_thread_with_the_page_check_first(monkeypatch):
    from app.api.main import app
    from app.api.routers import ui_flats, ui_flats_check, ui_flats_code
    from flats.provenance import spelling, store

    ran: list[str] = []

    def failing() -> None:
        ran.append("code")
        raise RuntimeError("one step failing leaves the others")

    monkeypatch.setattr(store, "_FROZEN", {})
    monkeypatch.setattr(ui_flats_check, "warm", lambda: ran.append("check"))
    monkeypatch.setattr(ui_flats_check, "warm_cities", lambda: ran.append("cities"))
    monkeypatch.setattr(ui_flats_code, "warm", failing)
    monkeypatch.setattr(ui_flats, "warm_reading", lambda: ran.append("reading"))
    monkeypatch.setattr(spelling, "warm", lambda: ran.append("spelling"))
    before = set(threading.enumerate())
    next(f for f in app.router.on_startup if f.__name__ == "_warm_flats_check")()
    for t in set(threading.enumerate()) - before:
        t.join(10)
    assert ran == ["check", "cities", "code", "reading", "spelling"]
