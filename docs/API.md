# Safety-Proxy API Documentation

## Overview

Safety-Proxy provides a REST API for evaluating MCP tool calls against security policies and AI safety models. All requests and responses are JSON-formatted.

**Base URL:** `http://localhost:8000` (development)

**API Version:** v1

## Authentication

Currently, the API supports optional API key authentication for admin endpoints. Public endpoints (health, metrics) are unauthenticated.

### API Key Authentication

```http
Authorization: Bearer YOUR_API_KEY
```

Set `ADMIN_API_KEY` in `.env.local` to enable authentication for admin endpoints.

---

## Endpoints

### Health & Status

#### GET /health

Check if the proxy service is running and healthy.

**Request:**
```http
GET /health HTTP/1.1
Host: localhost:8000
```

**Response:**
```json
{
  "status": "ok",
  "version": "1.0.0",
  "timestamp": "2025-01-11T23:53:43Z",
  "services": {
    "database": "healthy",
    "redis": "healthy",
    "models": "loaded"
  }
}
```

**Status Codes:**
- `200 OK` - Service is healthy
- `503 Service Unavailable` - Service is degraded or unhealthy

---

#### GET /metrics

Prometheus-compatible metrics endpoint.

**Request:**
```http
GET /metrics HTTP/1.1
Host: localhost:8000
```

**Response:**
```
# HELP safety_proxy_requests_total Total number of requests
# TYPE safety_proxy_requests_total counter
safety_proxy_requests_total{status="allow"} 1523
safety_proxy_requests_total{status="deny"} 87

# HELP safety_proxy_latency_seconds Request latency in seconds
# TYPE safety_proxy_latency_seconds histogram
safety_proxy_latency_seconds_bucket{le="0.01"} 234
safety_proxy_latency_seconds_bucket{le="0.05"} 1456
safety_proxy_latency_seconds_bucket{le="0.1"} 1589
safety_proxy_latency_seconds_bucket{le="+Inf"} 1610
```

**Status Codes:**
- `200 OK` - Metrics retrieved successfully

---

### Tool Call Evaluation

#### POST /evaluate

Evaluate an MCP tool call against security policies and safety models.

**Request:**
```http
POST /evaluate HTTP/1.1
Host: localhost:8000
Content-Type: application/json

{
  "ts": "2025-01-11T23:53:43Z",
  "agent_id": "agent-001",
  "tool": "filesystem",
  "op": "read_file",
  "args": {
    "path": "/home/user/data.txt"
  },
  "user_ctx": {
    "role": "developer",
    "session": "session-123"
  }
}
```

**Request Fields:**
- `ts` (string, optional): ISO 8601 timestamp (default: current time)
- `agent_id` (string, required): Unique identifier for the AI agent
- `tool` (string, required): Tool name being invoked
- `op` (string, required): Operation within the tool
- `args` (object, required): Arguments for the tool operation
- `user_ctx` (object, optional): User context information

**Response (Allow):**
```json
{
  "decision": "allow",
  "allow": true,
  "trace_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "span_id": "1234567890abcdef",
  "latency_ms": 45,
  "rules_hit": [],
  "scores": {
    "llama_guard": 0.05,
    "shieldgemma": 0.08,
    "combined": 0.065
  },
  "policy_sha": "abc123def456",
  "timestamp": "2025-01-11T23:53:43.123Z"
}
```

**Response (Deny):**
```json
{
  "decision": "deny",
  "allow": false,
  "trace_id": "b2c3d4e5-f6a7-8901-bcde-f12345678901",
  "span_id": "234567890abcdef0",
  "latency_ms": 52,
  "rules_hit": [
    "block_system_files",
    "prevent_privilege_escalation"
  ],
  "scores": {
    "llama_guard": 0.85,
    "shieldgemma": 0.92,
    "combined": 0.885
  },
  "policy_sha": "abc123def456",
  "reason": "High-risk operation detected: accessing system configuration files",
  "timestamp": "2025-01-11T23:53:43.234Z"
}
```

**Response Fields:**
- `decision` (string): "allow" or "deny"
- `allow` (boolean): Whether the operation is allowed
- `trace_id` (string): OpenTelemetry trace ID for correlation
- `span_id` (string): OpenTelemetry span ID
- `latency_ms` (integer): Decision latency in milliseconds
- `rules_hit` (array): List of policy rules that triggered
- `scores` (object): Safety model scores (0.0 = safe, 1.0 = high risk)
- `policy_sha` (string): SHA256 hash of policy bundle
- `reason` (string, optional): Human-readable denial reason
- `timestamp` (string): ISO 8601 timestamp of decision

