"""No name out of our own files reaches a lot page (FOLLOWUPS 565).

Read by hand on 2026-12-27, live lots said "the drawing's end_door", "ground_error_ft in
our files", "near_ft", "gap-fixes Fix 5" and "rel11 move read G1", and a shopping centre
was ruled out as "public land ... or a parcel worth $0". Every text the page can show is
read here for such a name, after the pass the page makes over it.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
import yaml

from app.api.routers import ui_flats as ui
from app.services.flats_plain import leftover_codes, plain, ruled_out
from flats.geom import historic_lists, pdx_overlays
from flats.ingest import foundation_cap, window_check
from flats.score import cites, screen
from flats.score import flags as flag_plan

pytestmark = pytest.mark.unit


def _strings(node: object, at: str) -> Iterator[tuple[str, str]]:
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("measure", "design", "note"):
                yield f"{at}.{k}", str(v)
            elif k not in ("ruling", "doc", "fields", "config"):
                yield from _strings(v, f"{at}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _strings(v, f"{at}[{i}]")


def _texts() -> Iterator[tuple[str, str]]:
    for code, kind in flag_plan.registry().types.items():
        yield f"flag {code}", kind.description
    yield from _strings(yaml.safe_load(cites.PATH.read_text(encoding="utf-8")), "cite")
    for name in ("_CHECK_WORDS", "_CHECK_SHORT", "_REASON_WORDS", "_WARNING_WORDS", "_VERDICT_WORDS",
                 "_GREEN_REASON_WORDS", "_COLOUR_WORDS", "_SLOPE_MAP_WORDS"):
        for key, words in getattr(ui, name).items():
            for w in words if isinstance(words, (list, tuple)) else [words]:
                yield f"{name} {key}", str(w)
    for key, words in ui._ruling_words().items():
        yield f"ruling {key}", words


def test_no_text_the_lot_page_shows_carries_a_name_out_of_our_files():
    bad = {at: left for at, text in _texts() if (left := leftover_codes(plain(text.replace("{description}", ""))))}
    assert bad == {}


@pytest.mark.parametrize("said, code", [
    ("the front door is the drawing's end_door", "end_door"),
    ("ground_error_ft in our files is 0.5 ft", "ground_error_ft"),
    ("within near_ft of the line", "near_ft"),
    ("ruled on the gap-fixes Fix 5 list", "Fix 5"),
    ("the rel11 move read G1 found it", "rel11"),
    ("held by flats/config/roll_red.yaml", "roll_red"),
])
def test_the_names_read_on_live_lots_are_caught(said, code):
    assert any(code in left for left in leftover_codes(said)), leftover_codes(said)


def test_a_new_code_name_is_caught_even_after_the_page_s_pass():
    assert leftover_codes(plain("the lot's brand_new_width_ft is unread")) == ["brand_new_width_ft"]
    assert leftover_codes(plain("33.110.220.C asks 5 ft; the lot has 4.2 ft on the 1S2E08BA 9500 side")) == []


def test_every_check_a_lot_can_miss_has_words_and_a_short_name():
    raised = {
        v for mod in (screen, historic_lists, pdx_overlays, foundation_cap) for n, v in vars(mod).items()
        if n.endswith("_CHECK") and isinstance(v, str)
    }
    assert len(raised) > 10
    for check in raised | set(ui._CHECK_WORDS):
        for words in (ui._check_words(check), ui._why("red", True, [{"check": check}], [], None)):
            assert words and leftover_codes(words) == [] and check not in words.split(), (check, words)


@pytest.mark.parametrize("source, what", [
    ("a mall or shopping center, per the OpenStreetMap (way 93292071: Eastport Plaza, 44.4 acres of shops)",
     "a mall or shopping center"),
    ("public land, per the county's tax roll", "public land"),
])
def test_a_lot_the_records_rule_out_says_which_reason_is_its_own(source, what):
    assert ruled_out(source)[0] == what
    checks = {"head": "roll_red", "binds": [{"check": "roll_red", "source": source}]}
    row = ui._bind_rows(checks)[0]
    assert row["words"] == f"the lot is {what}" and "$0" not in row["words"] + row["source"]
    assert ui._why("red", True, [row], [], None) == f"ruled out: {what}"


def test_a_place_whose_windows_follow_another_text_is_named_in_words():
    rows = yaml.safe_load(window_check.RULES.read_text(encoding="utf-8"))["rules"]
    asked = {k for r in rows for k in r.get("not_where") or ()}
    assert asked and asked <= set(window_check.OTHER_TEXT)
    assert not any("_" in words for words in window_check.OTHER_TEXT.values())
