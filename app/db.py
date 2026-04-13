"""SQLAlchemy engine and session helpers."""

from contextlib import contextmanager
from functools import lru_cache
from typing import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    s = get_settings()
    return create_engine(
        s.database_url,
        pool_size=s.database_pool_size,
        max_overflow=s.database_max_overflow,
        pool_pre_ping=True,
    )


SessionLocal = sessionmaker(autocommit=False, autoflush=False)


def init_engine() -> None:
    SessionLocal.configure(bind=get_engine())


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    init_engine()
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_db_ready() -> bool:
    try:
        init_engine()
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def get_simulated_replication_lag_seconds() -> float:
    """Return demo metric for Grafana; in production use replica SQL or exporter."""
    init_engine()
    with get_engine().connect() as conn:
        row = conn.execute(
            text(
                "SELECT simulated_lag_seconds FROM sre_cluster_state WHERE id = 1"
            )
        ).fetchone()
        if row is None:
            return 0.0
        return float(row[0])
