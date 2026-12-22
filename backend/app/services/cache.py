"""Semantic answer cache in Redis. Any Redis failure is logged and treated as a miss."""
import hashlib
import json
import logging
import re
from functools import lru_cache
from math import sqrt
from typing import Optional

import redis

from ..config import settings

log = logging.getLogger("cache")


@lru_cache(maxsize=1)
def _redis() -> redis.Redis:
    return redis.Redis.from_url(
        settings.redis_url, decode_responses=True, socket_timeout=1, socket_connect_timeout=1
    )


def make_key(user_id: int, document_ids: list[int]) -> str:
    """One bucket per user, model and document set, so uploading or deleting a file starts fresh."""
    scope = f"{settings.llm_model}|{sorted(document_ids)}"
    return f"semcache:{user_id}:{hashlib.sha256(scope.encode()).hexdigest()[:16]}"


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = sqrt(sum(x * x for x in a)) * sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def _numbers(text: str) -> list[str]:
    # "page 3" and "page 4" embed almost identically, so numbers must match exactly.
    return sorted(re.findall(r"\d+", text))


def lookup(key: str, query: str, vector: list[float]) -> Optional[dict]:
    if not settings.cache_enabled:
        return None
    try:
        best, best_score = None, 0.0
        for raw in _redis().lrange(key, 0, -1):
            entry = json.loads(raw)
            if _numbers(entry["query"]) != _numbers(query):
                continue
            score = _cosine(vector, entry["vector"])
            if score > best_score:
                best, best_score = entry, score
        if best is None or best_score <= settings.cache_similarity:
            log.info("cache MISS (best similarity %.3f)", best_score)
            return None
        log.info("cache HIT (similarity %.3f) for %r", best_score, best["query"])
        return best
    except redis.RedisError as exc:
        log.warning("cache unavailable: %s", exc)
        return None


def store(key: str, query: str, vector: list[float], result: dict, sources: list[dict]) -> None:
    if not settings.cache_enabled:
        return
    entry = {"query": query, "vector": [float(v) for v in vector], "result": result, "sources": sources}
    try:
        pipe = _redis().pipeline()
        pipe.lpush(key, json.dumps(entry))
        pipe.ltrim(key, 0, settings.cache_max_entries - 1)
        pipe.expire(key, settings.cache_ttl_seconds)
        pipe.execute()
    except redis.RedisError as exc:
        log.warning("cache unavailable: %s", exc)