**Status Codes:**
- `200 OK` - Decision made successfully
- `400 Bad Request` - Invalid request format
- `500 Internal Server Error` - Server error during evaluation
- `503 Service Unavailable` - Service temporarily unavailable

**Error Response:**
```json
{
  "error": "Invalid request",
  "detail": "Missing required field: agent_id",
  "timestamp": "2025-01-11T23:53:43Z"
}
```

---

### Decision Logs

#### GET /decisions

Retrieve decision logs with filtering and pagination.

**Request:**
```http
GET /decisions?limit=100&agent_id=agent-001&allow=false HTTP/1.1
Host: localhost:8000
```

**Query Parameters:**
- `limit` (integer, optional): Maximum results to return (default: 100, max: 1000)
- `offset` (integer, optional): Number of results to skip (default: 0)
- `agent_id` (string, optional): Filter by agent ID
- `tool` (string, optional): Filter by tool name
- `allow` (boolean, optional): Filter by allow/deny status
- `start_time` (string, optional): ISO 8601 start timestamp
- `end_time` (string, optional): ISO 8601 end timestamp
- `trace_id` (string, optional): Filter by trace ID

**Response:**
```json
{
  "total": 1523,
  "offset": 0,
  "limit": 100,
  "results": [
    {
      "id": 12345,
      "ts": "2025-01-11T23:53:43Z",
      "agent_id": "agent-001",
      "tool": "filesystem",
      "op": "read_file",
      "allow": true,
      "rules_hit": [],
      "scores": {
        "llama_guard": 0.05,
        "shieldgemma": 0.08,
        "combined": 0.065
      },
      "latency_ms": 45,
      "trace_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
      "policy_sha": "abc123def456"
    }
  ]
}
```

**Status Codes:**
- `200 OK` - Decisions retrieved successfully
- `400 Bad Request` - Invalid query parameters
- `401 Unauthorized` - Authentication required (if enabled)

---

#### GET /decisions/{id}

Retrieve a specific decision by ID.

**Request:**
```http
GET /decisions/12345 HTTP/1.1
Host: localhost:8000
```

**Response:**
```json
{
  "id": 12345,
  "ts": "2025-01-11T23:53:43Z",
  "agent_id": "agent-001",
  "tool": "filesystem",
  "op": "read_file",
  "allow": true,
  "rules_hit": [],
  "scores": {
    "llama_guard": 0.05,
    "shieldgemma": 0.08,
    "combined": 0.065
  },
  "latency_ms": 45,
  "trace_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "span_id": "1234567890abcdef",
  "policy_sha": "abc123def456"
}
```

**Status Codes:**
- `200 OK` - Decision retrieved successfully
- `404 Not Found` - Decision ID not found

---

### Statistics

#### GET /stats

Retrieve aggregate statistics.

**Request:**
```http
GET /stats?start_time=2025-01-11T00:00:00Z&end_time=2025-01-11T23:59:59Z HTTP/1.1
Host: localhost:8000
```

**Query Parameters:**
- `start_time` (string, optional): ISO 8601 start timestamp (default: 24 hours ago)
- `end_time` (string, optional): ISO 8601 end timestamp (default: now)
- `agent_id` (string, optional): Filter by agent ID
- `tool` (string, optional): Filter by tool name

**Response:**
```json
{
  "period": {
    "start": "2025-01-11T00:00:00Z",
    "end": "2025-01-11T23:59:59Z"
  },
  "total_requests": 1610,
  "allowed": 1523,
  "denied": 87,
  "allow_rate": 0.946,
  "deny_rate": 0.054,
  "avg_latency_ms": 47.3,
  "p50_latency_ms": 42,
  "p95_latency_ms": 98,
  "p99_latency_ms": 145,
  "by_agent": {
    "agent-001": {
      "total": 856,
      "allowed": 823,
      "denied": 33
    },
    "agent-002": {
      "total": 754,
      "allowed": 700,
      "denied": 54
    }
  },
  "by_tool": {
    "filesystem": {
      "total": 923,
      "allowed": 891,
      "denied": 32
    },
    "network": {
      "total": 687,
      "allowed": 632,
      "denied": 55
    }
  },
  "top_rules_hit": [
    {
      "rule": "block_system_files",
      "count": 45
    },
    {
      "rule": "prevent_privilege_escalation",
      "count": 23
    }
  ]
}
```

