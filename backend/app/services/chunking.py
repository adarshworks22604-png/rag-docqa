"""Step 2 of ingestion: split pages into chunks, keeping table rows whole."""
import re
from dataclasses import dataclass

from .parsing import Page

WORDS_PER_TOKEN = 0.75


@dataclass
class TextChunk:
    index: int
    text: str
    page_start: int
    page_end: int
    token_count: int


def estimate_tokens(text: str) -> int:
    return max(1, round(len(text.split()) / WORDS_PER_TOKEN))


def _hard_split(line: str, max_tokens: int) -> list[str]:
    words = line.split()
    size = max(1, int(max_tokens * WORDS_PER_TOKEN))
    return [" ".join(words[i : i + size]) for i in range(0, len(words), size)]


def chunk_pages(pages: list[Page], max_tokens: int = 500, overlap_tokens: int = 80) -> list[TextChunk]:
    max_tokens = min(max_tokens, 250)  # smaller chunks work better for tables
    chunks: list[TextChunk] = []
    current: list[tuple[str, int]] = []  # (line, page number)
    header, was_row = "", False

    def emit() -> None:
        text = "\n".join(line for line, _ in current)
        chunks.append(TextChunk(len(chunks), text, current[0][1], current[-1][1], estimate_tokens(text)))

    for page in pages:
        for raw in page.text.splitlines():
            for line in _hard_split(raw, max_tokens):
                is_row = len(re.findall(r"\d[\d,.]*", line)) >= 3
                if is_row and not was_row and current:
                    header = current[-1][0]  # line just above the table
                was_row = is_row

                size = estimate_tokens(" ".join(l for l, _ in current) + " " + line)
                if current and size > max_tokens:
                    emit()
                    current = [(header, page.number)] if is_row and header else current[-2:]
                current.append((line, page.number))

    if current:
        emit()
    return chunks