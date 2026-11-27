"""
Database bootstrap: SQLAlchemy engine, session factory, and declarative base.

This module owns the connection lifecycle. All ORM models import `Base`
from here, and all services obtain sessions via `get_session()` /
`session_scope()` rather than constructing engines themselves.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from config.settings import settings


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""
    pass


# `check_same_thread=False` is required for SQLite when the pipeline
# polls on a background thread/scheduler while the main thread is idle.
engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False} if "sqlite" in settings.database_url else {},
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def init_db() -> None:
    """Create all tables if they do not already exist."""
    # Import models so they register themselves on Base.metadata before create_all.
    from models import ocr_record, error_log  # noqa: F401

    Base.metadata.create_all(bind=engine)


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """
    Provide a transactional scope around a series of operations.

    Usage:
        with session_scope() as session:
            session.add(obj)
    Commits on success, rolls back on exception, always closes the session.
    """
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
