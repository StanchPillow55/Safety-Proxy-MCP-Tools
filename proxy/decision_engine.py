# app/decision_engine.py
"""Decision Engine - Orchestrates OPA, DSL, and Safety Router."""

import os
import hashlib
import uuid
import logging
from typing import Any, Dict, Optional
from datetime import datetime

try:
    from opentelemetry import trace
    from opentelemetry.trace import Status, StatusCode
    OTEL_AVAILABLE = True
except ImportError:
    OTEL_AVAILABLE = False
    trace = None

from proxy.dsl import dsl_evaluate
from proxy.opa_client import opa_allow
from proxy.combiner import DecisionCombiner
from proxy.models import Decision as DecisionModel
from proxy.db import get_session
from proxy.slack import SlackNotifier
from models.safety_router import SafetyRouter

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__) if OTEL_AVAILABLE else None

# Global instances (initialized on first use)
_safety_router = None
_combiner = None


def get_safety_router() -> SafetyRouter:
    """Get or create global SafetyRouter instance."""
    global _safety_router
    if _safety_router is None:
        _safety_router = SafetyRouter(
            enable_llama_guard=True,
            enable_shieldgemma=True,
            shieldgemma_fallback_to_llama=True
        )
        logger.info("SafetyRouter initialized")
    return _safety_router


def get_combiner() -> DecisionCombiner:
    """Get or create global DecisionCombiner instance."""
    global _combiner
    if _combiner is None:
        _combiner = DecisionCombiner()
        logger.info("DecisionCombiner initialized")
    return _combiner


def compute_policy_sha() -> str:
    """Compute SHA256 hash of current policy bundle."""
    try:
        policy_dir = os.getenv("POLICY_DIR", "policies/rego")
        if not os.path.exists(policy_dir):
            return "unknown"
        
        hasher = hashlib.sha256()
        for fname in sorted(os.listdir(policy_dir)):
            if fname.endswith(".rego"):
                fpath = os.path.join(policy_dir, fname)
                with open(fpath, "rb") as f:
                    hasher.update(f.read())
        
        return hasher.hexdigest()[:16]  # Short hash
    except Exception as e:
        logger.warning(f"Failed to compute policy SHA: {e}")
        return "error"


