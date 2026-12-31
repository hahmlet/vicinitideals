"""A past release's plan offered as one more place to look (FOLLOWUPS 526)."""

from __future__ import annotations

import contextlib
import dataclasses
import json

import pytest

from flats.designs.model import StairRoom

from flats.fit import searches
from flats.fit.rectangle import Orientation, orientation_held
from flats.ingest import foundation_cap as fc
from flats.ingest import end_door, known_plan, quadfit
from flats.score import flags as flag_plan
from flats.score.flags import Colour
from flats.score.screen import Triage
from flats.tests.test_each_reading_302 import _red, green  # noqa: F401 -- the fixture
from flats.tests.test_passing_plan import _held

pytestmark = pytest.mark.unit


ROOM = {"court_ft": 7.0, "fixes_tried": [[7.0, 0.0, 1.0]]}


def _plan(s, colour: str, front: float | None = None) -> dict:
    return {"colour": colour, "way": s.fit.orientation.value, "building": s.drawing["building"], "release": "r1",
            "front_deg": front, "room": ROOM}


def _screened(s, run, plans, offered=(), named=None):
    named = [] if named is None else named

    @contextlib.contextmanager
    def fronting(front):
        named.append(front)
        yield

    (out,) = known_plan.screened(s.lot, [s.design], run, plans, fronts=lambda lot, one: offered, fronting=fronting)
    return out


def _run(first, *others):
    """A lot's whole screen answering ``first``, then each of ``others`` at the
    spot asked for, noting how wide that spot was and which way round."""
    asked: list[float] = []
    answers = iter(others)

    def run(lot, designs):
        room = designs[0].stairs
        if room is None:
            return [first]
        assert (room.court_ft, room.fixes_tried) == (7.0, ((7.0, 0.0, 1.0),))
        xs = [x for x, _ in room.spot]
        assert room.spot_any_angle and lot.searches is not first.lot.searches  # nothing held from the first screen
        assert orientation_held() is first.fit.orientation
        asked.append(max(xs) - min(xs))
        return [next(answers)]

    return run, asked


def _wide(s) -> float:
    xs = [x for x, _ in s.drawing["building"]]
    return max(xs) - min(xs)


def test_a_lot_as_good_as_it_was_is_not_asked(green) -> None:  # noqa: F811
    held = _held(green, fc.NEAR_FLAG)
    for s, plans in ((green, {green.design.key: _plan(green, "green")}), (held, {held.design.key: _plan(green, "yellow")}),
                     (_red(green), {}), (_red(green), {"another": _plan(green, "green")})):
        run, asked = _run(s)
        out = _screened(s, run, plans)
        assert out is s and not asked


def test_a_worse_lot_is_screened_on_its_old_spot_then_further_and_further_about_it(green) -> None:  # noqa: F811
    """1N135BC01100: the spot itself lost, 3.6 ft over GREEN."""
    red, held = _red(green), _held(green, fc.NEAR_FLAG)
    plans = {green.design.key: _plan(green, "green")}
    run, asked = _run(red, red, green)
    out = _screened(green, run, plans)
    assert out.signed is green.signed and out.drawing is green.drawing
    assert out.foundation[known_plan.KEY] == {
        "release": "r1", "colour": "green", "near_ft": 4.0, "instead_of": red.signed.colour.value, "room": ROOM}
    assert [round(w - _wide(green), 3) for w in asked] == [0.0, 8.0]
    # The first that is as good as it was ends it; one better than nothing is kept.
    run, asked = _run(red, green)
    assert _screened(green, run, plans).signed is green.signed and len(asked) == 1
    run, asked = _run(red, held, *[red] * 3)
    assert _screened(green, run, plans).signed is held.signed
    # Nothing nearer passing, it is looked for further off: 2S123DC00600 12 ft, 1S129DB00600 40 (FOLLOWUPS 535).
    assert [round(w - _wide(green), 3) for w in asked] == [0.0, 8.0, 24.0, 80.0]


