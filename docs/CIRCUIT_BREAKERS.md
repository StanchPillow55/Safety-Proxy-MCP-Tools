# Circuit Breakers

## Overview

The Safety-Proxy implements circuit breakers around model calls and OPA policy engine to ensure fail-safe behavior during service degradation or outages.

**Key Features:**
- **Fail-Safe Deny**: When circuit is open, returns deny decision (risk score 1.0) instead of propagating errors
- **No 5xx Errors**: During chaos (model/OPA down), no HTTP 5xx errors - always returns valid decision
- **Automatic Recovery**: Transitions through HALF_OPEN state to test if service recovered
- **Thread-Safe**: Safe for concurrent use
- **OTEL Integration**: All circuit breaker state transitions are traced

## Circuit States

```
CLOSED ──(failures)──> OPEN ──(timeout)──> HALF_OPEN ──(successes)──> CLOSED
   │                     │                      │
   └──(success resets)   └──────────────────────┘
                              (failure reopens)
```

- **CLOSED**: Normal operation, requests pass through
- **OPEN**: Too many failures, fail fast with safe deny
- **HALF_OPEN**: Testing if service recovered

## Configuration

Circuit breakers can be configured via environment variables:

```bash
# OPA circuit breaker
CIRCUIT_OPA_FAILURE_THRESHOLD=5      # Failures before opening (default: 5)
CIRCUIT_OPA_SUCCESS_THRESHOLD=2      # Successes to close from half-open (default: 2)
CIRCUIT_OPA_TIMEOUT=60.0             # Seconds before trying half-open (default: 60.0)
CIRCUIT_OPA_FAIL_SAFE_DENY=true      # Return deny on circuit open (default: true)

# Model circuit breakers
CIRCUIT_MODEL_LLAMA_GUARD_FAILURE_THRESHOLD=5
CIRCUIT_MODEL_LLAMA_GUARD_TIMEOUT=60.0

CIRCUIT_MODEL_SHIELDGEMMA_FAILURE_THRESHOLD=5
CIRCUIT_MODEL_SHIELDGEMMA_TIMEOUT=60.0
```

## Usage

### OPA Circuit Breaker

The OPA client automatically uses circuit breaker protection:

```python
from proxy.opa_client import opa_allow

# OPA call is automatically protected by circuit breaker
result = opa_allow({"tool": "delete", "path": "/etc/passwd"})

# If circuit is open (OPA unavailable), returns False (deny)
# No exception propagated - always returns valid boolean
```

### Model Adapter Circuit Breaker

Wrap model adapters with circuit breaker protection:

```python
from models.llama_guard.adapter import LlamaGuardAdapter
from models.circuit_wrapper import wrap_with_circuit_breaker

# Create and wrap adapter
adapter = LlamaGuardAdapter()
protected = wrap_with_circuit_breaker(adapter)

# Score text with circuit breaker protection
score = protected.score_text("malicious content")

# If circuit is open (model unavailable), returns 1.0 (deny)
# No exception propagated - always returns valid score
```

### Manual Circuit Breaker

For custom use cases, use circuit breakers directly:

```python
from proxy.circuits import get_circuit, CircuitBreakerError

circuit = get_circuit("my_service")

try:
    with circuit.protect():
        result = call_my_service()
except CircuitBreakerError as e:
    # Circuit is open, fail-safe behavior
    result = fail_safe_value
```

## Fail-Safe Behavior

When a circuit is **OPEN**, the system exhibits fail-safe deny behavior:

| Component | Circuit Open Behavior | Rationale |
|-----------|----------------------|-----------|
| **OPA** | Return `False` (deny) | Security-first: deny unknown operations |
| **Models** | Return risk score `1.0` (deny) | Safety-first: treat as high risk |
| **HTTP** | Return `200` with deny decision | No 5xx errors during chaos |

This ensures:
- ✅ No cascading failures
- ✅ No HTTP 5xx errors
- ✅ Always return valid decision (never crash)
- ✅ Fail closed (deny) for safety

## Monitoring

### Circuit Breaker Metrics

Get current circuit breaker state:

```python
from proxy.circuits import get_circuit, get_all_circuit_metrics

# Get specific circuit
circuit = get_circuit("opa")
metrics = circuit.get_metrics()
print(metrics)
# {
#   "name": "opa",
#   "state": "closed",
#   "failure_count": 0,
#   "success_count": 0,
#   "last_failure_time": None,
#   "config": {
#     "failure_threshold": 5,
#     "success_threshold": 2,
#     "timeout_seconds": 60.0,
#     "fail_safe_deny": True
#   }
# }

# Get all circuits
all_metrics = get_all_circuit_metrics()
```

### OTEL Tracing

All circuit breaker operations emit OTEL spans:

