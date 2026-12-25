# app/decision_engine.py
"""Decision Engine - Orchestrates OPA, DSL, and Safety Router."""

import logging
import math
import os
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

try:
    from opentelemetry import trace
    from opentelemetry.trace import Status, StatusCode

    OTEL_AVAILABLE = True
except Exception:
    OTEL_AVAILABLE = False
    trace = None

from models.llama_guard.adapter import FAIL_SAFE_DENY
from models.safety_router import SafetyRouter
from proxy import metrics
from proxy.combiner import DecisionCombiner, DecisionSource
from proxy.db import get_session
from proxy.decision_writer import get_decision_writer
from proxy.dsl import dsl_evaluate
from proxy.models import Decision as DecisionModel
from proxy.opa_client import opa_allow
from proxy.otel import (
    add_span_event,
    enrich_span_with_agent_context,
    enrich_span_with_decision,
    enrich_span_with_model_score,
    enrich_span_with_policy_evaluation,
    set_span_error,
)
from proxy.policy_manager import get_policy_manager
from proxy.slack import SlackNotifier
from proxy.slack_alerter import get_slack_alerter
from proxy.tenancy import get_current_tenant

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__) if OTEL_AVAILABLE else None

# Global instances (initialized on first use)
_safety_router: Optional[SafetyRouter] = None
_combiner: Optional[DecisionCombiner] = None


def _env_flag(name: str, default: str) -> bool:
    return os.getenv(name, default).lower() == "true"


def _model_timeout_s() -> int:
    """MODEL_TIMEOUT_MS as whole seconds, within the 1-30 s the adapters accept."""
    return min(30, max(1, math.ceil(int(os.getenv("MODEL_TIMEOUT_MS", "5000")) / 1000)))


def load_models_if_configured() -> None:
    """Load the safety models at startup if LOAD_MODELS_ON_STARTUP=true, and say what is missing."""
    router = get_safety_router()
    if _env_flag("LOAD_MODELS_ON_STARTUP", "false"):
        router.load_models()
    if not router.has_loaded_model():
        if FAIL_SAFE_DENY:
            logger.error(
                "No safety model is loaded, so every request will be denied. Set "
                "LOAD_MODELS_ON_STARTUP=true to load them, or FAIL_SAFE_DENY=false to run on "
                "policies alone (development only)."
            )
        else:
            logger.warning(
                "FAIL_SAFE_DENY=false and no safety model is loaded: policies alone decide"
            )


