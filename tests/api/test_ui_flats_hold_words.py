"""The lot page says why a lot is held or ruled out (FOLLOWUPS 571).

Read by hand on 2026-12-28: a YELLOW lot said "the flag's own words say which" and never
showed them; a mall and a day care ended "the county roll marks the lot a tract, common
ground or a zero-value parcel"; and pages carried "per the ChildRoots Fremont", "-1 cars
(not_evaluated)" and "run 168 (code 545c81dd) cited this reason differently". Every hold
and every named lot in the config is read here as the page shows it.
"""

from __future__ import annotations

import json
import re
from html import unescape

import pytest
import yaml
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers import ui_flats as ui
from app.models.flats import FlatsLot, FlatsLotResult
from app.services.flats_plain import held_because, leftover_codes, plain, rolled_measure
from flats.geom import roll
from flats.ingest import reader_holds
from tests.api.test_ui_flats_lots import _login, _seed

LOT = "1S2E08BA  -09500"
PAGE = "/flats/lots/multnomah/1S2E08BA%20%20-09500"
#: What only our own files or people's names would put there.
_OURS = re.compile(
    r"\bSteph\b|FOLLOWUPS|\bruling 2|coordinator|\d{4}-\d\d-\d\d|\bRED\b|\bYELLOW\b|\bGREEN\b|\.txt|#L\d"
    r"|^(?:doubtful|wrong):|settled, ruling|Reformation Lutheran|a person read this lot's plan|\brun \d",
)
_ROLL_SAYS = "marks the lot a tract"


def _flag(source: str) -> dict:
    cite = {"measure": "a person's reading of the lot's plan before release, named with its reason in flats/config/reader_holds.yaml"}
    return ui._flag_rows({"flags": [{"code": "READER-HOLD", "key": "lot", "by": "READER_HOLD", "source": source, "cite": cite}]})[0]


@pytest.mark.unit
def test_every_held_lot_says_why_in_words_and_names_nobody_of_ours() -> None:
    holds = reader_holds.load()
    assert len(holds) > 150
    bad = {}
    for tlid, source in holds.items():
        row = _flag(source)
        said = plain(row["what"])
        why = said.removeprefix("A person read this lot's plan and held it: ")
        assert why != said and len(why) > 20 and "own words" not in said, (tlid, said)
        assert "reader_holds" not in row["cite"]["measure"] and "reason in" not in row["cite"]["measure"]
        if left := [*leftover_codes(why), *_OURS.findall(why)]:
            bad[tlid] = (left, why)
    assert bad == {}


@pytest.mark.unit
def test_every_note_says_what_it_is_about_and_names_nobody_of_ours() -> None:
    from flats.ingest import car_cases, map_shift, reader_notes

    said = [(reader_notes.FLAG, w) for w in reader_notes.load().values()] + [(map_shift.FLAG, w) for w in map_shift.load().values()]
    said += [(car_cases.FLAG, car_cases._words(w)) for w in car_cases.load().values()]
    bad = {}
    for code, source in said:
        what = plain(ui._flag_rows({"flags": [{"code": code, "key": "lot", "by": code.replace("-", "_"), "source": source}]})[0]["what"])
        assert source.split(": ", 1)[-1][:20] in what, (what, source)
        if left := [*leftover_codes(what), *_OURS.findall(what)]:
            bad[source] = (left, what)
    assert bad == {}


@pytest.mark.unit
def test_the_code_a_hold_cites_is_linked_and_never_printed() -> None:
    from flats.score import cites

    source = "a person read this lot's plan: the only way in is a private lane about 18 feet wide (FOLLOWUPS 587; or/ofc.2025.applications-guide.txt#L171-L173)"
    assert ".txt" in source and ".txt" not in _flag(source)["what"]
    stored = {"code": "READER-HOLD", "key": "lot", "by": "READER_HOLD", "source": source}
    (code,) = ui._cite_view(cites.resolve(stored).as_json())["code"]
    assert code["link"] == "/flats/code/or/ofc.2025.applications-guide.txt#L171"


@pytest.mark.unit
@pytest.mark.parametrize("stored, said", [
    ("a person read this lot's plan: Wildwood Preschool works here in a building a church owns (settled, ruling 2026-12-27-preschool-and-day-care-is-a-school)",
     "Wildwood Preschool works here in a building a church owns"),
    ("a person read this lot's plan: doubtful: mast on the lot: A mast stands at the east edge. (FOLLOWUPS 532)",
     "mast on the lot: A mast stands at the east edge."),
    ("a person read this lot's plan: A School works here; another church, St Test, owns the lot. Steph ruled a school's land RED, a church's school too;"
     " whether that reaches one that rents its rooms is not settled (FOLLOWUPS 536)",
     "A School works here; another church owns the lot. A school's land is red, and a church's school is a school;"
     " whether that reaches one that rents its rooms is not settled"),
    ("a person read this lot's plan: Steph named it YELLOW 2026-12-24: the site is big (settled, ruling 2026-12-24-x-y)", "the site is big"),
])
def test_a_hold_s_stored_note_is_put_in_words(stored: str, said: str) -> None:
    assert held_because(stored) == said


