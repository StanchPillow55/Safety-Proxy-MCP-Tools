"""Simple migrations helper: create tables.

This is intentionally minimal. For production use Alembic.
"""

from proxy.db import engine
from proxy.models import Base


def migrate():
    Base.metadata.create_all(bind=engine)


if __name__ == "__main__":
    migrate()
    print("migrations applied")
