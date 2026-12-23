"""OM arithmetic ties and the second look (FOLLOWUPS 267).

The OM restates its numbers; a reading that ties is very unlikely to hold a
misread one. When a total does not tie, the reader asks Claude once more about
only those numbers and keeps the answer only if more totals tie with it.
Steph's rule (12-13): a table that does not add up is asked ("ask"); two
places that disagree are a note, the statement or rent roll being used.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services import om_checks
from app.services.om_reader import OmDocument, OmField, OmLine, normalize, read_om, second_look_text
from tests.services.om_fixtures import SAMPLE_OM, make_pdf

pytestmark = pytest.mark.unit


def _f(key, printed):
    return OmField(key=key, printed=printed)


def _unit(name, count, rent):
    return OmLine(kind="unit", parts=[name, str(count), "890 SF", rent])


def _exp(label, amount, cat):
    return OmLine(kind="expense", parts=[label, amount, cat])


#: Fran-Mar (12-13 re-read), the first real OM: everything ties.
FRAN_FIELDS = [
    _f("asking_price", "$3,250,000"), _f("unit_count", "22"), _f("noi", "$250,820.66"),
    _f("cap_rate", "7.72%"), _f("gross_rent", "$361,452"), _f("other_income", "$264"),
    _f("operating_expenses", "$110,895.34"),
]
FRAN_UNITS = [
    _unit("2BR / 1BA", 2, "$0"), _unit("2BR / 1BA", 3, "$1,545"), _unit("2BR / 1BA", 4, "$1,570"),
    _unit("2BR / 1BA", 1, "$1,408"), _unit("2BR / 1BA", 1, "$1,535"), _unit("2BR / 1BA", 2, "$1,415"),
    _unit("2BR / 1BA", 1, "$1,478"), _unit("2BR / 1BA", 1, "$1,335"), _unit("2BR / 1BA", 1, "$1,440"),
    _unit("2BR / 1BA", 2, "$1,575"), _unit("2BR / 1BA", 2, "$1,465"), _unit("2BR / 1BA", 2, "$1,550"),
]
FRAN_EXPENSES = [
    _exp("Real Estate Taxes", "$30,398.34", "Real Estate Taxes"),
    _exp("Property Insurance", "$22,759", "Insurance"),
    _exp("Utilities", "$30,488", "Utilities — All"),
    _exp("Maintenance/ Repair", "$18,000", "Repairs & Maintenance"),
    _exp("Office/Admin /Business License", "$3,850", "Administrative"),
    _exp("Reserves", "$5,400", "CapEx Reserve"),
]


def _by_key(checks):
    return {c.key: c for c in checks}


def test_fran_mar_ties_on_every_check():
    rep = om_checks.report(FRAN_FIELDS, FRAN_UNITS + FRAN_EXPENSES)
    assert {c.key: c.outcome for c in rep.checks} == {
        "expenses": "ties", "noi": "ties", "egi": "cannot", "cap_rate": "ties", "units": "ties",
        "rent_roll": "ties"}
    assert rep.complete and rep.tied == rep.run == 5
    assert rep.missing == []
    assert "6 lines add to $110,895" in _by_key(rep.checks)["expenses"].detail


def test_expense_lines_short_of_the_total_is_a_question_for_steph():
    lines = FRAN_EXPENSES[:-1]  # Reserves missed
    c = _by_key(om_checks.run_checks(FRAN_FIELDS, lines))["expenses"]
    assert (c.outcome, c.severity) == ("off", "ask")
    assert "$5,400 apart" in c.detail


def test_a_misread_unit_count_is_a_note_and_the_rent_roll_is_used():
    fields = [f if f.key != "unit_count" else _f("unit_count", "20") for f in FRAN_FIELDS]
    c = _by_key(om_checks.run_checks(fields, FRAN_UNITS))["units"]
    assert (c.outcome, c.severity) == ("off", "note")
    assert "uses the rent roll" in c.detail


def test_vacancy_printed_as_a_percent_comes_off_gross():
    fields = [_f("gross_rent", "$100,000"), _f("vacancy_loss", "5%"),
              _f("operating_expenses", "$40,000"), _f("noi", "$55,000")]
    assert _by_key(om_checks.run_checks(fields, []))["noi"].outcome == "ties"


def test_effective_gross_income_is_used_when_printed():
    fields = [_f("effective_gross_income", "$95,000"), _f("gross_rent", "$1"),
              _f("operating_expenses", "$40,000"), _f("noi", "$55,000")]
    assert _by_key(om_checks.run_checks(fields, []))["noi"].outcome == "ties"


def test_checks_without_the_numbers_do_not_run_and_missing_is_listed():
    rep = om_checks.report([_f("asking_price", "$1,000,000")], [])
    assert all(c.outcome == "cannot" for c in rep.checks)
    assert not rep.complete
    assert rep.missing == ["Unit count", "Gross rent", "Total operating expenses", "NOI",
                           "Rent roll", "Expense lines"]


def test_no_tax_line_is_listed_as_missing():
    lines = [ln for ln in FRAN_EXPENSES if ln.parts[2] != "Real Estate Taxes"]
    assert "Property taxes" in om_checks.missing(FRAN_FIELDS, FRAN_UNITS + lines)


def test_summarize_matches_the_report():
    rep = om_checks.report(FRAN_FIELDS, FRAN_UNITS + FRAN_EXPENSES[:-1])
    view = om_checks.summarize(rep.as_dict())
    assert view["run"] == rep.run and view["tied"] == rep.tied
    assert [c["key"] for c in view["asks"]] == ["expenses"]
    assert not view["complete"]
    assert om_checks.summarize(None) is None


def test_second_look_question_names_only_the_failed_totals():
    rep = om_checks.report(FRAN_FIELDS, FRAN_UNITS + FRAN_EXPENSES[:-1])
    text = second_look_text(FRAN_FIELDS, FRAN_UNITS + FRAN_EXPENSES[:-1], om_checks.off_checks(rep.checks))
    assert "operating_expenses | $110,895.34" in text
    assert "expense | Property Insurance ; $22,759 ; Insurance" in text
    assert "unit |" not in text  # the rent roll tied: not asked again
    assert "$5,400 apart" in text


# --- the second look, end to end with a fake client -------------------------


def _text(text):
    return SimpleNamespace(type="text", text=text, citations=None)


def _reply(text):
    return SimpleNamespace(stop_reason="end_turn", model="claude-opus-5-5",
                           usage=SimpleNamespace(input_tokens=1000, output_tokens=100),
                           content=[_text(text)])


def _client(*replies):
    sent: list[dict] = []
    queue = list(replies)

    class _Stream:
        def __init__(self, reply):
            self.reply = reply

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return self.reply

    def _stream(**kwargs):
        sent.append(kwargs)
        return _Stream(queue.pop(0))

    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=_stream))), sent


FIRST = (
    "operating_expenses | $50,000\n"
    "expense | Taxes ; $20,000 ; Real Estate Taxes\n"
    "expense | Insurance ; $10,000 ; Insurance\n"
)


@pytest.fixture(scope="module")
def om_pdf() -> bytes:
    return make_pdf(SAMPLE_OM)


def test_second_look_that_finds_the_missed_line_is_kept(om_pdf):
    second = FIRST + "expense | Utilities ; $20,000 ; Utilities — All\n"
    client, sent = _client(_reply(FIRST), _reply(second))
    reading = read_om([OmDocument(title="om.pdf", pdf=om_pdf)], api_key="x", model="m", client=client)
    assert len(sent) == 2
    assert "These do not add up" in sent[1]["messages"][0]["content"][-1]["text"]
    exp = _by_key(reading.checks.checks)["expenses"]
    assert exp.outcome == "ties" and exp.fixed
    assert reading.checks.second_look
    assert [ln.parts[0] for ln in reading.lines] == ["Taxes", "Insurance", "Utilities"]
    assert reading.usage == {"input_tokens": 2000, "output_tokens": 200}


def test_second_look_that_does_not_help_keeps_the_first_reading_and_its_note(om_pdf):
    second = FIRST + "note | The statement's expense column adds to $30,000, not the $50,000 total.\n"
    client, sent = _client(_reply(FIRST), _reply(second))
    reading = read_om([OmDocument(title="om.pdf", pdf=om_pdf)], api_key="x", model="m", client=client)
    exp = _by_key(reading.checks.checks)["expenses"]
    assert (exp.outcome, exp.severity, exp.fixed) == ("off", "ask", False)
    assert reading.checks.second_look
    assert any("adds to $30,000" in n.text for n in reading.notes)


def test_no_second_look_when_everything_ties(om_pdf):
    tied = FIRST.replace("$50,000", "$30,000")
    client, sent = _client(_reply(tied))
    reading = read_om([OmDocument(title="om.pdf", pdf=om_pdf)], api_key="x", model="m", client=client)
    assert len(sent) == 1
    assert not reading.checks.second_look


def test_ledger_counts_complete_second_looks_and_questions():
    import importlib.util
    from datetime import UTC, datetime
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "om_check_ledger", Path(__file__).parents[2] / "scripts" / "om_check_ledger.py")
    ledger = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ledger)

    ok = om_checks.report(FRAN_FIELDS, FRAN_UNITS + FRAN_EXPENSES).as_dict()
    off = om_checks.report(FRAN_FIELDS, FRAN_UNITS + FRAN_EXPENSES[:-1], second_look=True).as_dict()
    when = datetime(2026, 12, 13, tzinfo=UTC)
    out = ledger.ledger_lines([(when, "Fran-Mar", ok), (when, "Other", off)])
    assert out[0].startswith("12-13 5/5 tie COMPLETE")
    assert "second-look" in out[1] and "off=expenses" in out[1]
    assert out[-1] == ("2 OMs: 1 complete; 1 needed a second look, 0 of them fixed by it; "
                       "1 with a total that does not add up; 0 missing something the deal needs.")


def test_income_printed_below_effective_gross_income_counts():
    """Walnut Manor (12-16): utilities and fees come after the EGI line."""
    fields = [_f("effective_gross_income", "$201,187"), _f("operating_expenses", "$89,272"),
              _f("noi", "$126,818")]
    lines = [OmLine(kind="income", parts=["Utility Income", "$13,703"]),
             OmLine(kind="income", parts=["Budget Fee Income", "$1,200"])]
    noi = _by_key(om_checks.run_checks(fields, lines))["noi"]
    assert noi.outcome == "ties" and "plus other income $14,903" in noi.detail
    # Not when adding it does not tie either: that is still a question.
    assert _by_key(om_checks.run_checks(fields, lines[:1]))["noi"].outcome == "off"


def test_a_unit_count_in_words_is_read():
    for text, n in (("six", "6"), ("Twenty-Four Units", "24"), ("22", "22"), ("a community", None)):
        assert normalize(_f("unit_count", text)) == n


def test_a_read_om_keeps_the_rent_roll_and_makes_the_rent_difference_a_line(om_pdf):
    """Steph 12-23 (Ford Street): the units keep the rent roll's rents, the
    statement's rent less its loss to lease is reached by one other-income
    line, and the rent roll check says so instead of flagging a gap."""
    from app.services.om_rent import GAP_ABOVE, RENT_GAP

    ford = (
        "gross_rent | $574,020\n"
        "loss_to_lease | -$34,059\n"
        "vacancy_loss | -5.00%\n"
        "effective_gross_income | $552,535\n"
        "operating_expenses | $180,450\n"
        "noi | $372,085\n"
        "unit | 1 bd + 1 ba ; 18 ; 650 ; $1,310\n"
        "unit | 2 bd + 1 ba ; 15 ; 800 ; $1,383\n"
        "income | Parking ; $9,179\n"
        "income | RUBS ; $26,428\n"
        "income | Other Income ; $5,668\n"
    )
    # The rent roll gap asks for a second look first (a misread rent is
    # caught before a line covers it); the same answer comes back.
    client, sent = _client(_reply(ford), _reply(ford))
    reading = read_om([OmDocument(title="om.pdf", pdf=om_pdf)], api_key="x", model="m", client=client)
    assert len(sent) == 2
    made = [ln for ln in reading.lines if ln.made]
    assert len(made) == 1 and made[0].made == RENT_GAP
    assert made[0].values()["label"] == GAP_ABOVE and made[0].values()["amount"] == 8061.0
    assert [ln.values()["rent"] for ln in reading.lines if ln.kind == "unit"] == [1310.0, 1383.0]
    by = _by_key(reading.checks.checks)
    assert by["rent_roll"].outcome == "ties"
    assert "adds the $8,061 difference" in by["rent_roll"].detail
    assert by["egi"].outcome == "ties"