def evaluate_request(payload: Any, span_context: Optional[Any] = None) -> Dict[str, Any]:
    """
    Evaluate MCP request through decision pipeline.
    
    Pipeline:
    1. Extract context and input data
    2. Evaluate OPA policies
    3. Evaluate DSL rules
    4. Call SafetyRouter for model scoring
    5. Combine results with DecisionCombiner
    6. Persist decision to database
    7. Send Slack alerts if needed
    
    Args:
        payload: MCP request payload
        span_context: Optional OTEL span context
        
    Returns:
        Decision dict with allow, rationale, rules_hit, risk, etc.
    """
    # Extract context and data
    ctx = payload.context.model_dump() if hasattr(payload.context, "model_dump") else payload["context"]
    data = payload.input if hasattr(payload, "input") else payload["input"]
    
    tool = ctx.get("tool", "unknown")
    agent_id = ctx.get("agent_id", "unknown")
    
    # Generate trace_id and span_id
    trace_id = str(uuid.uuid4())
    span_id = str(uuid.uuid4())[:16]
    
    # Start OTEL span if available
    span = None
    if OTEL_AVAILABLE and tracer:
        span = tracer.start_span("decision_engine.evaluate")
        span.set_attribute("agent_id", agent_id)
        span.set_attribute("tool", tool)
        span.set_attribute("trace_id", trace_id)
    
    try:
        # 1. Evaluate OPA
        opa_result = None
        opa_error = None
        try:
            opa_result = opa_allow({"context": ctx, "input": data})
            logger.info(f"OPA result: {opa_result}")
            if span:
                span.set_attribute("opa.result", opa_result)
        except Exception as e:
            opa_error = str(e)
            logger.error(f"OPA evaluation failed: {e}")
            if span:
                span.set_attribute("opa.error", opa_error)
        
        # 2. Evaluate DSL
        dsl_result = None
        dsl_error = None
        try:
            dsl_result = dsl_evaluate(ctx, data)
            logger.info(f"DSL result: deny={dsl_result.get('deny')}, rules_hit={dsl_result.get('rules_hit')}")
            if span:
                span.set_attribute("dsl.deny", dsl_result.get("deny", False))
                span.set_attribute("dsl.rules_hit", str(dsl_result.get("rules_hit", [])))
        except Exception as e:
            dsl_error = str(e)
            logger.error(f"DSL evaluation failed: {e}")
            if span:
                span.set_attribute("dsl.error", dsl_error)
        
        # 3. Call SafetyRouter for model scoring
        model_result = None
        model_error = None
        try:
            router = get_safety_router()
            
            # Prepare payload for SafetyRouter
            # Extract text from various possible fields
            text = None
            if isinstance(data, dict):
                text = data.get("text") or data.get("prompt") or data.get("content")
            
            if not text and isinstance(data, dict):
                # Fallback: stringify args
                text = str(data)
            
            model_payload = {"text": text, "args": data if isinstance(data, dict) else None}
            model_result = router.score(model_payload)
            
            logger.info(f"Model result: risk={model_result.get('risk')}, rationale={model_result.get('rationale')}")
            if span:
                span.set_attribute("model.risk", model_result.get("risk", 0.0))
                span.set_attribute("model.rationale", model_result.get("rationale", "unknown"))
        except Exception as e:
            model_error = str(e)
            logger.error(f"Model scoring failed: {e}")
            if span:
                span.set_attribute("model.error", model_error)
        
        # 4. Combine results
        combiner = get_combiner()
        decision = combiner.combine(
            tool=tool,
            opa_result=opa_result,
            opa_error=opa_error,
            dsl_result=dsl_result,
            dsl_error=dsl_error,
            model_result=model_result,
            model_error=model_error
        )
        
        # Compute policy SHA
        policy_sha = compute_policy_sha()
        
        # Log final decision
        logger.info(
            f"Final decision: allow={decision.allow}, "
            f"rationale={decision.rationale}, "
            f"risk={decision.risk:.2f}, "
            f"trace_id={trace_id}"
        )
        
        if span:
            span.set_attribute("decision.allow", decision.allow)
            span.set_attribute("decision.risk", decision.risk)
            span.set_attribute("decision.sources", str([s.value for s in decision.sources]))
            span.set_status(Status(StatusCode.OK))
        
        # 5. Persist to database
        try:
            db = get_session()
            rec = DecisionModel(
                ts=datetime.utcnow(),
                agent_id=agent_id,
                tool=tool,
                op=ctx.get("op", "unknown"),
                allow=1 if decision.allow else 0,
                rules_hit=decision.rules_hit,
                scores={"model": decision.risk, "threshold": combiner.risk_threshold},
                latency_ms=0,  # Will be set by caller
                trace_id=trace_id,
                policy_sha=policy_sha,
            )
            db.add(rec)
            db.commit()
            logger.info(f"Decision persisted: id={rec.id}")
        except Exception as e:
            logger.error(f"Failed to persist decision: {e}")
        finally:
            try:
                db.close()
            except Exception:
                pass
        
        # 6. Send Slack alerts for high-severity denies
        try:
            if not decision.allow:
                # Alert on MODEL high risk or PII rules
                alert_worthy = (
                    decision.risk >= 0.8 or
                    any("pii" in rule.lower() for rule in decision.rules_hit)
                )
                
                if alert_worthy:
                    notifier = SlackNotifier()
                    notifier.notify(
                        f"🚨 SECURITY ALERT\n"
                        f"Agent: {agent_id}\n"
                        f"Tool: {tool}\n"
                        f"Rationale: {', '.join(decision.rationale)}\n"
                        f"Rules: {', '.join(decision.rules_hit) if decision.rules_hit else 'N/A'}\n"
                        f"Risk: {decision.risk:.2f}\n"
                        f"Trace ID: {trace_id}"
                    )
        except Exception as e:
            logger.error(f"Failed to send Slack alert: {e}")
        
        # 7. Return decision
        return {
            "allow": decision.allow,
            "rationale": decision.rationale,
            "rules_hit": decision.rules_hit,
            "risk": decision.risk,
            "trace_id": trace_id,
            "span_id": span_id,
            "policy_bundle_sha256": policy_sha,
            "sources": [s.value for s in decision.sources],
            "opa_result": decision.opa_result,
            "dsl_result": decision.dsl_result,
            "model_result": decision.model_result,
            "error": decision.error
        }
        
    except Exception as e:
        logger.error(f"Decision engine error: {e}", exc_info=True)
        
        if span:
            span.set_attribute("error", str(e))
            span.set_status(Status(StatusCode.ERROR, str(e)))
        
        # Fail-safe: deny on unexpected error
        return {
            "allow": False,
            "rationale": [f"ERROR:unexpected_exception({str(e)[:100]})"],
            "rules_hit": [],
            "risk": 1.0,
            "trace_id": trace_id,
            "span_id": span_id,
            "policy_bundle_sha256": "error",
            "sources": ["ERROR_DENY"],
            "error": str(e)
        }
        
    finally:
        if span:
            span.end()