def test_the_looks_at_a_past_plan_have_their_own_share_of_work(green) -> None:  # noqa: F811
    """1N3E36A   -01002: the first screen had used the lot's share up, and its
    past plan was stood with no room to be looked for (FOLLOWUPS 535)."""
    red, seen = _red(green), []
    lot = dataclasses.replace(red.lot, searches=searches.Searches(), second=dataclasses.replace(red.lot))
    lot.searches.work.done = searches.WORK_MAX

    def run(here, designs):
        seen.append((here.searches.spent, here.searches.work, here.second.searches.work))
        here.searches.work.done += 5
        return [red]

    plans = {red.design.key: _plan(green, "green")}
    known_plan.screened(lot, [red.design], run, plans, fronts=lambda lot, one: (), fronting=lambda f: contextlib.nullcontext())
    (first, on, *_, near) = seen
    assert first[0] and not on[0] and not near[0]
    # One share between them, and between the lot's two readings.
    assert on[1] is near[1] is on[2] is near[2] and on[1] is not first[1] and near[1].done == 5 * len(known_plan.NEAR_FT)


def test_a_past_plan_red_on_its_steps_alone_is_told_to_the_lower_floor(green) -> None:  # noqa: F811
    """1S2E11DA  -00500: no better a colour than the lot's own RED, so it is not
    kept, but the floor may be set lower for it (FOLLOWUPS 526)."""
    red = _red(green)
    lot = dataclasses.replace(red.lot, searches=searches.Searches())

    def run(here, designs):
        if designs[0].stairs is not None:
            here.searches.work.on_steps["pod"] = {30.0}
        return [red]

    plans = {red.design.key: _plan(green, "green")}
    (out,) = known_plan.screened(lot, [red.design], run, plans, fronts=lambda lot, one: (), fronting=lambda f: contextlib.nullcontext())
    assert out is red and lot.searches.work.on_steps == {"pod": {30.0}}


def test_a_plan_shown_by_another_row_is_asked_for_both_ways_round_on_its_spot(green) -> None:  # noqa: F811
    """1S2E21DA  -03900: with the lane its front, the building that passes stands the other way
    round of the same spot, and it was asked for one way alone (FOLLOWUPS 644)."""
    shown = known_plan.shown(quadfit.row_for(green))
    assert shown["colour"] == "green" and shown["building"] == green.drawing["building"] and shown["either_way"]
    asked = []

    def run(lot, designs):
        if designs[0].stairs is None or designs[0].stairs.spot is None:
            return [_red(green)]
        way = orientation_held()
        asked.append(way)
        return [_red(green) if way is green.fit.orientation else green]

    out = _screened(green, run, {green.design.key: shown})
    assert out.signed.colour is Colour.green and len(asked) == 2 and len(set(asked)) == 2
    assert known_plan.shown({"colour": "red", "fit_orientation": "width_facing", "drawing": quadfit.row_for(green)["drawing"]}) is None
    assert known_plan.shown({"colour": "green", "fit_orientation": "width_facing", "drawing": None}) is None


@pytest.mark.parametrize(("proven", "colour", "looks"), [(True, Colour.green, 1), (False, Colour.red, 8)])
def test_a_plan_shown_with_its_door_on_the_street_end_is_asked_for_with_it(green, monkeypatch, proven, colour, looks) -> None:  # noqa: F811
    """1S110AD01902: end-on to 107th Ave with home 1's door there, and with the lane a front too
    it was asked for with its doors toward the lane alone (FOLLOWUPS 644). GREEN only where that
    end is drawn to the street and its steps are measured at the door."""
    row = quadfit.row_for(green)
    mark = {"wall": [[0, 0], [25, 0]], "looks": [0, -1], "others_look": [1, 0]}
    shown = known_plan.shown({**row, "drawing": json.dumps({**json.loads(row["drawing"]), "end_door": mark})})
    assert shown["end_door"] is True and known_plan.shown(row)["end_door"] is False
    monkeypatch.setattr(end_door, "_proven", lambda s: proven)
    asked = []

    def run(lot, designs):
        if designs[0].stairs is None or designs[0].stairs.spot is None:
            return [_red(green)]
        asked.append(lot.facts.end_door)
        return [green if lot.facts.end_door else _red(green)]

    assert _screened(green, run, {green.design.key: shown}).signed.colour is colour
    assert asked == [True] * looks


