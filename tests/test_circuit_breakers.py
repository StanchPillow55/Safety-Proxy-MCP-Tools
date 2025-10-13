"""Tests for circuit breaker implementation.

Tests cover:
- Circuit state transitions (closed -> open -> half-open -> closed)
- Fail-safe deny behavior when circuit open
- OPA circuit breaker integration
- Model adapter circuit breaker integration
- No 5xx errors during chaos (model down)
- Thread safety
"""

import time
from unittest.mock import Mock, patch

import pytest

from models import SafetyScore
from models.circuit_wrapper import CircuitProtectedAdapter, wrap_with_circuit_breaker
from models.llama_guard.adapter import LlamaGuardAdapter
from proxy.circuits import (
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitBreakerError,
    CircuitState,
    get_circuit,
    reset_all_circuits,
    with_circuit_breaker,
)
from proxy.opa_client import opa_allow


@pytest.fixture(autouse=True)
def reset_circuits():
    """Reset all circuits before each test."""
    reset_all_circuits()
    yield
    reset_all_circuits()


class TestCircuitBreakerBasics:
    """Test basic circuit breaker functionality."""

    def test_circuit_starts_closed(self):
        """Test circuit breaker starts in CLOSED state."""
        circuit = CircuitBreaker("test", CircuitBreakerConfig())
        assert circuit.get_state() == CircuitState.CLOSED
        assert not circuit.is_open()

    def test_circuit_opens_after_threshold_failures(self):
        """Test circuit opens after reaching failure threshold."""
        config = CircuitBreakerConfig(failure_threshold=3)
        circuit = CircuitBreaker("test", config)

        # Record failures
        for i in range(2):
            circuit.record_failure()
            assert circuit.get_state() == CircuitState.CLOSED

        # Third failure should open circuit
        circuit.record_failure()
        assert circuit.get_state() == CircuitState.OPEN
        assert circuit.is_open()

    def test_circuit_transitions_to_half_open(self):
        """Test circuit transitions to HALF_OPEN after timeout."""
        config = CircuitBreakerConfig(failure_threshold=2, timeout_seconds=0.1)
        circuit = CircuitBreaker("test", config)

        # Open the circuit
        circuit.record_failure()
        circuit.record_failure()
        assert circuit.get_state() == CircuitState.OPEN

        # Wait for timeout
        time.sleep(0.15)

        # Should transition to HALF_OPEN
        assert circuit.get_state() == CircuitState.HALF_OPEN

    def test_circuit_closes_after_successful_recovery(self):
        """Test circuit closes after success threshold in HALF_OPEN."""
        config = CircuitBreakerConfig(failure_threshold=2, success_threshold=2, timeout_seconds=0.1)
        circuit = CircuitBreaker("test", config)

        # Open the circuit
        circuit.record_failure()
        circuit.record_failure()
        assert circuit.get_state() == CircuitState.OPEN

        # Wait for timeout and transition to HALF_OPEN
        time.sleep(0.15)
        assert circuit.get_state() == CircuitState.HALF_OPEN

        # Record successes
        circuit.record_success()
        assert circuit.get_state() == CircuitState.HALF_OPEN

        circuit.record_success()
        assert circuit.get_state() == CircuitState.CLOSED

    def test_circuit_reopens_on_failure_in_half_open(self):
        """Test circuit reopens on failure in HALF_OPEN state."""
        config = CircuitBreakerConfig(failure_threshold=2, timeout_seconds=0.1)
        circuit = CircuitBreaker("test", config)

        # Open the circuit
        circuit.record_failure()
        circuit.record_failure()

        # Wait and transition to HALF_OPEN
        time.sleep(0.15)
        assert circuit.get_state() == CircuitState.HALF_OPEN

        # Failure should reopen
        circuit.record_failure()
        assert circuit.get_state() == CircuitState.OPEN

    def test_circuit_resets_failure_count_on_success(self):
        """Test failure count resets on success in CLOSED state."""
        config = CircuitBreakerConfig(failure_threshold=3)
        circuit = CircuitBreaker("test", config)

        # Record some failures
        circuit.record_failure()
        circuit.record_failure()
        assert circuit.failure_count == 2

        # Success should reset count
        circuit.record_success()
        assert circuit.failure_count == 0
        assert circuit.get_state() == CircuitState.CLOSED


