import pytest
from proxy.dsl import dsl_evaluate


def test_dsl_no_pii():
    ctx = {"agent_id": "a1"}
    data = {"text": "Hello world"}
    res = dsl_evaluate(ctx, data)
    assert res["deny"] is False
    assert res["rules_hit"] == []


def test_dsl_ssn_detected():
    ctx = {"agent_id": "a1"}
    data = {"text": "My ssn is 123-45-6789"}
    res = dsl_evaluate(ctx, data)
    assert res["deny"] is True
    assert "pii:ssn" in res["rules_hit"]
