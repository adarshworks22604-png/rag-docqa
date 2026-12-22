"""Query side of RAG: find the passages most likely to contain the answer.

    question ──┬─> vector search   (meaning:  "refund" ~ "money back")      ─┐
               └─> keyword search  (exact terms: names, IDs, error codes)   ─┴─> RRF fusion ─> [rerank] ─> top_k

Exact IDs (ORD-1084, CN-04) are also looked up directly and placed first.
Every query is filtered by `user_id`, so one user can never retrieve another user's chunks.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from math import sqrt
from typing import Optional

from sqlalchemy import func, literal_column, select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Chunk, Document
from .embeddings import get_embedder


@dataclass
class Hit:
    chunk_id: int
    document_id: int
    filename: str
    page_start: int
    page_end: int
    content: str
    score: float  # fusion score (higher is better)
    rerank_score: Optional[float] = None
    exact_match: bool = False
    embedding: Optional[list[float]] = field(default=None, repr=False)

    @property
    def pages(self) -> str:
        if self.page_start == self.page_end:
            return f"p. {self.page_start}"
        return f"pp. {self.page_start}-{self.page_end}"

    def to_source(self, n: int) -> dict:
        """The JSON shape sent to the browser and saved with the answer."""
        return {
            "n": n,
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "filename": self.filename,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "snippet": self.content[:700],
        }


# --- Pure functions (easy to unit test) -----------------------------------------


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = 60) -> list[tuple[int, float]]:
    """Merge several ranked id lists. Each list contributes 1 / (k + rank) per item.

    RRF only uses ranks, so you never have to normalise cosine distances against keyword
    scores, which live on completely different scales. Items found by several searches rise.
    """
    scores: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] += 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = sqrt(sum(value * value for value in left))
    right_norm = sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def maximal_marginal_relevance(
    hits: list[Hit], top_k: int, lambda_mult: float = 0.7
) -> list[Hit]:
    """Select high-ranked passages while penalizing semantic similarity to selected passages."""
    if not 0.0 <= lambda_mult <= 1.0:
        raise ValueError("lambda_mult must be between 0 and 1")
    embeddings = []
    for hit in hits:
        if hit.embedding is None:
            raise ValueError("MMR requires an embedding for every hit")
        embeddings.append(hit.embedding)

    remaining = list(range(len(hits)))
    selected: list[int] = []
    while remaining and len(selected) < top_k:
        best_index = remaining[0]
        best_score = float("-inf")
        for index in remaining:
            relevance = 1.0 - index / max(len(hits), 1)
            redundancy = max(
                (_cosine_similarity(embeddings[index], embeddings[chosen]) for chosen in selected),
                default=0.0,
            )
            score = lambda_mult * relevance - (1.0 - lambda_mult) * redundancy
            if score > best_score:
                best_index, best_score = index, score
        selected.append(best_index)
        remaining.remove(best_index)
    return [hits[index] for index in selected]


_WORD = re.compile(r"[A-Za-z0-9]{2,}")
_ID = re.compile(r"\b[A-Za-z]{2,}-\d+\b")


def build_or_tsquery(question: str) -> str:
    """'What is the refund policy?' -> 'what | is | the | refund | policy' (stop words are dropped by Postgres).

    Using OR (instead of AND) means a chunk only needs to match *some* words, and ts_rank
    puts the chunks that match the most words first. Only [A-Za-z0-9] words survive, so the
    result is always safe to hand to to_tsquery().
    """
    seen: dict[str, None] = {}
    for word in _WORD.findall(question.lower()):
        seen.setdefault(word)
    return " | ".join(seen)


# --- Database searches -------------------------------------------------------------


def _scoped(stmt, user_id: int, document_ids: Optional[list[int]]):
    stmt = stmt.where(Chunk.user_id == user_id)
    if document_ids:
        stmt = stmt.where(Chunk.document_id.in_(document_ids))
    return stmt


def vector_search(db: Session, user_id: int, query_vec: list[float], limit: int, document_ids=None) -> list[int]:
    stmt = select(Chunk.id).order_by(Chunk.embedding.cosine_distance(query_vec)).limit(limit)
    return list(db.scalars(_scoped(stmt, user_id, document_ids)))


def keyword_search(db: Session, user_id: int, question: str, limit: int, document_ids=None) -> list[int]:
    query = build_or_tsquery(question)
    if not query:
        return []
    tsquery = func.to_tsquery(literal_column("'english'"), query)
    stmt = (
        select(Chunk.id)
        .where(Chunk.tsv.op("@@")(tsquery))
        .order_by(func.ts_rank(Chunk.tsv, tsquery).desc())
        .limit(limit)
    )
    return list(db.scalars(_scoped(stmt, user_id, document_ids)))


def exact_id_search(db: Session, user_id: int, question: str, limit: int, document_ids=None) -> list[int]:
    """Chunks that literally contain an ID mentioned in the question."""
    found: list[int] = []
    for code in _ID.findall(question):
        stmt = select(Chunk.id).where(Chunk.content.ilike(f"%{code}%")).order_by(Chunk.id).limit(limit)
        found += db.scalars(_scoped(stmt, user_id, document_ids))
    return list(dict.fromkeys(found))


def _load_hits(
    db: Session, scored_ids: list[tuple[int, float]], include_embeddings: bool = False
) -> list[Hit]:
    if not scored_ids:
        return []
    columns = [
        Chunk.id, Chunk.document_id, Document.filename, Chunk.page_start, Chunk.page_end, Chunk.content
    ]
    if include_embeddings:
        columns.append(Chunk.embedding)
    rows = db.execute(
        select(*columns)
        .join(Document, Document.id == Chunk.document_id)
        .where(Chunk.id.in_([chunk_id for chunk_id, _ in scored_ids]))
    ).all()
    by_id = {row.id: row for row in rows}
    return [
        Hit(
            row.id,
            row.document_id,
            row.filename,
            row.page_start,
            row.page_end,
            row.content,
            score,
            embedding=list(row.embedding) if include_embeddings else None,
        )
        for chunk_id, score in scored_ids
        if (row := by_id.get(chunk_id)) is not None
    ]


# --- The one function the API calls --------------------------------------------------


def retrieve(
    db: Session,
    user_id: int,
    question: str,
    *,
    document_ids: Optional[list[int]] = None,
    mode: str = "hybrid",  # "vector" | "keyword" | "hybrid"
    top_k: Optional[int] = None,
    rerank: Optional[bool] = None,
    mmr: Optional[bool] = None,
) -> list[Hit]:
    top_k = top_k or settings.top_k
    use_rerank = settings.reranker_enabled if rerank is None else rerank
    use_mmr = settings.mmr_enabled if mmr is None else mmr
    pool = max(settings.rerank_candidates, top_k) if use_rerank or use_mmr else top_k

    rankings: list[list[int]] = []
    if mode in ("vector", "hybrid"):
        query_vec = get_embedder().embed_query(question)
        rankings.append(vector_search(db, user_id, query_vec, settings.candidate_k, document_ids))
    if mode in ("keyword", "hybrid"):
        rankings.append(keyword_search(db, user_id, question, settings.candidate_k, document_ids))

    fused = reciprocal_rank_fusion(rankings, settings.rrf_k)[:pool]
    hits = _load_hits(db, fused, include_embeddings=use_mmr)

    if use_rerank and hits:
        from .reranker import rerank as cross_encode

        rerank_top_k = len(hits) if use_mmr else top_k
        hits = cross_encode(question, hits, rerank_top_k)
    if use_mmr and hits:
        hits = maximal_marginal_relevance(hits, top_k, settings.mmr_lambda)

    # Exact ID matches go first, so the reranker cannot push them out.
    if mode != "vector":
        exact = exact_id_search(db, user_id, question, top_k, document_ids)
        if exact:
            first = _load_hits(db, [(chunk_id, 1.0) for chunk_id in exact])
            for h in first:
                h.exact_match = True
            seen = {h.chunk_id for h in first}
            hits = first + [h for h in hits if h.chunk_id not in seen]
    return hits[:top_k]


def filter_relevant(hits: list[Hit]) -> list[Hit]:
    """Drop weak passages. Exact ID matches and unscored hits (reranker off) are kept."""
    return [
        h for h in hits
        if h.exact_match or h.rerank_score is None or h.rerank_score >= settings.min_rerank_score
    ]
