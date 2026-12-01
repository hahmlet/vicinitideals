"""Canby's fire road is 26 ft (coordinator 2026-11-30, rulings.yaml
``2026-11-30-canby-fire-road-26``).

The Canby Fire District's Conditions of Construction (rev 10.28) -- the guide
whose 300 ft dead end Steph took for Canby on 2026-11-10 -- print "an
unobstructed driving surface width of not less than 26 feet, exclusive of
shoulders" for fire apparatus access roads (OFC D103.1;
or/clackamas/canby/cfd.conditions-of-construction.txt#L83-L85), with no height
or apparatus condition, and a way down only for "two or less dwelling units"
(#L87-L89). So Canby's narrow-street test reads 26 ft of road plus the same
curbs: 28 ft of right-of-way, on a network cut of its own. A Canby lot the
truck reaches only along a narrower street is YELLOW (FIRE-NARROW-STREET);
every other place keeps 22.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from flats.fit import fire_roads
from flats.tests.test_fire_roads import _loop

pytestmark = pytest.mark.unit

CANBY = "or/clackamas/canby"
DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"


def _quoted(quote: str) -> str:
    doc, spans = quote.split("#")
    lines = (DOCS / doc).read_text(encoding="utf-8").splitlines()
    out = []
    for span in spans.split(","):
        first, _, last = span.lstrip("L").partition("-L")
        out.append(" ".join(lines[int(first) - 1 : int(last or first)]))
    return " ".join(" ".join(out).split())


def test_canby_reads_26_ft_of_road_and_28_of_right_of_way() -> None:
    ruled = fire_roads.rules()
    assert ruled.row_at(CANBY) == (28.0, 26.0)
    assert ruled.row_ft == 22.0
    for other in ("or/multnomah/portland", "or/clackamas/oregon-city", None):
        assert ruled.row_at(other) is None
    # One extra cut, at Canby's own dead-end length.
    assert ruled.cuts == {(28.0, 26.0): (300.0,)}


def test_the_26_ft_is_the_guides_printed_figure_and_its_way_down_misses_the_pod() -> None:
    import yaml

    entry = yaml.safe_load(fire_roads.CONFIG.read_text(encoding="utf-8"))["narrow_row"]["clear_ft_by_layer"][CANBY]
    text = _quoted(entry["quote"])
    assert "not less than 26 feet, exclusive of shoulders" in text
    assert "(OFC D103.1)" in text
    # The 12 ft surface is for two or fewer dwelling units; the pod has four.
    assert "two or less dwelling units" in text


def test_a_width_with_no_quote_is_refused(tmp_path) -> None:
    bad = tmp_path / "fire_roads.yaml"
    text = fire_roads.CONFIG.read_text(encoding="utf-8")
    bad.write_text(
        text.replace('quote: "or/clackamas/canby/cfd.conditions-of-construction.txt#L83-L85,L87-L89"', 'quote: ""'),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="clear_ft_by_layer"):
        fire_roads.rules(bad)


def test_a_25_ft_street_is_narrow_in_canby_and_not_elsewhere() -> None:
    lines, kinds, lots = _loop(25.0)
    state = fire_roads.build(lines, kinds, [], lots, [True] * len(lots), row_ft=22.0)
    assert all(p.stand for p in state)
    canby = fire_roads.build(lines, kinds, [], lots, [True] * len(lots), row_ft=28.0, paved_ft=26.0)
    held = [p for p in canby if not p.stand]
    assert held and fire_roads.NARROW_ROW in {p.why for p in held}
    # Driven on the narrow-street reading: YELLOW, never RED.
    assert all(p.row for p in held if p.why == fire_roads.NARROW_ROW)


def test_canby_lots_read_their_own_cut_round_tripped(tmp_path) -> None:
    lines, kinds, lots = _loop(25.0)
    every = {
        **fire_roads.build_all(lines, kinds, [], lots, [True] * len(lots), lengths=(150.0, 300.0), row_ft=22.0),
        **{
            (ft, 28.0): pieces
            for ft, pieces in fire_roads.build_all(
                lines, kinds, [], lots, [True] * len(lots), lengths=(300.0,), row_ft=28.0, paved_ft=26.0
            ).items()
        },
    }
    back = fire_roads.load_all(fire_roads.write(every, tmp_path / "fire_roads.parquet"))
    assert set(back) == {150.0, 300.0, (300.0, 28.0)}
    net = fire_roads.Network(back, fire_roads.rules())
    assert net.at(CANBY) is back[(300.0, 28.0)]
    assert net.at("or/multnomah/portland") is back[300.0]
    assert not net.at(CANBY).walks.stand.all()
    assert net.at("or/multnomah/portland").walks.stand.all()


def test_a_file_built_without_canbys_cut_is_refused_not_read_at_22() -> None:
    stale = fire_roads.Roads(None, None, None, None)  # type: ignore[arg-type]
    net = fire_roads.Network({150.0: stale, 300.0: stale}, fire_roads.rules())
    assert net.at("or/multnomah/portland") is stale
    with pytest.raises(KeyError, match="rebuild"):
        net.at(CANBY)


def test_the_call_is_on_the_register() -> None:
    import yaml

    register = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "rulings.yaml").read_text(encoding="utf-8"))
    entry = next(r for r in register if r["id"] == "2026-11-30-canby-fire-road-26")
    assert entry["scope"] == {"county": "clackamas", "city": "canby"}
    assert "Coordinator call" in entry["ruling"]
