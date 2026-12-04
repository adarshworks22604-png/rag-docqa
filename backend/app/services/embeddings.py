"""Text -> vector. Everything else in the app talks to `get_embedder()` only.

To use a hosted embedding API (OpenAI, Cohere, ...) add a class with the same two methods,
return it from `get_embedder()`, and set EMBEDDING_DIM to that model's size.
"""
import hashlib
import math
import re
from functools import lru_cache
from typing import Protocol

from ..config import settings


class Embedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedEmbedder:
    """Runs a small open-source model locally on CPU. The first run downloads it (~130 MB)."""

    def __init__(self, model_name: str, expected_dim: int):
        from fastembed import TextEmbedding

        self.model = TextEmbedding(model_name=model_name)
        actual_dim = len(next(iter(self.model.embed(["dimension check"]))))
        if actual_dim != expected_dim:
            raise RuntimeError(
                f"{model_name} produces {actual_dim}-dimensional vectors but EMBEDDING_DIM={expected_dim}. "
                "Fix EMBEDDING_DIM in backend/.env (and recreate the chunks table if it already exists)."
            )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self.model.embed(texts, batch_size=32)]

    def embed_query(self, text: str) -> list[float]:
        # BGE models use a different prefix for queries than for passages; query_embed adds it.
        return next(iter(self.model.query_embed(text))).tolist()


class HashEmbedder:
    """Bag-of-words hashed into a fixed-size vector. No download, deterministic, NOT semantic.

    Only meant for unit tests and quick demos; real quality needs a real model.
    """

    def __init__(self, dim: int):
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for token in re.findall(r"\w+", text.lower()):
            slot = int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dim
            vec[slot] += 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    if settings.embedding_backend == "hash":
        return HashEmbedder(settings.embedding_dim)
    return FastEmbedEmbedder(settings.embedding_model, settings.embedding_dim)