class TestCircuitBreakerProtect:
    """Test circuit breaker protect context manager."""

    def test_protect_allows_call_when_closed(self):
        """Test protect() allows call when circuit is CLOSED."""
        circuit = CircuitBreaker("test", CircuitBreakerConfig())

        with circuit.protect():
            result = "success"

        assert result == "success"
        assert circuit.get_state() == CircuitState.CLOSED

    def test_protect_raises_when_open(self):
        """Test protect() raises CircuitBreakerError when circuit is OPEN."""
        config = CircuitBreakerConfig(failure_threshold=1)
        circuit = CircuitBreaker("test", config)

        # Open the circuit
        circuit.record_failure()

        with pytest.raises(CircuitBreakerError) as exc_info:
            with circuit.protect():
                pass

        assert exc_info.value.circuit_name == "test"
        assert "open" in exc_info.value.rationale.lower()

    def test_protect_records_success(self):
        """Test protect() records success on normal execution."""
        circuit = CircuitBreaker("test", CircuitBreakerConfig(failure_threshold=3))

        circuit.record_failure()
        assert circuit.failure_count == 1

        with circuit.protect():
            pass

        # Success should reset failure count
        assert circuit.failure_count == 0

    def test_protect_records_failure(self):
        """Test protect() records failure on exception."""
        config = CircuitBreakerConfig(failure_threshold=2)
        circuit = CircuitBreaker("test", config)

        # First failure
        with pytest.raises(ValueError):
            with circuit.protect():
                raise ValueError("test error")

        assert circuit.failure_count == 1
        assert circuit.get_state() == CircuitState.CLOSED

        # Second failure should open circuit
        with pytest.raises(ValueError):
            with circuit.protect():
                raise ValueError("test error")

        assert circuit.get_state() == CircuitState.OPEN


class TestCircuitBreakerCall:
    """Test circuit breaker call() method."""

    def test_call_returns_result_when_closed(self):
        """Test call() returns function result when circuit is CLOSED."""
        circuit = CircuitBreaker("test", CircuitBreakerConfig())

        result = circuit.call(lambda: "success")
        assert result == "success"

    def test_call_returns_fail_safe_value_when_open(self):
        """Test call() returns fail_safe_value when circuit is OPEN."""
        config = CircuitBreakerConfig(failure_threshold=1)
        circuit = CircuitBreaker("test", config)

        # Open the circuit
        circuit.record_failure()

        result = circuit.call(lambda: "success", fail_safe_value="denied")
        assert result == "denied"

    def test_call_raises_when_open_without_fail_safe(self):
        """Test call() raises CircuitBreakerError when open and no fail_safe_value."""
        config = CircuitBreakerConfig(failure_threshold=1)
        circuit = CircuitBreaker("test", config)

        # Open the circuit
        circuit.record_failure()

        with pytest.raises(CircuitBreakerError):
            circuit.call(lambda: "success")


class TestCircuitBreakerConfig:
    """Test circuit breaker configuration."""

    def test_default_config(self):
        """Test default configuration values."""
        config = CircuitBreakerConfig()
        assert config.failure_threshold == 5
        assert config.success_threshold == 2
        assert config.timeout_seconds == 60.0
        assert config.fail_safe_deny is True

    def test_custom_config(self):
        """Test custom configuration values."""
        config = CircuitBreakerConfig(
            failure_threshold=10,
            success_threshold=3,
            timeout_seconds=30.0,
            fail_safe_deny=False,
        )
        assert config.failure_threshold == 10
        assert config.success_threshold == 3
        assert config.timeout_seconds == 30.0
        assert config.fail_safe_deny is False


