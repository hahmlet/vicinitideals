"""A lot's repeated measurements are worked out once, and never answer another question (FOLLOWUPS 574)."""

from __future__ import annotations

import random
from types import SimpleNamespace

import numpy as np
import pytest
import shapely
from shapely.geometry import box

from flats.fit import frontage, outdoor, repeats
from flats.ingest import quadfit


def _looks(x0: float = 0.0, n: int = 40, reach: float = 120.0):
    at = np.stack([x0 + np.arange(n) + 0.5, np.zeros(n)], axis=1)
    return shapely.points(at), shapely.linestrings(np.stack([at, at + [0.0, reach]], axis=1))


@pytest.fixture
def worked(monkeypatch):
    """How often each measurement was really taken."""
    n = SimpleNamespace(seen=0, square=0)
    seen, largest = frontage._seen, outdoor._largest

    def count_seen(*a):
        n.seen += 1
        return seen(*a)

    def count_largest(*a):
        n.square += 1
        return largest(*a)

    monkeypatch.setattr(frontage, "_seen", count_seen)
    monkeypatch.setattr(outdoor, "_largest", count_largest)
    return n


def test_the_same_question_is_worked_out_once_a_lot(worked) -> None:
    shape, ground = box(5, 20, 30, 40), box(0, 0, 40, 60)
    with repeats.a_run_of_lots():
        for lot in (1, 2):
            repeats.next_lot()
            for _ in range(5):
                # Made anew each time, as the screen makes them.
                frontage._first_seen(*_looks(), shapely.from_wkb(shape.wkb))
                outdoor.largest_square(shapely.from_wkb(ground.wkb), iter([0.0, 30.0]), min_area_sqft=100)
            assert (worked.seen, worked.square) == (lot, lot)


def test_nothing_is_kept_outside_a_run_of_lots(worked) -> None:
    for _ in range(3):
        frontage._first_seen(*_looks(), box(5, 20, 30, 40))
        outdoor.largest_square(box(0, 0, 40, 60), [0.0])
    assert (worked.seen, worked.square) == (3, 3)
    with repeats.a_run_of_lots():
        frontage._first_seen(*_looks(), box(5, 20, 30, 40))
    assert not repeats.on()


def test_every_input_makes_another_question(worked) -> None:
    ground = box(0, 0, 40, 60)
    with repeats.a_run_of_lots():
        frontage._first_seen(*_looks(), box(5, 20, 30, 40))
        frontage._first_seen(*_looks(), box(5, 20, 30, 40 + 1e-12))
        frontage._first_seen(*_looks(), box(5, 20 + 1e-12, 30, 40))
        frontage._first_seen(*_looks(1e-9), box(5, 20, 30, 40))
        frontage._first_seen(*_looks(reach=121.0), box(5, 20, 30, 40))
        frontage._first_seen(*_looks(n=39), box(5, 20, 30, 40))
        # The same looks, met from another place.
        pts, lines = _looks()
        frontage._first_seen(_looks(0.25)[0], lines, box(5, 20, 30, 40))
        # An outline is not the ground inside it.
        frontage._first_seen(pts, lines, box(5, 20, 30, 40).boundary)
        assert worked.seen == 8
        asked = [
            outdoor.largest_square(ground, [0.0]),
            outdoor.largest_square(ground, [0.0], min_area_sqft=5000.0),
            outdoor.largest_square(ground, [0.0], res=0.25),
            outdoor.largest_square(ground, [17.0]),
            outdoor.largest_square(ground, [17.0, 0.0]),
            outdoor.largest_square(box(0, 0, 40 - 1e-9, 60), [0.0]),
        ]
        assert worked.square == 6
        assert asked[1] == 0.0 and asked[0] > 0


def test_answers_are_those_worked_out_afresh() -> None:
    rng = random.Random(574)
    shapes = [
        shapely.affinity.rotate(box(x, y, x + w, y + d), a)
        for x, y, w, d, a in (
            (rng.uniform(-5, 30), rng.uniform(1, 60), rng.uniform(3, 30), rng.uniform(3, 40), rng.uniform(0, 90))
            for _ in range(12)
        )
    ]
    questions = [(rng.choice(shapes), rng.choice([0.0, 0.25, 3.0]), rng.choice([0.0, 12.5, 45.0])) for _ in range(120)]
    plain = [
        (frontage._first_seen(*_looks(x), s), outdoor.largest_square(s, [a, 0.0], min_area_sqft=50)) for s, x, a in questions
    ]
    with repeats.a_run_of_lots():
        for (s, x, a), (seen, square) in zip(questions, plain, strict=True):
            assert np.array_equal(frontage._first_seen(*_looks(x), s), seen)
            assert outdoor.largest_square(s, [a, 0.0], min_area_sqft=50) == square


def test_a_kept_answer_cannot_be_changed_and_few_are_kept(monkeypatch) -> None:
    monkeypatch.setattr(repeats, "KEPT", 3)
    with repeats.a_run_of_lots():
        got = frontage._first_seen(*_looks(), box(5, 20, 30, 40))
        with pytest.raises(ValueError):
            got[0] = 1.0
        asked = []
        for k in (1, 2, 3, 1, 4, 1, 2):
            repeats.kept("k", k, lambda k=k: asked.append(k) or k)
        assert asked == [1, 2, 3, 4, 2]  # 2 went when 4 came: the longest unasked


def test_the_scan_forgets_between_lots(monkeypatch) -> None:
    """Each lot of a worker's chunk starts with nothing kept."""
    held = []

    class Stop(Exception):
        pass

    def lot_from_row(row, *_):
        held.append(dict(repeats._HELD.get()))
        repeats.kept("k", row["TLID"], lambda: 1)
        if row["TLID"] == "last":
            raise Stop
        return SimpleNamespace(second=None)

    # The rest of the lot's screen is not this test's: nothing to screen it for.
    monkeypatch.setitem(quadfit._WORKER, "rules", SimpleNamespace(layers={}))
    monkeypatch.setitem(quadfit._WORKER, "corridors", ())
    for name in ("policy", "relief", "step_deg"):
        monkeypatch.setitem(quadfit._WORKER, name, None)
    monkeypatch.setitem(quadfit._WORKER, "designs", [])
    monkeypatch.setattr(quadfit, "lot_from_row", lot_from_row)
    monkeypatch.setattr(quadfit, "with_steep", lambda lot, _: SimpleNamespace(second=None, strip_reading=None, searches=None))
    monkeypatch.setattr(quadfit.lower_floor, "screened", lambda *a, **k: [])
    monkeypatch.setattr(quadfit.turned_last, "screened", lambda *a, **k: [])
    with pytest.raises(Stop):
        quadfit._work_chunk([{"TLID": "one"}, {"TLID": "two"}, {"TLID": "last"}])
    assert held == [{}, {}, {}]
    assert not repeats.on()
