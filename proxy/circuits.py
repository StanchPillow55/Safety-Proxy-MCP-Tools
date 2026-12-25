"""Circuit breaker implementation for model calls and OPA.

Implements circuit breaker pattern with fail-safe deny on trip:
- CLOSED: Normal operation, requests pass through
- OPEN: Too many failures, requests fail fast with safe deny
- HALF_OPEN: Testing if service recovered

Features:
- Configurable failure threshold and timeout
- Fail-safe deny on circuit open (returns high risk score)
- OTEL tracing integration
- Thread-safe state management
"""

import logging
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from threading import Lock
from typing import Any, Callable, Dict, Optional, TypeVar

try:
    from opentelemetry import trace
    from opentelemetry.trace import Status, StatusCode

    OTEL_AVAILABLE = True
except ImportError:
    OTEL_AVAILABLE = False
    trace = None

from proxy import metrics

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__) if OTEL_AVAILABLE else None

T = TypeVar("T")


class CircuitState(str, Enum):
    """Circuit breaker states."""

    CLOSED = "closed"  # Normal operation
    OPEN = "open"  # Too many failures, fail fast
    HALF_OPEN = "half_open"  # Testing recovery


@dataclass
class CircuitBreakerConfig:
    """Configuration for circuit breaker."""

    failure_threshold: int = 5  # Number of failures before opening
    success_threshold: int = 2  # Number of successes in half-open before closing
    timeout_seconds: float = 60.0  # Time to wait before trying half-open
    fail_safe_deny: bool = True  # Return deny (1.0) when circuit open


class CircuitBreakerError(Exception):
    """Raised when circuit breaker is open."""

    def __init__(self, circuit_name: str, rationale: str):
        self.circuit_name = circuit_name
        self.rationale = rationale
        super().__init__(f"Circuit breaker '{circuit_name}' is open: {rationale}")


