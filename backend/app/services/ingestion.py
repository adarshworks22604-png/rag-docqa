"""The ingestion pipeline, run in the background after an upload.

    queued -> processing -> ready
                         or failed (with a readable error message)

FastAPI's BackgroundTasks is enough for learning. Its limits: jobs are lost if the server
restarts and cannot be retried. When you outgrow it, move `ingest_document` to Celery, RQ or
Arq; the function itself does not need to change."""
import logging
import threading
import time

from sqlalchemy import delete, update

from ..config import settings
from ..db import SessionLocal
from ..models import Chunk, Document
from .chunking import chunk_pages
from .embeddings import get_embedder
from .parsing import ParseError, parse_file

log = logging.getLogger("ingestion")

# Embedding is CPU-heavy; don't let ten simultaneous uploads fight over the same cores.
_slots = threading.Semaphore(settings.ingest_concurrency)


def ingest_document(document_id: int) -> None:
    with SessionLocal() as db:
        doc = db.get(Document, document_id)
        if doc is None:
            return
        try:
            with _slots:
                doc.status, doc.error = "processing", None
                db.commit()

                started = time.perf_counter()
                pages = parse_file(doc.stored_path, doc.filename)
                parsed = time.perf_counter()

                chunks = chunk_pages(pages, settings.chunk_tokens, settings.chunk_overlap_tokens)
                if not chunks:
                    raise ParseError("No readable text was found in this file.")
                chunked = time.perf_counter()

                vectors = get_embedder().embed_documents([c.text for c in chunks])
                embedded = time.perf_counter()

                db.execute(delete(Chunk).where(Chunk.document_id == doc.id))  # makes re-ingest safe
                db.add_all(
                    Chunk(
                        document_id=doc.id,
                        user_id=doc.user_id,
                        chunk_index=c.index,
                        page_start=c.page_start,
                        page_end=c.page_end,
                        content=c.text,
                        token_count=c.token_count,
                        embedding=vec,
                    )
                    for c, vec in zip(chunks, vectors)
                )
                doc.status, doc.num_pages, doc.num_chunks = "ready", len(pages), len(chunks)
                db.commit()

                log.info(
                    "ingested %s: %d pages, %d chunks | parse %.2fs, chunk %.2fs, embed %.2fs, store %.2fs",
                    doc.filename,
                    len(pages),
                    len(chunks),
                    parsed - started,
                    chunked - parsed,
                    embedded - chunked,
                    time.perf_counter() - embedded,
                )
        except Exception as exc:
            log.exception("ingestion failed for document %s", document_id)
            db.rollback()
            doc = db.get(Document, document_id)
            if doc is not None:
                message = str(exc) if isinstance(exc, ParseError) else "Processing failed. Check the server log."
                doc.status, doc.error = "failed", message[:500]
                db.commit()


def mark_interrupted_documents() -> None:
    """Called at startup: background jobs die with the server, so don't leave documents 'processing' forever."""
    with SessionLocal() as db:
        db.execute(
            update(Document)
            .where(Document.status.in_(["queued", "processing"]))
            .values(status="failed", error="Processing was interrupted by a server restart. Delete the file and upload it again.")
        )
        db.commit()
