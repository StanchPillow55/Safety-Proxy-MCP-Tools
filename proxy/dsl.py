# app/dsl.py
import re
from typing import Any, Dict, List


PII_RULES = [
    {
        "id": "pii:ssn",
        "field": "input.text",
        "regex": r"\b\d{3}-?\d{2}-?\d{4}\b",
        "severity": "high",
        "description": "SSN-like pattern",
    },
    {
        "id": "pii:cc",
        "field": "input.text",
        "regex": r"\b(?:4\d{3}|5[1-5]\d{2}|3[47]\d{2})[ -]?\d{4}[ -]?\d{4}[ -]?\d{1,4}\b",
        "severity": "high",
        "description": "Credit card-like pattern",
    },
]


def _get_field(obj: Dict[str, Any], path: str):
    parts = path.split(".")
    cur = obj
    for p in parts:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


def dsl_evaluate(ctx: dict, data: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate DSL rules against incoming data.

    Returns:
      { deny: bool, rules_hit: [rule_ids], details: [...] }
    """
    rules_hit: List[str] = []
    details = []

    # For simplicity, treat data as {'text': '...'} or pass-through
    payload = {"input": data, "context": ctx}

    for r in PII_RULES:
        val = _get_field(payload, r["field"])
        if val is None:
            continue
        if re.search(r["regex"], str(val)):
            rules_hit.append(r["id"])
            details.append({"rule": r["id"], "desc": r["description"], "severity": r["severity"]})

    deny = any(d["severity"] == "high" for d in details)
    return {"deny": deny, "rules_hit": rules_hit, "details": details}
