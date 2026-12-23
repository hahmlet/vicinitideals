"""Every set of numbers the OM prints (FOLLOWUPS 268 slice 3).

Many OMs print the current / in-place figures beside a T-12 or the broker's
pro forma. The current set is read as before (model 1); each other set is a
model of its own, on ``m<n>.`` lines, checked on its own statement, with its
copy of the rent roll fitted to its own rent (Steph 12-16: the statement is
the truth). Claude recommends one in the same reading.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services import om_checks
from app.services.om_reader import (
    MODEL_INSTRUCTIONS,
    OmDocument,
    instructions,
    model_kind,
    parse_all,
    parse_reply,
    read_om,
)
from app.services.om_rent import fit_to_rent
from tests.services.om_fixtures import SAMPLE_OM, make_pdf

pytestmark = pytest.mark.unit


def _text(text, citations=None):
    return SimpleNamespace(type="text", text=text, citations=citations)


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


@pytest.fixture(scope="module")
def om_pdf() -> bytes:
    return make_pdf(SAMPLE_OM)


#: The Drake (p14): Current beside Pro-Forma, both tying on their own.
DRAKE = (
    "asking_price | $1,640,000\n"
    "unit_count | 12\n"
    "gross_rent | $216,000\n"
    "vacancy_loss | ($11,815)\n"
    "effective_gross_income | $224,493\n"
    "operating_expenses | $92,330\n"
    "noi | $132,163\n"
    "cap_rate | 8.06%\n"
    "unit | 1BR ; 12 ; 650 ; $1,500\n"
    "income | Utility Reimbursement ; $12,554\n"
    "income | Misc. Income ; $7,755\n"
    "expense | Property Taxes ; $18,959 ; Real Estate Taxes\n"
    "expense | Insurance ; $10,427 ; Insurance\n"
    "expense | Everything else ; $62,944 ; Other\n"
    "model | 1 ; Current ; current\n"
    "model | 2 ; Pro-Forma ; pro forma\n"
    "m2.gross_rent | $229,680\n"
    "m2.vacancy_loss | ($12,530)\n"
    "m2.effective_gross_income | $238,068\n"
    "m2.operating_expenses | $87,893\n"
    "m2.noi | $150,175\n"
    "m2.cap_rate | 9.16%\n"
    "m2.income | Utility Reimbursement ; $12,930\n"
    "m2.income | Misc. Income ; $7,988\n"
    "m2.expense | Property Taxes ; $19,527 ; Real Estate Taxes\n"
    "m2.expense | Insurance ; $10,740 ; Insurance\n"
    "m2.expense | Everything else ; $57,626 ; Other\n"
    "recommend | m1 ; The current figures are what the property earns today.\n"
)


def test_the_prompt_asks_for_every_set_and_a_recommendation():
    text = instructions()
    assert text.endswith(MODEL_INSTRUCTIONS)
    assert "`m2.noi`" in text and "`m2.expense | ...`" in text
    assert "recommend | m<n>" in text
    assert "the trailing 12 months' actuals when the OM prints them complete" in text
    assert "never copy a figure from another set" in text


def test_a_one_set_reply_parses_exactly_as_before():
    one = DRAKE.split("model |")[0]
    fields, notes, items, _ = parse_reply([_text(one)])
    parsed = parse_all([_text(one)])
    assert parsed.models == {} and parsed.head is None and parsed.recommended is None
    assert [f.key for f in fields] == [f.key for f in parsed.fields]
    assert len(items) == 6


def test_model_lines_go_to_their_own_set_and_never_to_model_one():
    parsed = parse_all([_text(DRAKE)])
    main = {f.key: f.printed for f in parsed.fields}
    assert main["noi"] == "$132,163" and main["cap_rate"] == "8.06%"
    assert [i.parts[0] for i in parsed.items if i.kind == "expense"] == [
        "Property Taxes", "Insurance", "Everything else"]
    assert parsed.head.name == "Current" and parsed.head.kind == "current"
    pro = parsed.models[2]
    assert (pro.name, pro.kind) == ("Pro-Forma", "pro forma")
    assert {f.key: f.printed for f in pro.fields}["noi"] == "$150,175"
    assert [i.parts[1] for i in pro.lines if i.kind == "expense"] == ["$19,527", "$10,740", "$57,626"]
    assert (parsed.recommended, parsed.reason) == (1, "The current figures are what the property earns today.")


def test_a_model_never_takes_shared_fields_or_its_own_rent_roll():
    parsed = parse_all([_text("noi | $1\nmodel | 2 ; T-12 ; actual\nm2.asking_price | $9\n"
                              "m2.unit | 1BR ; 3 ; ; $1\nm2.noi | $2\n")])
    m2 = parsed.models[2]
    assert [f.key for f in m2.fields] == ["noi"] and m2.lines == []


def test_a_header_with_no_numbers_is_not_a_set():
    parsed = parse_all([_text("noi | $1\nmodel | 1 ; Current ; current\nmodel | 2 ; Pro Forma ; pro forma\n")])
    assert parsed.models == {}


@pytest.mark.parametrize(("text", "kind"), [
    ("pro forma", "pro forma"), ("Budget", "pro forma"), ("Projected", "pro forma"),
    ("Stabilized", "pro forma"), ("actual", "actual"), ("T-12 Actual", "actual"),
    ("Trailing 12", "actual"), ("current", "current"), ("Annualized", "current")])
def test_model_kind(text, kind):
    assert model_kind(text) == kind


def test_reading_keeps_each_set_with_its_own_checks_and_fitted_rents(om_pdf):
    client, sent = _client(_reply(DRAKE))
    reading = read_om([OmDocument(title="om.pdf", pdf=om_pdf)], api_key="x", model="m", client=client)
    assert len(sent) == 1  # everything ties: no second look
    assert [m.n for m in reading.models] == [1, 2]
    assert reading.recommended == 1
    pro = reading.models[1]
    assert {c.key for c in pro.checks.checks} == set(om_checks.STATEMENT_CHECKS)
    by = {c.key: c.outcome for c in pro.checks.checks}
    assert by == {"expenses": "ties", "noi": "ties", "egi": "ties", "cap_rate": "ties"}
    # Model 1 unchanged: today's checks, today's unit rents.
    assert reading.lines[0].values()["rent"] == 1500.0
    # The pro forma's copy of the rent roll adds up to its own rent.
    rent = pro.units[0].values()["rent"]
    assert round(rent * 12 * 12) == 229680
    assert "Pro-Forma's rent" in pro.units[0].basis
    assert any("raised 6.3%" in n for n in pro.notes)
    stored = reading.models_dict()
    assert stored["recommended"] == 1 and stored["picked"] is None
    assert [m["name"] for m in stored["models"]] == ["Current", "Pro-Forma"]
    assert stored["models"][1]["totals"]["noi"] == 150175.0
    assert stored["models"][0]["totals"]["noi"] == 132163.0
    assert stored["models"][1]["checks"]["checks"][0]["key"] == "expenses"


def test_one_set_stores_no_models(om_pdf):
    client, _ = _client(_reply(DRAKE.split("model |")[0]))
    reading = read_om([OmDocument(title="om.pdf", pdf=om_pdf)], api_key="x", model="m", client=client)
    assert reading.models == [] and reading.models_dict() is None


def test_a_set_that_does_not_add_up_joins_the_one_second_look(om_pdf):
    first = DRAKE.replace("m2.expense | Everything else ; $57,626 ; Other\n", "")
    second = ("model | 2 ; Pro-Forma ; pro forma\nm2.operating_expenses | $87,893\n"
              "m2.expense | Property Taxes ; $19,527 ; Real Estate Taxes\n"
              "m2.expense | Insurance ; $10,740 ; Insurance\n"
              "m2.expense | Everything else ; $57,626 ; Other\n")
    client, sent = _client(_reply(first), _reply(second))
    reading = read_om([OmDocument(title="om.pdf", pdf=om_pdf)], api_key="x", model="m", client=client)
    assert len(sent) == 2
    asked = sent[1]["messages"][0]["content"][-1]["text"]
    assert "Pro-Forma (m2): Expense lines add up to total expenses" in asked
    assert "for the set Pro-Forma, its `model | 2` line" in asked and "`m2.expense`" in asked
    pro = reading.models[1]
    exp = next(c for c in pro.checks.checks if c.key == "expenses")
    assert exp.outcome == "ties" and exp.fixed and pro.checks.second_look
    assert not reading.checks.second_look  # model 1 tied; its reading is untouched
    assert len([i for i in pro.lines if i.kind == "expense"]) == 3


def test_fit_to_rent_leaves_a_set_that_already_adds_up():
    parsed = parse_all([_text("gross_rent | $216,000\nunit | 1BR ; 12 ; ; $1,500\n")])
    assert fit_to_rent(parsed.fields, parsed.items, "Current") == []
    assert parsed.items[0].rent_set is None


def test_fit_to_rent_without_a_printed_rent_does_nothing():
    parsed = parse_all([_text("noi | $1\nunit | 1BR ; 12 ; ; $1,500\n")])
    assert fit_to_rent(parsed.fields, parsed.items, "T-12") == []


#: The Drake with a pro forma that prints only its totals, no expense lines.
DRAKE_TOTALS_ONLY = "".join(
    ln + "\n" for ln in DRAKE.splitlines() if not ln.startswith("m2.expense |"))


def test_a_set_that_prints_only_a_total_says_so(om_pdf):
    client, _ = _client(_reply(DRAKE_TOTALS_ONLY))
    reading = read_om([OmDocument(title="om.pdf", pdf=om_pdf)], api_key="x", model="m", client=client)
    pro = reading.models[1]
    assert not [i for i in pro.lines if i.kind == "expense"]
    exp = next(c for c in pro.checks.checks if c.key == "expenses")
    assert exp.outcome == "cannot"
    assert exp.detail == "Only a total is printed, $87,893, and no expense lines."
    assert reading.models_dict()["models"][1]["totals"]["operating_expenses"] == 87893.0
    # The current set, with its lines, is checked as before.
    assert next(c for c in reading.checks.checks if c.key == "expenses").outcome == "ties"


def test_a_set_with_no_total_and_no_lines_says_no_lines():
    parsed = parse_all([_text("noi | $1\n")])
    exp = next(c for c in om_checks.run_checks(parsed.fields, parsed.items) if c.key == "expenses")
    assert exp.detail == "No expense lines."
