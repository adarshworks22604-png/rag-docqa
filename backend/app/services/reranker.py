"""Optional second-stage ranking with a cross-encoder.

Search (vector / keyword) is fast but coarse: query and passage are scored separately.
A cross-encoder reads the query and one passage *together*, which is slower but much more
accurate, so we only run it on the ~20 candidates that survived the first stage.

By default the cross-encoder does not replace the first-stage order. Both rankings are
merged with Reciprocal Rank Fusion, so a chunk must score well in both to win. This keeps
a weak reranker (for example one trained on prose, run over table-heavy documents) from
throwing away chunks that keyword and vector search agreed on.
"""
from functools import lru_cache

from ..config import settings


@lru_cache(maxsize=1)
def _load():
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(model_name=settings.reranker_model)


def rerank(query: str, hits: list, top_k: int, blend: bool = True) -> list:
    """Re-order `hits` (objects with `.chunk_id`, `.content` and `.rerank_score` attributes).

    `hits` must arrive in first-stage (fusion) order. With blend=True the final order
    combines that order with the cross-encoder order; with blend=False it is the
    cross-encoder order alone.
    """
    if not hits:
        return hits

    scores = list(_load().rerank(query, [h.content for h in hits]))
    for hit, score in zip(hits, scores):
        hit.rerank_score = float(score)

    by_rerank = sorted(hits, key=lambda h: h.rerank_score, reverse=True)
    if not blend:
        return by_rerank[:top_k]

    fused: dict[int, float] = {}
    for ranking in (hits, by_rerank):
        for rank, hit in enumerate(ranking, start=1):
            fused[hit.chunk_id] = fused.get(hit.chunk_id, 0.0) + 1.0 / (settings.rrf_k + rank)

    return sorted(hits, key=lambda h: fused[h.chunk_id], reverse=True)[:top_k]