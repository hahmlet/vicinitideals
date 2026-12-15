"""OM reader (FOLLOWUPS 258): preset by address, parsing Claude's cited lines,
checking each number on its PDF page, and turning printed values into stored ones.

The rule under test throughout: a number is pre-filled into the deal only
when its source was found (boxed on the cited PDF page, or quoted from the
email text). Everything else is shown but left blank.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.models.deal import ProjectType
from app.services.om_presets import preset_for_address, preset_for_recipients
from app.services.om_reader import (
    OmDocument,
    OmField,
    build_content,
    normalize,
    parse_response,
    read_om,
    verify,
)
from tests.services.om_fixtures import SAMPLE_OM, make_pdf

pytestmark = pytest.mark.unit

pdfium = pytest.importorskip("pypdfium2")


# --- preset by forwarding address -------------------------------------------


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("valueadd@viciniti.deals", ProjectType.value_add),
        ("Value-Add <value-add@viciniti.deals>", ProjectType.value_add),
        ("deals+newbuild@viciniti.deals", ProjectType.new_construction),
        ("acquisition@viciniti.deals", ProjectType.acquisition),
        ("conversion@viciniti.deals", ProjectType.conversion),
        ("deals@viciniti.deals", None),
        ("", None),
    ],
)
def test_preset_for_address(address, expected):
    assert preset_for_address(address) == expected


def test_first_recipient_naming_a_preset_wins():
    assert preset_for_recipients(["deals@viciniti.deals", "conversion@viciniti.deals"]) == ProjectType.conversion
    assert preset_for_recipients("deals@x.com, groundup@x.com") == ProjectType.new_construction
    assert preset_for_recipients(None) is None


# --- parsing the reply --------------------------------------------------------


def _text(text, *cits):
    return SimpleNamespace(type="text", text=text, citations=list(cits) or None)


def _page_cit(quote, page, doc=0):
    return SimpleNamespace(type="page_location", cited_text=quote, document_index=doc,
                           start_page_number=page, end_page_number=page + 1)


def _char_cit(quote, doc):
    return SimpleNamespace(type="char_location", cited_text=quote, document_index=doc,
                           start_char_index=0, end_char_index=len(quote))


def test_parse_attaches_citations_split_across_blocks():
    blocks = [
        _text("Here is what I found.\n\nasking_price | "),
        _text("$2,450,000", _page_cit("Asking Price: $2,450,000", 2)),
        _text("\nunit_count | "),
        _text("24", _page_cit("Units: 24", 2)),
        _text("\nbroker_email | jo@brokers.com\nnote | Pro forma NOI differs.\nmade_up | 7\n"),
    ]
    fields, notes, _raw = parse_response(blocks)
    by = {f.key: f for f in fields}
    assert set(by) == {"asking_price", "unit_count", "broker_email"}
    assert by["asking_price"].printed == "$2,450,000"
    assert by["asking_price"].sources[0].start_page == 2
    assert by["unit_count"].sources[0].quote == "Units: 24"
    assert by["broker_email"].sources == []  # uncited -> stays unsourced
    assert [n.text for n in notes] == ["Pro forma NOI differs."]


def test_parse_drops_a_quote_repeated_after_the_value():
    # Seen on the first real OM (12-11): Claude wrote the value, then a cited
    # quote of the passage; the quote was glued onto the value.
    blocks = [
        _text("apn | R337354 "),
        _text("Parcel ID: R337354", _page_cit("Parcel ID: R337354", 3)),
        _text("\nbroker_name | HOPE BERAKA "),
        _text("HOPE BERAKA | hope@x.com | 503-679-9243", _page_cit("HOPE BERAKA", 1)),
        _text("\nrent_roll_pages | "),
        _text("RENT ROLL", _page_cit("Unit Current Rent", 4)),
        _text(" (pages 4-4)\nzoning | "),
        _text("Gresham DRL-2", _page_cit("Zoning: Gresham DRL-2", 3)),
        _text("\n"),
    ]
    fields, _n, _r = parse_response(blocks)
    by = {f.key: f for f in fields}
    assert by["apn"].printed == "R337354"
    assert by["apn"].sources[0].start_page == 3
    assert by["broker_name"].printed == "HOPE BERAKA"
    assert by["rent_roll_pages"].printed == "RENT ROLL (pages 4-4)"
    assert by["zoning"].printed == "Gresham DRL-2"


def test_parse_keeps_first_line_for_a_repeated_key():
    fields, _n, _r = parse_response([_text("noi | $100,000\nnoi | $120,000\n")])
    assert [f.printed for f in fields] == ["$100,000"]


# --- checking each number on its page ---------------------------------------


@pytest.fixture(scope="module")
def om_pdf() -> bytes:
    return make_pdf(SAMPLE_OM)


def _field(key, printed, *sources):
    f = OmField(key=key, printed=printed)
    f.sources = [s for s in sources]
    return f


def _src(quote, page, doc=0):
    from app.services.om_reader import Source

    return Source(doc=doc, quote=quote, start_page=page, end_page=page + 1)


def test_value_on_cited_page_is_boxed_and_prefilled(om_pdf):
    docs = [OmDocument(title="om.pdf", pdf=om_pdf, task_id="t1")]
    f = _field("asking_price", "$2,450,000", _src("Asking Price: $2,450,000", 2))
    verify([f], docs)
    assert f.state == "boxed"
    assert f.page == 2 and f.task_id == "t1"
    assert f.normalized == "2450000"
    assert f.prefill
    box = f.boxes[0]
    # The value itself, not its label: "$2,450,000" starts after
    # "Asking Price: " on the line printed at y=690pt of a 792pt page.
    assert 0.2 < box.x0 < 0.3 and 0.1 < box.y0 < 0.15


def test_value_not_on_cited_page_is_still_filled_in(om_pdf):
    """Claude says p.3 but the price is printed on p.2: not boxed, filled in.

    Steph 12-14: "if Claude read it, write it in" (the review page marks it).
    """
    docs = [OmDocument(title="om.pdf", pdf=om_pdf)]
    f = _field("asking_price", "$2,450,000", _src("Asking Price: $2,450,000", 3))
    verify([f], docs)
    assert f.state == "quoted"
    assert f.prefill


def test_value_with_no_holding_citation_is_unsourced_but_filled_in(om_pdf):
    docs = [OmDocument(title="om.pdf", pdf=om_pdf)]
    f = _field("noi", "$153,125", _src("Cap Rate: 6.25%", 2))
    verify([f], docs)
    assert f.state == "unsourced"
    assert f.prefill


def test_note_cites_become_page_pins_boxed_where_found(om_pdf):
    from app.services.om_reader import verify_notes

    blocks = [
        _text("note | The cover says "),
        _text("Brittany Place Apartments", _page_cit("Brittany Place Apartments 1234 SE", 1)),
        _text(" but the summary lists "),
        _text("Units: 24", _page_cit("Offering Summary Asking Price", 2)),
        _text(" and the email says "),
        _text("26 units", _char_cit("We have 26 units", 1)),
        _text(".\nnote | Nothing cited here.\n"),
    ]
    _f, notes, _r = parse_response(blocks)
    docs = [OmDocument(title="om.pdf", pdf=om_pdf, task_id="t1"),
            OmDocument(title="Forwarded email", text="We have 26 units")]
    verify_notes(notes, docs)
    first, second = notes
    assert first.text.startswith("The cover says Brittany Place Apartments")
    pages = [(p.get("task_id"), p.get("page")) for p in first.pins if not p.get("email")]
    assert pages == [("t1", 1), ("t1", 2)]
    assert all(p["boxes"] for p in first.pins if not p.get("email"))
    assert first.pins[-1] == {"email": True, "quote": "We have 26 units"}
    assert second.pins == []
    assert first.as_dict()["pins"] == first.pins


def test_note_passage_not_on_its_page_still_pins_the_page(om_pdf):
    from app.services.om_reader import verify_notes

    _f, notes, _r = parse_response([
        _text("note | Taxes are "),
        _text("$29,494.30", _page_cit("Taxes: $29,494.30", 3)),
        _text(".\n"),
    ])
    verify_notes(notes, [OmDocument(title="om.pdf", pdf=om_pdf, task_id="t1")])
    assert notes[0].pins == [{"task_id": "t1", "page": 3, "boxes": [], "quote": "Taxes: $29,494.30"}]


def test_three_broker_slots_cover_every_broker_key():
    from app.services.om_reader import BROKER_KEYS, BROKER_SLOTS, FIELD_BY_KEY

    assert [n for n, *_k in BROKER_SLOTS] == [1, 2, 3]
    assert all(k in FIELD_BY_KEY for k in BROKER_KEYS)
    assert len(BROKER_KEYS) == 9


def test_parse_keeps_the_numbered_broker_lines():
    # Seen on the Fran-Mar OM (12-12): broker2_* lines were written but dropped.
    fields, _n, _r = parse_response([_text(
        "broker_name | HOPE BERAKA\nbroker2_name | ZACK OSTROM\n"
        "broker2_email | zack@example.com\nbroker3_phone | 503-705-8602\n"
    )])
    assert {f.key: f.printed for f in fields} == {
        "broker_name": "HOPE BERAKA", "broker2_name": "ZACK OSTROM",
        "broker2_email": "zack@example.com", "broker3_phone": "503-705-8602",
    }


def test_instructions_ask_for_every_broker_and_not_the_forwarder():
    from app.services.om_reader import instructions

    text = instructions()
    assert "broker2_*" in text and "never comment on that" in text
    assert "co-listing agents from another firm" in text


def test_short_value_boxed_only_inside_its_quote(om_pdf):
    """'24' is also inside '2024' on the same page; only the quoted one counts."""
    docs = [OmDocument(title="om.pdf", pdf=om_pdf)]
    f = _field("unit_count", "24", _src("Units: 24", 2))
    verify([f], docs)
    assert f.state == "boxed"
    assert len(f.boxes) == 1
    assert f.boxes[0].y0 < 0.17  # the "Units" line, not "Renovated: 2024"
    g = _field("unit_count", "24", _src("Something not on the page", 2))
    verify([g], docs)
    assert g.state != "boxed"


def test_email_quote_counts_as_a_source():
    docs = [OmDocument(title="Forwarded email", text="Call Jo at jo@brokers.com")]
    f = OmField(key="broker_email", printed="jo@brokers.com")
    from app.services.om_reader import Source

    f.sources = [Source(doc=0, quote="Call Jo at jo@brokers.com")]
    verify([f], docs)
    assert f.state == "email" and f.prefill


def test_pages_field_boxes_the_heading_and_keeps_the_range(om_pdf):
    docs = [OmDocument(title="om.pdf", pdf=om_pdf, task_id="t1")]
    f = _field("rent_roll_pages", "Rent Roll (pages 3-4)", _src("Rent Roll", 3))
    verify([f], docs)
    assert f.state == "boxed" and f.page == 3
    assert f.normalized == "3-4"


# --- printed -> stored --------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "printed", "stored"),
    [
        ("asking_price", "$2,450,000", "2450000"),
        ("asking_price", "$2.45M", "2450000"),
        ("asking_price", "$2.45 million", "2450000"),
        ("noi", "$153,125 (in place)", "153125"),
        ("cap_rate", "6.25%", "6.25"),
        ("occupancy", "95.8% occupied", "95.8"),
        ("unit_count", "24 units", "24"),
        ("year_built", "Built in 1978", "1978"),
        ("building_sf", "18,400 SF", "18400"),
        ("lot_size", "0.5 acres", "21780"),
        ("lot_size", "10,000 SF", "10000"),
        ("zoning", "RM2", "RM2"),
        ("year_built", "circa", None),
    ],
)
def test_normalize(key, printed, stored):
    assert normalize(OmField(key=key, printed=printed)) == stored


# --- the request ---------------------------------------------------------------


def test_build_content_cites_every_document():
    content = build_content([OmDocument(title="om.pdf", pdf=b"%PDF-1.4"),
                             OmDocument(title="Forwarded email", text="hi")])
    docs = [c for c in content if c["type"] == "document"]
    assert [d["source"]["type"] for d in docs] == ["base64", "text"]
    assert all(d["citations"] == {"enabled": True} for d in docs)
    assert content[-1]["type"] == "text" and "key | value exactly as printed" in content[-1]["text"]


def test_read_om_end_to_end_with_a_fake_client(om_pdf):
    reply = SimpleNamespace(
        stop_reason="end_turn",
        model="claude-opus-5-5",
        usage=SimpleNamespace(input_tokens=12000, output_tokens=300),
        content=[
            _text("asking_price | "),
            _text("$2,450,000", _page_cit("Asking Price: $2,450,000", 2)),
            _text("\ncap_rate | "),
            _text("6.25%", _page_cit("Cap Rate: 6.25%", 2)),
            _text("\n"),
        ],
    )
    sent = {}

    class _Stream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return reply

    def _stream(**kwargs):
        sent.update(kwargs)
        return _Stream()

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=_stream)))
    reading = read_om([OmDocument(title="om.pdf", pdf=om_pdf, task_id="t1")],
                      api_key="x", model="claude-opus-5-5", client=client)
    assert sent["model"] == "claude-opus-5-5"
    assert sent["fallbacks"] == "default"
    assert {f.key: f.state for f in reading.fields} == {"asking_price": "boxed", "cap_rate": "boxed"}
    assert reading.usage == {"input_tokens": 12000, "output_tokens": 300}


def test_read_om_refusal_raises(om_pdf):
    reply = SimpleNamespace(stop_reason="refusal", content=[], usage=None, model="m")

    class _Stream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return reply

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=lambda **k: _Stream())))
    with pytest.raises(RuntimeError):
        read_om([OmDocument(title="om.pdf", pdf=om_pdf)], api_key="x", model="m", client=client)


def test_rendered_page_is_a_png(om_pdf):
    from app.services.om_pages import page_count, render_png

    assert page_count(om_pdf) == 3
    png = render_png(om_pdf, 2, scale=0.5)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert render_png(om_pdf, 9) is None


def test_huge_declared_page_is_drawn_capped():
    """A PDF can declare any page size; the drawing stays under MAX_SIDE_PX."""
    import io

    from PIL import Image

    from app.services.om_pages import MAX_SIDE_PX, render_png

    pdf = make_pdf([[(72, 72, "x")]]).replace(b"/MediaBox [0 0 612 792]", b"/MediaBox [0 0 14400 14400]")
    png = render_png(pdf, 1)
    assert max(Image.open(io.BytesIO(png)).size) <= MAX_SIDE_PX


# --- line items (FOLLOWUPS 264) ---------------------------------------------


def test_line_items_are_parsed_checked_and_read(om_pdf):
    """Unit and expense lines come back cited; an amount on its cited page is
    boxed and pre-filled, one that is not stays unticked."""
    from app.services.om_reader import parse_reply, verify_lines

    blocks = [
        _text("unit_count | "),
        _text("Units: 24", _page_cit("Units: 24", 2)),
        _text("\nunit | "),
        _text("2BR ; 1 ; ; $1,450", _page_cit("Unit 1  2BR  $1,450", 3)),
        _text("\nexpense | "),
        _text("Real Estate Taxes ; $30,398 ; Real Estate Taxes", _page_cit("Rent Roll", 3)),
        _text("\nexpense | Insurance ; ; Insurance\n"),
    ]
    fields, _notes, items, _raw = parse_reply(blocks)
    assert [f.key for f in fields] == ["unit_count"]
    assert [i.kind for i in items] == ["unit", "expense", "expense"]
    docs = [OmDocument(title="om.pdf", pdf=om_pdf, task_id="t1")]
    verify_lines(items, docs)
    unit, taxes, insurance = items
    assert (unit.state, unit.page, unit.task_id) == ("boxed", 3, "t1")
    assert unit.boxes and unit.prefill
    assert unit.values() == {"name": "2BR", "count": 1, "sqft": 0.0, "rent": 1450.0}
    # $30,398 is not printed on page 3: cited but not found, not pre-filled.
    assert taxes.state == "quoted" and taxes.prefill  # not boxed, still filled in
    assert taxes.values() == {"label": "Real Estate Taxes", "amount": 30398.0,
                              "category": "Real Estate Taxes"}
    # No amount at all: nothing to store.
    assert insurance.values() is None


def test_expense_category_falls_back_to_other():
    from app.services.om_reader import OmLine

    line = OmLine(kind="expense", parts=["Office/Admin", "$3,850", "Office stuff"])
    assert line.values()["category"] == "Other"
    line = OmLine(kind="expense", parts=["Water", "(4,200)", "utilities — water/sewer"])
    assert line.values() == {"label": "Water", "amount": 4200.0, "category": "Utilities — Water/Sewer"}


def test_reader_categories_match_the_deal_categories():
    from app.models.deal import STANDARD_OPEX_CATEGORIES
    from app.services.om_reader import OPEX_CATEGORIES

    assert OPEX_CATEGORIES == STANDARD_OPEX_CATEGORIES


def test_instructions_ask_for_unit_and_expense_lines():
    from app.services.om_reader import instructions

    text = instructions()
    assert "unit | unit type ; number of units ; average SF ; monthly rent" in text
    assert "expense | expense as printed ; annual amount as printed ; category" in text
    assert "Real Estate Taxes" in text and "not pro forma" in text