def test_a_plan_no_better_today_changes_nothing(green) -> None:  # noqa: F811
    """The past says where to look, never what the lot reads."""
    held = _held(green, fc.NEAR_FLAG)
    run, asked = _run(held, held, *[_red(green)] * 3)
    out = _screened(green, run, {green.design.key: _plan(green, "green")})
    assert out is held and len(asked) == len(known_plan.NEAR_FT)


def test_the_front_it_faced_is_named_again_where_the_owner_may(green) -> None:  # noqa: F811
    """1S116DD06300: on its old spot, but fronting the other street, whose busier line its drive then opened on."""
    red = dataclasses.replace(_red(green), front_deg=177.7)
    for was, offered, want in ((94.8, (94.0,), [94.0]), (177.7, (94.0,), [177.7]), (94.8, (), []), (None, (94.0,), []),
                               (30.0, (94.0,), [])):
        named: list[float] = []
        run, _ = _run(red, green)
        assert _screened(red, run, {green.design.key: _plan(green, "green", was)}, offered, named).drawing is green.drawing
        assert named == want


def _hose_red(s):
    def missed(x):
        return dataclasses.replace(x, triage=Triage.red, binds=(flag_plan.Bind(known_plan.HOSE, 173.0, 155.0, 18.0),))

    return dataclasses.replace(s, screening=missed(s.screening), signed=missed(s.signed))


def test_a_past_plan_short_of_hose_is_measured_from_every_street_and_yellow_at_best(green) -> None:  # noqa: F811
    """1S124AC02900: 173 ft from one private road, 128 ft with the other (FOLLOWUPS 601)."""
    short, plans = _hose_red(green), {green.design.key: _plan(green, "green")}
    asked = []

    def run(here, designs):
        asked.append((designs[0].stairs is not None, here.hose_from_doubted))
        return [green if here.hose_from_doubted else short]

    def screened(every_street):
        asked.clear()
        (out,) = known_plan.screened(
            green.lot, [green.design], run, plans, fronts=lambda lot, one: (),
            fronting=lambda f: contextlib.nullcontext(), every_street=every_street)
        return out

    out = screened(lambda lot: dataclasses.replace(lot, hose_from_doubted=True))
    assert out.signed.colour.value == "yellow" and out.screening.colour.value != "green"
    assert "LOT-READING-UNSETTLED" in {f.code for f in out.signed.flags}
    assert out.foundation[known_plan.KEY]["near_ft"] == 0.0
    # The wider looks go on for the GREEN there was, on the lot's own hose alone.
    assert asked == [(False, False), (True, False), (True, True), (True, False), (True, False), (True, False)]
    # A lot with every street counted already is asked nothing more.
    assert screened(lambda lot: None).signed.colour.value == "red" and not any(e for _, e in asked)


def test_a_past_plan_red_on_anything_else_is_not_asked_of_the_other_streets(green) -> None:  # noqa: F811
    red, seen = _red(green), []

    def run(here, designs):
        seen.append(here.hose_from_doubted)
        return [red]

    known_plan.screened(green.lot, [green.design], run, {green.design.key: _plan(green, "green")},
                        fronts=lambda lot, one: (), fronting=lambda f: contextlib.nullcontext(),
                        every_street=lambda lot: dataclasses.replace(lot, hose_from_doubted=True))
    assert not any(seen)


