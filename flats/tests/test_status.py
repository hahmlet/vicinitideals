"""The failure-state warning: every rule fires once, and a fresh copy is quiet.

The banner is computed from rows already in the database, never from a live
request; these tests hand it literals and read the notices back.
"""

from __future__ import annotations

import datetime as dt

from flats.ingest.probe import RE_READ
from flats.ingest.status import (
    CANDIDATE_WAIT_DAYS,
    PROBE_GAP_DAYS,
    STALE_DAYS,
    Notice,
    Probe,
    Snapshot,
    assess,
    city_name,
    footer,
    holes,
    source_name,
    source_rows,
)

TODAY = dt.date(2026, 10, 1)


def snap(
    id: int = 1,
    date: dt.date = dt.date(2026, 9, 18),
    status: str = "current",
    registered: dt.date | None = None,
    manifest: dict | None = None,
    release: str | None = "2026_08",
    new_zones: dict | None = None,
) -> Snapshot:
    return Snapshot(
        id=id,
        snapshot_date=date,
        status=status,
        registered_at=registered or date,
        rlis_release=release,
        manifest=manifest if manifest is not None else {"datasets": {"rlis_taxlots": {"status": "acquired"}}},
        new_zones=new_zones or {},
    )


def probe(date: dt.date = dt.date(2026, 9, 20), *findings: tuple[str, str]) -> Probe:
    return Probe(
        ran_at=date,
        status="warn" if findings else "ok",
        findings=tuple({"key": k, "finding": f, "detail": ""} for k, f in findings),
    )


def codes(notices: list[Notice]) -> list[tuple[str, str]]:
    return [(n.level, n.code) for n in notices]


def test_a_fresh_checked_copy_raises_nothing() -> None:
    current = snap()
    out = assess(current=current, latest=current, candidates=[], probes=[probe()], today=TODAY)
    assert out == []
    assert footer(current, [probe()]) == "County map copy: RLIS 2026_08 + ArcGIS layers, taken 2026-09-18; sources checked 2026-09-20."


def test_no_copy_at_all_is_red_and_the_footer_says_so() -> None:
    out = assess(current=None, latest=None, candidates=[], probes=[], today=TODAY)
    assert codes(out) == [("red", "none"), ("amber", "unchecked")]
    assert footer(None, []) == "County map copy: none recorded."


def test_a_copy_older_than_a_missed_quarter_is_red() -> None:
    old = snap(date=TODAY - dt.timedelta(days=STALE_DAYS + 1))
    out = assess(current=old, latest=old, candidates=[], probes=[probe(TODAY)], today=TODAY)
    assert codes(out) == [("red", "stale")]
    assert f"{STALE_DAYS + 1} days old" in out[0].text and "2026-06-02" in out[0].text

    fine = snap(date=TODAY - dt.timedelta(days=STALE_DAYS))
    assert assess(current=fine, latest=fine, candidates=[], probes=[probe(TODAY)], today=TODAY) == []


def test_a_download_with_a_hole_is_red_and_names_the_hole() -> None:
    manifest = {
        "datasets": {
            "rlis_taxlots": {"status": "acquired"},
            "zoning_gladstone": {"status": "refused", "error": "ZONE missing"},
            "util_sewer_wood_village": {"status": "failed", "error": "Invalid URL"},
            "overlay_fema_flood": {"status": "acquired", "unfetched_ids": [1, 2, 3]},
            "dem_3dep": {"status": "deferred"},
            "rlis_ugb": {"status": "retired"},
        }
    }
    assert holes(manifest) == [
        "FEMA's flood map (3 features unfetched)",
        "the Wood Village sanitary mains map (failed)",
        "Gladstone's zoning map (refused)",
    ]
    current = snap(id=1, date=dt.date(2026, 9, 18))
    latest = snap(id=2, date=dt.date(2026, 9, 28), status="candidate", manifest=manifest)
    out = assess(current=current, latest=latest, candidates=[latest], probes=[probe(TODAY)], today=TODAY)
    assert codes(out) == [("red", "incomplete")]
    assert "Gladstone's zoning map (refused)" in out[0].text
    assert "The copy in use is from 2026-09-18" in out[0].text


