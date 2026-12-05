"""The rule notes in Gresham and unincorporated Clackamas state the pod's height as it is.

The pod stood 26 ft until 2026-11-12 and stands 20 ft now (flats/rules/fields.py
DESIGN_HEIGHT_FT; flats/config/pods/pod80x25.yaml). FOLLOWUPS 205 item 3 re-read
every note that reasoned from the old height. A ceiling the 26 ft pod cleared
the 20 ft pod clears too, so none of those conclusions moved; what was wrong
was the sentence "the pod is 26 feet", which a later reader copies as a fact.
Each such sentence now names today's height and keeps the old one only as
"when this was written". This holds that down.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from flats.rules.fields import DESIGN_HEIGHT_FT

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
FILES = (
    ROOT / "flats/config/jurisdictions/or/multnomah/gresham.yaml",
    ROOT / "flats/config/jurisdictions/or/clackamas/_unincorporated.yaml",
)

#: Present-tense ways the old notes put it. A line quoting what a note used
#: to say ('Until 2026-11-29 this read "a 26 ft pod is ...') is history, not a claim.
PRESENT = re.compile(
    r"pod,? which is 26 feet|The pod is 26 feet|clear a 26 ft pod|a 26 ft pod is|"
    r"pod's 26 feet|reaches a 26 ft quadplex|which a 26 ft\s*$"
)


def test_the_design_height_the_notes_now_name_is_the_one_the_screen_uses() -> None:
    assert DESIGN_HEIGHT_FT == 20


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_no_note_says_the_pod_is_26_feet_today(path: Path) -> None:
    stale = [
        f"{path.name}#L{n}: {line.strip()}"
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if PRESENT.search(line) and 'this read "' not in line
    ]
    assert stale == []
