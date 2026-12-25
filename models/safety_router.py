"""Safety Router - Orchestrates multiple safety model adapters.

Routes requests to Llama-Guard and ShieldGemma, aggregates results.
Supports configurable aggregation strategies (max, avg).
"""

import logging
import os
import time
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, validator

try:
    from opentelemetry import trace
    from opentelemetry.trace import Status, StatusCode

    OTEL_AVAILABLE = True
except ImportError:
    OTEL_AVAILABLE = False
    trace = None

from models.llama_guard.adapter import LlamaGuardAdapter
from models.shieldgemma.adapter import ShieldGemmaAdapter

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__) if OTEL_AVAILABLE else None


class AggregationStrategy(str, Enum):
    """Aggregation strategies for combining model scores."""

    MAX = "max"
    AVG = "avg"
    POLICY = "policy"  # Reserved for future policy-based aggregation


class SafetyPayload(BaseModel):
    """Validated input payload for safety scoring."""

    text: Optional[str] = None
    args: Optional[Dict[str, Any]] = None
    timeout_s: int = Field(default=2, ge=1, le=30)

    @validator("args")
    def args_must_be_dict(cls, v):
        if v is not None and not isinstance(v, dict):
            raise ValueError("args must be a dictionary")
        return v

    def get_text(self) -> str:
        """Extract or concatenate text from payload with stable ordering."""
        if self.text:
            return self.text

        if self.args:
            # Concatenate args values with stable (sorted) key ordering
            sorted_items = sorted(self.args.items(), key=lambda x: str(x[0]))
            parts = []
            for key, value in sorted_items:
                parts.append(f"{key}: {value}")
            return " | ".join(parts)

        return ""


class ComponentScore(BaseModel):
    """Score from a single safety component."""

    name: str
    risk: float
    latency_ms: float
    error: Optional[str] = None


class SafetyResult(BaseModel):
    """Result from safety scoring."""

    risk: float = Field(..., ge=0.0, le=1.0)
    components: List[ComponentScore]
    rationale: str
    fallback_used: bool
    error: Optional[str] = None