def test_the_road_a_reading_doubts_is_a_start_for_the_hose_only_when_asked(green) -> None:  # noqa: F811
    road = (0.0, 0.0, 0.0, 98.0)
    second = dataclasses.replace(green.lot, doubted_streets=(road,))
    lot = dataclasses.replace(green.lot, second=second)
    asked = quadfit.hose_from_every_street(lot)
    assert road not in quadfit._hose_lines(lot.second)
    assert quadfit._hose_lines(asked.second) == (*quadfit._hose_lines(lot.second), road)
    # Nothing but the hose's start: no way in for the car, no yard moved.
    assert asked.second.access == lot.second.access and asked.second.edges is lot.second.edges
    assert quadfit.hose_from_every_street(green.lot) is None
    assert quadfit.hose_from_every_street(dataclasses.replace(lot, second=green.lot)) is None
    row = {"edges_json": json.dumps([[0, 0, 0, 98, "F"], [0, 98, 9, 98, "F"], [9, 98, 9, 0, "S"]]),
           "street_kind_json": json.dumps(["drive_off_lot", "drive", None])}
    assert quadfit._doubted_streets(row) == (road,)


def test_the_file_keeps_each_lots_best_plan_and_the_newest_of_those(tmp_path) -> None:
    pd = pytest.importorskip("pandas")

    def release(name, *lots):
        rows = [{"TLID": t, "design": "pod", "colour": c, "fit_orientation": "depth_facing", "front_deg": 9.0 if t == "B" else None,
                 "foundation_cap": json.dumps({"stair_room": {"kept": {"court_ft": at, "lot_ft": 5.0} if t == "D" else None,
                                                                 "standoff_ft": 6.5 if t == "A  1" else None}}),
                 "drawing": json.dumps({"fits": True, "building": [[at, 0.0], [at + 80, 0], [at + 80, 25], [at, 25]]})}
                for t, c, at in lots]
        path = tmp_path / f"{name}.parquet"
        pd.DataFrame(rows).to_parquet(path)
        return name, path

    old = release("r1", ("A  1", "green", 1.0), ("B", "yellow", 1.0), ("C", "red", 1.0), ("D", "yellow", 1.0))
    new = release("r2", ("A  1", "yellow", 2.0), ("B", "yellow", 2.0), ("C", "red", 2.0), ("D", "red", 2.0))
    out = tmp_path / "known.parquet"
    assert known_plan.build([old, new], out) == 3
    held = known_plan.read(out)
    assert {t: (p["pod"]["colour"], p["pod"]["release"], p["pod"]["building"][0][0]) for t, p in held.items()} == {
        "A  1": ("green", "r1", 1.0), "B": ("yellow", "r2", 2.0), "D": ("yellow", "r1", 1.0)}
    assert known_plan.due(out, new[1]) == ["A  1", "D"]
    assert {t: (p["pod"]["front_deg"], p["pod"]["room"]) for t, p in held.items()} == {
        "A  1": (None, {"court_ft": 6.5}), "B": (9.0, {}), "D": (None, {"court_ft": 1.0})}
    rows = [{"TLID": "A  1"}, {"TLID": "C"}]
    assert known_plan.with_plans(rows, out) == 1 and known_plan.KEY not in rows[1]
    assert known_plan.of_row(rows[0]) == held["A  1"] and known_plan.of_row(rows[1]) == {}


