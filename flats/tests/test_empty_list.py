"""An empty list of lots is refused, never read as "every lot" (FOLLOWUPS 300)."""

from __future__ import annotations

import pytest

from flats.ingest import quadfit


@pytest.mark.parametrize("text", ["", "\n", "  \n\n"])
def test_an_empty_list_is_refused_before_anything_is_screened(tmp_path, monkeypatch, text):
    listed = tmp_path / "lots.txt"
    listed.write_text(text, encoding="utf-8")
    monkeypatch.setattr(quadfit, "run", lambda *_, **__: pytest.fail("the whole county was screened"))
    with pytest.raises(SystemExit, match="lists no lot"):
        quadfit.main(["--tlid-file", str(listed), "--out", str(tmp_path / "out")])


def test_a_list_is_read_with_its_inner_spaces_kept(tmp_path):
    listed = tmp_path / "lots.txt"
    listed.write_text("1S2E08BA  -09500\n\n1S128CD01800\n", encoding="utf-8")
    assert quadfit._read_tlids(listed) == ["1S2E08BA  -09500", "1S128CD01800"]
