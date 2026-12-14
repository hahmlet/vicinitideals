"""Foundation showing above grade (Gladstone GMC 17.10.060(5), 17.12.060(5);
fg6 leftovers 2026-12-12): a cut under 4 ft is a note, a deeper one is held
YELLOW, never RED; the rule reaches only Gladstone's R-7.2, R10 and R-5."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from types import SimpleNamespace

import pytest

from flats.ingest import foundation_cap
from flats.ingest import foundation_exposure as fx

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "flats" / "provenance" / "docs"


def _line(name: str, kind: str, avg: float, top: float) -> SimpleNamespace:
    return SimpleNamespace(name=name, kind=kind, showing_avg_in=avg, showing_max_in=top)


def _result(low: float, lines: list[SimpleNamespace], high: float = 8.0, method: str = "A dry") -> SimpleNamespace:
    return SimpleNamespace(
        method=method, floor_above_high_in=high, floor_above_low_in=high + low, lines=tuple(lines),
        showing_max_in=max(ln.showing_max_in for ln in lines),
    )


def test_the_rule_is_quoted_as_printed_and_reaches_only_its_zones() -> None:
    rules = fx.load()
    for rule in rules.rules:
        path, _, lines = rule.quote.partition("#L")
        text = (DOCS / path).read_text(encoding="utf-8").splitlines()
        quoted = " ".join(text[int(n.lstrip("L")) - 1] for n in lines.split(","))
        assert "Foundations shall meet the following design standards" in quoted
        assert "no more than 12 inches of the enclosing material" in quoted
        assert "uphill side of the home" in quoted
        assert rule.max_in == 12
        bpath, _, bline = rule.basement.partition("#L")
        assert "basement" in (DOCS / bpath).read_text(encoding="utf-8").splitlines()[int(bline) - 1]
    assert fx.rule_for("or/clackamas/gladstone", "R7.2").section == "GMC 17.10.060(5)"
    assert fx.rule_for("or/clackamas/gladstone", "R10").section == "GMC 17.10.060(5)"
    assert fx.rule_for("or/clackamas/gladstone", "R5").section == "GMC 17.12.060(5)"
    assert fx.rule_for("or/clackamas/gladstone", "C3") is None
    assert fx.rule_for("or/clackamas/oregon-city", "R7.2") is None
    assert fx.rule_for(None, "R5") is None


def test_on_sloping_ground_only_the_uphill_wall_counts() -> None:
    rule = fx.rule_for("or/clackamas/gladstone", "R7.2")
    # The front wall stands highest (least mean showing) and shows 11 in at
    # most; the downhill back wall shows 40 in, which (b) leaves alone.
    got = fx.exposure_facts(
        _result(32.0, [_line("front", "long", 9.0, 11.0), _line("back", "long", 30.0, 40.0),
                       _line("left end", "end", 20.0, 40.0)]), rule,
    )
    assert got["state"] == fx.WITHIN and got["side"] == "front" and got["shown_in"] == 11.0
    assert fx.exposure_flag(got) is None


def test_a_cut_under_four_feet_is_a_note_and_deeper_is_held() -> None:
    rule = fx.rule_for("or/clackamas/gladstone", "R5")
    cut = fx.exposure_facts(_result(30.0, [_line("left end", "end", 12.0, 26.6), _line("back", "long", 25.0, 38.0)]), rule)
    assert cut["state"] == fx.CUT and cut["cut_in"] == 14.6 and cut["side"] == "left end"
    assert fx.exposure_flag(cut) == (fx.CUT_FLAG, fx.CUT_REASON, False)
    deep = fx.exposure_facts(_result(80.0, [_line("front", "long", 40.0, 61.0), _line("back", "long", 70.0, 88.0)]), rule)
    assert deep["state"] == fx.HELD and deep["cut_in"] == 49.0
    assert fx.exposure_flag(deep) == (fx.HELD_FLAG, fx.HELD_REASON, True)


def test_on_level_ground_the_whole_perimeter_counts_and_party_lines_never() -> None:
    rule = fx.rule_for("or/clackamas/gladstone", "R7.2")
    level = fx.exposure_facts(_result(1.5, [_line("front", "long", 8.5, 9.5), _line("back", "long", 9.0, 9.5)]), rule)
    assert level["side"] == "perimeter" and level["state"] == fx.WITHIN
    # B's lines include the party walls, which show nothing outside.
    raised = fx.exposure_facts(
        _result(20.0, [_line("party 1", "party", 0.0, 0.0), _line("front", "long", 19.0, 22.0),
                       _line("back", "long", 30.0, 38.0)], high=32.75, method="B"), rule,
    )
    assert raised["side"] == "front" and raised["state"] == fx.CUT and raised["cut_in"] == 10.0


def _view():
    from flats.score.screen import Triage
    from flats.tests.test_historic_lists import _screened

    s = _screened("22E17CD03000", zone="R7.2", jurisdiction="gladstone")
    return dataclasses.replace(s.signed, triage=Triage.green, binds=(), flags=(), reasons=())


def test_the_note_keeps_a_green_lot_green_and_the_hold_turns_it_yellow() -> None:
    from flats.score.flags import Colour
    from flats.score.screen import Triage

    rule = fx.rule_for("or/clackamas/gladstone", "R7.2")
    green = _view()
    cut = fx.exposure_facts(_result(30.0, [_line("front", "long", 12.0, 20.0)]), rule)
    noted = foundation_cap._apply_exposure(green, cut)
    assert noted.triage is Triage.green and noted.colour is Colour.green and not noted.reasons
    assert [f.code for f in noted.flags] == [fx.CUT_FLAG]
    assert foundation_cap._apply_exposure(noted, cut).flags == noted.flags
    deep = fx.exposure_facts(_result(80.0, [_line("front", "long", 40.0, 70.0)]), rule)
    held = foundation_cap._apply_exposure(green, deep)
    assert held.triage is Triage.yellow and held.colour is Colour.yellow
    assert fx.HELD_REASON in held.reasons and [f.code for f in held.flags] == [fx.HELD_FLAG]
    red = dataclasses.replace(green, triage=Triage.red)
    assert foundation_cap._apply_exposure(red, deep) is red
    assert foundation_cap._apply_exposure(green, None) is green


def test_the_screen_reads_the_rule_off_the_lots_place_and_zone() -> None:
    lot = SimpleNamespace(layer_id="or/clackamas/gladstone", zone="R5")
    assert foundation_cap.exposure_for(SimpleNamespace(lot=lot)).section == "GMC 17.12.060(5)"
    assert foundation_cap.exposure_for(SimpleNamespace(lot=SimpleNamespace(layer_id="or/clackamas/gladstone", zone="MR"))) is None
    assert foundation_cap.exposure_for(SimpleNamespace()) is None


class _Plane:
    """A fake elevation model: ground rising ``rise`` ft per ft north."""

    def __init__(self, rise: float) -> None:
        self.rise = rise

    def z_reader(self, ring, *, coarse: bool = False):
        import numpy as np

        return (lambda pts: 100.0 + self.rise * np.asarray(pts, dtype=float).reshape(-1, 2)[:, 1]), "dem_1m", 1.0


def test_the_screen_pass_writes_the_reading_on_a_gladstone_lot(monkeypatch) -> None:
    import shapely

    from flats.score.flags import Colour
    from flats.score.screen import Triage
    from flats.tests.test_historic_lists import _screened

    monkeypatch.setattr(foundation_cap, "dem_of", lambda terrain: terrain)
    s = _screened("22E17CD03000", zone="R7.2", jurisdiction="gladstone")
    assert s.lot.layer_id == "or/clackamas/gladstone"
    clean = dataclasses.replace(s.signed, triage=Triage.green, binds=(), flags=(), reasons=())
    s = dataclasses.replace(s, signed=clean, screening=clean)
    got = {}
    for rise in (0.0, 0.03):
        foundation_cap._CACHE.clear()
        out = foundation_cap.checked(s, terrain=_Plane(rise), streets=lambda: ((0.0, 0.0, 300.0, 0.0),),
                                     lot_geom=shapely.box(0, 0, 300, 300), classes=("FIRM", None), tlid=s.lot.tlid)
        got[rise] = out
    foundation_cap._CACHE.clear()
    flat = got[0.0].foundation["exposure"]
    assert flat["side"] == "perimeter" and flat["state"] == fx.WITHIN and flat["section"] == "GMC 17.10.060(5)"
    assert got[0.0].signed.colour is Colour.green
    sloped = got[0.03].foundation["exposure"]
    assert sloped["side"] != "perimeter" and sloped["fall_in"] > 2
    # The drawn building sits across the slope: its front wall stands
    # highest and still shows 18 in at its low end, a 6 in cut: a note.
    assert sloped["side"] == "front" and sloped["state"] == fx.CUT and sloped["cut_in"] == 6.0
    assert got[0.03].signed.colour is Colour.green
    assert fx.CUT_FLAG in [f.code for f in got[0.03].signed.flags]
    assert fx.CUT_REASON not in got[0.03].signed.reasons