@pytest.mark.unit
def test_a_lot_drawn_larger_or_redrawn_shows_its_own_words_too() -> None:
    over = "the map draws this lot at 9,000 sq ft and the county records 7,000: nobody has read which is right (FOLLOWUPS 542)"
    [row] = ui._flag_rows({"flags": [{"code": "PLAN-ON-UNPROVEN-GROUND", "key": "lot", "source": over}]})
    assert plain(row["what"]) == "The map draws this lot at 9,000 sq ft and the county records 7,000: nobody has read which is right"
    cut = "county lot map of 2026-12-20: 300 sq ft of the ground measured is no longer in the lot, a piece 8 ft across at its widest"
    [row] = ui._flag_rows({"flags": [{"code": "LOT-OUTLINE-CHANGED", "key": "lot", "source": cut}]})
    assert row["what"].endswith(f". Here: {cut}")


@pytest.mark.unit
def test_a_footpath_beside_the_lot_reads_in_words() -> None:
    """A GREEN beside a public footpath says so as a note, and a lot the path
    takes out of GREEN names a footpath too (Steph 2026-12-28, FOLLOWUPS 572)."""
    from flats.ingest import missed_streets as ms

    said = ui._said_reason(ms.PATH_REASON, "green")
    assert said.startswith("a public footpath runs along one side of the lot")
    assert "no car comes in off it" in said and "keeps its colour" in said
    assert "footpath" in ui._said_reason(ms.MISSED_REASON, "yellow")
    stored = {"code": ms.PATH_FLAG, "key": "lot", "by": ms.PATH_REASON, "source": f"a public footpath -- {ms.PATH_RULING}"}
    [row] = ui._flag_rows({"flags": [stored]})
    shown = plain(row["what"])
    assert shown.startswith("A public footpath runs along one side of the lot") and not row["counts"]
    assert not leftover_codes(shown) and not _OURS.findall(shown), shown


@pytest.mark.unit
def test_a_lot_on_a_street_nobody_keeps_up_says_so_in_its_own_words() -> None:
    """Portland allows no fourplex there (Steph 2026-12-30 "Yellow", FOLLOWUPS 608): the
    page shows what was read of this lot's street, for each way it can be read."""
    from flats.geom.street_upkeep import KEPT, NO_RECORD, NOT_KEPT, PRIVATE, UNREAD, Frontage
    from flats.ingest import maintained_street as ms

    fronts = [
        Frontage({NOT_KEPT: 80.0}, {NOT_KEPT: ("SE 103RD AVE",)}),
        Frontage({KEPT: 14.0, NOT_KEPT: 41.0}, {KEPT: ("SE 167TH AVE",)}),
        Frontage({UNREAD: 60.0}, {UNREAD: ("SW 45TH AVE",)}),
        Frontage({NO_RECORD: 96.0}, {}),
        Frontage({PRIVATE: 77.0}, {}, (NOT_KEPT, "SE 147TH AVE")),
    ]
    said = [ms.why(front) for front in fronts]
    assert [w and w[0] for w in said] == [ms.NOT_MAINTAINED, *[ms.UPKEEP_UNREAD] * 4]
    codes = {ms.NOT_MAINTAINED: ms.FLAG, ms.UPKEEP_UNREAD: ms.UNREAD_FLAG}
    for (reason, source), name in zip(said, ("permit desk", "SE 167TH AVE", "SW 45TH AVE", "does not show", "SE 147TH AVE"), strict=True):
        [row] = ui._flag_rows({"flags": [{"code": codes[reason], "key": "lot", "by": reason, "source": source}]})
        shown = plain(row["what"])
        assert name in shown and "fourplex" in shown and row["counts"]
        assert not leftover_codes(shown) and not _OURS.findall(shown), shown
        words = ui._said_reason(reason, "yellow")
        assert "fourplex" in words and not _OURS.findall(words)


@pytest.mark.unit
def test_a_lot_whose_road_is_a_parks_says_so_in_its_own_words() -> None:
    """16134 SE Powell Blvd, rear (FOLLOWUPS 619): the page names the road and whose land it is on."""
    from flats.ingest import public_road as pr

    for source in (
        f"The only street this lot has is a private road (162ND AVE) on land that belongs to {pr.OWNERS['public']}, "
        f"not a public street, so a right to use it is not assumed. {pr.ASK}",
        pr.UNREAD,
    ):
        [row] = ui._flag_rows({"flags": [{"code": pr.FLAG, "key": "lot", "by": pr.REASON, "source": source}]})
        shown = plain(row["what"])
        assert "private road" in shown and "before buying" in shown and row["counts"]
        assert not leftover_codes(shown) and not _OURS.findall(shown), shown
    words = ui._said_reason(pr.REASON, "yellow")
    assert "park" in words and not _OURS.findall(words)


