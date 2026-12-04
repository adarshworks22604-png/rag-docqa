"""Step 2 of ingestion: split pages into overlapping chunks.

Strategy (easy to read, easy to replace):
  1. Split every page into sentences and remember which page each sentence came from.
  2. Pack sentences into a chunk until it would exceed `max_tokens`.
  3. Start the next chunk with the last few sentences of the previous one (the overlap),
     so an answer that straddles a boundary still appears whole in at least one chunk.

Tokens are *estimated* from word counts (about 0.75 words per token for English), which
avoids downloading a tokenizer. Swap `estimate_tokens` for tiktoken if you need exact counts.
"""
import re
from dataclasses import dataclass

from .parsing import Page

WORDS_PER_TOKEN = 0.75

# Split after . ! ? or on blank lines, and before bullet / numbered list lines.
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n{2,}|\n(?=\s*(?:[-*•]|\d+[.)])\s)")


@dataclass
class TextChunk:
    index: int
    text: str
    page_start: int
    page_end: int
    token_count: int


@dataclass
class _Unit:
    text: str
    page: int
    tokens: int


def estimate_tokens(text: str) -> int:
    return max(1, round(len(text.split()) / WORDS_PER_TOKEN))


def split_sentences(text: str) -> list[str]:
    parts = _SENTENCE_SPLIT.split(text)
    return [re.sub(r"\s+", " ", p).strip() for p in parts if p and p.strip()]


def _hard_split(sentence: str, max_tokens: int) -> list[str]:
    """Cut a very long 'sentence' (a table, a code block...) into word windows."""
    words = sentence.split()
    max_words = max(1, int(max_tokens * WORDS_PER_TOKEN))
    if len(words) <= max_words:
        return [sentence]
    return [" ".join(words[i : i + max_words]) for i in range(0, len(words), max_words)]


def _overlap_tail(units: list[_Unit], overlap_tokens: int) -> list[_Unit]:
    tail: list[_Unit] = []
    total = 0
    for unit in reversed(units):
        if total + unit.tokens > overlap_tokens:
            break
        tail.insert(0, unit)
        total += unit.tokens
    return tail


def chunk_pages(pages: list[Page], max_tokens: int = 500, overlap_tokens: int = 80) -> list[TextChunk]:
    if overlap_tokens >= max_tokens:
        raise ValueError("overlap_tokens must be smaller than max_tokens")

    units: list[_Unit] = []
    for page in pages:
        for sentence in split_sentences(page.text):
            for piece in _hard_split(sentence, max_tokens):
                units.append(_Unit(piece, page.number, estimate_tokens(piece)))

    chunks: list[TextChunk] = []
    current: list[_Unit] = []
    current_tokens = 0
    fresh = 0  # units in `current` that are not just overlap copied from the previous chunk

    def emit() -> None:
        text = " ".join(u.text for u in current)
        chunks.append(
            TextChunk(
                index=len(chunks),
                text=text,
                page_start=current[0].page,
                page_end=current[-1].page,
                token_count=estimate_tokens(text),
            )
        )

    for unit in units:
        if current and current_tokens + unit.tokens > max_tokens:
            emit()
            current = _overlap_tail(current, overlap_tokens)
            current_tokens = sum(u.tokens for u in current)
            fresh = 0
            if current_tokens + unit.tokens > max_tokens:  # overlap + this unit would be too big
                current, current_tokens = [], 0
        current.append(unit)
        current_tokens += unit.tokens
        fresh += 1

    if current and fresh:
        emit()
    return chunks
