"""A ready-to-send note asking the broker for what the OM leaves out (FOLLOWUPS 268 slice 5).

Steph 12-13: when an OM does not print a number the deal needs, leave it blank
(no estimate) and have a short email body ready to copy to the broker. This
builds that body from the reading's "Not in the OM" list (``om_checks.missing``).

Only what is MISSING goes to the broker. A table that does not add up is a
question for Steph (review page, "Does not add up"), not for the broker.

Nothing here sends anything: the review page shows the note with a copy
button and a link that opens Steph's own email program, and the "OM read"
email (which goes only to ``OM_NOTIFY_TO``) carries the same text.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import quote

#: What each "Not in the OM" item asks the broker for, in the order asked.
#: Several items share one ask: an operating statement answers the totals,
#: the expense lines and NOI at once.
_T12 = "A trailing 12-month operating statement (income and each expense line)"
_ROLL = "A current rent roll (each unit's type, size and current rent)"
ASKS: dict[str, str] = {
    "Asking price": "The asking price",
    "Unit count": "The number of units",
    "Rent roll": _ROLL,
    "Gross rent": _ROLL,
    "Expense lines": _T12,
    "Total operating expenses": _T12,
    "NOI": _T12,
    "Property taxes": "The annual property tax amount",
    "Insurance": "The annual insurance cost",
}


@dataclass(frozen=True, slots=True)
class BrokerNote:
    to: str
    subject: str
    body: str
    asks: tuple[str, ...]

    @property
    def mailto(self) -> str:
        """A link that opens Steph's own email program with the note filled in."""
        return (f"mailto:{quote(self.to, safe='@')}?subject={quote(self.subject)}"
                f"&body={quote(self.body)}")


def asks_for(missing: Sequence[str]) -> list[str]:
    """The broker asks for a "Not in the OM" list, each once, in a fixed order."""
    wanted = {ASKS[m] for m in missing if m in ASKS}
    order = list(dict.fromkeys(ASKS.values()))
    out = [a for a in order if a in wanted]
    # An item this module does not know yet is still asked for, as named.
    out += [m for m in missing if m not in ASKS]
    return out


def _first_name(name: str) -> str:
    parts = (name or "").replace(",", " ").split()
    return parts[0] if parts else ""


def broker_note(missing: Sequence[str], *, property_name: str = "", address: str = "",
                broker_name: str = "", broker_email: str = "") -> BrokerNote | None:
    """The note to the broker, or None when the OM has everything the deal needs."""
    asks = asks_for(missing)
    if not asks:
        return None
    what = (property_name or "").strip() or (address or "").strip() or "the property"
    first = _first_name(broker_name)
    greeting = f"Hi {first}," if first else "Hi,"
    body = "\n".join([
        greeting,
        "",
        f"Thanks for sending the offering memorandum for {what}. To underwrite it we still need:",
        "",
        *[f"- {a}" for a in asks],
        "",
        "Could you send those over?",
        "",
        "Thanks,",
    ])
    return BrokerNote(to=(broker_email or "").strip(), subject=f"{what}: a few more numbers",
                      body=body, asks=tuple(asks))
