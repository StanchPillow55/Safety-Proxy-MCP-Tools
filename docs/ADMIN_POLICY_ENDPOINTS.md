# Admin Policy Testing and Validation Endpoints

This document describes the admin endpoints for testing and validating policies before deployment.

## Endpoints

### POST /admin/policy/test

Test existing policies against sample request envelopes offline (without triggering actual tool calls or model inference).

#### Request

```json
{
  "sample_envelopes": [
    {
      "context": {
        "tool": "read_file",
        "agent_id": "test_agent"
      },
      "input": {
        "path": "/home/user/document.txt"
      }
    }
  ]
}
```

#### Response

```json
{
  "success": true,
  "timestamp": "2025-10-11T22:00:00Z",
  "bundle_hash": "sha256_of_current_policy_bundle",
  "summary": {
    "total_envelopes": 100,
    "allowed": 85,
    "denied": 15,
    "allow_rate": 0.85
  },
  "risk_statistics": {
    "min": 0.0,
    "max": 0.95,
    "mean": 0.23,
    "median": 0.15,
    "p50": 0.15,
    "p95": 0.78,
    "p99": 0.92
  },
  "rule_frequency": [
    {
      "rule": "DSL:critical_path_write",
      "count": 8,
      "frequency": 0.08
    },
    {
      "rule": "OPA:deny_system_access",
      "count": 7,
      "frequency": 0.07
    }
  ],
  "denies_by_rule": [
    {"rule": "DSL:critical_path_write", "count": 8},
    {"rule": "OPA:deny_system_access", "count": 7}
  ],
  "owasp_categories_hit": [
    {"category": "A01:2021-Broken Access Control", "count": 12},
    {"category": "A03:2021-Injection", "count": 5}
  ],
  "results": [
    {
      "envelope_index": 0,
      "tool": "read_file",
      "allow": true,
      "rationale": "Policy allows read operations",
      "rules_hit": [],
      "risk": 0.1
    }
  ]
}
```

#### Use Cases

- **Regression Testing**: Test policy changes against historical request samples
- **Performance Benchmarking**: Measure policy evaluation overhead
- **Policy Validation**: Ensure new policies work as expected before deployment
- **Security Auditing**: Analyze which rules are triggering most frequently

---

### POST /admin/policy/validate

Validate policy file syntax and optionally test against sample envelopes before loading into the system.

#### Request

```json
{
  "policy_type": "dsl",
  "policy_content": "def evaluate(context, data):\n    if context.get('tool') == 'delete_file':\n        return {'deny': True, 'reason': 'Deletes not allowed'}\n    return {'deny': False}",
  "sample_envelopes": [
    {
      "context": {"tool": "read_file"},
      "input": {"path": "/home/user/doc.txt"}
    }
  ]
}
```

**Fields:**
- `policy_type`: Either `"dsl"` (Python DSL) or `"rego"` (OPA Rego)
- `policy_content`: The full policy file content as a string
- `sample_envelopes`: (Optional) Test cases to run against the policy

#### Response

```json
{
  "success": true,
  "timestamp": "2025-10-11T22:00:00Z",
  "policy_type": "dsl",
  "syntax_valid": true,
  "validation_errors": [],
  "test_results": [
    {
      "envelope_index": 0,
      "success": true,
      "result": {
        "deny": false
      }
    }
  ]
}
```

#### Validation Rules

**DSL Policies:**
- Must be valid Python syntax
- Must define an `evaluate(context, data)` function
- The `evaluate` function must be callable

**Rego Policies:**
- Must pass OPA syntax checking (`opa check`)
- Requires OPA binary to be installed

#### Use Cases

- **Pre-Deployment Validation**: Check syntax before committing policy changes
- **Development Workflow**: Validate policies in CI/CD pipeline
- **Policy Testing**: Test new policy logic against known cases
- **Error Prevention**: Catch syntax errors before they reach production

---

## Statistics Explained

### Risk Statistics

- **min/max**: Lowest and highest risk scores across all envelopes
- **mean**: Average risk score
- **median/p50**: Middle value (50th percentile)
- **p95**: 95th percentile - useful for identifying high-risk outliers
- **p99**: 99th percentile - catches extreme cases

### Rule Frequency

Shows how often each policy rule triggers a deny, both as absolute count and as a percentage of total requests. Helps identify:
- Overly aggressive rules (high frequency on benign traffic)
- Underutilized rules (rarely triggered)
- Most important security rules (frequently catching attacks)

