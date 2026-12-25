"""Test database imports."""

import pytest


def test_psycopg2_import():
    """Test that psycopg2 can be imported."""
    try:
        import psycopg2

        assert psycopg2 is not None
    except ImportError as e:
        pytest.fail(f"Failed to import psycopg2: {e}")


def test_sqlalchemy_import():
    """Test that SQLAlchemy can be imported."""
    try:
        import sqlalchemy

        assert sqlalchemy is not None
    except ImportError as e:
        pytest.fail(f"Failed to import sqlalchemy: {e}")


def test_db_module_import():
    """Test that proxy.db module can be imported."""
    try:
        from proxy import db

        assert db is not None
    except ImportError as e:
        pytest.fail(f"Failed to import proxy.db: {e}")


def test_migrations_create_the_schema_the_models_use(tmp_path):
    """A column missing from the migrations makes every audit write fail."""
    import os
    import subprocess
    import sys

    from sqlalchemy import create_engine, inspect

    from proxy.models import Decision

    url = f"sqlite:///{tmp_path}/migrated.db"
    env = {**os.environ, "DATABASE_URL": url}
    for command in (["upgrade", "head"], ["downgrade", "001"], ["upgrade", "head"]):
        subprocess.run([sys.executable, "-m", "alembic", *command], env=env, check=True)

    inspector = inspect(create_engine(url))
    columns = {c["name"] for c in inspector.get_columns("decisions")}
    indexes = {i["name"] for i in inspector.get_indexes("decisions")}
    assert columns == {c.name for c in Decision.__table__.columns}
    assert indexes == {i.name for i in Decision.__table__.indexes}