@pytest.mark.unit
def test_a_drive_onto_the_court_next_door_says_so_in_its_own_words() -> None:
    """15015 SW Trenton Ct (FOLLOWUPS 619): the page names the court and says the lot's own street may do."""
    from flats.ingest import plat_road as pl

    source = f"The driveway as drawn opens onto a private road (CYBER CT) that was made for the homes beside it. {pl.ASK}"
    [row] = ui._flag_rows({"flags": [{"code": pl.FLAG, "key": "lot", "by": pl.REASON, "source": source}]})
    shown = plain(row["what"])
    assert "CYBER CT" in shown and "own street" in shown and row["counts"]
    assert not leftover_codes(shown) and not _OURS.findall(shown), shown
    words = ui._said_reason(pl.REASON, "yellow")
    assert "private road" in words and not _OURS.findall(words)


def _named() -> dict[str, list[str]]:
    """Each kind the records or the map rule out, with the notes its lots carry."""
    tiers = yaml.safe_load(roll.CONFIG.read_text(encoding="utf-8"))["tiers"]
    return {t["words"]: [r["why"] for r in t.get("lots") or []] for t in tiers.values()}


@pytest.mark.unit
def test_every_lot_ruled_out_by_name_says_what_was_read_and_which_ruling() -> None:
    stored = ui._cite_view({"measure": "the county roll marks the lot a tract, common ground or a zero-value parcel",
                            "ruling": ["2026-10-09-tracts-and-zero-value-red", "2026-11-18-condo-common-ground-red"]})
    seen = 0
    for words, whys in _named().items():
        assert words in ui._RULED_OUT_BY, "a new kind of land needs its ruling named"
        assert all(ui._ruling_words().get(r) for r in ui._RULED_OUT_BY[words]), "a ruling the register does not hold"
        for why in whys:
            [row] = ui._bind_rows({"binds": [{"check": "roll_red", "source": f"{words}, per the {why}"}]}, lambda _b: dict(stored))
            assert _ROLL_SAYS not in row["cite"]["measure"] and row["cite"]["measure"]
            assert [r["id"] for r in row["cite"]["ruling"]] == list(ui._RULED_OUT_BY[words])
            shown = plain(row["source"])
            assert leftover_codes(shown) == [] and leftover_codes(plain(row["cite"]["measure"])) == []
            # A record is "per the ..."; a school's name is not.
            record = why.startswith("owner of record")
            assert shown.startswith("per the owner of record") if record else not shown.startswith("per the "), shown
            seen += 1
    assert seen > 300


@pytest.mark.unit
@pytest.mark.parametrize("note, read", [
    ("ChildRoots Fremont, a day care and preschool with the building to itself (a licence list)", "the school or day care named here"),
    ("OpenStreetMap (way 1: Eastport Plaza, 44.4 acres of shops)", "the shopping center the public map (OpenStreetMap) draws"),
    ("owner of record (City of Milwaukie) and OpenStreetMap (node 1: the police department)", "marks on the lot"),
    ("multnomah owner of record (a public body), with no assessed value and vacant class 100", "tax roll shows"),
    ("clackamas roll, value $0, no street address", "what the county's tax roll says of this parcel"),
])
def test_what_was_read_is_told_from_the_note(note: str, read: str) -> None:
    assert read in rolled_measure(f"x, per the {note}")


@pytest.mark.unit
def test_a_lot_the_county_map_stopped_on_early_has_no_cars_to_count() -> None:
    out = ui._quadfit_words({"triage": "red", "stalls_provided": -1, "parking_tier": "not_evaluated", "layout_method": ""})
    assert out["stalls_provided"] is None and out["parking_tier"] is None and out["parking_unread"]
    kept = ui._quadfit_words({"triage": "green", "stalls_provided": 4, "parking_tier": "minimum"})
    assert (kept["stalls_provided"], kept["parking_tier"]) == (4, "minimum") and "parking_unread" not in kept


async def _show(client: AsyncClient, session: AsyncSession, checks: dict, quadfit: dict | None = None) -> str:
    await _login(client, session)
    run = await _seed(session)
    lot = (await session.execute(select(FlatsLot).where(FlatsLot.tlid == LOT))).scalar_one()
    if quadfit is not None:
        lot.facts = {**(lot.facts or {}), "quadfit": quadfit}
    for r in (await session.execute(select(FlatsLotResult).where(
            FlatsLotResult.lot_id == lot.id, FlatsLotResult.run_id == run.id))).scalars():
        r.checks = {**r.checks, **checks}
    await session.commit()
    page = (await client.get(PAGE)).text
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", page)).split())


