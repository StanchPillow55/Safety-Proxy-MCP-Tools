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
