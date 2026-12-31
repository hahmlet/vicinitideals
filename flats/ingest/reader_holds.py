"""GREENs a person read and would not pass, held YELLOW (FOLLOWUPS 503).

Before a release a reader looks at every lot that turns GREEN. One they find
wrong, or cannot settle, must not go out GREEN, and a fix to the screen takes a
new scan. ``flats/config/reader_holds.yaml`` names such lots, each with the
item that will settle it; the assign step holds them YELLOW
(:func:`flats.ingest.holds.held`), so a RED row is left alone and no lot ever
gains a colour here. A lot Steph ruled YELLOW names the ruling instead of an item:
it is settled, and stays.

Holds of one kind too many to type there stand in a file of their own beside it, which its
``lists`` names (:func:`_listed`): one row a lot, in groups that are lifted as one. A lot
held for two things gives both.

A whole kind of plan, named by the note it carries (``plans``), is held at every GREEN on such a
plan while its ``hold`` is true (:func:`held_plans`): a question that is open for all of them.

A hold taken off because the screen has learned the answer is safe only once the
new screen has read that lot: until then its stored answer is the old GREEN.
:func:`unscreened` names the lots that would slip out that way, and the command
stops a release on them::

    python -m flats.ingest.reader_holds --before <live reader_holds.yaml> --screened <list> [<list> ...]
"""

from __future__ import annotations

import argparse
import csv
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from flats.ingest.holds import held as hold_rows
from flats.ingest.holds import hold
from flats.ingest.lot_map import HOLD_COLUMNS

CONFIG = Path(__file__).resolve().parents[1] / "config" / "reader_holds.yaml"
READER_HOLD = "READER_HOLD"
FLAG = "READER-HOLD"


def load(path: Path = CONFIG) -> dict[str, str]:
    """TLID -> the flag's words. A lot without an item or a reason is refused:
    a hold nobody can settle would stand for ever. One a ruling settled names that.
    The code lines a hold cites go in the closing bracket, where
    :mod:`flats.score.cites` finds them and the lot page links them."""
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    # TLID -> each reason held: its words, whose they are, the code lines.
    why_of: dict[str, list[tuple[str, str, list[str]]]] = {}
    for tlid, said in (doc.get("lots") or {}).items():
        why = str((said or {}).get("why") or "").strip()
        item, ruling = (said or {}).get("item"), (said or {}).get("ruling")
        if not why or isinstance(item, int) == bool(ruling):
            raise ValueError(f"{path.name}: {tlid!r} needs a why and an item, or a why and a ruling")
        by = f"settled, ruling {ruling}" if ruling else f"FOLLOWUPS {item}"
        why_of.setdefault(str(tlid).rstrip(), []).append((why, by, list((said or {}).get("cite") or ())))
    for name, said in (doc.get("lists") or {}).items():
        for tlid, reason in _listed(path.with_name(name), said).items():
            why_of.setdefault(tlid, []).append(reason)
    return {
        tlid: "a person read this lot's plan: {} ({})".format(
            ". Also: ".join(why.rstrip(".") if n < len(got) - 1 else why for n, (why, _by, _cite) in enumerate(got)),
            "; ".join(dict.fromkeys([*(by for _why, by, _cite in got), *(c for _why, _by, cite in got for c in cite)])),
        )
        for tlid, got in why_of.items()
    }


def _listed(path: Path, said: Mapping[str, Any]) -> dict[str, tuple[str, str, list[str]]]:
    """The lots a list file holds, each with its reason: the group's words, then the row's own."""
    item, groups = said.get("item"), said.get("groups") or {}
    if not isinstance(item, int) or any(not isinstance(g.get("says"), str) or not isinstance(g.get("hold"), bool) for g in groups.values()):
        raise ValueError(f"{path.name} needs an item, and for each group what it says and whether it holds")
    with path.open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(line for line in src if not line.startswith("#")))
    out: dict[str, tuple[str, str, list[str]]] = {}
    seen: set[str] = set()
    for r in rows:
        tlid, group, why = r["tlid"].rstrip(), groups.get(r["group"]), (r["why"] or "").strip()
        if not tlid or tlid in seen or group is None or not why:
            raise ValueError(f"{path.name}: {tlid!r} stands twice, or has no why or a group nobody named ({r['group']!r})")
        seen.add(tlid)
        if group["hold"]:
            out[tlid] = (f"{group['says']}: {why}" if group["says"] else why, f"FOLLOWUPS {item}", list(said.get("cite") or ()))
    return out


def held(frame: Any, holds: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every listed lot that is not RED held, and
    those lots."""
    return hold_rows(frame, holds, FLAG, READER_HOLD)


def load_plans(path: Path = CONFIG) -> dict[str, str]:
    """The notes (reason codes) whose every plan is held now -> the flag's words."""
    out: dict[str, str] = {}
    for code, said in (yaml.safe_load(path.read_text(encoding="utf-8")).get("plans") or {}).items():
        why = str(said.get("why") or "").strip()
        if not why or not isinstance(said.get("item"), int) or not isinstance(said.get("hold"), bool):
            raise ValueError(f"{path.name}: {code} needs a why, an item and whether it holds")
        if said["hold"]:
            out[code] = f"{why} (FOLLOWUPS {said['item']})"
    return out


def held_plans(frame: Any, plans: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every GREEN row held whose plan carries a note of ``plans``, and
    those lots. By the row, so a lot GREEN on another plan too keeps that one."""
    lots: set[str] = set()
    if not len(frame) or not plans:
        return frame, []
    frame = frame.copy()
    said = frame["reasons"].fillna("").astype(str).str.split(",")
    for i in frame.index[frame["colour"] == "green"]:
        why = [plans[c] for c in plans if c in said[i]]
        if why:
            row = hold({c: frame.at[i, c] for c in HOLD_COLUMNS}, FLAG, READER_HOLD, ". Also: ".join(why))
            for c in HOLD_COLUMNS[1:]:
                frame[c] = frame[c].astype(object)
                frame.at[i, c] = row[c]
            lots.add(str(frame.at[i, "TLID"]).rstrip())
    return frame, sorted(lots)


def unscreened(before: Iterable[str], after: Iterable[str], screened: Iterable[str]) -> list[str]:
    """The lots held ``before`` and not ``after`` that are not on the ``screened`` lists."""
    return sorted({t.rstrip() for t in before} - {t.rstrip() for t in after} - {t.rstrip() for t in screened})


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stop where a hold came off a lot nobody screens again.")
    ap.add_argument("--before", type=Path, required=True, help="the hold list of the release that is live")
    ap.add_argument("--after", type=Path, default=CONFIG, help="the hold list of this release")
    ap.add_argument("--screened", type=Path, nargs="+", required=True, help="lots screened on this release's code, one a line")
    args = ap.parse_args(argv)
    before, after = load(args.before), load(args.after)
    seen = [t for p in args.screened for t in p.read_text(encoding="utf-8").splitlines() if t.strip()]
    lost = unscreened(before, after, seen)
    lifted = len(before.keys() - after.keys())
    print(f"holds {len(before)} before, {len(after)} now; {lifted} lifted, {len(lost)} of them on no screened list")
    for tlid in lost:
        print(f"  NOT SCREENED: {tlid!r}")
    return 1 if lost else 0


if __name__ == "__main__":
    raise SystemExit(main())
