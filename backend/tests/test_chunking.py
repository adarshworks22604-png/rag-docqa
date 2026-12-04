import pytest

from app.services.chunking import chunk_pages, estimate_tokens, split_sentences
from app.services.parsing import Page


def make_page(number: int, sentences: int, words_per_sentence: int = 10) -> Page:
    text = " ".join(
        " ".join(f"w{number}_{s}_{i}" for i in range(words_per_sentence)) + "." for s in range(sentences)
    )
    return Page(number, text)


def test_split_sentences_handles_punctuation_and_lists():
    text = "First sentence. Second one!\n\nNew paragraph\n- bullet one\n- bullet two"
    parts = split_sentences(text)
    assert parts[0] == "First sentence."
    assert "bullet one" in parts[3] and "bullet two" in parts[4]


def test_chunks_respect_size_limit():
    chunks = chunk_pages([make_page(1, sentences=100)], max_tokens=60, overlap_tokens=10)
    assert len(chunks) > 1
    assert all(c.token_count <= 60 + 2 for c in chunks)  # +2: rounding of the estimate


def test_overlap_repeats_text_between_neighbours():
    chunks = chunk_pages([make_page(1, sentences=60)], max_tokens=60, overlap_tokens=20)
    shared = set(split_sentences(chunks[0].text)) & set(split_sentences(chunks[1].text))
    assert shared, "neighbouring chunks should share at least one sentence"


def test_page_numbers_are_tracked():
    pages = [make_page(1, 20), make_page(2, 20), make_page(3, 20)]
    chunks = chunk_pages(pages, max_tokens=60, overlap_tokens=10)
    assert chunks[0].page_start == 1
    assert chunks[-1].page_end == 3
    assert all(c.page_start <= c.page_end for c in chunks)
    assert [c.index for c in chunks] == list(range(len(chunks)))


def test_very_long_sentence_is_hard_split():
    giant = Page(1, " ".join(f"word{i}" for i in range(1000)))  # no punctuation at all
    chunks = chunk_pages([giant], max_tokens=100, overlap_tokens=10)
    assert len(chunks) > 5
    assert all(c.token_count <= 102 for c in chunks)


def test_overlap_must_be_smaller_than_chunk():
    with pytest.raises(ValueError):
        chunk_pages([make_page(1, 5)], max_tokens=50, overlap_tokens=50)


def test_short_document_is_one_chunk():
    chunks = chunk_pages([Page(1, "A tiny document. Two sentences.")])
    assert len(chunks) == 1
    assert estimate_tokens(chunks[0].text) >= 1
