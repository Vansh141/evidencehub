from __future__ import annotations

import pytest

from evidencehub.ingestion.parsers import (
    ParseError,
    guess_heading_level,
    parse_document,
    parse_html,
    parse_markdown,
    parse_txt,
    repeated_page_furniture,
)

from .conftest import SAMPLES


def test_markdown_tracks_heading_path() -> None:
    doc = parse_markdown("# Policy\n\nIntro.\n\n## Travel\n\n### Meals\n\nMeals are **$75**.\n")
    assert doc.title == "Policy"
    assert [(b.section, b.text) for b in doc.blocks] == [
        ("Policy", "Intro."),
        ("Policy > Travel > Meals", "Meals are $75."),
    ]


def test_html_strips_scripts_and_keeps_tables_and_sections() -> None:
    html = """<html><head><title>SOP</title><script>alert('x')</script></head><body>
      <h1>SOP</h1><h2>Severity</h2>
      <table><tr><td>SEV1</td><td>15 minutes</td></tr></table>
      <ul><li><p>Nested paragraph</p></li></ul></body></html>"""
    doc = parse_html(html)
    texts = [b.text for b in doc.blocks]
    assert "SEV1 | 15 minutes" in texts
    assert "Nested paragraph" in texts  # emitted once, not duplicated by the <li>
    assert not any("alert" in t for t in texts)
    assert doc.blocks[0].section == "SOP > Severity"


def test_txt_detects_underlined_headings() -> None:
    doc = parse_txt("Travel FAQ\n==========\n\nIntro line.\n\nHotels?\n-------\n\nCap is $200.\n")
    assert doc.title == "Travel FAQ"
    assert doc.blocks[-1].section == "Travel FAQ > Hotels?"


@pytest.mark.parametrize(
    ("line", "level"),
    [
        ("3. Paid Time Off", 1),
        ("4.2 Remote Work Stipend", 2),
        ("SEVERITY LEVELS", 1),
        ("1. Submit receipts within 30 days", None),  # list item, not Title Case
        ("This is a normal sentence.", None),
        ("", None),
    ],
)
def test_heading_heuristic(line: str, level: int | None) -> None:
    assert guess_heading_level(line) == level


def test_repeated_headers_and_footers_are_detected() -> None:
    pages = [["ACME Handbook 2025", f"Body {i}", f"Page {i} of 5"] for i in range(1, 6)]
    furniture = repeated_page_furniture(pages)
    assert "acme handbook #" in furniture
    assert "page # of #" in furniture


def test_sample_pdf_keeps_page_numbers_and_drops_running_header() -> None:
    doc = parse_document("pdf", (SAMPLES / "employee-handbook.pdf").read_bytes())
    assert doc.page_count == 5
    pto = [b for b in doc.blocks if "25 days of paid time off" in b.text]
    assert pto and pto[0].page_number == 2 and pto[0].section == "3. Paid Time Off"
    assert not any("2025 Edition" in b.text for b in doc.blocks)


def test_sample_docx_has_nested_sections_and_table() -> None:
    doc = parse_document("docx", (SAMPLES / "it-access-policy.docx").read_bytes())
    sections = {b.section for b in doc.blocks}
    assert "IT Access Policy > Account Security > Passwords" in sections
    assert any("Restricted" in b.text and "|" in b.text for b in doc.blocks)


def test_empty_documents_raise_parse_error() -> None:
    with pytest.raises(ParseError):
        parse_markdown("\n\n   \n")
    with pytest.raises(ParseError):
        parse_document("pdf", b"%PDF-1.4 garbage")