```
circuit_breaker.opa
├── circuit.name: "opa"
├── circuit.state: "closed"
├── circuit.failure_count: 0
├── circuit.success: true
└── status: OK

circuit_breaker.model_llama_guard
├── circuit.name: "model_llama_guard"
├── circuit.state: "open"
├── circuit.open: true
├── circuit.fail_safe_deny: true
└── status: ERROR (Circuit open)
```

## Testing

### Unit Tests

```bash
# Run circuit breaker tests
pytest tests/test_circuit_breakers.py -v

# Run specific test
pytest tests/test_circuit_breakers.py::TestChaosScenarios::test_no_5xx_during_model_down -v
```

### Chaos Testing

```bash
# Run chaos tests (from exploit suite)
python exploit/chaos_test.py

# Verifies:
# - No 5xx errors during model/OPA outages
# - Always returns valid decisions
# - Circuit breakers open and close correctly
```

## Examples

### Example 1: Model Unavailable

```python
from models.circuit_wrapper import wrap_with_circuit_breaker
from models.llama_guard.adapter import LlamaGuardAdapter

adapter = LlamaGuardAdapter()
protected = wrap_with_circuit_breaker(adapter)

# First 5 calls fail (opening circuit)
for i in range(5):
    try:
        score = protected.score_text("test")  # Raises exception
    except Exception:
        print(f"Call {i+1}: Model failed")

# Circuit is now OPEN
# Subsequent calls return fail-safe deny (1.0) without calling model
for i in range(10):
    score = protected.score_text("test")
    print(f"Call {i+6}: score={score}")  # Always 1.0

# Output:
# Call 1: Model failed
# Call 2: Model failed
# Call 3: Model failed
# Call 4: Model failed
# Call 5: Model failed
# Call 6: score=1.0  (circuit open, fail-safe)
# Call 7: score=1.0
# ...
```

### Example 2: OPA Recovery

```python
from proxy.opa_client import opa_allow
from proxy.circuits import get_circuit
import time

# OPA is down - circuit will open after 5 failures
for i in range(10):
    result = opa_allow({"test": "input"})
    print(f"Call {i+1}: {result}")  # False (deny)

# Circuit is now OPEN
circuit = get_circuit("opa")
print(f"Circuit state: {circuit.get_state()}")  # "open"

# Wait for timeout (default 60s, can be configured)
time.sleep(60)

# Circuit transitions to HALF_OPEN
print(f"Circuit state: {circuit.get_state()}")  # "half_open"

# If OPA is back online, successful calls will close circuit
result = opa_allow({"test": "input"})  # True (if OPA allows)
result = opa_allow({"test": "input"})  # True

print(f"Circuit state: {circuit.get_state()}")  # "closed"
```

### Example 3: Custom Configuration

```python
from proxy.circuits import get_circuit, CircuitBreakerConfig

# Create circuit with custom config
config = CircuitBreakerConfig(
    failure_threshold=10,     # More tolerant
    success_threshold=3,      # Require more successes
    timeout_seconds=30.0,     # Shorter timeout
    fail_safe_deny=False      # Return 0.5 instead of 1.0
)

circuit = get_circuit("custom_service", config)

# Use circuit
result = circuit.call(
    lambda: call_service(),
    fail_safe_value="default_value"
)
```

## Best Practices

1. **Always Use Fail-Safe Values**: When integrating services, always provide fail-safe values
2. **Monitor Circuit States**: Alert on circuit state transitions to detect issues
3. **Configure Timeouts Appropriately**: Balance between quick recovery and stability
4. **Test Chaos Scenarios**: Regularly test system behavior with services down
5. **Use OTEL Tracing**: Track circuit breaker behavior in production

## Troubleshooting

### Circuit Stays Open

**Problem**: Circuit breaker stays open even after service recovers

**Solutions**:
- Check timeout configuration - may need to wait longer
- Verify service is actually healthy before expecting circuit to close
- Check success threshold - may need more successful calls in HALF_OPEN

### Too Many False Opens

**Problem**: Circuit opens too frequently from transient failures

**Solutions**:
- Increase `failure_threshold`
- Add retry logic before circuit breaker
- Review service health and fix underlying issues

### Fail-Safe Score Too Aggressive

**Problem**: Fail-safe deny (1.0) blocks too many requests

**Solutions**:
- Set `fail_safe_deny=False` to return 0.5 (neutral) instead
- Add secondary policies to handle circuit open cases
- Improve service reliability to reduce circuit opens

## References

- Circuit Breaker Pattern: [Martin Fowler](https://martinfowler.com/bliki/CircuitBreaker.html)
- Implementation: `proxy/circuits.py`
- Tests: `tests/test_circuit_breakers.py`
- Integration: `proxy/opa_client.py`, `models/circuit_wrapper.py`