class CircuitBreaker:
    """Circuit breaker for protecting services with fail-safe behavior.

    Thread-safe implementation of circuit breaker pattern.
    When open, returns fail-safe deny response instead of propagating errors.
    """

    def __init__(self, name: str, config: Optional[CircuitBreakerConfig] = None):
        """Initialize circuit breaker.

        Args:
            name: Name of the circuit (e.g., "opa", "llama_guard")
            config: Circuit breaker configuration
        """
        self.name = name
        self.config = config or CircuitBreakerConfig()

        # State management
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time: Optional[float] = None
        self.lock = Lock()

        logger.info(
            f"Circuit breaker '{name}' initialized: "
            f"failure_threshold={self.config.failure_threshold}, "
            f"timeout={self.config.timeout_seconds}s, "
            f"fail_safe_deny={self.config.fail_safe_deny}"
        )

    def _transition_to_open(self) -> None:
        """Transition circuit to OPEN state."""
        self.state = CircuitState.OPEN
        self.last_failure_time = time.time()
        metrics.update_circuit_breaker_state(self.name, 1)
        metrics.track_circuit_breaker_trip(self.name, "failure_threshold")
        logger.warning(f"Circuit breaker '{self.name}' opened after {self.failure_count} failures")

    def _transition_to_half_open(self) -> None:
        """Transition circuit to HALF_OPEN state."""
        self.state = CircuitState.HALF_OPEN
        self.success_count = 0
        metrics.update_circuit_breaker_state(self.name, 2)
        logger.info(f"Circuit breaker '{self.name}' half-open, testing recovery")

    def _transition_to_closed(self) -> None:
        """Transition circuit to CLOSED state."""
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.success_count = 0
        metrics.update_circuit_breaker_state(self.name, 0)
        logger.info(f"Circuit breaker '{self.name}' closed, service recovered")

    def _should_attempt_reset(self) -> bool:
        """Check if enough time has passed to attempt reset."""
        if self.last_failure_time is None:
            return False

        elapsed = time.time() - self.last_failure_time
        return elapsed >= self.config.timeout_seconds

    def record_success(self) -> None:
        """Record a successful call."""
        with self.lock:
            if self.state == CircuitState.HALF_OPEN:
                self.success_count += 1
                logger.debug(
                    f"Circuit '{self.name}' success in half-open: {self.success_count}/{self.config.success_threshold}"
                )

                if self.success_count >= self.config.success_threshold:
                    self._transition_to_closed()
            elif self.state == CircuitState.CLOSED:
                # Reset failure count on success
                self.failure_count = 0

    def record_failure(self) -> None:
        """Record a failed call."""
        with self.lock:
            if self.state == CircuitState.HALF_OPEN:
                # Failure in half-open, immediately reopen
                logger.warning(f"Circuit '{self.name}' failed in half-open, reopening")
                self._transition_to_open()
            elif self.state == CircuitState.CLOSED:
                self.failure_count += 1
                logger.debug(
                    f"Circuit '{self.name}' failure: {self.failure_count}/{self.config.failure_threshold}"
                )

                if self.failure_count >= self.config.failure_threshold:
                    self._transition_to_open()

    def get_state(self) -> CircuitState:
        """Get current circuit state (thread-safe)."""
        with self.lock:
            # Check if we should transition from OPEN to HALF_OPEN
            if self.state == CircuitState.OPEN and self._should_attempt_reset():
                self._transition_to_half_open()

            return self.state

    def is_open(self) -> bool:
        """Check if circuit is open."""
        return self.get_state() == CircuitState.OPEN

    def get_metrics(self) -> Dict[str, Any]:
        """Get current circuit breaker metrics."""
        with self.lock:
            return {
                "name": self.name,
                "state": self.state.value,
                "failure_count": self.failure_count,
                "success_count": self.success_count,
                "last_failure_time": self.last_failure_time,
                "config": {
                    "failure_threshold": self.config.failure_threshold,
                    "success_threshold": self.config.success_threshold,
                    "timeout_seconds": self.config.timeout_seconds,
                    "fail_safe_deny": self.config.fail_safe_deny,
                },
            }

    @contextmanager
    def protect(self):
        """Context manager for protecting a call with circuit breaker.

        Usage:
            with circuit.protect():
                result = call_service()

        Raises:
            CircuitBreakerError: If circuit is open
        """
        state = self.get_state()

        # Start OTEL span
        span = None
        if OTEL_AVAILABLE and tracer:
            span = tracer.start_span(f"circuit_breaker.{self.name}")
            span.set_attribute("circuit.name", self.name)
            span.set_attribute("circuit.state", state.value)
            span.set_attribute("circuit.failure_count", self.failure_count)

        # Check if circuit is open (fail fast)
        if state == CircuitState.OPEN:
            rationale = f"Circuit breaker open after {self.failure_count} failures"
            logger.warning(f"Circuit '{self.name}' is open, failing fast")

            if span:
                span.set_attribute("circuit.open", True)
                span.set_attribute("circuit.fail_safe_deny", self.config.fail_safe_deny)
                span.set_status(Status(StatusCode.ERROR, "Circuit open"))
                span.end()

            raise CircuitBreakerError(self.name, rationale)

        # Attempt the call
        try:
            yield
            self.record_success()

            if span:
                span.set_attribute("circuit.success", True)
                span.set_status(Status(StatusCode.OK))

        except Exception as e:
            self.record_failure()

            if span:
                span.set_attribute("circuit.failure", True)
                span.set_attribute("circuit.error", str(e))
                span.set_status(Status(StatusCode.ERROR, str(e)))

            raise

        finally:
            if span:
                span.end()

    def call(self, func: Callable[[], T], fail_safe_value: Optional[T] = None) -> T:
        """Call a function with circuit breaker protection.

        Args:
            func: Function to call
            fail_safe_value: Value to return if circuit is open (optional)

        Returns:
            Result from func, or fail_safe_value if circuit open

        Raises:
            CircuitBreakerError: If circuit is open and no fail_safe_value provided
            Exception: Any exception from func
        """
        try:
            with self.protect():
                return func()
        except CircuitBreakerError:
            if fail_safe_value is not None:
                return fail_safe_value
            raise


