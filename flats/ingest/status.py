"""What the Lots pages say about the county copy: the failure-state warning.

Steph's condition on keeping the county map in the app's database (HUMAN_TODO
20): "I don't trust an automated connection unless there's a failure state
warning." The warning is computed here from rows already in the database --
the snapshots registered, the last monthly probe -- and never from a live
request, so a dead service or a dead analysis box cannot silence it. The
absence of a warning is also said out loud (:func:`footer`), so silence is
never mistaken for health.

Red means the copy in use should not be trusted without a look, or the next
refresh will fail; amber means something is waiting or unchecked. The rules:

* red ``none``     -- no copy has been registered at all.
* red ``stale``    -- the copy in use is older than :data:`STALE_DAYS` (one
  missed quarter).
* red ``failed``   -- the newest snapshot attempt failed outright.
* red ``incomplete`` -- the newest snapshot has a refused or failed dataset,
  or features it could not fetch. Deferred (terrain) and retired do not count.
* amber ``source_changed`` -- the newest probe found that a source has put out
  something newer than the copy: a count outside tolerance, an edited layer, a
  new quarterly release. One line for all of them, naming at most two.
* amber ``source_unread`` -- a layer moved, lost a field the screen reads, or
  answered neither of the last two probes: the next refresh cannot read it. A
  layer that missed one probe is on the refresh page only (a site being down
  for an hour is not news).
* amber ``unruled_zones`` -- the copy in use holds a zone code nobody has
  ruled on. Since Steph's decision of 2026-09-22 (HUMAN_TODO 22) such a code
  no longer holds a refresh back: the county goes live and only that code's
  lots sit, shown as a new zone under evaluation. The banner is what keeps it
  visible, so it names the code, the city and how many lots wait on it.
* amber ``ruled_since`` -- a code that was unruled when the copy was screened
  and that today's rules hold; its lots move at the next re-screen.
* amber ``waiting``  -- a candidate has sat unreviewed for more than
  :data:`CANDIDATE_WAIT_DAYS`.
* amber ``unchecked`` -- no probe in the last :data:`PROBE_GAP_DAYS`.

The two source notices are amber, never red: the colours shown were worked out
from the copy, and nothing a source does afterwards moves them. They say it in
plain words and link to the refresh page, which lists each source
(:func:`source_rows`). Two things the probe can find are not said anywhere:

* ``registry_changed`` -- we edited our own list of sources since the copy was
  registered. That is not news about the county, it happens with most releases,
  and on 2026-12-29 it named 40-odd layers on every page.
* a count the scans already hold (:data:`flats.ingest.probe.RE_READ`), which a
  probe row written before that table existed still carries.

Everything is plain data (:class:`Snapshot`, :class:`Probe`) so the page can
build it from ORM rows and the tests from literals.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable

from flats.ingest.probe import RE_READ

STALE_DAYS = 120
CANDIDATE_WAIT_DAYS = 14
PROBE_GAP_DAYS = 45

#: Manifest statuses that leave a hole in the copy.
_HOLES = ("refused", "failed")


@dataclass(frozen=True)
class Snapshot:
    id: int
    snapshot_date: dt.date
    status: str  # candidate | current | retired | failed
    registered_at: dt.date
    rlis_release: str | None = None
    manifest: dict[str, Any] = field(default_factory=dict)
    notes: str = ""
    #: ``counts["new_zones"]``: ``{layer_id: {code: lots}}`` -- the codes on
    #: this copy of the map that nobody has ruled on yet.
    new_zones: dict[str, dict[str, int]] = field(default_factory=dict)


@dataclass(frozen=True)
class Probe:
    ran_at: dt.date
    status: str  # ok | warn | failed
    findings: tuple[dict[str, str], ...] = ()


@dataclass(frozen=True)
class Notice:
    level: str  # red | amber
    code: str
    text: str
    #: The refresh page lists what this line sums up, so the banner links to it.
    details: bool = False


def long_day(day: dt.date) -> str:
    """A date as a person writes it: October 1, 2026."""
    return f"{day:%B} {day.day}, {day.year}"


@lru_cache(maxsize=1)
def _labels() -> dict[str, tuple[str, str]]:
    """``{key: (label, what it provides)}`` from the source registry."""
    from flats.ingest.sources import load_pipeline

    try:
        return {k: (d.label, d.provides.value) for k, d in load_pipeline().datasets.items()}
    except Exception:  # noqa: BLE001 -- a banner must not fail the page
        return {}


#: Sources whose registry label would not mean much in a sentence.
_NAMES = {
    "zoning_washington_county": "Washington County's zoning map",
    "rlis_zoning_metro": "Metro's regional zoning map",
    "rlis_taxlots": "Metro's map of lots",
    "overlay_fema_flood": "FEMA's flood map",
    "transit_rail_stations": "the rail station map",
    "transit_stops": "the bus stop map",
    "transit_routes": "the bus route map",
}


def source_name(key: str) -> str:
    """A source as a person names it, never its key: ``zoning_wilsonville`` ->
    "Wilsonville's zoning map", ``util_sewer_milwaukie`` -> "the Milwaukie
    sanitary mains map". Metro's archive is found under its web address."""
    if key in _NAMES:
        return _NAMES[key]
    if key.startswith("http"):
        return "Metro's map of lots and streets"
    if key.startswith("zoning_"):
        return f"{key.removeprefix('zoning_').replace('_', ' ').title()}'s zoning map"
    label = _labels().get(key, ("", ""))[0].split(" (")[0]
    # Said without a key even where the registry no longer lists it.
    return f"the {label or key.replace('_', ' ')} map"