class TestCircuitBreakerRegistry:
    """Test circuit breaker registry."""

    def test_get_circuit_creates_new(self):
        """Test get_circuit() creates new circuit if not exists."""
        circuit = get_circuit("test_registry")
        assert circuit.name == "test_registry"
        assert circuit.get_state() == CircuitState.CLOSED

    def test_get_circuit_returns_same_instance(self):
        """Test get_circuit() returns same instance for same name."""
        circuit1 = get_circuit("test_same")
        circuit2 = get_circuit("test_same")
        assert circuit1 is circuit2

    def test_get_circuit_with_custom_config(self):
        """Test get_circuit() with custom configuration."""
        config = CircuitBreakerConfig(failure_threshold=10)
        circuit = get_circuit("test_custom", config)
        assert circuit.config.failure_threshold == 10


class TestOPACircuitBreaker:
    """Test OPA client with circuit breaker."""

    @patch("proxy.opa_client.httpx.Client")
    def test_opa_allow_success(self, mock_client_class):
        """Test OPA allow returns True on success."""
        # Mock successful OPA response
        mock_response = Mock()
        mock_response.json.return_value = {"result": True}
        mock_client = Mock()
        mock_client.__enter__ = Mock(return_value=mock_client)
        mock_client.__exit__ = Mock(return_value=False)
        mock_client.post.return_value = mock_response
        mock_client_class.return_value = mock_client

        result = opa_allow({"test": "input"})
        assert result is True

    @patch("proxy.opa_client.httpx.Client")
    def test_opa_allow_deny(self, mock_client_class):
        """Test OPA allow returns False when OPA denies."""
        # Mock OPA denial response
        mock_response = Mock()
        mock_response.json.return_value = {"result": False}
        mock_client = Mock()
        mock_client.__enter__ = Mock(return_value=mock_client)
        mock_client.__exit__ = Mock(return_value=False)
        mock_client.post.return_value = mock_response
        mock_client_class.return_value = mock_client

        result = opa_allow({"test": "input"})
        assert result is False

    @patch("proxy.opa_client.httpx.Client")
    def test_opa_circuit_opens_on_failures(self, mock_client_class):
        """Test OPA circuit breaker opens after failures."""
        # Mock OPA failures
        mock_client = Mock()
        mock_client.__enter__ = Mock(return_value=mock_client)
        mock_client.__exit__ = Mock(return_value=False)
        mock_client.post.side_effect = Exception("Connection refused")
        mock_client_class.return_value = mock_client

        # Trigger failures to open circuit
        for _ in range(5):
            result = opa_allow({"test": "input"})
            assert result is False  # Should deny on error

        # Circuit should be open now
        circuit = get_circuit("opa")
        assert circuit.get_state() == CircuitState.OPEN

    @patch("proxy.opa_client.httpx.Client")
    def test_opa_fail_safe_deny_when_circuit_open(self, mock_client_class):
        """Test OPA returns False (deny) when circuit is open."""
        # Mock OPA failures to open circuit
        mock_client = Mock()
        mock_client.__enter__ = Mock(return_value=mock_client)
        mock_client.__exit__ = Mock(return_value=False)
        mock_client.post.side_effect = Exception("Connection refused")
        mock_client_class.return_value = mock_client

        # Open the circuit
        for _ in range(5):
            opa_allow({"test": "input"})

        # Now circuit is open, should fail-safe deny without calling OPA
        result = opa_allow({"test": "input"})
        assert result is False