def test_a_plan_taken_from_a_past_release_keeps_the_room_it_was_asked_with(tmp_path) -> None:
    """1S117CB02300: release 32 stood it on its old plan with 4.42 ft of flank,
    said nothing of the flank, and offered without it the plan fails its steps
    (FOLLOWUPS 530)."""
    pd = pytest.importorskip("pandas")
    kept = {"stair_room": {"kept": {"court_ft": 7.0, "flank_ft": 4.42, "fixes_tried": [[7, 0, 1]]}}}
    past = {"stair_room": {"standoff_ft": 8.0}, known_plan.KEY: {"release": "r1"}}
    names = []
    for name, cap in (("r1", kept), ("r2", past), ("r3", {known_plan.KEY: {"release": "r2", "room": {"flank_ft": 3.0}}})):
        _, path = _release(tmp_path, name, read=("green", 0), unread=("green", 0))
        pd.read_parquet(path).assign(foundation_cap=json.dumps(cap)).to_parquet(path)
        names.append((name, path))
    good = _said(tmp_path, "r2", ("read", "YELLOW>GREEN", "right"))
    out = tmp_path / "known.parquet"
    known_plan.build(names[:2], out, [("r2", good)])
    room = {"court_ft": 8.0, "flank_ft": 4.42, "fixes_tried": [[7, 0, 1]]}
    assert {(p["pod"]["release"], json.dumps(p["pod"]["room"], sort_keys=True)) for p in known_plan.read(out).values()} == {
        ("r2", json.dumps(room, sort_keys=True))}
    known_plan.build(names, out)  # one that says its room is taken at its word
    assert [p["pod"]["room"] for p in known_plan.read(out).values()] == [{"flank_ft": 3.0}] * 2


HOLDS = """lots:
  # why each is held
  "A  1": {item: 522, why: "end-on to its only street"}
  "E": {item: 521, why: "its side door is not judged"}
"""


def _release(tmp_path, name, **lots):
    """A release's answers: each lot's colour, and where its building stands."""
    pd = pytest.importorskip("pandas")
    rows = [{"TLID": t, "design": "pod", "colour": c, "fit_orientation": "depth_facing", "front_deg": None,
             "foundation_cap": None, "drawing": json.dumps(
                 {"fits": True, "building": [[x, 0], [x + 80, 0], [x + 80, 25], [x, 25]]})}
            for t, (c, x) in lots.items()]
    path = tmp_path / f"{name}.parquet"
    pd.DataFrame(rows).to_parquet(path)
    return name, path


def _said(tmp_path, name, *rows):
    path = tmp_path / f"{name}.verdicts.csv"
    path.write_text("tlid,jurisdiction,transition,verdict,why\n" + "".join(f"{t},x,{m},{v},\"a, b\"\n" for t, m, v in rows),
                    encoding="utf-8")
    return str(path)


def test_what_a_file_says_of_the_plans_read(tmp_path) -> None:
    holds, more = tmp_path / "holds.yaml", tmp_path / "new.tsv"
    holds.write_text(HOLDS, encoding="utf-8")
    more.write_text("1N2E  -1\t530\twhy\nB\t531\twhy\n", encoding="utf-8")
    said = _said(tmp_path, "r", ("B", "YELLOW>GREEN", "wrong"), ("C", "GREEN>YELLOW", "wrong"),
                 ("D", "YELLOW>GREEN", "right"), ("E", "RED>GREEN", "can't tell"), ("F", "GREEN>YELLOW", "right"))
    assert known_plan.verdicts(str(holds)) == {"A  1": "held", "E": "held"}
    assert known_plan.verdicts(str(more)) == {"1N2E  -1": "held", "B": "held"}
    assert known_plan.verdicts(said) == {"B": "wrong", "D": "right"}