#: The finding, as the refresh page's table says it.
_FOUND = {
    "count_drift": "The map has changed since our copy",
    "new_release": "A newer version is out",
    "moved": "No longer at the address we read it from",
    "fields_missing": "No longer publishes something the screen reads",
    "unreachable": "Did not answer this check",
}
#: Zoning first, then the lots, then the rest: what a line names when it
#: cannot name everything.
_WEIGHT = {"zoning": 0, "lots": 1}


def _weight(key: str) -> tuple[int, str]:
    kind = "lots" if key.startswith("http") else _labels().get(key, ("", ""))[1]
    return _WEIGHT.get(kind or ("zoning" if key.startswith("zoning_") else ""), 2), key


def _held_already(finding: dict[str, str]) -> bool:
    """A count the scans already hold: the probe compared it with the copy's older download."""
    count = RE_READ.get(finding.get("key", ""), (None, ""))[0]
    return finding.get("finding") == "count_drift" and count is not None and f", {count:,} now" in finding.get("detail", "")


def source_rows(probe: Probe | None) -> list[dict[str, str]]:
    """What the newest check found, one row a source, for the refresh page.

    Leaves out what is ``ok``, our own registry edits and the counts the scans
    already hold; the module docstring says why."""
    out = []
    for f in probe.findings if probe is not None else ():
        if f.get("finding") not in _FOUND or _held_already(f):
            continue
        detail = f.get("detail", "")
        if f["finding"] == "count_drift":
            detail = detail.replace(" features when the copy was taken, ", " shapes in our copy, ")
        elif f["finding"] == "unreachable":
            detail = ""  # the network's own error text says nothing to a reader
        out.append({"key": f["key"], "finding": f["finding"], "name": source_name(f["key"]), "found": _FOUND[f["finding"]], "detail": detail})
    return sorted(out, key=lambda r: _weight(r["key"]))


def _named(keys: list[str]) -> str:
    """At most two sources by name, and how many more."""
    names = [source_name(k) for k in sorted(set(keys), key=_weight)]
    if len(names) <= 2:
        return " and ".join(names)
    return f"{names[0]}, {names[1]} and {len(names) - 2} more"


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _source_notices(
    current: Snapshot | None, newest: Probe, before: Probe | None, candidates: list[Snapshot]
) -> list[Notice]:
    """What the newest check found, in at most two short lines."""
    # A check older than the copy in use compared some other copy.
    if current is not None and current.snapshot_date > newest.ran_at:
        return []
    rows = source_rows(newest)
    out: list[Notice] = []
    newer = [r["key"] for r in rows if r["finding"] in ("count_drift", "new_release")]
    # A refreshed copy taken since holds what was newer then.
    if newer and not any(s.snapshot_date >= newest.ran_at for s in candidates):
        taken = f" our copy of {long_day(current.snapshot_date)}" if current is not None else " our copy"
        out.append(
            Notice(
                "amber",
                "source_changed",
                _sentence(f"{_named(newer)} {'has' if len(set(newer)) == 1 else 'have'} been updated since{taken}. The colours here use our copy."),
                details=True,
            )
        )
    missed = {f.get("key") for f in before.findings if f.get("finding") == "unreachable"} if before is not None else set()
    unread = [
        r["key"]
        for r in rows
        if r["finding"] in ("moved", "fields_missing") or (r["finding"] == "unreachable" and r["key"] in missed)
    ]
    if unread:
        out.append(
            Notice(
                "amber",
                "source_unread",
                _sentence(f"{_named(unread)} could not be read at the last check. The colours here use our copy and are not affected."),
                details=True,
            )
        )
    return out


