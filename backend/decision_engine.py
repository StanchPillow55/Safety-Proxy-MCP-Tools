# app/decision_engine.py
from typing import Any
from backend.dsl import dsl_evaluate
from backend.opa_client import opa_allow

def evaluate_request(payload: Any) -> dict:
    ctx = payload.context.model_dump() if hasattr(payload.context, "model_dump") else payload["context"]
    data = payload.input if hasattr(payload, "input") else payload["input"]

    dsl_res = dsl_evaluate(ctx, data)
    opa_res = opa_allow({"context": ctx, "input": data})

    # Base pipeline: deny if either denies; here DSL never denies and OPA returns true
    deny = dsl_res.get("deny", False) or (opa_res is False)
    rationale = []
    if dsl_res.get("deny", False):
        rationale.append("DSL:deny")
    if opa_res is False:
        rationale.append("OPA:deny")
    if not rationale:
        rationale.append("All checks passed")

    return {
        "allow": not deny,
        "rationale": rationale,
        "rules_hit": dsl_res.get("rules_hit", []),
    }