def test_the_newest_verdict_on_a_drawing_decides(tmp_path) -> None:
    """1N2E21AD  -13100, refused in release 31, came back GREEN in the next on
    that very drawing; 1N2E28DC  -01100, held in 29, was read again in 32 and
    called right (FOLLOWUPS 530)."""
    green = lambda x: ("green", x)  # noqa: E731
    r1 = _release(tmp_path, "r1", stays=green(0), back=green(0), near=green(5), apart=green(80), other=green(0),
                  lifted=green(0), unread=green(0), fell=green(0), gone=green(0))
    r2 = _release(tmp_path, "r2", stays=green(0), back=green(0), near=green(0), apart=green(0), other=green(0),
                  lifted=green(0), unread=green(9), fell=green(0))
    r3 = _release(tmp_path, "r3", stays=green(0), back=green(0), near=("yellow", 90), other=green(3),
                  lifted=green(0), fell=green(0))
    bad = _said(tmp_path, "r2", *((t, "YELLOW>GREEN", "wrong") for t in ("stays", "back", "near", "apart", "other", "lifted", "gone")),
                ("fell", "YELLOW>GREEN", "right"))
    good = _said(tmp_path, "r3", ("back", "YELLOW>GREEN", "right"), ("other", "YELLOW>GREEN", "right"),
                 ("lifted", "YELLOW>GREEN", "can't tell"), ("fell", "YELLOW>GREEN", "right"))
    late = tmp_path / "late.tsv"
    late.write_text("fell\t530\twhy\n", encoding="utf-8")
    read = [("r3", good), ("r2", bad), ("r3", str(late))]  # the releases' order counts, not the files'
    out = tmp_path / "known.parquet"
    known_plan.build([r1, r2, r3], out, read)
    got = {t: (p["pod"]["release"], p["pod"]["colour"]) for t, p in known_plan.read(out).items()}
    assert got == {
        "back": ("r3", "green"), "other": ("r3", "green"), "unread": ("r2", "green"),
        "apart": ("r1", "green"),  # another drawing, that nobody refused
        "near": ("r3", "yellow"),  # and one so near the refused that it could be drawn there again
        "fell": ("r3", "yellow"),  # called right and held all the same: a YELLOW (FOLLOWUPS 538)
    }
    assert [t for t, p in known_plan.read(out).items() if p["pod"]["held"]] == ["fell"]
    # What a release's readers read counts though its plans are not offered.
    known_plan.build([r1, r2], out, [("r2", bad)], shown=["r2"])
    assert {t: p["pod"]["release"] for t, p in known_plan.read(out).items()} == {
        "apart": "r1", "unread": "r1", "fell": "r1"}
    with pytest.raises(ValueError, match="no release given"):
        known_plan.build([r1], out, [("r2", bad)])


def test_a_plan_only_held_is_kept_as_a_yellow(tmp_path) -> None:
    """1S1E01BA  -00102 and 1S2E20AB  -08000 (FOLLOWUPS 538)."""
    green = lambda x: ("green", x)  # noqa: E731
    lots = ("held", "wrong_first", "right_since", "right_before", "gone", "free")
    r1 = _release(tmp_path, "r1", **{t: green(0) for t in lots}, two=green(0))
    r2 = _release(tmp_path, "r2", **{t: green(0) for t in lots if t != "gone"}, two=("yellow", 90))
    r3 = _release(tmp_path, "r3", **{t: green(0) for t in lots if t != "gone"})
    early = _said(tmp_path, "r1", ("wrong_first", "YELLOW>GREEN", "wrong"), ("right_before", "YELLOW>GREEN", "right"))
    late = _said(tmp_path, "r3", ("right_since", "YELLOW>GREEN", "right"))
    holds = tmp_path / "holds.tsv"
    holds.write_text("".join(f"{t}\t520\twhy\n" for t in (*lots[:-1], "two")), encoding="utf-8")
    out = tmp_path / "known.parquet"
    # "two" is held on the drawing of its first release.
    said = [("r1", early), ("r2", str(holds)), ("r3", late), ("r1", str(_only(tmp_path, "two")))]
    known_plan.build([r1, r2, r3], out, said)
    got = {t: (p["pod"]["colour"], p["pod"]["held"]) for t, p in known_plan.read(out).items()}
    assert got == {
        "held": ("yellow", True), "right_before": ("yellow", True), "gone": ("yellow", True), "two": ("yellow", True),
        "right_since": ("green", False), "free": ("green", False),
    }  # "wrong_first" was called wrong, and a hold that still stands does not lift that