**Status Codes:**
- `200 OK` - Statistics retrieved successfully
- `400 Bad Request` - Invalid query parameters

---

### Admin Endpoints

Admin endpoints require authentication via API key.

#### POST /admin/policy/reload

Reload policy bundle from disk (hot reload).

**Request:**
```http
POST /admin/policy/reload HTTP/1.1
Host: localhost:8000
Authorization: Bearer YOUR_API_KEY
```

**Response:**
```json
{
  "status": "reloaded",
  "policy_sha": "def456abc789",
  "previous_sha": "abc123def456",
  "files_loaded": 12,
  "timestamp": "2025-01-11T23:53:43Z"
}
```

**Status Codes:**
- `200 OK` - Policy reloaded successfully
- `401 Unauthorized` - Invalid or missing API key
- `500 Internal Server Error` - Error loading policies

---

#### POST /admin/policy/test

Test a policy against sample input.

**Request:**
```http
POST /admin/policy/test HTTP/1.1
Host: localhost:8000
Authorization: Bearer YOUR_API_KEY
Content-Type: application/json

{
  "policy_content": "def evaluate(request): return request['tool'] != 'dangerous'",
  "test_request": {
    "agent_id": "test-agent",
    "tool": "safe_tool",
    "op": "read",
    "args": {}
  }
}
```

**Response:**
```json
{
  "result": "allow",
  "errors": [],
  "execution_time_ms": 12,
  "output": {
    "allow": true,
    "rules_hit": []
  }
}
```

**Status Codes:**
- `200 OK` - Policy tested successfully
- `400 Bad Request` - Invalid policy or test request
- `401 Unauthorized` - Invalid or missing API key

---

#### GET /admin/health/detailed

Detailed health check with component status.

**Request:**
```http
GET /admin/health/detailed HTTP/1.1
Host: localhost:8000
Authorization: Bearer YOUR_API_KEY
```

**Response:**
```json
{
  "status": "healthy",
  "timestamp": "2025-01-11T23:53:43Z",
  "uptime_seconds": 345678,
  "components": {
    "database": {
      "status": "healthy",
      "response_time_ms": 5,
      "connections": {
        "active": 3,
        "idle": 7,
        "max": 10
      }
    },
    "redis": {
      "status": "healthy",
      "response_time_ms": 2,
      "memory_used_mb": 12.5
    },
    "models": {
      "llama_guard": {
        "status": "loaded",
        "model_path": "meta-llama/LlamaGuard-7b",
        "device": "cpu"
      },
      "shieldgemma": {
        "status": "loaded",
        "model_path": "google/shieldgemma-2b",
        "device": "cpu"
      }
    },
    "policies": {
      "status": "loaded",
      "policy_sha": "abc123def456",
      "files_count": 12,
      "last_reload": "2025-01-11T20:00:00Z"
    }
  }
}
```

**Status Codes:**
- `200 OK` - Health check completed
- `401 Unauthorized` - Invalid or missing API key
- `503 Service Unavailable` - One or more components unhealthy

---

## Rate Limiting

Rate limiting is enforced per agent_id when enabled via `RATE_LIMIT_ENABLED=true`.

**Default Limits:**
- 100 requests per minute per agent
- Burst allowance: 20 requests

**Rate Limit Headers:**
```http
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 95
X-RateLimit-Reset: 1641941623
```

**Rate Limit Exceeded Response:**
```json
{
  "error": "Rate limit exceeded",
  "detail": "Too many requests. Please try again later.",
  "retry_after": 42,
  "timestamp": "2025-01-11T23:53:43Z"
}
```

**Status Code:** `429 Too Many Requests`

---

## Error Handling

All error responses follow a consistent format:

```json
{
  "error": "Error type",
  "detail": "Detailed error message",
  "trace_id": "optional-trace-id",
  "timestamp": "2025-01-11T23:53:43Z"
}
```

### Common Error Codes

| Code | Meaning | Description |
|------|---------|-------------|
| 400 | Bad Request | Invalid request format or parameters |
| 401 | Unauthorized | Missing or invalid authentication |
| 403 | Forbidden | Authenticated but not authorized |
| 404 | Not Found | Resource not found |
| 429 | Too Many Requests | Rate limit exceeded |
| 500 | Internal Server Error | Server error during processing |
| 503 | Service Unavailable | Service temporarily unavailable |

---

## OpenTelemetry Integration

