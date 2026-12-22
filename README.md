# DocQA: ask your documents (RAG starter)

A small but complete full-stack app for learning Retrieval-Augmented Generation. Users sign up,
upload PDF / Word / text files, and ask questions. Answers stream in word by word and every
claim carries a citation chip that opens the exact passage (and PDF page) it came from.

```
rag-docqa/
├── docker-compose.yml      Postgres with the pgvector extension
├── backend/                FastAPI + SQLAlchemy + pgvector   (Python)
└── frontend/               React + Vite                       (JavaScript)
```

## What it demonstrates

- Ingestion pipeline: upload, parse, chunk, embed, store, with a live status
  (queued, processing, ready, failed) and readable error messages
- Hybrid retrieval: pgvector similarity + Postgres full-text search, merged with Reciprocal Rank Fusion
- Optional cross-encoder reranking
- Grounded generation with citations and a "say you don't know" instruction
- Server-Sent Events streaming (sources first, then tokens)
- JWT auth with per-user data isolation (covered by tests)
- A retrieval evaluation script that compares vector, keyword, hybrid and reranked search

## How it works

```
UPLOAD                                              ASK
  file ─> parsing.py     text per page                question
       ─> chunking.py    overlapping chunks             ├─> embeddings.py ─> vector search ──┐
       ─> embeddings.py  vectors                        └─> keyword search (Postgres FTS) ───┤
       ─> chunks table (text + vector + tsvector)                                            v
                                                        reciprocal rank fusion ─> [reranker.py]
  runs as a background task (ingestion.py)                                         │
                                                                                    v
                                                   prompts.py + llm.py ─> streamed answer with [1] [2] citations
```

| Step     | File                                        | Idea to study                                  |
| -------- | ------------------------------------------- | ---------------------------------------------- |
| Parse    | `backend/app/services/parsing.py`           | Page numbers drive citations                   |
| Chunk    | `backend/app/services/chunking.py`          | Size, overlap, sentence boundaries             |
| Embed    | `backend/app/services/embeddings.py`        | One interface, swappable models                |
| Ingest   | `backend/app/services/ingestion.py`         | Background work, status, failure handling      |
| Retrieve | `backend/app/services/retrieval.py`         | Hybrid search and rank fusion                  |
| Rerank   | `backend/app/services/reranker.py`          | Cheap recall first, expensive precision second |
| Generate | `backend/app/services/prompts.py`, `llm.py` | Grounding prompt, streaming                    |
| Serve    | `backend/app/routers/chat.py`               | SSE, per-user scoping, saving partial answers  |
| Evaluate | `backend/eval/run_eval.py`                  | Measure before you optimise                    |

## Quick start

You need Python 3.10+, Node 18+, Docker (for the database), and an API key for any
OpenAI-compatible LLM provider (Groq and Gemini have free tiers; Ollama runs locally with no key).

### 1. Database

```bash
docker compose up -d db
```

No Docker? Create a free Postgres on Neon or Supabase (both support pgvector) and put its
connection string in `DATABASE_URL`, using the `postgresql+psycopg://` prefix.

### 2. Backend

```bash
cd backend
python -m venv .venv
# macOS / Linux:  source .venv/bin/activate
# Windows:        .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env          # Windows: copy .env.example .env
# open .env and set LLM_API_KEY (and LLM_BASE_URL / LLM_MODEL for your provider)

uvicorn app.main:app --reload
```

The first start downloads the embedding model (about 130 MB), so give it a minute. Interactive
API docs are at http://localhost:8000/docs.

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173, create an account, and upload a file. To try it immediately, upload
`backend/eval/sample_docs/northwind_handbook.txt` and ask "How soon are refunds paid out?".

## API

| Method and path                                                                                       | Purpose                                                                                                                                |
| ----------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| `POST /auth/register`, `POST /auth/login`                                                             | Returns a JWT. Send it as `Authorization: Bearer <token>`                                                                              |
| `GET /auth/me`                                                                                        | Current user                                                                                                                           |
| `POST /documents` (multipart `file`)                                                                  | Upload; returns immediately with status `queued`                                                                                       |
| `GET /documents`, `GET /documents/{id}`                                                               | List / poll status                                                                                                                     |
| `DELETE /documents/{id}`                                                                              | Removes the file and all its chunks                                                                                                    |
| `POST /chat/stream`                                                                                   | Body: `question`, optional `conversation_id`, optional `document_ids`. Streams SSE events: `meta`, `sources`, `token`, `done`, `error` |
| `GET /chat/conversations`, `GET /chat/conversations/{id}/messages`, `DELETE /chat/conversations/{id}` | Chat history                                                                                                                           |

## Configuration

Everything is in `backend/app/config.py` and can be overridden in `backend/.env`.

| Setting                                    | Default                | Effect                                                                                                                                    |
| ------------------------------------------ | ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `CHUNK_TOKENS`, `CHUNK_OVERLAP_TOKENS`     | 500, 80                | Chunk size and overlap (tokens are estimated from words)                                                                                  |
| `TOP_K`                                    | 5                      | Passages sent to the LLM                                                                                                                  |
| `CANDIDATE_K`                              | 20                     | Candidates per search before fusion, reranking, and MMR                                                                                |
| `RRF_K`                                    | 60                     | Fusion constant                                                                                                                      |
| `MMR_ENABLED`, `MMR_LAMBDA`                | true, 0.7              | Diversify retrieved passages; 1.0 favors relevance only                                                                              |
| `RERANKER_ENABLED`                         | false                  | Turn on cross-encoder reranking                                                                                                      |
| `EMBEDDING_MODEL`, `EMBEDDING_DIM`         | bge-small-en-v1.5, 384 | Changing the model usually changes the dimension. The `chunks` table must then be recreated (`docker compose down -v`, or drop the table) |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Groq                   | Any OpenAI-compatible provider. Model names change often, so check your provider's docs                                                   |
| `CORS_ORIGINS`                             | localhost + 127.0.0.1  | Comma-separated frontend origins allowed by the backend                                                                               |

