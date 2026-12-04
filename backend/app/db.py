"""Database engine and session helpers.

We use plain SQLAlchemy (sync) to keep the code easy to follow. Tables are created at
startup with create_all(); for a real product you would switch to Alembic migrations.
"""
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency: one session per request."""
    with SessionLocal() as db:
        yield db


def init_db() -> None:
    """Enable pgvector and create all tables and indexes (idempotent)."""
    from . import models  # noqa: F401  (registers the tables on Base.metadata)

    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)