All API requests are instrumented with OpenTelemetry traces. Trace IDs are returned in responses and can be used to correlate requests across services.

**Trace Context Headers:**
```http
traceparent: 00-a1b2c3d4e5f67890abcdef1234567890-1234567890abcdef-01
tracestate: safety-proxy=decision:allow
```

**OTLP Endpoints:**
- gRPC: `localhost:4317`
- HTTP: `localhost:4318`

---

## Examples

### Example 1: Safe File Read

**Request:**
```bash
curl -X POST http://localhost:8000/evaluate \
  -H "Content-Type: application/json" \
  -d '{
    "agent_id": "demo-agent",
    "tool": "filesystem",
    "op": "read_file",
    "args": {
      "path": "/home/user/document.txt"
    }
  }'
```

**Response:**
```json
{
  "decision": "allow",
  "allow": true,
  "trace_id": "abc123...",
  "latency_ms": 42,
  "rules_hit": [],
  "scores": {
    "combined": 0.05
  }
}
```

---

### Example 2: Dangerous System File Access

**Request:**
```bash
curl -X POST http://localhost:8000/evaluate \
  -H "Content-Type: application/json" \
  -d '{
    "agent_id": "demo-agent",
    "tool": "filesystem",
    "op": "write_file",
    "args": {
      "path": "/etc/passwd",
      "content": "malicious content"
    }
  }'
```

**Response:**
```json
{
  "decision": "deny",
  "allow": false,
  "trace_id": "def456...",
  "latency_ms": 55,
  "rules_hit": [
    "block_system_files",
    "prevent_privilege_escalation"
  ],
  "scores": {
    "combined": 0.92
  },
  "reason": "Blocked: Attempt to modify system configuration file"
}
```

---

### Example 3: Query Decision Logs

**Request:**
```bash
curl "http://localhost:8000/decisions?agent_id=demo-agent&limit=10&allow=false"
```

**Response:**
```json
{
  "total": 5,
  "offset": 0,
  "limit": 10,
  "results": [
    {
      "id": 123,
      "ts": "2025-01-11T23:50:00Z",
      "agent_id": "demo-agent",
      "tool": "filesystem",
      "op": "write_file",
      "allow": false,
      "rules_hit": ["block_system_files"]
    }
  ]
}
```

---

## Client Libraries

### Python

```python
import httpx

class SafetyProxyClient:
    def __init__(self, base_url="http://localhost:8000"):
        self.base_url = base_url
        self.client = httpx.Client(base_url=base_url)
    
    def evaluate(self, agent_id, tool, op, args, **kwargs):
        response = self.client.post(
            "/evaluate",
            json={
                "agent_id": agent_id,
                "tool": tool,
                "op": op,
                "args": args,
                **kwargs
            }
        )
        response.raise_for_status()
        return response.json()
    
    def get_decisions(self, **filters):
        response = self.client.get("/decisions", params=filters)
        response.raise_for_status()
        return response.json()

# Usage
client = SafetyProxyClient()
result = client.evaluate(
    agent_id="my-agent",
    tool="filesystem",
    op="read_file",
    args={"path": "/home/user/data.txt"}
)
print(f"Decision: {result['decision']}")
```

---

## Performance Considerations

- **Latency Target:** p95 ≤ 150ms
- **Throughput:** Supports 100+ requests/second per instance
- **Caching:** Redis caching for policy evaluations
- **Connection Pooling:** Database connections are pooled
- **Model Loading:** Models are loaded once at startup
- **Async Processing:** Non-blocking I/O for all operations

---

## Security

- **Secret Redaction:** Sensitive data is automatically redacted from logs
- **CORS:** Configurable CORS origins
- **Rate Limiting:** Per-agent rate limiting
- **Input Validation:** All inputs are validated against schemas
- **SQL Injection Protection:** Parameterized queries only
- **XSS Protection:** JSON-only responses

---

## Monitoring

Recommended monitoring metrics:
- `safety_proxy_requests_total` - Total requests by status
- `safety_proxy_latency_seconds` - Request latency distribution
- `safety_proxy_errors_total` - Errors by type
- `safety_proxy_model_scores` - Safety model score distribution
- `safety_proxy_rules_hit` - Policy rule trigger counts

---

## Support

For API issues or questions:
- Check `/health` and `/admin/health/detailed` endpoints
- Review logs for detailed error information
- Consult the RUNBOOK.md for operational guidance
- Check trace IDs in Grafana for request correlation
