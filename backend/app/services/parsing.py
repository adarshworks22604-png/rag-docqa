"""Step 1 of ingestion: turn an uploaded file into a list of pages of clean text.

Page numbers matter because they end up in the citations. PDFs have real pages; DOCX, TXT and
MD files have no page concept, so the whole file is treated as page 1.
"""
import re
from dataclasses import dataclass
from pathlib import Path


class ParseError(Exception):
    """Raised with a message that is safe to show to the user."""


@dataclass
class Page:
    number: int  # 1-based
    text: str


def clean_text(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # re-join words hyphenated across lines
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_pdf(path: Path) -> list[Page]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:
            raise ParseError("This PDF is password protected.") from exc
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""  # one broken page should not fail the whole document
        pages.append(Page(number, clean_text(text)))
    return pages


def _parse_docx(path: Path) -> list[Page]:
    from docx import Document as DocxDocument
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = DocxDocument(str(path))
    blocks: list[str] = []
    for item in doc.iter_inner_content():  # paragraphs and tables, in reading order
        if isinstance(item, Paragraph):
            if item.text.strip():
                blocks.append(item.text)
        elif isinstance(item, Table):
            for row in item.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    blocks.append(" | ".join(cells))
    return [Page(1, clean_text("\n\n".join(blocks)))]


def _parse_text(path: Path) -> list[Page]:
    return [Page(1, clean_text(path.read_text(encoding="utf-8", errors="replace")))]


_PARSERS = {
    ".pdf": _parse_pdf,
    ".docx": _parse_docx,
    ".txt": _parse_text,
    ".md": _parse_text,
}

SUPPORTED_EXTENSIONS = set(_PARSERS)


def parse_file(path: str | Path, filename: str) -> list[Page]:
    ext = Path(filename).suffix.lower()
    parser = _PARSERS.get(ext)
    if parser is None:
        raise ParseError(f"Unsupported file type: {ext or 'unknown'}")
    try:
        pages = [p for p in parser(Path(path)) if p.text.strip()]
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError(f"Could not read this file: {exc}") from exc
    if not pages:
        raise ParseError(
            "No readable text was found. Scanned documents need OCR, which this starter does not include."
        )
    return pages
