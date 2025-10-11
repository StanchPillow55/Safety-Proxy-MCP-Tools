# app/dsl.py
from typing import Any

def dsl_evaluate(ctx: dict, data: dict[str, Any]) -> dict[str, Any]:
    # Stub: no local denies in the base run
    return {"deny": False, "rules_hit": []}
