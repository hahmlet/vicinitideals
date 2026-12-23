"""Email ingest: storing every set of numbers the OM prints (FOLLOWUPS 268 slice 3).

The current set's rows are stored as before; each other set's fields and lines
carry its prefix (``m2.noi``, ``m2.om_expense_1``), and ``om_models`` holds
the sets, their checks and the recommendation. The "OM read" email names them
in one line.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models.email_ingest import EmailDealSuggestion, InboundEmail
from app.services.om_reader import OmDocument, read_om
from app.tasks import email_ingest as task
from tests.conftest import seed_org
from tests.services.om_fixtures import SAMPLE_OM, make_pdf
from tests.services.test_om_models import DRAKE, DRAKE_TOTALS_ONLY, _client, _reply


def _drake_reading():
    client, _ = _client(_reply(DRAKE))
    return read_om([OmDocument(title="om.pdf", pdf=make_pdf(SAMPLE_OM))], api_key="x", model="m",
                   client=client)


@pytest.mark.asyncio
async def test_each_other_set_is_stored_under_its_prefix(session):
    from app.services.om_derived import add_derived

    org, _user = await seed_org(session)
    row = InboundEmail(id=uuid.uuid4(), org_id=org.id, sender_email="s@x.com",
                       status="processing", proforma_task_ids=[], attachments_meta=[])
    session.add(row)
    await session.flush()
    reading = _drake_reading()
    task._persist_om_fields(session, row, reading)
    task._persist_om_lines(session, row, reading)
    assert task._persist_om_models(session, row, reading) == 6 + 6  # six totals; a unit, two income and three expense lines
    await session.flush()
    await add_derived(session, row.id)
    await session.commit()

    rows = {s.field_path: s for s in (await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id)
    )).scalars()}
    assert rows["noi"].suggested_value == "132163"
    assert rows["m2.noi"].suggested_value == "150175"
    assert "m2.acquisition_cost" not in rows  # the price is shared
    assert json.loads(rows["m2.om_expense_1"].suggested_value)["amount"] == 19527.0
    # The pro forma's copy of the rent roll carries its own fitted rent.
    assert json.loads(rows["om_unit_1"].suggested_value)["rent"] == 1500.0
    assert json.loads(rows["m2.om_unit_1"].suggested_value)["rent"] == 1595.0
    # Other income worked out from each set's own lines.
    assert rows["other_income"].suggested_value == "20309"
    assert rows["m2.other_income"].suggested_value == "20918"
    assert "m2.occupancy" not in rows


@pytest.mark.asyncio
async def test_the_reading_stores_its_sets_on_the_email():
    row = SimpleNamespace(subject="Fwd: OM", sender_email="s@x.com", reader_notes=[])
    reading = _drake_reading()
    log: list[str] = []
    from unittest.mock import patch

    class _R:
        def get(self, key):
            return None

    with patch("app.services.om_reader.read_om", return_value=reading):
        await task._read_om_for_email(row, "body", [], _R(), log)
    assert [m["name"] for m in row.om_models["models"]] == ["Current", "Pro-Forma"]
    assert row.om_models["recommended"] == 1
    assert any("model 2: 'Pro-Forma' (pro forma)" in line for line in log)


def _row(models):
    return SimpleNamespace(id=uuid.uuid4(), subject="Fwd: The Drake", sender_email="s@x.com",
                           preset=None, om_checks=None, status="pending_review", error_message=None,
                           raw_mime_b64=None, org_id=uuid.uuid4(), om_models=models)


def test_the_ready_email_names_the_sets_and_the_recommendation():
    stored = _drake_reading().models_dict()
    stored["recommended"], stored["reason"] = 2, "The pro forma is all that adds up."
    _subject, body = task.ready_email(_row(stored), task.ExtractedDealInfo())
    assert ("The OM prints 2 sets of numbers: Current, Pro-Forma. Claude recommends Pro-Forma: "
            "The pro forma is all that adds up.") in body


def test_a_one_set_reading_has_no_models_line():
    _subject, body = task.ready_email(_row(None), task.ExtractedDealInfo())
    assert "sets of numbers" not in body


@pytest.mark.asyncio
async def test_a_set_with_only_totals_is_stored_with_its_total_and_no_lines(session):
    """The pro forma prints only its totals: its total expenses are stored
    for the review page (which puts that total in as one line), and no
    expense line rows, so the page knows the set has none."""
    org, _user = await seed_org(session)
    row = InboundEmail(id=uuid.uuid4(), org_id=org.id, sender_email="s@x.com",
                       status="processing", proforma_task_ids=[], attachments_meta=[])
    session.add(row)
    await session.flush()
    client, _ = _client(_reply(DRAKE_TOTALS_ONLY))
    reading = read_om([OmDocument(title="om.pdf", pdf=make_pdf(SAMPLE_OM))], api_key="x", model="m",
                      client=client)
    task._persist_om_fields(session, row, reading)
    task._persist_om_lines(session, row, reading)
    assert task._persist_om_models(session, row, reading) == 6 + 3  # six totals; a unit and two income lines
    await session.commit()
    paths = {s.field_path: s for s in (await session.execute(
        select(EmailDealSuggestion).where(EmailDealSuggestion.inbound_email_id == row.id)
    )).scalars()}
    assert paths["m2.operating_expenses"].suggested_value == "87893"
    assert not [p for p in paths if p.startswith("m2.om_expense_")]
    assert [p for p in paths if p.startswith("om_expense_")]  # the current set keeps its lines