class CircuitBreakerRegistry:
    """Registry for managing multiple circuit breakers.

    Singleton pattern for global circuit breaker management.
    """

    _instance: Optional["CircuitBreakerRegistry"] = None
    _lock = Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._circuits: Dict[str, CircuitBreaker] = {}
                cls._instance._configs: Dict[str, CircuitBreakerConfig] = {}
            return cls._instance

    def register(self, name: str, config: Optional[CircuitBreakerConfig] = None) -> CircuitBreaker:
        """Register or get a circuit breaker.

        Args:
            name: Name of the circuit
            config: Configuration (uses stored or default if not provided)

        Returns:
            CircuitBreaker instance
        """
        with self._lock:
            if name not in self._circuits:
                # Use provided config, stored config, or env-based config
                final_config = config or self._configs.get(name) or self._get_config_from_env(name)
                self._circuits[name] = CircuitBreaker(name, final_config)
                logger.info(f"Registered circuit breaker: {name}")

            return self._circuits[name]

    def _get_config_from_env(self, name: str) -> CircuitBreakerConfig:
        """Get circuit breaker config from environment variables.

        Environment variables:
        - CIRCUIT_{NAME}_FAILURE_THRESHOLD: Failure threshold
        - CIRCUIT_{NAME}_TIMEOUT: Timeout in seconds
        - CIRCUIT_{NAME}_FAIL_SAFE_DENY: Enable fail-safe deny
        """
        prefix = f"CIRCUIT_{name.upper()}_"

        return CircuitBreakerConfig(
            failure_threshold=int(os.getenv(f"{prefix}FAILURE_THRESHOLD", "5")),
            success_threshold=int(os.getenv(f"{prefix}SUCCESS_THRESHOLD", "2")),
            timeout_seconds=float(os.getenv(f"{prefix}TIMEOUT", "60.0")),
            fail_safe_deny=os.getenv(f"{prefix}FAIL_SAFE_DENY", "true").lower() == "true",
        )

    def get(self, name: str) -> Optional[CircuitBreaker]:
        """Get a registered circuit breaker."""
        return self._circuits.get(name)

    def get_all_metrics(self) -> Dict[str, Dict[str, Any]]:
        """Get metrics for all registered circuit breakers."""
        return {name: circuit.get_metrics() for name, circuit in self._circuits.items()}

    def reset_all(self) -> None:
        """Reset all circuit breakers (for testing)."""
        with self._lock:
            for circuit in self._circuits.values():
                with circuit.lock:
                    circuit.state = CircuitState.CLOSED
                    circuit.failure_count = 0
                    circuit.success_count = 0
                    circuit.last_failure_time = None
            logger.info("All circuit breakers reset")


# Global registry instance
_registry = CircuitBreakerRegistry()


def get_circuit(name: str, config: Optional[CircuitBreakerConfig] = None) -> CircuitBreaker:
    """Get or create a circuit breaker from the global registry.

    Args:
        name: Name of the circuit (e.g., "opa", "llama_guard", "shieldgemma")
        config: Optional configuration

    Returns:
        CircuitBreaker instance
    """
    return _registry.register(name, config)


def get_all_circuit_metrics() -> Dict[str, Dict[str, Any]]:
    """Get metrics for all registered circuit breakers."""
    return _registry.get_all_metrics()


def reset_all_circuits() -> None:
    """Reset all circuit breakers (for testing)."""
    _registry.reset_all()


# Convenience functions for common use cases


def with_circuit_breaker(
    circuit_name: str,
    func: Callable[[], T],
    fail_safe_value: Optional[T] = None,
    config: Optional[CircuitBreakerConfig] = None,
) -> T:
    """Execute a function with circuit breaker protection.

    Args:
        circuit_name: Name of the circuit breaker
        func: Function to execute
        fail_safe_value: Value to return if circuit is open
        config: Optional circuit breaker configuration

    Returns:
        Result from func, or fail_safe_value if circuit open

    Example:
        result = with_circuit_breaker(
            "opa",
            lambda: opa_allow(input_obj),
            fail_safe_value=False,  # Deny on circuit open
        )
    """
    circuit = get_circuit(circuit_name, config)
    return circuit.call(func, fail_safe_value)


def get_fail_safe_risk_score(config: Optional[CircuitBreakerConfig] = None) -> float:
    """Get fail-safe risk score based on configuration.

    Args:
        config: Circuit breaker configuration

    Returns:
        1.0 if fail_safe_deny enabled, 0.5 otherwise
    """
    cfg = config or CircuitBreakerConfig()
    return 1.0 if cfg.fail_safe_deny else 0.5
