import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from proxy.models import Base

_engine = None
_SessionLocal = None


def _ensure_engine():
    global _engine, _SessionLocal
    if _engine is None:
        DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./decisions.db")
        _engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_engine)
    return _engine, _SessionLocal


def init_db():
    """Initialize DB engine and create tables. Safe to call multiple times."""
    engine, _ = _ensure_engine()
    Base.metadata.create_all(bind=engine)


def get_session():
    """Return a new SQLAlchemy session (ensures engine is initialized)."""
    _, SessionLocal = _ensure_engine()
    return SessionLocal()


def get_database_url() -> str:
    """Return the DATABASE_URL used (resolves env var default)."""
    return os.getenv("DATABASE_URL", "sqlite:///./decisions.db")


def has_table(table_name: str) -> bool:
    """Return True if the given table exists in the configured database."""
    try:
        engine, _ = _ensure_engine()
        from sqlalchemy import inspect

        inspector = inspect(engine)
        return table_name in inspector.get_table_names()
    except Exception:
        return False
