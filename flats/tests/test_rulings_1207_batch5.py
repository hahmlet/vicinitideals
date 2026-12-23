"""Steph's 2026-12-07 fifth batch for Canby (lane rulings-1207).

* Corner lot second street: "Street yard: twenty feet on side with driveway;
  fifteen feet for all other street sides" (or/clackamas/canby/16.18/16.18.030.txt#L49,
  16.20/16.20.030.txt#L17): 15 ft where the drawn drive uses the other street
  (rulings.yaml 2026-12-07-canby-street-side-15-drive-elsewhere).
* The 13 units an acre cap (16.18.030.txt#L16) does not limit four townhomes on
  their own lots (2026-12-07-canby-townhouse-density-cap-off).

The Beaverton frequent-street tie is tested in test_transit_primary.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
import shapely

pytest.importorskip("shapely")

from flats import rulings  # noqa: E402
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier  # noqa: E402
from flats.ingest import quadfit as qf  # noqa: E402
from flats.ingest.quadfit import setbacks_for, street_side_drive_checked, street_side_no_drive  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.tests.test_quadfit_bridge import corpus  # noqa: E402,F401  (fixture)

pytestmark = pytest.mark.unit

CANBY = "or/clackamas/canby"


def test_both_are_registered_as_steph_rulings() -> None:
    by_id = {r.id: r for r in rulings.load()}
    for rid in (
        qf.STREET_SIDE_NO_DRIVE_RULING,
        "2026-12-07-canby-townhouse-density-cap-off",
        "2026-12-07-beaverton-frequent-tie-owner-chooses",
        "2026-12-07-small-creek-drainage-trust-federal",
        "2026-12-07-small-creek-drainage-trust-federal-troutdale",
    ):
        assert by_id[rid].source.startswith("Steph 2026-12-07"), rid
    # The density ruling says the held state text does not carry it.
    assert "does NOT bar" in by_id["2026-12-07-canby-townhouse-density-cap-off"].effect


@pytest.mark.parametrize("zone", ["R-1.5", "R-2", "C-R"])
def test_the_street_side_takes_15_only_on_the_second_screen(corpus, zone) -> None:  # noqa: F811
    got = corpus.resolve(CANBY, zone)
    assert got.get("setback_street_side_ft") == 20
    assert got.get("setback_street_side_no_drive_ft") == 15
    assert setbacks_for(got).street_side_ft == 20
    with street_side_no_drive():
        assert setbacks_for(got).street_side_ft == 15
    assert setbacks_for(got).street_side_ft == 20


def test_a_zone_without_the_field_keeps_its_street_side(corpus) -> None:  # noqa: F811
    got = corpus.resolve(CANBY, "C-1")
    assert got.get("setback_street_side_no_drive_ft") is None
    before = setbacks_for(got)
    with street_side_no_drive():
        assert setbacks_for(got) == before


def test_the_townhouse_path_is_not_capped_at_13_an_acre(corpus) -> None:  # noqa: F811
    """The townhouse path is free of it, by the ruling.

    rel18 round 4 (2026-12-08, lane state-gaps): the plex path used to be freed by the
    state layer (OAR 660-046-0220(2)(b)), but that is a Large Cities rule and Canby is
    not one, so the plex path is capped at 13 again; the ruling's own exempt variant
    (``when: [unit_lots]``) still frees the townhouse path."""
    plex = corpus.resolve(CANBY, "R-1.5", ("multi_story",))
    assert plex.get("max_density_du_per_acre") == 13
    townhouse = corpus.resolve(CANBY, "R-1.5", ("multi_story", "unit_lots"))
    assert townhouse.get("max_density_du_per_acre") is None
    assert "max_density_du_per_acre" in townhouse.exempted


# --- the second screen ---------------------------------------------------------


def _edges(corner: bool = True) -> LotEdges:
    cls = [EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.street_side if corner else EdgeClass.side]
    pts = [(0, 0), (100, 0), (100, 100), (0, 100)]
    edges = tuple(
        Edge(*pts[i], *pts[(i + 1) % 4], 100.0, 0.0, cls[i]) for i in range(4)
    )
    return LotEdges(tier=Tier.corner if corner else Tier.clean, edges=edges, front_bearings=(0.0,),
                    frontage_ft=200.0 if corner else 100.0, convexity=1.0)


def _reading(t: Triage) -> SimpleNamespace:
    return SimpleNamespace(triage=t)


def _screened(t: Triage, small: object = 15, signed: Triage | None = None) -> SimpleNamespace:
    values = {"setback_street_side_ft": 20, "setback_street_side_no_drive_ft": small}
    return SimpleNamespace(
        screening=_reading(t), signed=_reading(signed or t), rules=SimpleNamespace(get=values.get), tag=t.value
    )


def _run(monkeypatch, got, alt, *, drive_off=True, corner=True):
    lot = SimpleNamespace(edges=_edges(corner))
    asked: list[object] = []

    def again(some):
        asked.append(qf._STREET_SIDE_NO_DRIVE.get())
        return [alt[i] for i in range(len(some))]

    monkeypatch.setattr(qf, "drive_off_street_side", lambda s, lot: drive_off)
    return street_side_drive_checked(lot, ["d"] * len(got), got, again=again), asked


def test_a_better_answer_with_the_drive_off_the_street_side_is_kept(monkeypatch) -> None:
    old, new = _screened(Triage.yellow), _screened(Triage.green)
    out, asked = _run(monkeypatch, [old], [new])
    assert out == [new] and asked == [True]
    assert qf._STREET_SIDE_NO_DRIVE.get() is False


def test_the_drive_on_the_street_side_keeps_the_first_answer(monkeypatch) -> None:
    old, new = _screened(Triage.yellow), _screened(Triage.green)
    out, _ = _run(monkeypatch, [old], [new], drive_off=False)
    assert out == [old]


@pytest.mark.parametrize(
    "old, new",
    [
        (_screened(Triage.yellow), _screened(Triage.yellow)),  # no better
        (_screened(Triage.yellow), _screened(Triage.red)),  # worse
        (_screened(Triage.yellow, signed=Triage.green), _screened(Triage.green, signed=Triage.yellow)),  # worse on one
    ],
)
def test_only_an_answer_better_on_one_reading_and_worse_on_neither_is_kept(monkeypatch, old, new) -> None:
    out, _ = _run(monkeypatch, [old], [new])
    assert out == [old]


def test_green_a_zone_without_the_smaller_yard_or_no_street_side_asks_nothing(monkeypatch) -> None:
    for got, corner in (
        ([_screened(Triage.green)], True),
        ([_screened(Triage.yellow, small=None)], True),
        ([_screened(Triage.yellow, small=20)], True),
        ([_screened(Triage.yellow)], False),
    ):
        out, asked = _run(monkeypatch, got, [_screened(Triage.green)], corner=corner)
        assert out == got and asked == []


def test_the_drive_is_read_off_the_front_alley_or_private_road(monkeypatch) -> None:
    """drive_off_street_side asks reaches_street with the street side lines left out."""
    seen = {}

    def reaches(plan, lot, *, angle_deg=None, lines=(), streets=(), width_ft=None, land=None):
        seen["streets"] = tuple(streets)
        return True

    import flats.fit.front_drive as fd

    monkeypatch.setattr(fd, "reaches_street", reaches)
    monkeypatch.setattr(qf, "_drive_lines", lambda s, lot: {"lines": (), "streets": (), "width_ft": None})
    edges = _edges()
    edges = dataclasses.replace(edges, edges=(*edges.edges[:2], dataclasses.replace(edges.edges[2], alley=True), edges.edges[3]))
    lot = SimpleNamespace(edges=edges, lot_geom=shapely.box(0, 0, 10, 10), access=((5.0, 5.0, 6.0, 6.0),))
    s = SimpleNamespace(drawing={"fits": True}, fit=SimpleNamespace(angle_deg=0.0), street_edges=None)
    assert qf.drive_off_street_side(s, lot) is True
    front, alley, street_side = edges.edges[0], edges.edges[2], edges.edges[3]
    assert (front.x1, front.y1, front.x2, front.y2) in seen["streets"]
    assert (alley.x1, alley.y1, alley.x2, alley.y2) in seen["streets"]
    assert (5.0, 5.0, 6.0, 6.0) in seen["streets"]
    assert (street_side.x1, street_side.y1, street_side.x2, street_side.y2) not in seen["streets"]
    # Nothing drawn: no.
    assert qf.drive_off_street_side(SimpleNamespace(drawing=None, fit=None), lot) is False