def holes(manifest: dict[str, Any]) -> list[str]:
    """Datasets the snapshot does not hold as declared: ``name (status)``."""
    out = []
    for key, entry in sorted((manifest.get("datasets") or {}).items()):
        status = entry.get("status")
        if status in _HOLES:
            out.append(f"{source_name(key)} ({status})")
        elif entry.get("unfetched_ids"):
            out.append(f"{source_name(key)} ({len(entry['unfetched_ids'])} features unfetched)")
    return out


def city_name(layer_id: str) -> str:
    """A layer id as a person names the place: ``or/clackamas/_unincorporated``
    -> "unincorporated Clackamas", ``or/multnomah/wood-village`` -> "Wood Village"."""
    parts = [p for p in str(layer_id).split("/") if p]
    if not parts:
        return str(layer_id)
    last = parts[-1]
    if last.startswith("_"):
        county = parts[-2].replace("-", " ").title() if len(parts) > 1 else "the county"
        return f"unincorporated {county}"
    return last.replace("-", " ").title()


def unruled(snapshot: Snapshot | None, *, with_layer: bool = False) -> list[tuple]:
    """``(city, code, lots)`` for every zone code on this copy nobody had ruled on
    when it was screened; ``with_layer`` puts the layer id in front."""
    rows: list[tuple] = []
    for layer_id, by_code in sorted(((snapshot.new_zones if snapshot else None) or {}).items()):
        for code, lots in sorted((by_code or {}).items()):
            row = (city_name(layer_id), str(code), int(lots or 0))
            rows.append((layer_id, *row) if with_layer else row)
    return rows


