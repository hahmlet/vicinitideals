"""The note asking the broker for what the OM leaves out (FOLLOWUPS 268 slice 5)."""

from __future__ import annotations

from urllib.parse import unquote

from app.services.om_broker_note import ASKS, asks_for, broker_note
from app.services.om_checks import NEEDED


def test_every_missing_item_the_checks_name_has_an_ask() -> None:
    named = {label for _key, label in NEEDED} | {"Rent roll", "Expense lines", "Property taxes", "Insurance"}
    assert named <= set(ASKS)


def test_asks_are_each_made_once_in_a_fixed_order() -> None:
    asks = asks_for(["NOI", "Insurance", "Expense lines", "Total operating expenses", "Rent roll"])
    assert asks == [
        "A current rent roll (each unit's type, size and current rent)",
        "A trailing 12-month operating statement (income and each expense line)",
        "The annual insurance cost",
    ]
    # Something new the checks start naming is still asked for, as named.
    assert asks_for(["Year built"]) == ["Year built"]


def test_nothing_missing_means_no_note() -> None:
    assert broker_note([]) is None


def test_the_note_greets_the_broker_and_names_the_property() -> None:
    note = broker_note(["Property taxes", "Insurance"], property_name="Fran-Mar Apartments",
                       broker_name="Jane Q. Broker", broker_email="jane@brokers.example")
    assert note is not None
    assert note.body.startswith("Hi Jane,\n")
    assert "offering memorandum for Fran-Mar Apartments" in note.body
    assert "- The annual property tax amount\n- The annual insurance cost" in note.body
    assert note.subject == "Fran-Mar Apartments: a few more numbers"
    assert note.mailto.startswith("mailto:jane@brokers.example?subject=")
    assert unquote(note.mailto.split("&body=", 1)[1]) == note.body


def test_without_a_name_or_property_it_still_reads_right() -> None:
    note = broker_note(["Rent roll"], address="110 NW 15th Ave, Gresham")
    assert note is not None and note.body.startswith("Hi,\n")
    assert "for 110 NW 15th Ave, Gresham." in note.body
    assert note.to == "" and note.mailto.startswith("mailto:?subject=")
