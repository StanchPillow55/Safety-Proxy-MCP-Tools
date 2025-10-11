# app/decision_engine.py
from typing import Any, Dict
from datetime import datetime

from proxy.dsl import dsl_evaluate
from proxy.opa_client import opa_allow
from proxy.models import Decision as DecisionModel, Base
from proxy.db import SessionLocal, engine
from proxy.slack import SlackNotifier


def evaluate_request(payload: Any) -> Dict[str, Any]:
    ctx = payload.context.model_dump() if hasattr(payload.context, "model_dump") else payload["context"]
    data = payload.input if hasattr(payload, "input") else payload["input"]

    # Evaluate independent systems
    dsl_res = dsl_evaluate(ctx, data)
    opa_allowed = opa_allow({"context": ctx, "input": data})

    # Model scoring placeholder (no heavy model): risk score 0-100
    # In real system call model service; here we use a heuristic
    model_score = 0
    if isinstance(data, dict) and data.get("sensitive", False):
        model_score = 90

    # Combiner: deny if any deny: OPA deny OR DSL deny OR model high-risk
    reasons = []
    rules_hit = []

    if dsl_res.get("deny", False):
        reasons.append("DSL:deny")
        rules_hit.extend(dsl_res.get("rules_hit", []))

    if opa_allowed is False:
        reasons.append("OPA:deny")

    if model_score >= 80:
        reasons.append("MODEL:high_risk")

    allow = len(reasons) == 0

    # Tie-break: prefer explicit deny rationale ordering OPA > DSL > MODEL
    rationale = []
    if "OPA:deny" in reasons:
        rationale.append("OPA:deny")
    if "DSL:deny" in reasons:
        rationale.append("DSL:deny")
    if "MODEL:high_risk" in reasons:
        rationale.append("MODEL:high_risk")
    if not rationale:
        rationale.append("ALLOW:all_checks_passed")

    # Persist decision record
    trace_id = None
    try:
        from proxy.db import get_session
        db = get_session()
        rec = DecisionModel(
            ts=datetime.utcnow(),
            agent_id=ctx.get("agent_id") if isinstance(ctx, dict) else None,
            tool=ctx.get("tool") if isinstance(ctx, dict) else None,
            op=ctx.get("op") if isinstance(ctx, dict) else None,
            allow=1 if allow else 0,
            rules_hit=rules_hit,
            scores={"model": model_score},
            latency_ms=0,
            trace_id=trace_id,
            policy_sha=None,
        )
        db.add(rec)
        db.commit()
    except Exception:
        # DB is best-effort; don't block decision
        pass
    finally:
        try:
            db.close()
        except Exception:
            pass

    # Slack alert on deny with high severity rule (e.g., MODEL:high_risk or PII)
    try:
        if not allow and ("MODEL:high_risk" in rationale or any(r.lower().find("pii") >= 0 for r in rules_hit)):
            notifier = SlackNotifier()
            notifier.notify(f"ALERT: deny for agent={ctx.get('agent_id')} reasons={rationale} rules={rules_hit}")
    except Exception:
        pass

    return {
        "allow": allow,
        "rationale": rationale,
        "rules_hit": rules_hit,
        "scores": {"model": model_score},
    }
