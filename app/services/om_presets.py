"""Deal preset from the address an OM email was forwarded to (FOLLOWUPS 258).

Steph forwards a broker email to one address per deal type; the address picks
the ProjectType the deal is created with. ``deals@`` (or any address not
listed) picks nothing and the review page asks. A ``+tag`` works the same as
the bare local part (``deals+valueadd@`` = ``valueadd@``).
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.models.deal import ProjectType

#: Local part (lower case, punctuation removed) -> deal type.
PRESET_ADDRESSES: dict[str, ProjectType] = {
    "acquisition": ProjectType.acquisition,
    "acquire": ProjectType.acquisition,
    "stabilized": ProjectType.acquisition,
    "valueadd": ProjectType.value_add,
    "conversion": ProjectType.conversion,
    "convert": ProjectType.conversion,
    "newbuild": ProjectType.new_construction,
    "newconstruction": ProjectType.new_construction,
    "groundup": ProjectType.new_construction,
    "development": ProjectType.new_construction,
}

PRESET_LABELS: dict[str, str] = {
    ProjectType.acquisition.value: "Acquisition (stabilized)",
    ProjectType.value_add.value: "Value-add",
    ProjectType.conversion.value: "Conversion",
    ProjectType.new_construction.value: "New construction",
}

_ADDRESS = re.compile(r"<?([^<>\s@]+)@[^<>\s]+>?")


def _key(word: str) -> str:
    return re.sub(r"[^a-z]", "", word.lower())


def preset_for_address(address: str) -> ProjectType | None:
    """The deal type one recipient address names, or None."""
    m = _ADDRESS.search(address or "")
    if not m:
        return None
    local = m.group(1)
    parts = local.split("+")
    # deals+valueadd@ -> the tag decides; valueadd@ -> the local part does.
    for part in reversed(parts):
        hit = PRESET_ADDRESSES.get(_key(part))
        if hit is not None:
            return hit
    return None


def preset_for_recipients(recipients: Iterable[str] | str | None) -> ProjectType | None:
    """The first recipient that names a deal type decides; none -> None."""
    if recipients is None:
        return None
    if isinstance(recipients, str):
        recipients = re.split(r"[,;]", recipients)
    for address in recipients:
        hit = preset_for_address(str(address))
        if hit is not None:
            return hit
    return None