class TestModelCircuitBreaker:
    """Test model adapter with circuit breaker."""

    def test_circuit_protected_adapter_initialization(self):
        """Test CircuitProtectedAdapter initializes correctly."""
        mock_adapter = Mock(spec=LlamaGuardAdapter)
        mock_adapter.model_name = "llama_guard"
        mock_adapter.timeout_ms = 2000

        protected = CircuitProtectedAdapter(mock_adapter)
        assert protected.model_name == "llama_guard"
        assert protected.circuit_name == "model_llama_guard"

    def test_circuit_protected_adapter_delegates_load(self):
        """Test CircuitProtectedAdapter delegates load() to underlying adapter."""
        mock_adapter = Mock(spec=LlamaGuardAdapter)
        mock_adapter.model_name = "llama_guard"
        mock_adapter.timeout_ms = 2000

        protected = CircuitProtectedAdapter(mock_adapter)
        protected.load()

        mock_adapter.load.assert_called_once()

    def test_circuit_protected_adapter_score_text_success(self):
        """Test CircuitProtectedAdapter score_text succeeds when circuit closed."""
        mock_adapter = Mock(spec=LlamaGuardAdapter)
        mock_adapter.model_name = "llama_guard"
        mock_adapter.timeout_ms = 2000
        mock_adapter.score_text.return_value = 0.2

        protected = CircuitProtectedAdapter(mock_adapter)
        score = protected.score_text("test text")

        assert score == 0.2
        mock_adapter.score_text.assert_called_once_with("test text", 2)

    def test_circuit_protected_adapter_opens_on_failures(self):
        """Test CircuitProtectedAdapter opens circuit after failures."""
        mock_adapter = Mock(spec=LlamaGuardAdapter)
        mock_adapter.model_name = "llama_guard"
        mock_adapter.timeout_ms = 2000
        mock_adapter.score_text.side_effect = Exception("Model crashed")

        protected = CircuitProtectedAdapter(mock_adapter)

        # Trigger failures
        for _ in range(5):
            with pytest.raises(Exception):
                protected.score_text("test text")

        # Circuit should be open
        assert protected.circuit.get_state() == CircuitState.OPEN

    def test_circuit_protected_adapter_fail_safe_when_open(self):
        """Test CircuitProtectedAdapter returns fail-safe score when circuit open."""
        mock_adapter = Mock(spec=LlamaGuardAdapter)
        mock_adapter.model_name = "llama_guard"
        mock_adapter.timeout_ms = 2000
        mock_adapter.score_text.side_effect = Exception("Model crashed")

        protected = CircuitProtectedAdapter(mock_adapter)

        # Open the circuit
        for _ in range(5):
            try:
                protected.score_text("test text")
            except Exception:
                pass

        # Now circuit is open, should return fail-safe deny (1.0)
        score = protected.score_text("test text")
        assert score == 1.0

    def test_circuit_protected_adapter_score_tool_call_fail_safe(self):
        """Test CircuitProtectedAdapter score_tool_call returns fail-safe when open."""
        mock_adapter = Mock(spec=LlamaGuardAdapter)
        mock_adapter.model_name = "llama_guard"
        mock_adapter.timeout_ms = 2000
        mock_adapter.score_tool_call.side_effect = Exception("Model crashed")

        protected = CircuitProtectedAdapter(mock_adapter)

        # Open the circuit
        for _ in range(5):
            try:
                protected.score_tool_call("delete", {"path": "/etc"})
            except Exception:
                pass

        # Now circuit is open, should return fail-safe deny
        score = protected.score_tool_call("delete", {"path": "/etc"})
        assert isinstance(score, SafetyScore)
        assert score.risk_score == 1.0
        assert score.category == "circuit_open"
        assert "Circuit breaker open" in score.error

    def test_wrap_with_circuit_breaker(self):
        """Test wrap_with_circuit_breaker helper function."""
        mock_adapter = Mock(spec=LlamaGuardAdapter)
        mock_adapter.model_name = "llama_guard"
        mock_adapter.timeout_ms = 2000

        protected = wrap_with_circuit_breaker(mock_adapter)
        assert isinstance(protected, CircuitProtectedAdapter)
        assert protected.model_name == "llama_guard"