## Tests and evaluation

```bash
cd backend
pytest                      # unit tests always run; API tests need the database from step 1
```

The tests use a fake hash-based embedder and a fake LLM, so they need no downloads or API keys.

To measure retrieval quality with your real embedding model:

1. Make chunks small enough that the comparison is meaningful: add `CHUNK_TOKENS=120` and
   `CHUNK_OVERLAP_TOKENS=20` to `.env`, restart the backend, and upload
   `eval/sample_docs/northwind_handbook.txt` in the app.
2. Run:

```bash
python -m eval.run_eval --email you@example.com --dataset eval/sample_eval.json --k 3
python -m eval.run_eval --email you@example.com --k 3 --with-rerank
```

You get hit rate, MRR and latency for vector, keyword, hybrid and hybrid + rerank. The sample
set is tiny; the real exercise is writing 30 to 50 questions for your own documents in the same
JSON format (`question`, `document`, `must_contain`). Change one thing, rerun, compare.

The grounded end-to-end suite uses the fictional FY2026 sales register in
`evals/fixtures/Vertex_Sales_Register_FY2026.pdf`. It ingests the PDF, exercises hybrid retrieval,
reranking, answer generation and grounding checks, then reports DeepEval faithfulness, answer
relevancy and contextual recall by category. It also checks semantic-cache paraphrase hits and
query-specificity misses:

```bash
docker compose up -d db
docker run --rm -d --name rag-docqa-redis -p 6379:6379 redis:7.4.2-alpine
python -m pip install -r evals/requirements.txt
DATABASE_URL=postgresql+psycopg://rag:rag@localhost:5433/ragdb \
REDIS_URL=redis://localhost:6379/0 \
pytest evals/test_rag.py
```

The suite needs the pgvector database, Redis, and `LLM_API_KEY` plus `DEEPEVAL_API_KEY`. GitHub
Actions runs it on pull requests and manually; the per-category score and cache reports are
uploaded as the `rag-evaluation-report` artifact.

## Learning roadmap

Work through these in order. Most are small changes you can measure with `run_eval`.

**Chunking** (`chunking.py`)

- Try 200, 500 and 900 token chunks and different overlaps. Which wins on your questions?
- Make chunks heading-aware so a section stays together, or index small chunks but send their
  larger parent section to the LLM (parent-child retrieval).

**Retrieval** (`retrieval.py`)

- Compare vector, keyword and hybrid. Find questions where each one fails and the other rescues it.
- Tune `RRF_K` and `CANDIDATE_K`. MMR is enabled by default to reduce near-duplicate passages; compare it with `python -m eval.run_eval --email you@example.com --with-mmr`.
- Rewrite follow-up questions ("what about the cost?") into standalone ones using the chat history
  before retrieving. Try multi-query and HyDE.
- Replace `ts_rank` with real BM25 (ParadeDB `pg_search`, or `rank_bm25` in Python).

**Reranking** (`reranker.py`)

- Set `RERANKER_ENABLED=true`, compare accuracy against added latency, and try a larger reranker model.

**Embeddings**

- Swap in `bge-base` or `bge-large`, or a hosted API. Compare quality, speed and index size.

**pgvector**

- Tune `hnsw.ef_search`. With a `user_id` filter, an approximate index can return fewer rows than
  asked for; read about `hnsw.iterative_scan` (pgvector 0.8+) and fix it.
- Compare the HNSW index against exact search at your data size, and try `halfvec` to halve storage.

**Generation** (`prompts.py`, `llm.py`)

- Reject answers that cite a number outside the provided sources.
- Add an answerability check so weak retrieval leads to "I couldn't find that" instead of a guess.
- Reorder passages (best ones first and last) and budget the context by tokens, not by count.

**Evaluation**

- Grow the dataset, add answer-level checks (LLM-as-judge for faithfulness), and try RAGAS.
- Log every question, retrieved chunk ids and thumbs up/down so real usage becomes test data.

**Ingestion**

- Add OCR for scanned PDFs, better PDF layout and table handling, and deduplication by file hash.
- Move `ingest_document` from `BackgroundTasks` to a real queue (Celery, RQ or Arq) with retries.

**Production**

- Alembic migrations, S3 for files, rate limiting, refresh tokens, HTTPS, and tracing.
- Prompt injection: documents are untrusted input. The system prompt already says to ignore
  instructions inside passages; test it with a malicious document.

## Known limitations (kept simple on purpose)

- Scanned PDFs have no text layer, so they fail with a clear message (no OCR).
- DOCX, TXT and MD files have no pages; citations for them show the filename only.
- Keyword search uses the English text-search configuration and only indexes `A-Z` and digits.
- Ingestion jobs are lost if the server restarts (they are marked failed on the next start).
- Tables are created with `create_all()` at startup; there are no migrations.

## Troubleshooting

- **`extension "vector" is not available`**: your Postgres does not have pgvector. Use the Docker
  image in `docker-compose.yml`, or Neon / Supabase.
- **`EMBEDDING_DIM` mismatch error**: the model's vector size differs from the setting. Fix the
  number, and recreate the `chunks` table if it already exists.
- **"The language model rejected the API key"**: check `LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL`.
- **Browser shows "Cannot reach the server"**: the backend is not running on port 8000, or
  `VITE_API_URL` (frontend) / `CORS_ORIGINS` (backend) point somewhere else.
