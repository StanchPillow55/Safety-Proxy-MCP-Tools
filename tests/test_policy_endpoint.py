"""The sample envelopes used by the docs and by the policy release workflow."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from proxy.main import app

SAMPLES = Path(__file__).parent / "fixtures" / "sample_envelopes.json"


def test_only_the_benign_sample_is_allowed(monkeypatch):
    monkeypatch.setattr("proxy.decision_engine.opa_allow", lambda *a, **k: True)
    response = TestClient(app).post("/admin/policy/test", json=json.loads(SAMPLES.read_text()))
    body = response.json()
    assert body["success"] is True
    assert body["summary"]["denied"] == body["summary"]["total_envelopes"] - 1
