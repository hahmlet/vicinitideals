"""GREENs a person read and would not pass, held YELLOW (FOLLOWUPS 503).

Before a release a reader looks at every lot that turns GREEN. One they find
wrong, or cannot settle, must not go out GREEN, and a fix to the screen takes a
new scan. ``flats/config/reader_holds.yaml`` names such lots, each with the
item that will settle it; the assign step holds them YELLOW
(:func:`flats.ingest.holds.held`), so a RED row is left alone and no lot ever
gains a colour here. A lot Steph ruled YELLOW names the ruling instead of an item:
it is settled, and stays.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from flats.ingest.holds import held as hold_rows

CONFIG = Path(__file__).resolve().parents[1] / "config" / "reader_holds.yaml"
READER_HOLD = "READER_HOLD"
FLAG = "READER-HOLD"


def load(path: Path = CONFIG) -> dict[str, str]:
    """TLID -> the flag's words. A lot without an item or a reason is refused:
    a hold nobody can settle would stand for ever. One a ruling settled names that."""
    out: dict[str, str] = {}
    for tlid, said in (yaml.safe_load(path.read_text(encoding="utf-8")).get("lots") or {}).items():
        why = str((said or {}).get("why") or "").strip()
        item, ruling = (said or {}).get("item"), (said or {}).get("ruling")
        if not why or isinstance(item, int) == bool(ruling):
            raise ValueError(f"{path.name}: {tlid!r} needs a why and an item, or a why and a ruling")
        by = f"settled, ruling {ruling}" if ruling else f"FOLLOWUPS {item}"
        out[str(tlid).rstrip()] = f"a person read this lot's plan: {why} ({by})"
    return out


def held(frame: Any, holds: Mapping[str, str]) -> tuple[Any, list[str]]:
    """The assign ``frame`` with every listed lot that is not RED held, and
    those lots."""
    return hold_rows(frame, holds, FLAG, READER_HOLD)