def get_safety_router() -> SafetyRouter:
    """Get or create global SafetyRouter instance."""
    global _safety_router
    if _safety_router is None:
        _safety_router = SafetyRouter(
            enable_llama_guard=_env_flag("LLAMA_GUARD_ENABLED", "true"),
            enable_shieldgemma=_env_flag("SHIELDGEMMA_ENABLED", "true"),
            shieldgemma_fallback_to_llama=True,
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
    """Get SHA256 hash of current policy bundle from PolicyManager.

    Returns the full 64-character SHA256 hash for cryptographic verification.
    """
    try:
        policy_manager = get_policy_manager()
        bundle_hash = policy_manager.get_bundle_hash()
        return bundle_hash
    except Exception as e:
        logger.warning(f"Failed to get policy bundle hash: {e}")
        return "unknown"


def _text_to_score(data: Any) -> str:
    """Everything the caller sent, so nothing can hide beside a harmless `text` field."""
    if isinstance(data, dict):
        if len(data) == 1:
            only = next(iter(data.items()))
            if only[0] in ("text", "prompt", "content") and isinstance(only[1], str):
                return only[1]
        return str(data)
    return "" if data is None else str(data)


def _is_unscored(result: Dict[str, Any]) -> bool:
    """True if any model that should have judged the input did not. Empty input has nothing to judge."""
    if result.get("rationale") == "empty_text":
        return False
    return (
        bool(result.get("error"))
        or result.get("rationale") == "all_components_failed"
        or any(c.get("error") for c in result.get("components", []))
    )


def _track_metrics(decision, dsl_result, model_result, latencies_ms: Dict[str, float]) -> None:
    """Report which checks ran, how long they took and what they found to Prometheus."""
    opa = "error" if decision.opa_result is None else "allow" if decision.opa_result else "deny"
    dsl = "error" if dsl_result is None else "deny" if dsl_result.get("deny") else "allow"
    for policy_type, result in (("opa", opa), ("dsl", dsl)):
        if policy_type in latencies_ms:
            metrics.track_policy_evaluation(policy_type, result, latencies_ms[policy_type] / 1000)
    for rule in decision.rules_hit:
        metrics.track_policy_hit("dsl", rule, "deny")
    for component in _judged_components(model_result):
        name, error = component["name"], component.get("error")
        if error:
            kind = "timeout" if "timeout" in error.lower() else "inference_error"
            metrics.track_model_error(name, kind)
        metrics.track_model_inference(
            name,
            "error" if error else "success",
            component["latency_ms"] / 1000,
            None if error else component["risk"],
        )


def _judged_components(model_result: Optional[Dict[str, Any]]) -> list:
    """The per-model results, or none when no model is loaded and the scores mean nothing."""
    components = (model_result or {}).get("components")
    return components if components and get_safety_router().has_loaded_model() else []


@metrics.requests_in_flight.track_inprogress()
def evaluate_request(payload: Any, span_context: Optional[Any] = None) -> Dict[str, Any]:
    """Evaluate MCP request through the decision pipeline.

    Returns a dictionary with keys: allow, rationale, rules_hit, risk, trace_id, span_id,
    policy_bundle_sha256, sources, opa_result, dsl_result, model_result, error, error_message
    """
    # Extract context and data safely
    if hasattr(payload, "context"):
        raw_ctx = payload.context
        if hasattr(raw_ctx, "model_dump"):
            ctx = raw_ctx.model_dump()
        elif isinstance(raw_ctx, dict):
            ctx = dict(raw_ctx)
        else:
            ctx = {
                "agent_id": getattr(raw_ctx, "agent_id", "unknown"),
                "tool": getattr(raw_ctx, "tool", "unknown"),
                "op": getattr(raw_ctx, "op", "unknown"),
                "rules": getattr(raw_ctx, "rules", {}),
            }
    elif isinstance(payload, dict):
        ctx = payload.get("context", payload)
    else:
        ctx = {}

    if hasattr(payload, "input"):
        data = payload.input
    elif isinstance(payload, dict):
        data = payload.get("input", payload.get("args", {}))
    else:
        data = {}

    tool = ctx.get("tool", "unknown")
    agent_id = ctx.get("agent_id", "unknown")

    # Generate trace and span ids
    trace_id = str(uuid.uuid4())
    span_id = str(uuid.uuid4())[:16]
    start_time = datetime.utcnow()

    # Start OTEL span if available
    span = None
    if OTEL_AVAILABLE and tracer:
        span = tracer.start_span("decision_engine.evaluate")
        # Enrich span with agent context for incident reconstruction
        enrich_span_with_agent_context(
            span,
            agent_id=agent_id,
            tool=tool,
            operation=ctx.get("op", "unknown"),
            request_id=payload.request_id if hasattr(payload, "request_id") else None,
        )
        span.set_attribute("trace_id", trace_id)
        span.set_attribute("span_id", span_id)
        span.set_attribute("agent_id", agent_id)
        span.set_attribute("tool", tool)
        span.set_attribute("op", ctx.get("op", "unknown"))
        add_span_event(span, "decision_evaluation_started")

    try:
        # 1. Evaluate OPA (if enabled)
        opa_enabled = os.getenv("OPA_ENABLED", "true").lower() == "true"
        opa_result = None
        opa_error = None
        opa_start = datetime.utcnow()
        if opa_enabled:
            try:
                add_span_event(span, "opa_evaluation_started")
                opa_result = opa_allow({"context": ctx, "input": data})
                opa_latency_ms = (datetime.utcnow() - opa_start).total_seconds() * 1000
                logger.info(f"OPA result: {opa_result}")
                if span:
                    enrich_span_with_policy_evaluation(
                        span,
                        policy_type="opa",
                        result=opa_result,
                        latency_ms=opa_latency_ms,
                    )
                    add_span_event(span, "opa_evaluation_completed", {"result": opa_result})
            except Exception as e:
                opa_error = str(e)
                opa_latency_ms = (datetime.utcnow() - opa_start).total_seconds() * 1000
                logger.error(f"OPA evaluation failed: {e}")
                if span:
                    enrich_span_with_policy_evaluation(
                        span,
                        policy_type="opa",
                        result=False,
                        latency_ms=opa_latency_ms,
                        error=opa_error,
                    )
                    set_span_error(span, e, "opa")
        else:
            logger.debug("OPA evaluation skipped (OPA_ENABLED=false)")

        # 2. Evaluate DSL
        dsl_result = None
        dsl_error = None
        dsl_start = datetime.utcnow()
        try:
            add_span_event(span, "dsl_evaluation_started")
            dsl_result = dsl_evaluate(ctx, data)
            dsl_latency_ms = (datetime.utcnow() - dsl_start).total_seconds() * 1000
            logger.info(
                f"DSL result: deny={dsl_result.get('deny')}, rules_hit={dsl_result.get('rules_hit')}"
            )
            if span:
                enrich_span_with_policy_evaluation(
                    span,
                    policy_type="dsl",
                    result=not dsl_result.get("deny", False),
                    latency_ms=dsl_latency_ms,
                    rules_hit=dsl_result.get("rules_hit", []),
                )
                add_span_event(
                    span,
                    "dsl_evaluation_completed",
                    {
                        "deny": dsl_result.get("deny", False),
                        "rules_hit_count": len(dsl_result.get("rules_hit", [])),
                    },
                )
        except Exception as e:
            dsl_error = str(e)
            dsl_latency_ms = (datetime.utcnow() - dsl_start).total_seconds() * 1000
            logger.error(f"DSL evaluation failed: {e}")
            if span:
                enrich_span_with_policy_evaluation(
                    span,
                    policy_type="dsl",
                    result=False,
                    latency_ms=dsl_latency_ms,
                    error=dsl_error,
                )
                set_span_error(span, e, "dsl")

        # 3. Call SafetyRouter for model scoring
        model_result = None
        model_error = None
        model_start = datetime.utcnow()
        try:
            add_span_event(span, "model_scoring_started")
            router = get_safety_router()

            model_result = router.score(
                {"text": _text_to_score(data), "timeout_s": _model_timeout_s()}
            )
            if _is_unscored(model_result):
                # The router reports its own failures as risk 0.0. Nothing judged this request, so deny it.
                logger.error("Input could not be scored, denying")
                model_result = {**model_result, "risk": 1.0, "rationale": "unscored_input"}
            elif (
                model_result.get("risk", 0.0) >= 1.0
                or (FAIL_SAFE_DENY and model_result.get("rationale") == "empty_text")
            ) and router.has_loaded_model() is False:
                logger.error(
                    "No safety model is loaded, denying (FAIL_SAFE_DENY=false allows running "
                    "on policies alone)"
                )
                model_result = {**model_result, "risk": 1.0, "rationale": "no_model_loaded"}
            model_latency_ms = (datetime.utcnow() - model_start).total_seconds() * 1000

            logger.info(
                f"Model result: risk={model_result.get('risk')}, rationale={model_result.get('rationale')}"
            )
            if span:
                # Add individual model scores
                for model_name in ["llama_guard", "shieldgemma"]:
                    if model_name in model_result.get("details", {}):
                        model_details = model_result["details"][model_name]
                        enrich_span_with_model_score(
                            span,
                            model_name=model_name,
                            risk_score=model_details.get("risk_score", 0.0),
                            category=model_details.get("category"),
                            latency_ms=model_details.get("latency_ms"),
                            error=model_details.get("error"),
                        )
                # Add aggregated model result
                span.set_attribute("model.risk", model_result.get("risk", 0.0))
                span.set_attribute("model.rationale", model_result.get("rationale", "unknown"))
                span.set_attribute("model.latency_ms", model_latency_ms)
                add_span_event(
                    span,
                    "model_scoring_completed",
                    {
                        "risk": model_result.get("risk", 0.0),
                    },
                )
        except Exception as e:
            model_error = str(e)
            # Nothing judged this request, so deny it like any other unscored input
            model_result = {"risk": 1.0, "rationale": "unscored_input", "error": model_error}
            model_latency_ms = (datetime.utcnow() - model_start).total_seconds() * 1000
            logger.error(f"Model scoring failed: {e}")
            if span:
                span.set_attribute("model.error", model_error)
                span.set_attribute("model.latency_ms", model_latency_ms)
                set_span_error(span, e, "model")

        # 4. Combine results
        combiner = get_combiner()
        decision = combiner.combine(
            tool=tool,
            opa_result=opa_result,
            opa_error=opa_error,
            dsl_result=dsl_result,
            dsl_error=dsl_error,
            model_result=model_result,
            model_error=model_error,
        )

        # Compute policy SHA
        policy_sha = compute_policy_sha()

        if get_policy_manager().signature_rejected():
            decision.allow = False
            decision.rationale = [r for r in decision.rationale if not r.startswith("ALLOW:")]
            decision.rationale.append("ERROR:policy_signature_invalid")
            decision.sources = [s for s in decision.sources if s != DecisionSource.ALLOW]
            decision.sources.append(DecisionSource.ERROR_DENY)
            logger.error(
                "Policy files do not match their signature, denying "
                "(re-sign them, or set ENABLE_SIGNATURE_VERIFICATION=false)"
            )

        logger.info(
            f"Final decision: allow={decision.allow}, rationale={decision.rationale}, risk={decision.risk:.2f}, trace_id={trace_id}"
        )

        # Enrich span with complete decision context for incident reconstruction
        if span:
            enrich_span_with_decision(
                span,
                allow=decision.allow,
                rationale=decision.rationale,
                risk=decision.risk,
                rules_hit=decision.rules_hit,
                policy_bundle_sha256=policy_sha,
                sources=[s.value for s in decision.sources],
            )
            add_span_event(
                span,
                "decision_completed",
                {
                    "allow": decision.allow,
                    "risk": decision.risk,
                    "rationale_count": len(decision.rationale),
                    "rules_hit_count": len(decision.rules_hit),
                },
            )
            total_latency_ms = (datetime.utcnow() - start_time).total_seconds() * 1000
            span.set_attribute("decision.latency_ms", total_latency_ms)
            span.set_status(Status(StatusCode.OK))

        latencies_ms = {"dsl": dsl_latency_ms}
        if opa_enabled:
            latencies_ms["opa"] = opa_latency_ms
        _track_metrics(decision, dsl_result, model_result, latencies_ms)

        # 5. Persist to database
        scores = {"model": decision.risk, "threshold": combiner.risk_threshold}
        for component in _judged_components(model_result):
            if not component.get("error"):
                scores[component["name"]] = component["risk"]
        try:
            tenant = get_current_tenant()
            tenant_id = tenant.tenant_id if tenant else "default"
            elapsed_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
            try:
                writer = get_decision_writer()
                writer.write_decision(
                    agent_id=agent_id,
                    tool=tool,
                    op=ctx.get("op", "unknown"),
                    allow=decision.allow,
                    rules_hit=decision.rules_hit,
                    scores=scores,
                    latency_ms=elapsed_ms,
                    tenant_id=tenant_id,
                    trace_id=trace_id,
                    span_id=span_id,
                    policy_sha=policy_sha,
                )
            except Exception:
                db = get_session()
                rec = DecisionModel(
                    ts=datetime.utcnow(),
                    agent_id=agent_id,
                    tool=tool,
                    op=ctx.get("op", "unknown"),
                    allow=1 if decision.allow else 0,
                    rules_hit=decision.rules_hit,
                    scores=scores,
                    latency_ms=elapsed_ms,
                    tenant_id=tenant_id,
                    trace_id=trace_id,
                    policy_sha=policy_sha,
                )
                db.add(rec)
                db.commit()
                db.close()
        except Exception as e:
            logger.error(f"Failed to persist decision: {e}")

        # 6. Send Slack alerts for high-severity denies
        try:
            if not decision.allow:
                alert_worthy = decision.risk >= 0.8 or any(
                    "pii" in rule.lower() for rule in decision.rules_hit
                )

                if alert_worthy:
                    try:
                        alerter = get_slack_alerter()
                        alerter.alert(
                            agent_id=agent_id,
                            tool=tool,
                            op=ctx.get("op", "unknown"),
                            rules_hit=decision.rules_hit,
                            risk_score=decision.risk,
                            trace_id=trace_id,
                            span_id=span_id,
                        )
                    except Exception:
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

        # 7. Build return payload
        error_flag = False
        if decision.error:
            error_flag = True
        if decision.opa_result is False:
            error_flag = True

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
            "error": error_flag,
            "error_message": decision.error,
        }

    except Exception as e:
        logger.error(f"Decision engine error: {e}", exc_info=True)

        if span:
            span.set_attribute("error", str(e))
            span.set_status(Status(StatusCode.ERROR, str(e)))

        return {
            "allow": False,
            "rationale": [f"ERROR:unexpected_exception({str(e)[:100]})"],
            "rules_hit": [],
            "risk": 1.0,
            "trace_id": trace_id,
            "span_id": span_id,
            "policy_bundle_sha256": "error",
            "sources": ["ERROR_DENY"],
            "error": True,
            "error_message": str(e),
        }

    finally:
        if span:
            try:
                span.end()
            except Exception:
                pass