def test_a_lot_on_the_hold_list_in_force_is_offered_no_plan(tmp_path) -> None:
    """The coordinator's word on the file for run 162: its hold keeps it YELLOW
    whatever plan is found."""
    r1 = _release(tmp_path, "r1", **{"A  1": ("green", 0), "E": ("yellow", 0), "free": ("green", 0)})
    holds, out = tmp_path / "holds.yaml", tmp_path / "known.parquet"
    holds.write_text(HOLDS, encoding="utf-8")
    known_plan.build([r1], out)
    assert set(known_plan.read(out)) == {"A  1", "E", "free"}
    known_plan.main([f"r1={r1[1]}", "--without", str(holds), "--out", str(out)])
    assert set(known_plan.read(out)) == {"free"}


def _only(tmp_path, tlid):
    path = tmp_path / f"{tlid}.tsv"
    path.write_text(f"{tlid}\t520\twhy\n", encoding="utf-8")
    return path


def test_a_lot_standing_on_a_held_plan_is_never_green(green) -> None:  # noqa: F811
    """Whatever the screen makes of it (FOLLOWUPS 538)."""
    red, held = _red(green), _held(green, fc.NEAR_FLAG)
    plans = {green.design.key: {**_plan(green, "yellow"), "held": True}}
    for found in (green, held):
        run, asked = _run(red, found)
        out = _screened(green, run, plans)
        assert len(asked) == 1 and out.drawing is green.drawing and out.foundation[known_plan.KEY]["held"] is True
        for x in (out.signed, out.screening):
            assert x.colour is not Colour.green and x.reasons.count("READER_HOLD") == 1
            assert [f.code for f in x.flags].count("READER-HOLD") == 1
        assert out.signed.colour is Colour.yellow
    # A lot no worse than a held plan is not asked, and a RED stays RED.
    run, asked = _run(held)
    assert _screened(green, run, plans) is held and not asked
    run, asked = _run(red, *[red] * 4)
    assert _screened(green, run, plans) is red


def test_the_holds_are_read_as_they_were_when_they_stood(monkeypatch) -> None:
    """They come off their file once a release settles them."""
    asked: list[list[str]] = []

    def git(args, **kw):
        asked.append(args)
        return type("Done", (), {"stdout": HOLDS.encode()})()

    monkeypatch.setattr(known_plan.subprocess, "run", git)
    assert known_plan.verdicts("c3f603191:flats/config/reader_holds.yaml") == {"A  1": "held", "E": "held"}
    assert asked[0][-2:] == ["show", "c3f603191:flats/config/reader_holds.yaml"]


def test_the_committed_plans_are_ones_the_screen_can_look_for() -> None:
    pytest.importorskip("pandas")
    held = known_plan.read(known_plan.CURRENT)
    assert len(held) > 30_000
    for designs in held.values():
        for plan in designs.values():
            assert plan["colour"] in known_plan.RANK and Orientation(plan["way"]) and len(plan["building"]) >= 4
            StairRoom(**plan["room"])


