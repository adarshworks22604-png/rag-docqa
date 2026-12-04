import pytest
from docx import Document as DocxDocument

from app.services.parsing import ParseError, parse_file


def test_txt_is_one_page(tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("Hello world.\n\n\n\nSecond paragraph.", encoding="utf-8")
    pages = parse_file(f, "notes.txt")
    assert len(pages) == 1 and pages[0].number == 1
    assert "Second paragraph." in pages[0].text and "\n\n\n" not in pages[0].text


def test_docx_reads_paragraphs_and_tables(tmp_path):
    f = tmp_path / "report.docx"
    doc = DocxDocument()
    doc.add_paragraph("Quarterly report")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Revenue"
    table.rows[0].cells[1].text = "$10"
    doc.save(str(f))
    text = parse_file(f, "report.docx")[0].text
    assert "Quarterly report" in text and "Revenue | $10" in text


def test_empty_file_gives_friendly_error(tmp_path):
    f = tmp_path / "empty.txt"
    f.write_text("   \n  ", encoding="utf-8")
    with pytest.raises(ParseError):
        parse_file(f, "empty.txt")


def test_unsupported_extension(tmp_path):
    f = tmp_path / "image.png"
    f.write_bytes(b"x")
    with pytest.raises(ParseError):
        parse_file(f, "image.png")


def test_corrupt_pdf_gives_friendly_error(tmp_path):
    f = tmp_path / "broken.pdf"
    f.write_bytes(b"this is not a pdf")
    with pytest.raises(ParseError):
        parse_file(f, "broken.pdf")