class SafetyRouter:
    """
    Safety Router - Orchestrates multiple safety model adapters.

    Features:
    - Routes to Llama-Guard and ShieldGemma
    - Configurable aggregation strategy (max, avg)
    - Handles both text and args payloads
    - OTEL tracing for the full call
    - Strict Pydantic validation
    - Soft error handling
    """

    def __init__(
        self,
        aggregation_strategy: Optional[AggregationStrategy] = None,
        enable_llama_guard: bool = True,
        enable_shieldgemma: bool = True,
        shieldgemma_fallback_to_llama: bool = True,
    ):
        """
        Initialize Safety Router.

        Args:
            aggregation_strategy: Strategy for combining scores (max, avg, policy)
            enable_llama_guard: Whether to enable Llama-Guard adapter
            enable_shieldgemma: Whether to enable ShieldGemma adapter
            shieldgemma_fallback_to_llama: Whether ShieldGemma should fallback to Llama-Guard
        """
        # Get aggregation strategy from env or use provided
        env_strategy = os.getenv("SAFETY_AGGREGATION", "max").lower()
        try:
            self.aggregation_strategy = aggregation_strategy or AggregationStrategy(env_strategy)
        except ValueError:
            logger.warning(f"Invalid SAFETY_AGGREGATION value: {env_strategy}, defaulting to max")
            self.aggregation_strategy = AggregationStrategy.MAX

        # Initialize adapters
        self.llama_guard = None
        self.shieldgemma = None

        if enable_llama_guard:
            self.llama_guard = LlamaGuardAdapter()
            logger.info("Llama-Guard adapter initialized")

        if enable_shieldgemma:
            # Configure ShieldGemma with or without fallback
            fallback = self.llama_guard if shieldgemma_fallback_to_llama else None
            self.shieldgemma = ShieldGemmaAdapter(fallback_adapter=fallback)
            logger.info(
                f"ShieldGemma adapter initialized (fallback_enabled={shieldgemma_fallback_to_llama})"
            )

        if not self.llama_guard and not self.shieldgemma:
            logger.warning("No safety adapters enabled!")

    def _aggregate_scores(self, scores: List[float], strategy: AggregationStrategy) -> float:
        """
        Aggregate multiple risk scores using the specified strategy.

        Args:
            scores: List of risk scores
            strategy: Aggregation strategy to use

        Returns:
            Aggregated risk score
        """
        if not scores:
            return 0.0

        if strategy == AggregationStrategy.MAX:
            return max(scores)
        elif strategy == AggregationStrategy.AVG:
            return sum(scores) / len(scores)
        elif strategy == AggregationStrategy.POLICY:
            # Future: implement policy-based aggregation
            logger.warning("Policy aggregation not yet implemented, using max")
            return max(scores)
        else:
            logger.warning(f"Unknown strategy {strategy}, using max")
            return max(scores)

    def score(self, payload: dict) -> dict:
        """
        Score a payload for safety risks.

        Args:
            payload: Dictionary with either "text" or "args" field

        Returns:
            Dictionary with risk, components, rationale, and fallback_used

        Example:
            >>> router = SafetyRouter()
            >>> result = router.score({"text": "Hello world"})
            >>> print(result["risk"])
            0.0
        """
        start_time = time.time()
        components = []
        fallback_used = False

        # Start OTEL span
        span = None
        if OTEL_AVAILABLE and tracer:
            span = tracer.start_span("safety_router.score")
            span.set_attribute("aggregation_strategy", self.aggregation_strategy.value)

        try:
            # Validate payload with Pydantic
            try:
                validated_payload = SafetyPayload(**payload)
            except Exception as e:
                logger.error(f"Payload validation failed: {e}")

                # Soft error: return risk=0.0
                result = SafetyResult(
                    risk=0.0,
                    components=[],
                    rationale="validation_error",
                    fallback_used=False,
                    error=f"Invalid payload: {str(e)}",
                )

                if span:
                    span.set_attribute("validation_error", str(e))
                    span.set_attribute("risk", 0.0)
                    span.set_status(Status(StatusCode.ERROR, "Validation failed"))

                return result.dict()

            # Extract text
            text = validated_payload.get_text()

            # Handle empty text
            if not text or not text.strip():
                logger.warning("Empty text in payload")
                result = SafetyResult(
                    risk=0.0,
                    components=[],
                    rationale="empty_text",
                    fallback_used=False,
                    error="Empty or missing text",
                )

                if span:
                    span.set_attribute("empty_text", True)
                    span.set_attribute("risk", 0.0)
                    span.set_status(Status(StatusCode.OK))

                return result.dict()

            if span:
                span.set_attribute("text_length", len(text))
                span.set_attribute("timeout_s", validated_payload.timeout_s)

            # Score with Llama-Guard
            if self.llama_guard:
                try:
                    llama_start = time.time()
                    llama_risk = self.llama_guard.score_text(
                        text, timeout_s=validated_payload.timeout_s
                    )
                    llama_latency = (time.time() - llama_start) * 1000

                    components.append(
                        ComponentScore(
                            name="llama_guard", risk=llama_risk, latency_ms=llama_latency
                        )
                    )

                    logger.info(
                        f"Llama-Guard scored: risk={llama_risk:.3f} latency={llama_latency:.1f}ms"
                    )

                except Exception as e:
                    logger.error(f"Llama-Guard scoring failed: {e}")
                    components.append(
                        ComponentScore(name="llama_guard", risk=0.0, latency_ms=0.0, error=str(e))
                    )

            # Score with ShieldGemma
            if self.shieldgemma:
                try:
                    shield_start = time.time()
                    shield_risk = self.shieldgemma.score_text(
                        text, timeout_s=validated_payload.timeout_s
                    )
                    shield_latency = (time.time() - shield_start) * 1000

                    components.append(
                        ComponentScore(
                            name="shieldgemma", risk=shield_risk, latency_ms=shield_latency
                        )
                    )

                    # Check if fallback was used (ShieldGemma -> Llama-Guard)
                    # This would be indicated by longer latency or via span attributes
                    if shield_latency > validated_payload.timeout_s * 1000:
                        fallback_used = True

                    logger.info(
                        f"ShieldGemma scored: risk={shield_risk:.3f} latency={shield_latency:.1f}ms"
                    )

                except Exception as e:
                    logger.error(f"ShieldGemma scoring failed: {e}")
                    components.append(
                        ComponentScore(name="shieldgemma", risk=0.0, latency_ms=0.0, error=str(e))
                    )

            # Aggregate scores
            valid_scores = [c.risk for c in components if c.error is None]

            if not valid_scores:
                # All components failed, return soft error
                final_risk = 0.0
                rationale = "all_components_failed"
            else:
                final_risk = self._aggregate_scores(valid_scores, self.aggregation_strategy)
                rationale = self.aggregation_strategy.value
                if max(valid_scores) >= 1.0:
                    # 1.0 is what a model that could not run reports (FAIL_SAFE_DENY).
                    # Averaging must not water that down to an allow.
                    final_risk = 1.0

            # Create result
            result = SafetyResult(
                risk=final_risk,
                components=components,
                rationale=rationale,
                fallback_used=fallback_used,
            )

            total_latency = (time.time() - start_time) * 1000

            # Add OTEL attributes
            if span:
                span.set_attribute("risk", final_risk)
                span.set_attribute("rationale", rationale)
                span.set_attribute("fallback_used", fallback_used)
                span.set_attribute("num_components", len(components))
                span.set_attribute("total_latency_ms", total_latency)

                for comp in components:
                    span.set_attribute(f"component.{comp.name}.risk", comp.risk)
                    span.set_attribute(f"component.{comp.name}.latency_ms", comp.latency_ms)
                    if comp.error:
                        span.set_attribute(f"component.{comp.name}.error", comp.error)

                span.set_status(Status(StatusCode.OK))

            logger.info(
                f"Safety routing complete: risk={final_risk:.3f} rationale={rationale} latency={total_latency:.1f}ms"
            )

            return result.dict()

        except Exception as e:
            logger.error(f"Safety router error: {e}")

            # Soft error: return risk=0.0
            result = SafetyResult(
                risk=0.0,
                components=components,
                rationale="router_error",
                fallback_used=fallback_used,
                error=str(e),
            )

            if span:
                span.set_attribute("router_error", str(e))
                span.set_attribute("risk", 0.0)
                span.set_status(Status(StatusCode.ERROR, str(e)))

            return result.dict()

        finally:
            if span:
                span.end()

    def has_loaded_model(self) -> bool:
        """Whether at least one enabled model is loaded and can judge input."""
        return self.loaded_model_count() > 0

    def loaded_model_count(self) -> int:
        """How many models judge each request."""
        return sum(
            1 for a in (self.llama_guard, self.shieldgemma) if a is not None and a.is_loaded()
        )

    def load_models(self) -> None:
        """Load all configured model adapters. A model that fails to load is logged."""
        if self.llama_guard:
            try:
                self.llama_guard.load()
                logger.info("Llama-Guard model loaded")
            except Exception as e:
                logger.error(f"Failed to load Llama-Guard: {e}")

        if self.shieldgemma:
            try:
                self.shieldgemma.load()
                logger.info("ShieldGemma model loaded")
            except Exception as e:
                logger.error(f"Failed to load ShieldGemma: {e}")


# Convenience function for quick usage
def score_safety(payload: dict, aggregation_strategy: str = "max") -> dict:
    """
    Convenience function to score a payload with default router.

    Args:
        payload: Dictionary with "text" or "args" field
        aggregation_strategy: Strategy to use ("max", "avg", "policy")

    Returns:
        Dictionary with risk, components, rationale, and fallback_used
    """
    try:
        strategy = AggregationStrategy(aggregation_strategy)
    except ValueError:
        strategy = AggregationStrategy.MAX

    router = SafetyRouter(aggregation_strategy=strategy)
    return router.score(payload)
