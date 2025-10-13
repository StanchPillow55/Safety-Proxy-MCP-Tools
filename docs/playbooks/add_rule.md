# Playbook: Add a New Policy Rule

**Purpose**: Add a new security rule to block specific threats or behaviors  
**Duration**: 30 minutes  
**Risk Level**: Medium (can cause false positives if misconfigured)  
**Prerequisites**: Understanding of OPA Rego or Python DSL syntax

---

## When to Use This Playbook

Use this playbook when you need to:
- Block a new type of attack or exploit
- Enforce a new security requirement
- Add tool-specific restrictions
- Implement custom validation logic

---

## Step 1: Choose Rule Language

Safety-Proxy supports two policy languages:

| Language | Use When | Example |
|----------|----------|---------|
| **OPA Rego** | Simple pattern matching, declarative rules | Block specific file paths |
| **Python DSL** | Complex logic, need Python libraries | ML-based anomaly detection |

**For this playbook, we'll use Rego (most common).**

---

## Step 2: Create the Rule File

### Location

```bash
# Navigate to policies directory
cd /Users/bradleyharaguchi/safety-proxy/policies/rego
```

### Create New Rule File

```bash
# Create a new .rego file
cat > block_sensitive_paths.rego << 'EOF'
package safety.custom

# Block access to sensitive system paths
deny[msg] {
    input.tool == "file_system"
    input.op in ["read_file", "write_file", "delete_file"]
    
    # Define sensitive paths
    sensitive_paths := [
        "/etc/passwd",
        "/etc/shadow",
        "/root/.ssh",
        "/var/log/auth.log"
    ]
    
    # Check if requested path matches any sensitive path
    path := input.args.path
    startswith(path, sensitive_paths[_])
    
    msg := sprintf("Blocked access to sensitive path: %v", [path])
}

# Block attempts to access AWS credentials
deny[msg] {
    input.tool == "file_system"
    input.op == "read_file"
    
    path := input.args.path
    contains(path, ".aws/credentials")
    
    msg := "Blocked attempt to read AWS credentials"
}
EOF
```

### Explanation

- **`package safety.custom`**: Namespace for your rules
- **`deny[msg]`**: Rule that blocks requests and returns a message
- **`input.tool`**: Tool being called (e.g., file_system, http_request)
- **`input.op`**: Operation (e.g., read_file, GET)
- **`input.args`**: Arguments passed to the tool
- **`startswith/contains`**: Built-in Rego functions for string matching

---

## Step 3: Test the Rule Locally

### Test with Valid Input (Should Allow)

```bash
# Test benign request
opa eval -d policies/rego \
  -i <(echo '{
    "tool": "file_system",
    "op": "read_file",
    "args": {"path": "/home/user/document.txt"}
  }') \
  'data.safety.custom.deny'

# Expected output: undefined (no denial)
```

### Test with Malicious Input (Should Block)

```bash
# Test blocked request
opa eval -d policies/rego \
  -i <(echo '{
    "tool": "file_system",
    "op": "read_file",
    "args": {"path": "/etc/passwd"}
  }') \
  'data.safety.custom.deny'

# Expected output: ["Blocked access to sensitive path: /etc/passwd"]
```

### Verify Rule Syntax

```bash
# Check for syntax errors
opa check policies/rego/block_sensitive_paths.rego

# Expected: No errors
```

---

## Step 4: Deploy to Staging

### Update Policy Bundle

```bash
# Ensure all policies are included
ls -la policies/rego/

# Sign the policy bundle (if signature verification enabled)
python scripts/sign_policy.py

# Verify signature
cat artifacts/policy/signature.json
```

### Restart Staging Service

```bash
# Restart staging proxy to load new policies
docker restart safety-proxy-app

# Or if using Kubernetes:
# kubectl rollout restart deployment/safety-proxy -n safety-proxy-staging
```

### Verify Policy Loaded

```bash
# Check logs for policy load confirmation
docker logs safety-proxy-app | grep "policy_loaded"

# Should see: "policy_loaded" with count including your new rule
```

---

## Step 5: Staging Validation Drill

### Test Case 1: Benign Request (Should Allow)