def test_the_copy_in_use_with_a_hole_says_it_is_the_copy_in_use() -> None:
    manifest = {"datasets": {"rlis_taxlots": {"status": "failed", "error": "range refused"}}}
    current = snap(manifest=manifest)
    out = assess(current=current, latest=current, candidates=[], probes=[probe(TODAY)], today=TODAY)
    assert codes(out) == [("red", "incomplete")]
    assert out[0].text.startswith("The copy in use (2026-09-18) did not complete")


def test_a_failed_attempt_is_red_and_the_copy_in_use_is_named() -> None:
    current = snap(id=1)
    failed = snap(id=2, date=dt.date(2026, 9, 30), status="failed", manifest={})
    out = assess(current=current, latest=failed, candidates=[], probes=[probe(TODAY)], today=TODAY)
    assert codes(out) == [("red", "failed")]
    assert "2026-09-30" in out[0].text and "in use is from 2026-09-18" in out[0].text


def test_what_changed_at_the_source_is_one_short_amber_line_in_plain_words() -> None:
    """FOLLOWUPS 599: the banner named layers by key (overlay_fema_flood) in red
    on every page, for changes that move no lot shown."""
    current = snap()
    seen = probe(
        dt.date(2026, 9, 25),
        ("transit_stops", "new_release"),
        ("zoning_wilsonville", "count_drift"),
        ("https://portal/items/x/data", "new_release"),
        ("util_sewer_milwaukie", "new_release"),
    )
    out = assess(current=current, latest=current, candidates=[], probes=[seen], today=TODAY)
    assert codes(out) == [("amber", "source_changed")]
    assert out[0].text == (
        "Wilsonville's zoning map, Metro's map of lots and streets and 2 more have been updated since our copy of "
        "September 18, 2026. The colours here use our copy."
    )
    assert out[0].details and "_" not in out[0].text


def test_a_source_the_next_refresh_cannot_read_is_amber_and_says_so() -> None:
    current = snap()
    seen = probe(dt.date(2026, 9, 25), ("util_sewer_wood_village", "moved"), ("zoning_gladstone", "fields_missing"))
    out = assess(current=current, latest=current, candidates=[], probes=[seen], today=TODAY)
    assert codes(out) == [("amber", "source_unread")]
    assert "Gladstone's zoning map and the Wood Village sanitary mains map could not be read" in out[0].text
    assert "not affected" in out[0].text


def test_our_own_edit_of_the_source_list_is_said_nowhere() -> None:
    """It is not county data (FOLLOWUPS 599): on 2026-12-29 it named 40-odd
    layers in red on every page after an ordinary release."""
    current = snap()
    seen = probe(dt.date(2026, 9, 25), ("overlay_happy_valley_nroz", "registry_changed"), ("zoning_canby", "registry_changed"))
    assert assess(current=current, latest=current, candidates=[], probes=[seen], today=TODAY) == []
    assert source_rows(seen) == []


def test_a_count_the_scans_already_hold_is_no_change() -> None:
    """The check of 2026-12-29 compared FEMA's map with the copy's older download."""
    count, _taken = RE_READ["overlay_fema_flood"]

    def seen(now: int) -> Probe:
        detail = f"9,920 features when the copy was taken, {now:,} now"
        return Probe(dt.date(2026, 9, 25), "warn", ({"key": "overlay_fema_flood", "finding": "count_drift", "detail": detail},))

    assert source_rows(seen(count)) == []
    # A count nobody has read yet is still news.
    assert [r["name"] for r in source_rows(seen(count + 900))] == ["FEMA's flood map"]


def test_the_refresh_page_lists_each_source_in_plain_words() -> None:
    seen = Probe(
        dt.date(2026, 12, 29),
        "warn",
        (
            {"key": "util_sewer_portland", "finding": "ok", "detail": "48,889 features"},
            {"key": "overlay_tualatin_wfa", "finding": "unreachable", "detail": "metadata: ConnectError: [Errno -2]"},
            {"key": "zoning_wilsonville", "finding": "count_drift", "detail": "426 features when the copy was taken, 496 now"},
        ),
    )
    rows = source_rows(seen)
    assert [(r["name"], r["found"], r["detail"]) for r in rows] == [
        ("Wilsonville's zoning map", "The map has changed since our copy", "426 shapes in our copy, 496 now"),
        ("the Tualatin wetlands fringe area map", "Did not answer this check", ""),
    ]


