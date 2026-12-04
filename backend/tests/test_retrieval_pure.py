import pytest

from app.services.retrieval import (
    Hit,
    build_or_tsquery,
    maximal_marginal_relevance,
    reciprocal_rank_fusion,
)


def test_rrf_rewards_items_found_by_both_searches():
    vector = [1, 2, 3]
    keyword = [3, 4, 1]
    fused = [item for item, _ in reciprocal_rank_fusion([vector, keyword])]
    assert fused[0] == 1  # rank 1 + rank 3
    assert set(fused) == {1, 2, 3, 4}
    assert fused.index(3) < fused.index(4)  # 3 appears in both lists, 4 in one


def test_rrf_is_deterministic_on_ties():
    assert reciprocal_rank_fusion([[5], [7]]) == reciprocal_rank_fusion([[5], [7]])


def test_rrf_with_one_list_keeps_order():
    assert [i for i, _ in reciprocal_rank_fusion([[9, 4, 6]])] == [9, 4, 6]


def test_tsquery_is_or_joined_and_safe():
    assert build_or_tsquery("What is the refund policy?") == "what | is | the | refund | policy"
    assert build_or_tsquery("a & b | c'); DROP TABLE x;--") == "drop | table"
    assert build_or_tsquery("???") == ""
    assert build_or_tsquery("refund refund Refund") == "refund"


def test_mmr_prefers_a_relevant_passage_that_is_not_a_duplicate():
    hits = [
        Hit(1, 1, "doc.txt", 1, 1, "top result", 1.0, embedding=[1.0, 0.0]),
        Hit(2, 1, "doc.txt", 1, 1, "near duplicate", 0.9, embedding=[0.99, 0.01]),
        Hit(3, 1, "doc.txt", 2, 2, "different relevant passage", 0.8, embedding=[0.0, 1.0]),
    ]

    selected = maximal_marginal_relevance(hits, top_k=2, lambda_mult=0.7)

    assert [hit.chunk_id for hit in selected] == [1, 3]


def test_mmr_validates_lambda_and_requires_embeddings():
    with pytest.raises(ValueError, match="lambda_mult"):
        maximal_marginal_relevance([], top_k=1, lambda_mult=1.1)

    hit = Hit(1, 1, "doc.txt", 1, 1, "missing vector", 1.0)
    with pytest.raises(ValueError, match="embedding"):
        maximal_marginal_relevance([hit], top_k=1)
