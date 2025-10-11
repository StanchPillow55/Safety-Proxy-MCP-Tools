import os
import tempfile
from proxy.decision_engine import evaluate_request
from proxy.db import init_db, engine
from proxy.models import Decision


def test_decision_dsl_denies(tmp_path, monkeypatch):
    # ensure fresh sqlite for test
    dbfile = tmp_path / "decisions_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{dbfile}")
    init_db()

    class Ctx:
        def __init__(self):
            self.agent_id = "agent-x"
            self.tool = "tool-a"
            self.op = "create"

    payload = type("P", (), {"context": Ctx(), "input": {"text": "ssn 123-45-6789"}})()
    res = evaluate_request(payload)
    assert res["allow"] is False
    assert any("DSL" in r or "pii" in r for r in res["rules_hit"]) or res["rationale"]