def test_no_source_is_ever_named_by_its_key() -> None:
    from flats.ingest.sources import load_pipeline

    named = {key: source_name(key) for key in load_pipeline().datasets}
    assert not {k: n for k, n in named.items() if k in n or "_" in n}


def test_a_layer_that_did_not_answer_is_said_only_the_second_time() -> None:
    current = snap()
    once = probe(dt.date(2026, 9, 25), ("zoning_portland", "unreachable"))
    assert assess(current=current, latest=current, candidates=[], probes=[once], today=TODAY) == []
    assert len(source_rows(once)) == 1, "the refresh page lists it the first time"

    before = probe(dt.date(2026, 8, 25), ("zoning_portland", "unreachable"))
    out = assess(current=current, latest=current, candidates=[], probes=[once, before], today=TODAY)
    assert codes(out) == [("amber", "source_unread")]
    assert out[0].text.startswith("Portland's zoning map could not be read")

    # A different layer down last month is not the same layer down twice.
    other = probe(dt.date(2026, 8, 25), ("zoning_gresham", "unreachable"))
    assert assess(current=current, latest=current, candidates=[], probes=[once, other], today=TODAY) == []


def test_a_new_release_is_amber_until_a_snapshot_follows_it() -> None:
    current = snap()
    seen = probe(dt.date(2026, 11, 5), ("https://portal/items/x/data", "new_release"))
    out = assess(current=current, latest=current, candidates=[], probes=[seen], today=dt.date(2026, 11, 6))
    assert codes(out) == [("amber", "source_changed")]
    assert out[0].text.startswith("Metro's map of lots and streets has been updated")

    taken = snap(id=2, date=dt.date(2026, 11, 10), status="candidate")
    out = assess(current=current, latest=taken, candidates=[taken], probes=[seen], today=dt.date(2026, 11, 11))
    assert codes(out) == []
    # Promoted, it is the copy in use, and the older check was of another copy.
    now = snap(id=2, date=dt.date(2026, 11, 10))
    assert assess(current=now, latest=now, candidates=[], probes=[seen], today=dt.date(2026, 11, 11)) == []


def test_a_candidate_waiting_too_long_is_amber() -> None:
    current = snap(id=1)
    cand = snap(id=2, date=dt.date(2026, 9, 28), status="candidate", registered=TODAY - dt.timedelta(days=CANDIDATE_WAIT_DAYS + 1))
    out = assess(current=current, latest=cand, candidates=[cand], probes=[probe(TODAY)], today=TODAY)
    assert codes(out) == [("amber", "waiting")]
    assert f"{CANDIDATE_WAIT_DAYS + 1} days" in out[0].text

    fresh = snap(id=2, date=dt.date(2026, 9, 28), status="candidate", registered=TODAY)
    assert assess(current=current, latest=fresh, candidates=[fresh], probes=[probe(TODAY)], today=TODAY) == []


def test_a_zone_code_nobody_ruled_on_is_amber_and_names_the_code_the_city_and_the_lots() -> None:
    """Steph 2026-09-22: such a code no longer holds the refresh back, so the
    banner is the only thing that keeps it visible. It says which code, where,
    how many lots wait on it, and that those lots are the only ones sitting."""
    current = snap(new_zones={"or/multnomah/gresham": {"CX": 312}})
    out = assess(current=current, latest=current, candidates=[], probes=[probe()], today=TODAY)
    assert codes(out) == [("amber", "unruled_zones")]
    assert "CX in Gresham (312 lots)" in out[0].text
    assert "never green" in out[0].text and "The rest of the county is screened as usual." in out[0].text

    many = snap(
        new_zones={
            "or/multnomah/wood-village": {"TC2": 1},
            "or/clackamas/_unincorporated": {"MR3": 40, "VA2": 7},
        }
    )
    out = assess(current=many, latest=many, candidates=[], probes=[probe()], today=TODAY)
    assert codes(out) == [("amber", "unruled_zones")]
    assert "3 zone codes" in out[0].text and "48 lots" in out[0].text
    assert "MR3 in unincorporated Clackamas (40 lots)" in out[0].text
    assert "TC2 in Wood Village (1 lot)" in out[0].text

    # A candidate's unruled codes are the candidate's problem; the banner is
    # about the copy the pages are reading.
    cand = snap(id=2, date=dt.date(2026, 9, 28), status="candidate", registered=TODAY, new_zones={"or/x": {"Q": 1}})
    assert assess(current=snap(), latest=cand, candidates=[cand], probes=[probe()], today=TODAY) == []


