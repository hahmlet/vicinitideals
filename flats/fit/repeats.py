"""Two measurements a lot's screen asks for again and again, each worked out once a lot (FOLLOWUPS 574).

A screen reads one lot under many foundations, stair fixes and plans, and most
of those ask the same of the same shapes. The speed audit of 2026-12-28 found
98% of the calls of :func:`flats.fit.frontage._first_seen` and 97% of those of
:func:`flats.fit.outdoor.largest_square` to be repeats, some 7% of scan time.

:func:`kept` hands back the answer to exactly the same question. What keeps it
from ever being another question's:

- **The key is the inputs themselves**, not their names: every coordinate of
  every shape, byte for byte, and every number. Nothing is told apart by an
  object's identity, so a thing changed after it was asked about is a new
  question.
- **It lasts one lot.** Nothing is remembered outside :func:`a_run_of_lots`
  (the lot page, the tests), and :func:`next_lot` empties it before each lot.
- **It is small.** Past :data:`KEPT` answers of a kind the one asked longest
  ago goes, and is worked out again if it is asked again.
- **Nobody can change it.** An array handed out is read-only.
"""

from __future__ import annotations

import contextlib
import contextvars
from collections import OrderedDict
from typing import Callable, Hashable, Iterator, TypeVar

import numpy as np

T = TypeVar("T")

#: Answers kept of one kind of question. A lot asks some 70 different ones of
#: ``first seen`` and 15 of ``largest square``; at some 15 KB each, key and
#: all, this is at most a few megabytes.
KEPT = 256

_HELD: contextvars.ContextVar[dict[str, OrderedDict[Hashable, object]] | None] = contextvars.ContextVar(
    "repeats", default=None
)


@contextlib.contextmanager
def a_run_of_lots() -> Iterator[None]:
    """Answers are kept in here, for the lot being screened (:func:`next_lot`)."""
    token = _HELD.set({})
    try:
        yield
    finally:
        _HELD.reset(token)


def next_lot() -> None:
    """Forget every answer: another lot begins."""
    held = _HELD.get()
    if held is not None:
        held.clear()


def on() -> bool:
    """Whether answers are being kept: a key is not worth making where not."""
    return _HELD.get() is not None


def kept(kind: str, key: Hashable, ask: Callable[[], T]) -> T:
    """``ask()``, or its answer where this lot asked this ``kind`` of question
    with exactly this ``key``, which must hold all the answer rests on."""
    held = _HELD.get()
    if held is None:
        return ask()
    answers = held.setdefault(kind, OrderedDict())
    if key in answers:
        answers.move_to_end(key)
        return answers[key]  # type: ignore[return-value]
    got = ask()
    if isinstance(got, np.ndarray):
        got.flags.writeable = False
    answers[key] = got
    if len(answers) > KEPT:
        answers.popitem(last=False)
    return got
