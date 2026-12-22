"""All tunable settings live here. Override any of them in backend/.env (see .env.example)."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Database -----------------------------------------------------------
    database_url: str = "postgresql+psycopg://rag:rag@localhost:5432/ragdb"

    # --- Auth ---------------------------------------------------------------
    jwt_secret: str = "change-me-in-production-use-a-long-random-string"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 24

    # --- File storage -------------------------------------------------------
    storage_dir: str = "storage"
    max_upload_mb: int = 20
    ingest_concurrency: int = 2  # how many documents may be embedded at the same time

    # --- Chunking (tokens are estimated from word counts, ~0.75 words/token) ---
    chunk_tokens: int = 500
    chunk_overlap_tokens: int = 80

    # --- Embeddings ---------------------------------------------------------
    embedding_backend: str = "fastembed"  # "fastembed" (real) or "hash" (fast fake, tests only)
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384  # must match the model; changing it means recreating the chunks table

    # --- Retrieval ----------------------------------------------------------
    top_k: int = 4  # passages sent to the LLM
    candidate_k: int = 20  # candidates fetched per search before fusion
    rerank_candidates: int = 15  # fused results passed to the reranker
    rrf_k: int = 60  # Reciprocal Rank Fusion constant
    mmr_enabled: bool = False  # off so the reranker decides the final order
    mmr_lambda: float = 0.7  # relevance/diversity balance; 1.0 means relevance only
    reranker_enabled: bool = True
    reranker_model: str = "BAAI/bge-reranker-v2-m3"

    # Raw ms-marco-MiniLM score; passages below this are dropped. Tune with your eval set.
    min_rerank_score: float = -4.0

    # --- Semantic cache (Redis) ---------------------------------------------
    cache_enabled: bool = True
    redis_url: str = "redis://localhost:6379/0"
    cache_similarity: float = 0.95
    cache_ttl_seconds: int = 3600
    cache_max_entries: int = 200  # per user and document set

    # --- LLM (any OpenAI-compatible chat API) ---------------------------------
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "llama-3.3-70b-versatile"
    llm_temperature: float = 0.1
    history_messages: int = 6  # previous chat messages included in the prompt

    # --- CORS ---------------------------------------------------------------
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()