"""Circuit breaker wrapper for safety model adapters.

Wraps model adapters with circuit breaker protection:
- Fail-safe deny on circuit open
- Automatic failure tracking
- OTEL integration
"""

import logging
from typing import Dict, Optional

from models import SafetyModelAdapter, SafetyScore
from proxy.circuits import CircuitBreakerError, get_circuit, get_fail_safe_risk_score

logger = logging.getLogger(__name__)


class CircuitProtectedAdapter(SafetyModelAdapter):
    """Wrapper that adds circuit breaker protection to a model adapter.

    When the circuit is open, returns fail-safe deny score (1.0) instead of
    calling the underlying model.
    """

    def __init__(self, adapter: SafetyModelAdapter, circuit_name: Optional[str] = None):
        """Initialize circuit-protected adapter.

        Args:
            adapter: Underlying model adapter to protect
            circuit_name: Name for the circuit (defaults to adapter model_name)
        """
        # Don't call super().__init__ to avoid duplicate initialization
        self.adapter = adapter
        self.model_name = adapter.model_name
        self.timeout_ms = adapter.timeout_ms

        # Circuit breaker
        self.circuit_name = circuit_name or f"model_{adapter.model_name}"
        self.circuit = get_circuit(self.circuit_name)

        logger.info(
            f"Circuit-protected adapter initialized: {self.model_name} "
            f"(circuit: {self.circuit_name})"
        )

    def load(self) -> None:
        """Load the underlying model."""
        self.adapter.load()

    def is_loaded(self) -> bool:
        """Check if underlying model is loaded."""
        return self.adapter.is_loaded()

    def score_text(self, text: str, timeout_s: int = 2) -> float:
        """Score text with circuit breaker protection.

        Args:
            text: Text to score
            timeout_s: Timeout in seconds

        Returns:
            float: Risk score (0.0-1.0), or fail-safe score if circuit open
        """
        try:
            with self.circuit.protect():
                return self.adapter.score_text(text, timeout_s)
        except CircuitBreakerError as e:
            # Circuit is open, return fail-safe deny score
            fail_safe_score = get_fail_safe_risk_score(self.circuit.config)
            logger.warning(
                f"Circuit '{self.circuit_name}' open, returning fail-safe score: "
                f"{fail_safe_score} (rationale: {e.rationale})"
            )
            return fail_safe_score
        except Exception as e:
            # Other errors will be tracked by circuit breaker
            logger.error(f"Model {self.model_name} failed: {e}")
            raise

    def score_tool_call(self, tool: str, args: Dict) -> SafetyScore:
        """Score tool call with circuit breaker protection.

        Args:
            tool: Tool name
            args: Tool arguments

        Returns:
            SafetyScore: Risk score or fail-safe deny if circuit open
        """
        try:
            with self.circuit.protect():
                return self.adapter.score_tool_call(tool, args)
        except CircuitBreakerError as e:
            # Circuit is open, return fail-safe deny
            fail_safe_score = get_fail_safe_risk_score(self.circuit.config)
            logger.warning(
                f"Circuit '{self.circuit_name}' open, returning fail-safe score: "
                f"{fail_safe_score} (rationale: {e.rationale})"
            )
            return SafetyScore(
                risk_score=fail_safe_score,
                error=f"Circuit breaker open: {e.rationale}",
                category="circuit_open",
                confidence=1.0,
            )
        except Exception as e:
            # Other errors will be tracked by circuit breaker
            logger.error(f"Model {self.model_name} failed: {e}")
            raise


def wrap_with_circuit_breaker(
    adapter: SafetyModelAdapter, circuit_name: Optional[str] = None
) -> CircuitProtectedAdapter:
    """Wrap a model adapter with circuit breaker protection.

    Args:
        adapter: Model adapter to wrap
        circuit_name: Optional circuit name (defaults to model name)

    Returns:
        CircuitProtectedAdapter: Wrapped adapter with circuit breaker

    Example:
        adapter = LlamaGuardAdapter()
        protected = wrap_with_circuit_breaker(adapter)
        score = protected.score_text("test")  # Protected by circuit breaker
    """
    return CircuitProtectedAdapter(adapter, circuit_name)