def test_a_code_ruled_on_since_the_copy_was_screened_stops_reading_as_not_ruled() -> None:
    """Tab audit 2026-10-19: Cornelius GI and Tigard R-15 were ruled on
    2026-10-14 and the banner still said "not been ruled on yet" five days
    later. A ruled code is not waiting on anybody; its lots move at the next
    re-screen, and the banner says that instead."""
    current = snap(new_zones={"or/washington/cornelius": {"GI": 1}, "or/washington/tigard": {"R-15": 2, "Q": 3}})

    def ruled(layer: str, code: str) -> bool:
        return (layer, code) in {("or/washington/cornelius", "GI"), ("or/washington/tigard", "R-15")}

    out = assess(current=current, latest=current, candidates=[], probes=[probe()], today=TODAY, ruled=ruled)
    assert sorted(codes(out)) == [("amber", "ruled_since"), ("amber", "unruled_zones")]
    since = next(n for n in out if n.code == "ruled_since").text
    waiting = next(n for n in out if n.code == "unruled_zones").text
    assert "GI in Cornelius (1 lot)" in since and "R-15 in Tigard (2 lots)" in since
    assert "next re-screen" in since
    assert "Q in Tigard (3 lots)" in waiting and "GI" not in waiting

    # Without a rules lookup nothing is presumed ruled.
    out = assess(current=current, latest=current, candidates=[], probes=[probe()], today=TODAY)
    assert codes(out) == [("amber", "unruled_zones")]


def test_city_name_says_the_place_the_way_a_person_does() -> None:
    assert city_name("or/multnomah/wood-village") == "Wood Village"
    assert city_name("or/clackamas/_unincorporated") == "unincorporated Clackamas"
    assert city_name("") == ""


def test_a_check_that_has_not_run_lately_is_amber() -> None:
    current = snap()
    stale = probe(TODAY - dt.timedelta(days=PROBE_GAP_DAYS + 1))
    out = assess(current=current, latest=current, candidates=[], probes=[stale], today=TODAY)
    assert codes(out) == [("amber", "unchecked")]
    out = assess(current=current, latest=current, candidates=[], probes=[], today=TODAY)
    assert codes(out) == [("amber", "unchecked")]
    assert "not run yet" in out[0].text


def test_a_check_that_did_not_complete_is_said_and_does_not_count_as_a_check() -> None:
    current = snap()
    broken = Probe(
        ran_at=dt.date(2026, 9, 30),
        status="failed",
        findings=({"key": "-", "finding": "failed", "detail": "ConnectError: no route to host"},),
    )
    out = assess(current=current, latest=current, candidates=[], probes=[broken], today=TODAY)
    assert codes(out) == [("amber", "check_failed"), ("amber", "unchecked")]
    assert "2026-09-30" in out[0].text and "ConnectError" not in out[0].text
    # The footer names the last check that completed, not the one that broke.
    assert footer(current, [broken]) == "County map copy: RLIS 2026_08 + ArcGIS layers, taken 2026-09-18."
    assert footer(current, [broken, probe(dt.date(2026, 8, 30))]).endswith("sources checked 2026-08-30.")

    # The month before completed: the clock runs from that one.
    out = assess(current=current, latest=current, candidates=[], probes=[broken, probe(dt.date(2026, 9, 1))], today=TODAY)
    assert codes(out) == [("amber", "check_failed")]


def test_red_comes_before_amber_whatever_the_order_found() -> None:
    old = snap(date=TODAY - dt.timedelta(days=STALE_DAYS + 30))
    cand = snap(id=2, date=dt.date(2026, 9, 1), status="candidate", registered=dt.date(2026, 9, 1))
    out = assess(current=old, latest=cand, candidates=[cand], probes=[], today=TODAY)
    assert [n.level for n in out] == ["red", "amber", "amber"]
    assert codes(out)[0] == ("red", "stale")
