# Circuit breakers

If OPA fails 5 times in a row, the proxy stops asking it for 60 seconds and denies every call at
once, instead of waiting for each timeout. After that it tries again; two successes close the
circuit.

| Setting | Default |
|---------|---------|
| `CIRCUIT_OPA_FAILURE_THRESHOLD` | 5 |
| `CIRCUIT_OPA_SUCCESS_THRESHOLD` | 2 |
| `CIRCUIT_OPA_TIMEOUT` | 60 (seconds) |

An open circuit denies; no setting turns that into an allow. To run without OPA, set
`OPA_ENABLED=false`.

The state is in Prometheus as `safety_proxy_circuit_breaker_state` (0 closed, 1 open, 2 trying
again) and `safety_proxy_circuit_breaker_trips_total`. Each server process has its own circuit.

**Models have no circuit breaker in the server.** Each call waits up to `MODEL_TIMEOUT_MS` for a
hanging model and is then denied. `models/circuit_wrapper.py` can wrap an adapter in your own code:

```python
from models.circuit_wrapper import wrap_with_circuit_breaker

protected = wrap_with_circuit_breaker(adapter)
protected.score_text("text")   # 1.0, which means deny, while the circuit is open
```

Code: `proxy/circuits.py`. Tests: `pytest tests/test_circuit_breakers.py`.