def test_the_batch_asks_for_the_rows_own_plan(green, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(quadfit, "screen_lot",
                        lambda lot, designs, **kw: [_red(green) if designs[0].stairs is None else green])
    monkeypatch.setattr(quadfit, "lot_from_row", lambda *a: green.lot)
    monkeypatch.setattr(quadfit, "with_steep", lambda lot, terrain: lot)
    monkeypatch.setattr(quadfit, "_WORKER", {
        "rules": type("R", (), {"layers": {}})(), "corridors": {}, "designs": [green.design],
        "policy": None, "relief": None, "step_deg": 1.0})
    plans = json.dumps({green.design.key: _plan(green, "green")})
    assert quadfit._work_chunk([{}])[0]["colour"] == "red"
    row = quadfit._work_chunk([{known_plan.KEY: plans}])[0]
    assert row["colour"] == "green" and json.loads(row["foundation_cap"])[known_plan.KEY]["room"] == ROOM


def test_a_plan_moved_off_the_spot_it_was_asked_for_is_asked_for_there_too(green, tmp_path) -> None:  # noqa: F811
    """1S2E20AB  -08000: release 32 asked for release 31's plan and a later
    check stood it 19 ft over, where one reading of the lot has no plan
    (FOLLOWUPS 538)."""
    pd = pytest.importorskip("pandas")
    lots = ("moved", "stayed", "named", "refused")
    was = _release(tmp_path, "r1", **{t: ("yellow", 0) for t in lots})
    now = _release(tmp_path, "r2", moved=("yellow", 90), stayed=("yellow", 0), named=("yellow", 90), refused=("yellow", 90))
    frame = pd.read_parquet(now[1])
    past = {"release": "r1", "room": {}}
    there = [[7.0, 0.0], [87.0, 0.0], [87.0, 25.0], [7.0, 25.0]]
    frame["foundation_cap"] = [
        json.dumps({known_plan.KEY: {**past, "asked": there} if t == "named" else past}) for t in frame["TLID"]]
    frame.to_parquet(now[1])
    bad = _said(tmp_path, "r1", ("refused", "YELLOW>GREEN", "wrong"))
    out = tmp_path / "known.parquet"
    known_plan.build([was, now], out, [("r1", bad)])
    kept = {t: p["pod"] for t, p in known_plan.read(out).items()}
    assert {t: p["asked"] and p["asked"][0][0] for t, p in kept.items()} == {
        "moved": 0, "stayed": None, "named": 7.0, "refused": None}
    assert {p["release"] for p in kept.values()} == {"r2"}

    # Looked for where it was drawn first, the whole way, and then there.
    red = _red(green)
    plan = {**_plan(green, "green"), "asked": there}
    run, asked = _run(red, *[red] * 4, green)
    out = _screened(green, run, {green.design.key: plan})
    assert out.signed is green.signed and len(asked) == 5
    note = out.foundation[known_plan.KEY]
    assert (note["near_ft"], note["asked"]) == (0.0, there)


def test_a_plan_a_reader_found_is_offered_before_a_past_release_s_no_better_one(tmp_path, monkeypatch) -> None:
    """1N1E11CC  -01600: the kept plan is the one the hose does not reach."""
    past = {"a": {"pod": {"colour": "yellow", "release": "r1"}}, "b": {"pod": {"colour": "green", "release": "r1"}}}
    monkeypatch.setattr(known_plan, "read", lambda path: past)
    line = {"design": "pod", "colour": "yellow", "way": "width_facing", "building": [[0, 0], [80, 0], [80, 25], [0, 25]],
            "release": "read", "why": "found by hand"}
    where = tmp_path / "found.jsonl"
    where.write_text("".join(json.dumps({"tlid": t, **line}) + "\n" for t in "abc"), encoding="utf-8")
    read = known_plan.found
    monkeypatch.setattr(known_plan, "found", lambda: read(where))
    rows = [{"TLID": t} for t in "abcd"]
    assert known_plan.with_plans(rows, tmp_path / "any.parquet") == 3
    assert [known_plan.of_row(r).get("pod", {}).get("release") for r in rows] == ["read", "r1", "read", None]
    mine = known_plan.of_row(rows[2])["pod"]
    assert mine["room"] == {} and mine["held"] is False and mine["asked"] is None and "why" not in mine
    where.write_text(where.read_text(encoding="utf-8") * 2, encoding="utf-8")
    with pytest.raises(ValueError, match="given twice"):
        read(where)


def test_the_committed_found_plans_are_ones_the_screen_can_look_for() -> None:
    found = known_plan.found()
    assert "1N1E11CC  -01600" in found
    for designs in found.values():
        for plan in designs.values():
            assert plan["colour"] in known_plan.RANK and Orientation(plan["way"]) and len(plan["building"]) >= 4
            StairRoom(**plan["room"])