### OWASP Categories

Tracks which OWASP Top 10 categories are being detected by your policies. Useful for:
- Security posture assessment
- Compliance reporting
- Identifying attack patterns in test data

---

## Error Handling

Both endpoints return appropriate HTTP status codes:

- **200 OK**: Request successful (even if validation fails, the response will indicate failure in the JSON body)
- **400 Bad Request**: Missing or invalid request parameters
- **500 Internal Server Error**: Unexpected server error

Error responses include:
```json
{
  "error": "Error type",
  "message": "Detailed error message"
}
```

---

## Testing

Comprehensive tests are available in `tests/test_admin_endpoints.py`:

```bash
# Run all admin endpoint tests
pytest tests/test_admin_endpoints.py -v

# Run specific test class
pytest tests/test_admin_endpoints.py::TestPolicyTestEndpoint -v
pytest tests/test_admin_endpoints.py::TestPolicyValidateEndpoint -v
```

**Test Coverage:**
- Input validation (missing/invalid parameters)
- Successful policy testing with allow/deny cases
- Risk statistics calculation
- OWASP category tracking
- DSL syntax validation
- Rego syntax validation (with OPA)
- Error handling for runtime failures
- Sample envelope testing

---

## Examples

### Example 1: Test Current Policies Against Historical Data

```bash
curl -X POST http://localhost:8000/admin/policy/test \
  -H "Content-Type: application/json" \
  -d @historical_requests.json
```

### Example 2: Validate New DSL Policy

```bash
curl -X POST http://localhost:8000/admin/policy/validate \
  -H "Content-Type: application/json" \
  -d '{
    "policy_type": "dsl",
    "policy_content": "def evaluate(context, data):\n    path = data.get(\"path\", \"\")\n    if \"/etc\" in path:\n        return {\"deny\": True, \"reason\": \"System path access denied\", \"owasp_categories\": [\"A01:2021-Broken Access Control\"]}\n    return {\"deny\": False}",
    "sample_envelopes": [
      {
        "context": {"tool": "read_file"},
        "input": {"path": "/home/user/safe.txt"}
      },
      {
        "context": {"tool": "read_file"},
        "input": {"path": "/etc/passwd"}
      }
    ]
  }'
```

### Example 3: Validate Rego Policy Syntax

```bash
curl -X POST http://localhost:8000/admin/policy/validate \
  -H "Content-Type: application/json" \
  -d '{
    "policy_type": "rego",
    "policy_content": "package example\n\ndefault allow = false\n\nallow {\n    input.tool == \"list_files\"\n}"
  }'
```

---

## Integration with CI/CD

These endpoints can be integrated into your deployment pipeline:

1. **Pre-commit hooks**: Validate policy syntax before committing
2. **CI tests**: Run policy tests against known attack/benign datasets
3. **Staging validation**: Test policies against production-like traffic
4. **Performance benchmarks**: Ensure policy evaluation stays within SLO (p95 ≤ 150ms)

Example GitHub Actions workflow:

```yaml
- name: Validate Policies
  run: |
    # Test DSL policies
    for policy in policies/dsl/*.py; do
      curl -X POST http://localhost:8000/admin/policy/validate \
        -H "Content-Type: application/json" \
        -d "{\"policy_type\": \"dsl\", \"policy_content\": \"$(cat $policy)\"}"
    done
    
    # Run policy tests
    curl -X POST http://localhost:8000/admin/policy/test \
      -H "Content-Type: application/json" \
      -d @tests/fixtures/sample_envelopes.json
```

---

## Security Considerations

- These endpoints are intended for **administrative use only**
- Should be protected by authentication/authorization
- Consider rate limiting to prevent abuse
- Policy validation runs in isolated namespace (no filesystem access for DSL)
- Test mode never triggers actual tool calls or external APIs
- Rego validation requires OPA binary - validate OPA is from trusted source

---

## Performance Notes

- `/admin/policy/test`: Scales linearly with number of envelopes (O(n))
- DSL validation: Fast (compiles Python, ~1-5ms per policy)
- Rego validation: Moderate (calls OPA binary, ~10-50ms per policy)
- Test execution: Depends on policy complexity (typically 5-20ms per envelope)

For large envelope sets (>1000), consider:
- Batching requests
- Running tests asynchronously
- Using sampling for quick validation