def assess(
    *,
    current: Snapshot | None,
    latest: Snapshot | None,
    candidates: list[Snapshot],
    probes: list[Probe],
    today: dt.date,
    ruled: Callable[[str, str], bool] | None = None,
) -> list[Notice]:
    """The notices the banner shows, red first.

    ``latest`` is the newest snapshot by date whatever its status; ``probes``
    are the newest first (two are enough).
    """
    red: list[Notice] = []
    amber: list[Notice] = []

    if current is None:
        red.append(Notice("red", "none", "No county map copy has been recorded. The lots shown come from nowhere the app can name."))
    else:
        age = (today - current.snapshot_date).days
        if age > STALE_DAYS:
            red.append(
                Notice(
                    "red",
                    "stale",
                    f"The county map copy is {age} days old (taken {current.snapshot_date.isoformat()}). A refresh is due.",
                )
            )

    if latest is not None and (current is None or latest.id != current.id):
        in_use = f" The copy in use is from {current.snapshot_date.isoformat()}." if current else ""
        if latest.status == "failed":
            red.append(
                Notice(
                    "red",
                    "failed",
                    f"The last county download ({latest.snapshot_date.isoformat()}) failed.{in_use}",
                )
            )
    if latest is not None:
        gaps = holes(latest.manifest)
        if gaps:
            shown = ", ".join(gaps[:4]) + (f" and {len(gaps) - 4} more" if len(gaps) > 4 else "")
            same = current is not None and latest.id == current.id
            tail = "" if same or current is None else f" The copy in use is from {current.snapshot_date.isoformat()}."
            red.append(
                Notice(
                    "red",
                    "incomplete",
                    f"The {'copy in use' if same else 'last county download'} ({latest.snapshot_date.isoformat()}) "
                    f"did not complete: {shown}.{tail}",
                )
            )

    # A check that did not complete is not a check: it neither clears the
    # "unchecked" clock nor counts as a month the sources answered.
    if probes and probes[0].status == "failed":
        amber.append(
            Notice(
                "amber",
                "check_failed",
                f"The monthly source check on {probes[0].ran_at.isoformat()} did not complete.",
            )
        )
    probes = _completed(probes)
    newest = probes[0] if probes else None
    if newest is not None:
        before = probes[1] if len(probes) > 1 else None
        amber += _source_notices(current, newest, before, candidates)
        if (today - newest.ran_at).days > PROBE_GAP_DAYS:
            amber.append(
                Notice(
                    "amber",
                    "unchecked",
                    f"The monthly source check has not run since {newest.ran_at.isoformat()}.",
                )
            )
    else:
        amber.append(Notice("amber", "unchecked", "The monthly source check has not run yet."))

    # A zone code nobody has ruled on no longer holds a refresh back (Steph,
    # 2026-09-22): the county goes live and those lots sit. The banner is
    # what keeps them from sitting unseen, so it names every one of them.
    # ``ruled`` asks today's rules whether a code on the copy has been ruled on
    # since the copy was screened. Such a code is not waiting on anybody: its
    # lots move at the next re-screen, and "not been ruled on yet" for weeks
    # after the ruling was written reads as a job nobody did (tab audit
    # 2026-10-19: Cornelius GI and Tigard R-15, ruled 2026-10-14).
    listed = unruled(current, with_layer=True)
    waiting_codes = [(city, code, lots) for layer_id, city, code, lots in listed if ruled is None or not ruled(layer_id, code)]
    since = [(city, code, lots) for layer_id, city, code, lots in listed if ruled is not None and ruled(layer_id, code)]
    if since:
        shown = ", ".join(f"{code} in {city} ({lots:,} lot{'' if lots == 1 else 's'})" for city, code, lots in since[:4])
        if len(since) > 4:
            shown += f" and {len(since) - 4} more"
        amber.append(
            Notice(
                "amber",
                "ruled_since",
                f"Ruled on since this copy was screened: {shown}. Those lots still show as a new zone "
                "under evaluation and take their colour at the next re-screen.",
            )
        )
    if waiting_codes:
        shown = ", ".join(f"{code} in {city} ({lots:,} lot{'' if lots == 1 else 's'})" for city, code, lots in waiting_codes[:4])
        if len(waiting_codes) > 4:
            shown += f" and {len(waiting_codes) - 4} more"
        lots_total = sum(lots for _city, _code, lots in waiting_codes)
        amber.append(
            Notice(
                "amber",
                "unruled_zones",
                f"{'A zone code' if len(waiting_codes) == 1 else f'{len(waiting_codes)} zone codes'} on the county map "
                f"{'has' if len(waiting_codes) == 1 else 'have'} not been ruled on yet: {shown}. "
                f"{lots_total:,} lot{'' if lots_total == 1 else 's'} in "
                f"{'it' if len(waiting_codes) == 1 else 'them'} show as a new zone under evaluation -- never green, "
                "never red -- until the code is read. The rest of the county is screened as usual.",
            )
        )

    for cand in sorted(candidates, key=lambda s: s.registered_at):
        waited = (today - cand.registered_at).days
        if waited > CANDIDATE_WAIT_DAYS:
            amber.append(
                Notice(
                    "amber",
                    "waiting",
                    f"A refreshed copy from {cand.snapshot_date.isoformat()} has been waiting for review for {waited} days.",
                )
            )
    return red + amber


def _completed(probes: list[Probe]) -> list[Probe]:
    return [p for p in probes if p.status != "failed"]


def footer(current: Snapshot | None, probes: list[Probe]) -> str:
    """The one line that is always shown, so 'no warning' is a statement."""
    if current is None:
        return "County map copy: none recorded."
    release = f"RLIS {current.rlis_release}" if current.rlis_release else "RLIS"
    text = f"County map copy: {release} + ArcGIS layers, taken {current.snapshot_date.isoformat()}"
    probes = _completed(probes)
    if probes:
        text += f"; sources checked {probes[0].ran_at.isoformat()}"
    return text + "."
