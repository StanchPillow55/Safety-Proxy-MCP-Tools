"""Every query in the Grafana dashboards and alerts runs against the migrated database."""

import json
import os
from pathlib import Path

import pytest
import yaml
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.getenv("DATABASE_URL", "").startswith("postgresql"),
        reason="needs PostgreSQL in DATABASE_URL",
    ),
]

INFRA = Path(__file__).parents[2] / "infra"


def queries():
    for path in sorted(INFRA.glob("grafana/dashboards/*.json")):
        for panel in json.loads(path.read_text())["panels"]:
            for target in panel["targets"]:
                yield pytest.param(target["rawSql"], id=panel["title"])
    rules = yaml.safe_load((INFRA / "grafana-provisioning/alerting/slo-alerts.yaml").read_text())
    for rule in rules["groups"][0]["rules"]:
        yield pytest.param(rule["data"][0]["model"]["rawSql"], id=rule["uid"])


@pytest.fixture(scope="module")
def connection():
    command.upgrade(Config("alembic.ini"), "head")
    with create_engine(os.environ["DATABASE_URL"]).connect() as conn:
        # Rolled back at the end
        conn.execute(
            text(
                "INSERT INTO decisions (ts, tenant_id, agent_id, tool, op, allow, rules_hit, scores, latency_ms)"
                " VALUES (now() at time zone 'utc', 'default', 'a', 'read_file', 'read', false,"
                """ '["x:y", "z"]', '{"model": 0.9, "llama_guard": 0.9}', 12)"""
            )
        )
        yield conn


@pytest.mark.parametrize("sql", queries())
def test_query_finds_the_decision(connection, sql):
    sql = sql.replace("$__timeFilter(timestamp)", "timestamp > now() - interval '1 hour'")
    rows = connection.exec_driver_sql(sql).fetchall()
    assert rows
    assert any(value is not None for value in rows[0])