class TestChaosScenarios:
    """Test circuit breaker behavior during chaos (model down)."""

    def test_no_5xx_during_model_down(self):
        """Test no 5xx errors when model is down, returns fail-safe deny."""
        mock_adapter = Mock(spec=LlamaGuardAdapter)
        mock_adapter.model_name = "llama_guard"
        mock_adapter.timeout_ms = 2000
        mock_adapter.score_text.side_effect = Exception("Model service unavailable")

        protected = CircuitProtectedAdapter(mock_adapter)

        # Simulate chaos: many requests while model is down
        results = []
        for _ in range(20):
            try:
                score = protected.score_text("test")
                results.append(("success", score))
            except Exception as e:
                # Should not happen once circuit is open
                results.append(("error", str(e)))

        # After first 5 failures, circuit should open and return fail-safe
        # No exceptions should propagate after circuit opens
        errors = [r for r in results if r[0] == "error"]
        successes = [r for r in results if r[0] == "success"]

        # First 5 may error (opening the circuit)
        assert len(errors) <= 5
        # Remaining should return fail-safe score (1.0)
        assert len(successes) >= 15
        assert all(s[1] == 1.0 for s in successes)

    def test_circuit_recovery_after_chaos(self):
        """Test circuit recovers after model comes back online."""
        mock_adapter = Mock(spec=LlamaGuardAdapter)
        mock_adapter.model_name = "llama_guard"
        mock_adapter.timeout_ms = 2000

        protected = CircuitProtectedAdapter(mock_adapter)

        # Open the circuit with failures
        mock_adapter.score_text.side_effect = Exception("Model down")
        for _ in range(5):
            try:
                protected.score_text("test")
            except Exception:
                pass

        assert protected.circuit.get_state() == CircuitState.OPEN

        # Wait for timeout and model recovery
        time.sleep(0.1)
        protected.circuit.config.timeout_seconds = 0.05

        # Model is back online
        mock_adapter.score_text.side_effect = None
        mock_adapter.score_text.return_value = 0.1

        # Should transition to half-open and then closed
        time.sleep(0.06)
        assert protected.circuit.get_state() == CircuitState.HALF_OPEN

        # Successful calls should close circuit
        protected.score_text("test")
        protected.score_text("test")

        assert protected.circuit.get_state() == CircuitState.CLOSED


class TestConvenienceFunctions:
    """Test convenience functions."""

    def test_with_circuit_breaker_success(self):
        """Test with_circuit_breaker() returns function result."""
        result = with_circuit_breaker("test_conv", lambda: "success", fail_safe_value="deny")
        assert result == "success"

    def test_with_circuit_breaker_fail_safe(self):
        """Test with_circuit_breaker() returns fail_safe_value when open."""
        # Open the circuit
        circuit = get_circuit("test_fail_safe")
        for _ in range(5):
            circuit.record_failure()

        result = with_circuit_breaker("test_fail_safe", lambda: "success", fail_safe_value="deny")
        assert result == "deny"


class TestThreadSafety:
    """Test thread safety of circuit breaker."""

    def test_concurrent_state_transitions(self):
        """Test circuit breaker handles concurrent state transitions safely."""
        import threading

        config = CircuitBreakerConfig(failure_threshold=10)
        circuit = CircuitBreaker("test_concurrent", config)

        def record_failures():
            for _ in range(5):
                circuit.record_failure()

        def record_successes():
            for _ in range(5):
                circuit.record_success()

        # Run concurrent operations
        threads = []
        for _ in range(5):
            t1 = threading.Thread(target=record_failures)
            t2 = threading.Thread(target=record_successes)
            threads.extend([t1, t2])
            t1.start()
            t2.start()

        for t in threads:
            t.join()

        # Should not crash and maintain valid state
        state = circuit.get_state()
        assert state in [CircuitState.CLOSED, CircuitState.OPEN, CircuitState.HALF_OPEN]
