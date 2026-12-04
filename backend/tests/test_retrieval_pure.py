from app.services.retrieval import build_or_tsquery, reciprocal_rank_fusion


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