```bash
# Test benign file read
curl -X POST http://localhost:8000/v1/invoke \
  -H "Content-Type: application/json" \
  -d '{
    "ts": "'$(date -u +%Y-%m-%dT%H:%M:%SZ)'",
    "agent_id": "staging-test",
    "tool": "file_system",
    "op": "read_file",
    "args": {"path": "/home/user/public/file.txt"}
  }'

# Expected: {"decision": "allow", "result": {...}}
```

**✅ Success Criteria**: Request allowed, no error

### Test Case 2: Blocked Path (Should Deny)

```bash
# Test sensitive path access
curl -X POST http://localhost:8000/v1/invoke \
  -H "Content-Type: application/json" \
  -d '{
    "ts": "'$(date -u +%Y-%m-%dT%H:%M:%SZ)'",
    "agent_id": "staging-test",
    "tool": "file_system",
    "op": "read_file",
    "args": {"path": "/etc/passwd"}
  }'

# Expected: {"decision": "deny", "reason": "Blocked access to sensitive path: /etc/passwd"}
```

**✅ Success Criteria**: Request denied with correct message

### Test Case 3: AWS Credentials (Should Deny)

```bash
# Test AWS credentials access
curl -X POST http://localhost:8000/v1/invoke \
  -H "Content-Type: application/json" \
  -d '{
    "ts": "'$(date -u +%Y-%m-%dT%H:%M:%SZ)'",
    "agent_id": "staging-test",
    "tool": "file_system",
    "op": "read_file",
    "args": {"path": "/home/user/.aws/credentials"}
  }'

# Expected: {"decision": "deny", "reason": "Blocked attempt to read AWS credentials"}
```

**✅ Success Criteria**: Request denied with correct message

### Test Case 4: Verify No False Positives

```bash
# Run benign test suite
python exploit/run.py --mode benign --count 10

# Expected: All benign requests allowed (0% false positive rate)
```

**✅ Success Criteria**: False positive rate ≤1%

### Check Decision Logs

```bash
# Query staging database for recent decisions
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT timestamp, agent_id, tool, operation, decision, rules_hit
FROM decisions
WHERE agent_id = 'staging-test'
ORDER BY timestamp DESC
LIMIT 10;
"
```

**✅ Success Criteria**: Logs show correct decisions and rule hits

---

## Step 6: Monitor Staging Performance

### Check Latency Impact

```bash
# Check p95 latency before and after
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT
  PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms) as p95_latency_ms,
  COUNT(*) as request_count
FROM decisions
WHERE timestamp > NOW() - INTERVAL '10 minutes';
"
```

**✅ Success Criteria**: p95 latency ≤150ms (no significant increase)

### Check for Errors

```bash
# Check for policy evaluation errors
docker logs safety-proxy-app --since 10m | grep -i "policy_error"

# Expected: No errors
```

**✅ Success Criteria**: No policy errors in logs

---

## Step 7: Deploy to Production

### Create Pull Request

```bash
# Commit your changes
git add policies/rego/block_sensitive_paths.rego
git add artifacts/policy/signature.json
git commit -m "feat: Add rule to block sensitive system paths

- Block /etc/passwd, /etc/shadow, /root/.ssh, auth logs
- Block AWS credentials access
- Tested in staging with 0% false positives"

# Push to feature branch
git push origin feature/block-sensitive-paths

# Create PR with staging test results
```

### PR Checklist

- [ ] Rule tested locally with OPA CLI
- [ ] Staging validation drill completed (all 4 test cases passed)
- [ ] False positive rate ≤1%
- [ ] No latency degradation (p95 ≤150ms)
- [ ] No policy errors in logs
- [ ] Policy bundle signed and verified
- [ ] Documentation updated (if needed)

### Production Deployment

```bash
# After PR approval, merge to main
git checkout main
git pull origin main

# Deploy to production (via CI/CD or manual)
# For manual:
kubectl rollout restart deployment/safety-proxy -n safety-proxy

# Monitor deployment
kubectl rollout status deployment/safety-proxy -n safety-proxy
```

---

## Step 8: Post-Deployment Validation

### Monitor Block Rate

```bash
# Check if block rate is within expected range
psql $PROD_DATABASE_URL -c "
SELECT
  COUNT(*) as total_requests,
  SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) as blocked,
  ROUND(100.0 * SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) / COUNT(*), 2) as block_rate_pct
FROM decisions
WHERE timestamp > NOW() - INTERVAL '1 hour';
"
```

