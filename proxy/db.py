import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from proxy.models import Base

# Initialize database
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./decisions.db")
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)

if DATABASE_URL.startswith("sqlite"):
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    """Initialize DB engine and create tables. Safe to call multiple times."""
    Base.metadata.create_all(bind=engine)


def get_session():
    """Return a new SQLAlchemy session."""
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
