"""Second-stage ranking with a small local cross-encoder."""
from functools import lru_cache

from ..config import settings

MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"


@lru_cache(maxsize=1)
def _load():
    from sentence_transformers import CrossEncoder

    return CrossEncoder(MODEL_NAME, max_length=512)


def rerank(query: str, hits: list, top_k: int, blend: bool = False) -> list:
    """Re-order `hits`, which must arrive in first-stage (fusion) order."""
    if not hits:
        return hits

    scores = _load().predict([(query, h.content) for h in hits])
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