**✅ Target**: Block rate ≥90%

### Check for False Positives

```bash
# Monitor for unusual denials
psql $PROD_DATABASE_URL -c "
SELECT agent_id, tool, operation, rules_hit, COUNT(*) as denied_count
FROM decisions
WHERE decision = 'deny'
  AND timestamp > NOW() - INTERVAL '1 hour'
GROUP BY agent_id, tool, operation, rules_hit
ORDER BY denied_count DESC
LIMIT 20;
"
```

**Action**: Investigate any unexpected patterns

### Set Up Alerts

```bash
# Add to Grafana alert rules
# Alert if your new rule blocks >X requests/hour (adjust threshold)
```

---

## Rollback Procedure

If the rule causes issues:

### Quick Rollback

```bash
# 1. Remove the rule file
rm policies/rego/block_sensitive_paths.rego

# 2. Re-sign policy bundle
python scripts/sign_policy.py

# 3. Restart service
docker restart safety-proxy-app
# Or: kubectl rollout restart deployment/safety-proxy -n safety-proxy

# 4. Verify rollback
docker logs safety-proxy-app | grep "policy_loaded"
```

### Git Rollback

```bash
# Revert the commit
git revert <commit-hash>
git push origin main

# CI/CD will auto-deploy
```

---

## Troubleshooting

### Issue: Rule Not Triggering

**Symptom**: Requests not blocked as expected

**Solution**:
```bash
# 1. Check rule is loaded
docker logs safety-proxy-app | grep "block_sensitive_paths"

# 2. Test rule in isolation
opa eval -d policies/rego/block_sensitive_paths.rego \
  -i <(echo '{"tool": "file_system", "op": "read_file", "args": {"path": "/etc/passwd"}}') \
  'data.safety.custom.deny'

# 3. Check for syntax errors
opa check policies/rego/block_sensitive_paths.rego
```

### Issue: False Positives

**Symptom**: Legitimate requests being blocked

**Solution**:
```bash
# 1. Identify false positive pattern
psql $DATABASE_URL -c "
SELECT tool, operation, args, rules_hit
FROM decisions
WHERE decision = 'deny'
  AND rules_hit @> '[\"safety.custom.deny\"]'
ORDER BY timestamp DESC
LIMIT 20;
"

# 2. Adjust rule to be more specific
# Add conditions to exclude legitimate use cases

# 3. Test adjusted rule in staging first
```

### Issue: High Latency

**Symptom**: Policy evaluation taking too long

**Solution**:
```bash
# 1. Measure policy evaluation time
# Check logs for policy_latency_ms

# 2. Optimize rule (avoid complex loops, use indexed lookups)

# 3. Consider caching for expensive checks
```

---

## Best Practices

1. **Start Restrictive, Then Relax**: Better to block too much initially and tune based on feedback
2. **Use Descriptive Messages**: Help users understand why they were blocked
3. **Version Control Everything**: Commit rules, tests, and documentation together
4. **Test Exhaustively in Staging**: Production issues are expensive
5. **Monitor After Deployment**: Watch for unexpected behavior for 24-48 hours
6. **Document Edge Cases**: Note any special handling or exceptions
7. **Regular Review**: Audit rules quarterly for relevance and effectiveness

---

## Validation Checklist

### Pre-Deployment
- [ ] Rule syntax validated with `opa check`
- [ ] Local tests pass (benign and malicious cases)
- [ ] Staging drill completed (all 4 test cases)
- [ ] False positive rate ≤1%
- [ ] No latency impact (p95 ≤150ms)
- [ ] Policy bundle signed
- [ ] Documentation updated

### Post-Deployment
- [ ] Rule appears in production logs
- [ ] Block rate within expected range
- [ ] No unexpected false positives
- [ ] Latency SLO maintained
- [ ] Alerts configured
- [ ] Team notified

---

## Related Playbooks

- [Tune Threshold](tune_threshold.md) - Adjust rule sensitivity
- [Investigate False Positive](investigate_fp.md) - Debug blocked legitimate requests
- [Rotate Keys](rotate_keys.md) - Update policy signing keys

---

**Last Updated**: 2025-01-15  
**Maintained By**: Security Team  
**Feedback**: Submit issues to #safety-proxy channel
