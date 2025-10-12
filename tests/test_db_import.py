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