@pytest.mark.asyncio
async def test_the_page_of_a_held_lot_names_what_holds_it(client: AsyncClient, session: AsyncSession) -> None:
    source = "a person read this lot's plan: Wildwood Preschool works here in a building a church owns (FOLLOWUPS 536)"
    page = await _show(client, session, {
        "colour": "yellow", "binds": [], "reasons": ["READER_HOLD"],
        "flags": [{"code": "READER-HOLD", "key": "lot", "by": "READER_HOLD", "source": source, "cite": "000000"}],
    })
    assert "A person read this lot's plan and held it: Wildwood Preschool works here in a building a church owns" in page
    assert "own words say which" not in page and "FOLLOWUPS" not in page
    assert "cited this reason differently" not in page and "citation key" not in page


@pytest.mark.asyncio
async def test_the_page_of_a_day_care_says_what_was_found(client: AsyncClient, session: AsyncSession) -> None:
    source = "a school, preschool or day care, per the ChildRoots Fremont, a day care and preschool with the building to itself (a licence list)"
    page = await _show(client, session, {
        "colour": "red", "head": "roll_red", "reasons": ["COUNTY_ROLL_RED"], "flags": [],
        "binds": [{"check": "roll_red", "source": source, "cite": "000000"}],
    }, {"triage": "red", "stalls_provided": -1, "parking_tier": "not_evaluated", "layout_method": ""})
    assert "the lot is a school, preschool or day care · ChildRoots Fremont, a day care" in page
    assert "per the ChildRoots" not in page and _ROLL_SAYS not in page
    assert "measured: the school or day care named here" in page
    assert "-1 cars" not in page and "not_evaluated" not in page and "parking not worked out" in page
    assert "this reference has been updated since the lot was last screened" in page


@pytest.mark.unit
def test_a_plan_whose_new_lots_miss_the_street_says_so_in_words() -> None:
    """Held where it works only as townhouses, and said of the townhouse form where the
    apartment building works too (FOLLOWUPS 615)."""
    from flats.ingest import finished_forms, unit_lots

    source = (
        "the plan works only as four townhouses, each on its own new lot; the code asks each new lot for 10 ft of "
        "street line, and as drawn only 1 of the four homes would have it (PCC 33.613.100)"
    )
    [row] = ui._flag_rows({"flags": [{"code": unit_lots.FLAG, "key": "lot", "by": unit_lots.NO_LINE, "source": source}]})
    shown = plain(row["what"])
    assert shown.startswith("The plan works only as four townhouses") and not leftover_codes(shown) and not _OURS.findall(shown), shown
    both = {"works_as": "both", "kept": "apartment", "apartment": {"colour": "green"}, "townhomes": {"colour": "green"}}
    for homes, words in ((1, "only 1 of the 4 homes' new lots"), (0, "none of the 4 homes' new lots"), (None, "was not measured")):
        said = ui._forms_words(finished_forms.with_lot_lines(both, homes))
        assert words in str(said) and "lot_lines" not in str(said), said


@pytest.mark.unit
def test_a_lot_without_the_fast_split_says_so_in_words() -> None:
    """In the lot's own words, its passage and ruling left to the line beneath (FOLLOWUPS 614)."""
    import pandas as pd
    from flats.ingest import fast_split

    words = []
    for layer, zone in (("or/multnomah/portland", "CM2"), ("or/clackamas/estacada", "CMU"), ("or/clackamas/estacada", "NEW")):
        row = {c: "" for c in ("triage", "if_signed", "reasons", "if_signed_reasons")}
        frame = pd.DataFrame([{**row, "TLID": "A", "design": "d", "layer_id": layer, "zone": zone, "colour": "green", "flags": "[]"}])
        held, _ = fast_split.run(frame, fast_split.load_rules())
        [said] = ui._flag_rows({"flags": json.loads(held.iloc[0]["flags"])})
        words.append(shown := plain(said["what"]))
        assert not leftover_codes(shown) and not _OURS.findall(shown) and "#L" not in shown and "(" not in shown.replace(f"({zone})", ""), shown
    assert words[0] == (
        "The fast split into four for-sale lots isn't available here from January 1, 2027: the city's rules from that day "
        "allow it only in the house zones and the apartment zones, and this lot is zoned CM2. The homes could be sold as "
        "condos, not one by one with their land"
    )
    assert "2027" not in words[1] and "may not be available here" in words[2]
    assert "isn't available here" in ui._REASON_WORDS[fast_split.REASON]
