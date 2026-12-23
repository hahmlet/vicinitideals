"""The OM review page marks figures from the county's records (Steph 12-23).

A lot size or tax the OM leaves out, filled from county records
(``om_county_facts``), shows as the county's -- never as read from the OM --
with where it came from and a link to the record.
"""

from __future__ import annotations

import pytest

from app.models.email_ingest import EmailDealSuggestion
from tests.api.test_email_om_review import TASK, _call, _seed
from tests.services.om_fixtures import SAMPLE_OM, make_pdf

pytestmark = pytest.mark.integration

pytest.importorskip("pypdfium2")


@pytest.mark.asyncio
async def test_county_figures_are_marked_as_the_countys(session):
    _org, user, row = await _seed(session)
    session.add_all([
        EmailDealSuggestion(
            inbound_email_id=row.id, field_path="lot_size", suggested_value="5820", source_type="om_reader",
            printed_value="5,820 SF", source_state="county", confidence=0.9,
            source_quote="Multnomah County's assessor records (Portland Maps regional tax lots)"),
        EmailDealSuggestion(
            inbound_email_id=row.id, field_path="assessor_tax", suggested_value="35314", source_type="om_reader",
            printed_value="$35,314.36", source_state="county", confidence=0.9,
            source_quote="Multnomah County's tax records: the 2026-27 tax billed, account R143136\n"
                         "https://multcoproptax.com/Property-Search-Subscribed?searchtext=R143136"),
    ])
    await session.commit()
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review",
                       {f"proforma:{TASK}:file": make_pdf(SAMPLE_OM)})
    assert resp.status_code == 200, resp.text
    html = resp.text
    assert 'name="field_lot_size" value="5,820"' in html
    assert 'name="field_assessor_tax" value="$35,314"' in html
    lot = html.split('data-testid="om-county-lot_size"')[1].split("</div>")[0]
    assert "Not in the OM: from Multnomah County&#39;s assessor records" in lot
    assert "open the record" not in lot  # no link given
    tax = html.split('data-testid="om-county-assessor_tax"')[1].split("</div>")[0]
    assert 'href="https://multcoproptax.com/Property-Search-Subscribed?searchtext=R143136"' in tax
    assert "the 2026-27 tax billed" in tax
    row_html = html.split('id="om-row-assessor_tax"')[1].split("</tr>")[0]
    assert ">county records</button>" in row_html
    assert "not found as text on the page" not in row_html


@pytest.mark.asyncio
async def test_a_county_tax_beside_the_oms_own_is_shown_for_information_only(session):
    _org, user, row = await _seed(session)  # its statement prints Real Estate Taxes $30,398
    session.add(EmailDealSuggestion(
        inbound_email_id=row.id, field_path="county_info.assessor_tax", suggested_value=None,
        source_type="om_reader", printed_value="$35,314.36", source_state="county", confidence=0.0,
        source_quote="Multnomah County's tax records: the 2026-27 tax billed, account R143136\n"
                     "https://multcoproptax.com/Property-Search-Subscribed?searchtext=R143136"))
    await session.commit()
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review",
                       {f"proforma:{TASK}:file": make_pdf(SAMPLE_OM)})
    assert resp.status_code == 200, resp.text
    html = resp.text
    assert 'name="field_assessor_tax" value=""' in html  # never pre-filled
    info = html.split('data-testid="om-county-info-assessor_tax"')[1].split("</div>")[0]
    assert "For information only, not used (the deal keeps the OM's figure): $35,314.36" in info
    assert 'href="https://multcoproptax.com/Property-Search-Subscribed?searchtext=R143136"' in info
    assert "$30,398" in html  # the OM's tax line, as printed
