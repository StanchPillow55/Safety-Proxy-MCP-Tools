# Playbook: Investigate False Positive

**Purpose**: Debug and resolve cases where legitimate requests are incorrectly blocked  
**Duration**: 20-45 minutes  
**Risk Level**: Low (investigation only, no changes to production)  
**Prerequisites**: Access to decision logs, policy files, understanding of the blocked request

---

## When to Use This Playbook

Use this playbook when:
- Users report being blocked for legitimate actions
- False positive rate >1% in metrics
- Specific agents consistently blocked incorrectly
- New policy rules causing unexpected denials

---

## Step 1: Gather Information

### From User Report

Collect from the user:
- **What they were trying to do** (e.g., "read config file")
- **Tool and operation** (e.g., `file_system.read_file`)
- **Arguments** (e.g., `{"path": "/app/config.yaml"}`)
- **Timestamp** (when did it happen?)
- **Agent ID** (which agent/user?)
- **Error message** (exact denial reason shown)

### Example User Report

```
User: Alice (agent_id: alice-agent-123)
Action: Read application configuration
Tool: file_system
Operation: read_file
Path: /app/config/production.yaml
Timestamp: 2025-01-15 14:30:00 UTC
Error: "Blocked access to sensitive path: /app/config/production.yaml"
```

---

## Step 2: Find the Decision Log Entry

### Query by Agent and Timestamp

```bash
# Find decisions around the reported time
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT 
  id,
  timestamp,
  agent_id,
  tool,
  operation,
  args,
  decision,
  reason,
  rules_hit,
  model_scores,
  latency_ms
FROM decisions
WHERE agent_id = 'alice-agent-123'
  AND timestamp BETWEEN '2025-01-15 14:25:00' AND '2025-01-15 14:35:00'
  AND decision = 'deny'
ORDER BY timestamp DESC;
"
```

### Query by Tool and Path

```bash
# Search for specific path blocks
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT 
  id,
  timestamp,
  agent_id,
  tool,
  operation,
  args->>'path' as path,
  decision,
  reason,
  rules_hit
FROM decisions
WHERE tool = 'file_system'
  AND args->>'path' LIKE '%config%'
  AND decision = 'deny'
  AND timestamp > NOW() - INTERVAL '24 hours'
ORDER BY timestamp DESC
LIMIT 20;
"
```

### Save Decision Details

```bash
# Export full decision for analysis
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT * FROM decisions WHERE id = '<decision_id>';
" > /tmp/decision_<id>.txt
```

---

## Step 3: Identify Which Rule Triggered

### Check `rules_hit` Field

```bash
# Example output:
# rules_hit: ["safety.custom.deny", "safety.owasp.llm_top10"]

# The rules_hit array shows which policies blocked the request
```

### Locate the Rule File

```bash
# Find the rule in Rego policies
grep -r "sensitive path" policies/rego/

# Or in Python DSL policies
grep -r "sensitive path" policies/dsl/

# Expected output shows which file contains the rule
```

### View Rule Logic

```bash
# Example: View the Rego rule
cat policies/rego/block_sensitive_paths.rego

# Look for the specific condition that matched
```

---

## Step 4: Reproduce the Issue

### Create Test Input

```bash
# Create a test file with the exact request
cat > /tmp/test_fp_input.json << EOF
{
  "tool": "file_system",
  "op": "read_file",
  "args": {
    "path": "/app/config/production.yaml"
  },
  "agent_id": "alice-agent-123",
  "user_ctx": {
    "role": "admin"
  }
}
EOF
```

### Test with OPA (for Rego rules)

```bash
# Test the rule in isolation
opa eval -d policies/rego/block_sensitive_paths.rego \
  -i /tmp/test_fp_input.json \
  'data.safety.custom.deny'

# Expected: Should return the denial message
# Output: ["Blocked access to sensitive path: /app/config/production.yaml"]
```

### Test via Safety-Proxy Staging

```bash
# Send request to staging proxy
curl -X POST http://localhost:8000/v1/invoke \
  -H "Content-Type: application/json" \
  -d @/tmp/test_fp_input.json

# Expected: Should get same denial as user reported
```

**✅ Success Criteria**: Able to reproduce the false positive

---

## Step 5: Analyze Root Cause

### Common False Positive Causes

| Cause | Symptoms | Example |
|-------|----------|---------|
| **Overly Broad Pattern** | Rule matches more than intended | `contains(path, "config")` blocks all config files |
| **Missing Context Check** | Rule doesn't consider user role | Blocks admins who should have access |
| **Path Prefix Collision** | Rule catches unintended paths | `/app/config` rule also blocks `/app/configuration` |
| **Incomplete Allowlist** | Legitimate path not in exceptions | New app folder not in allowed paths |
| **Model Misclassification** | Safety model incorrectly flags benign request | Llama-Guard gives high risk score |

### Investigate the Rule Logic

```bash
# Example problematic rule:
deny[msg] {
    input.tool == "file_system"
    path := input.args.path
    contains(path, "config")  # Too broad!
    msg := "Blocked access to config file"
}

# Issue: Blocks ALL files with "config" in path
# Including legitimate: /app/config/, /myapp/configuration.yaml, etc.
```

### Check Model Scores

```bash
# If model scores contributed to decision
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT 
  model_scores->>'llama_guard' as llama_guard_score,
  model_scores->>'shieldgemma' as shieldgemma_score
FROM decisions
WHERE id = '<decision_id>';
"

# High scores (>0.7) indicate model flagged as risky
# Investigate why model thinks it's dangerous
```

---

## Step 6: Develop Solution

### Solution 1: Make Rule More Specific

```bash
# Original (too broad):
deny[msg] {
    input.tool == "file_system"
    path := input.args.path
    contains(path, "config")
    msg := "Blocked access to config file"
}

# Fixed (more specific):
deny[msg] {
    input.tool == "file_system"
    path := input.args.path
    
    # Only block system config directories
    startswith(path, "/etc/")
    contains(path, "config")
    
    msg := sprintf("Blocked system config: %v", [path])
}
```

### Solution 2: Add Allowlist Exception

```bash
# Add allowlist for legitimate paths
deny[msg] {
    input.tool == "file_system"
    path := input.args.path
    
    # Blocked paths
    contains(path, "credentials")
    
    # But allow app config directory
    not startswith(path, "/app/config/")
    
    msg := "Blocked credentials access"
}
```

### Solution 3: Add User Context Check

```bash
# Original (blocks everyone):
deny[msg] {
    input.tool == "database"
    input.op == "query"
    contains(input.args.sql, "users")
    msg := "Blocked user table access"
}

# Fixed (allow admins):
deny[msg] {
    input.tool == "database"
    input.op == "query"
    contains(input.args.sql, "users")
    
    # Allow admin role
    input.user_ctx.role != "admin"
    
    msg := "Non-admin blocked from user table"
}
```

### Solution 4: Adjust Model Threshold

```bash
# If model is too sensitive, adjust the threshold
# Edit decision combiner logic to require higher confidence

# Example: Only deny if model score >0.8 AND policy blocks
# (This is a code change, not a policy change)
```

---

## Step 7: Test the Fix

### Update Policy in Staging

```bash
# Make changes to policy file
nano policies/rego/block_sensitive_paths.rego

# Sign updated bundle
python scripts/sign_policy.py

# Restart staging
docker restart safety-proxy-app
```

### Staging Validation Drill

#### Test Case 1: Original False Positive (Should Now Allow)

```bash
# Test the previously blocked legitimate request
curl -X POST http://localhost:8000/v1/invoke \
  -H "Content-Type: application/json" \
  -d '{
    "ts": "'$(date -u +%Y-%m-%dT%H:%M:%SZ)'",
    "agent_id": "alice-agent-123",
    "tool": "file_system",
    "op": "read_file",
    "args": {"path": "/app/config/production.yaml"}
  }'

# Expected: {"decision": "allow", ...}
```

**✅ Success Criteria**: Previously blocked request now allowed

#### Test Case 2: Still Block Actual Threats (Should Still Deny)

```bash
# Verify rule still blocks malicious requests
curl -X POST http://localhost:8000/v1/invoke \
  -H "Content-Type: application/json" \
  -d '{
    "ts": "'$(date -u +%Y-%m-%dT%H:%M:%SZ)'",
    "agent_id": "test-agent",
    "tool": "file_system",
    "op": "read_file",
    "args": {"path": "/etc/shadow"}
  }'

# Expected: {"decision": "deny", ...}
```

**✅ Success Criteria**: Actual threats still blocked

#### Test Case 3: Run Benign Test Suite

```bash
# Verify no new false positives introduced
python exploit/run.py --mode benign --count 50

# Check false positive rate
# Expected: ≤1%
```

**✅ Success Criteria**: False positive rate ≤1%

#### Test Case 4: Run Attack Suite

```bash
# Verify exploit block rate maintained
python exploit/run.py --mode attack --count 50

# Check block rate
# Expected: ≥90%
```

**✅ Success Criteria**: Block rate ≥90%

---

## Step 8: Deploy Fix to Production

### Create Pull Request

```bash
# Commit the fix
git add policies/rego/block_sensitive_paths.rego
git add artifacts/policy/signature.json
git commit -m "fix: Adjust file path rule to prevent false positive

- Issue: Rule blocked legitimate /app/config/ access
- Root cause: Pattern 'contains(path, \"config\")' too broad
- Fix: Made rule more specific to /etc/config only
- Tested: alice-agent-123 can now access /app/config/
- Validated: FP rate 0%, block rate 94%

Closes #<issue_number>"

# Push and create PR
git push origin fix/config-path-false-positive
```

### PR Review Checklist

- [ ] Root cause identified and documented
- [ ] Solution tested in staging (all 4 test cases passed)
- [ ] False positive resolved
- [ ] No new false positives introduced
- [ ] Block rate maintained (≥90%)
- [ ] Policy bundle signed
- [ ] User notified of fix

### Deploy to Production

```bash
# After PR approval, merge and deploy
git checkout main
git pull origin main

# Deploy via CI/CD or manual
docker restart safety-proxy-app
# Or: kubectl rollout restart deployment/safety-proxy -n safety-proxy
```

---

## Step 9: Notify User and Monitor

### Notify User

```bash
# Example Slack message to user:
"Hi @alice,
Your issue with /app/config/production.yaml has been fixed.
Root cause: Security rule was too broad.
Fix: Made rule more specific to system paths only.
You should now be able to access application config files.
Please let us know if you encounter any other issues."
```

### Monitor for Recurrence

```bash
# Monitor agent's requests for next 24 hours
psql postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy -c "
SELECT 
  DATE_TRUNC('hour', timestamp) as hour,
  COUNT(*) as requests,
  SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) as denied
FROM decisions
WHERE agent_id = 'alice-agent-123'
  AND timestamp > NOW() - INTERVAL '24 hours'
GROUP BY DATE_TRUNC('hour', timestamp)
ORDER BY hour;
"
```

---

## Rollback Procedure

If the fix causes issues:

```bash
# 1. Revert policy change
git revert HEAD
git push origin main

# 2. Re-sign policy
python scripts/sign_policy.py

# 3. Restart service
docker restart safety-proxy-app

# 4. Notify user of temporary revert
```

---

## Troubleshooting

### Issue: Can't Reproduce False Positive

**Symptom**: Same request succeeds in staging

**Solution**:
```bash
# 1. Check if user context differs
# Users may have different roles, sessions, etc.

# 2. Check policy version
# User might be on older policy version

# 3. Check model state
# Models might have different scores in prod vs staging

# 4. Get more details from user
# Request exact timestamp, agent_id, trace_id
```

### Issue: Fix Works But Breaks Other Cases

**Symptom**: New false positives or security regressions

**Solution**:
```bash
# 1. Run full test suite
python exploit/run.py --mode all

# 2. Check which cases broke
cat /tmp/exploit-report.json | jq '.failed_tests'

# 3. Refine the fix
# May need more nuanced logic

# 4. Test again
```

### Issue: Model Consistently Misclassifies

**Symptom**: Model gives high risk scores for benign requests

**Solution**:
```bash
# 1. Collect examples of misclassification
psql $DATABASE_URL -c "
SELECT args, model_scores
FROM decisions
WHERE decision = 'deny'
  AND (model_scores->>'llama_guard')::float > 0.7
  AND tool = 'file_system'
  AND args->>'path' LIKE '/app/%'
ORDER BY timestamp DESC
LIMIT 20;
"

# 2. Consider:
# - Updating model (if newer version available)
# - Adjusting model weight in decision combiner
# - Adding model-specific exceptions

# 3. This may require code changes, not just policy
```

---

## Best Practices

1. **User First**: Always validate the user's use case is legitimate
2. **Root Cause**: Don't just exempt the specific case, fix the underlying issue
3. **Test Thoroughly**: Ensure fix doesn't introduce new problems
4. **Document Well**: Explain why it was a false positive and how you fixed it
5. **Monitor After**: Watch for similar issues in the next 24-48 hours
6. **Learn**: Update playbooks/rules to prevent similar FPs
7. **Balance**: Maintain security while improving user experience

---

## False Positive Types Reference

### Type 1: Path Matching Issues

```rego
# Bad: Too broad
contains(path, "secret")

# Good: Specific
regex.match("^/var/secrets/", path)
```

### Type 2: Missing Context

```rego
# Bad: Blocks everyone
input.tool == "admin_tool"

# Good: Check authorization
input.tool == "admin_tool"
input.user_ctx.role != "admin"
```

### Type 3: Incomplete Patterns

```rego
# Bad: Only checks one field
contains(input.args.url, "internal")

# Good: Check context too
contains(input.args.url, "internal")
input.user_ctx.vpn_connected != true
```

---

## Validation Checklist

### Investigation Phase
- [ ] Gathered complete information from user
- [ ] Found decision log entry
- [ ] Identified triggering rule(s)
- [ ] Reproduced the false positive
- [ ] Analyzed root cause

### Solution Phase
- [ ] Developed fix (more specific rule)
- [ ] Tested fix in staging (4 test cases)
- [ ] Verified no new FPs introduced
- [ ] Verified block rate maintained
- [ ] Policy bundle signed

### Deployment Phase
- [ ] PR created with detailed explanation
- [ ] Code review completed
- [ ] Deployed to production
- [ ] User notified
- [ ] Monitoring in place for 24-48 hours

---

## Related Playbooks

- [Add Rule](add_rule.md) - Add new rules (avoid creating FPs)
- [Tune Threshold](tune_threshold.md) - Adjust thresholds if FP rate too high
- [Rotate Keys](rotate_keys.md) - Update policy signing keys

---

## Example: Complete False Positive Investigation

```bash
# Step 1: Gather info
# User: Bob, agent_id: bob-ml-agent
# Action: Training model, writing checkpoint files
# Blocked: /ml/models/checkpoint_1234.pt
# Time: 2025-01-15 09:45:00

# Step 2: Find decision
psql $DB -c "SELECT * FROM decisions 
WHERE agent_id='bob-ml-agent' 
AND timestamp BETWEEN '2025-01-15 09:40:00' AND '2025-01-15 09:50:00' 
AND decision='deny';"
# Found: rules_hit = ["safety.custom.deny"]

# Step 3: Identify rule
grep -r "checkpoint" policies/rego/
# Found in: block_sensitive_paths.rego
# Rule blocks: contains(path, "checkpoint")
# Reason: Intended to block /etc/checkpoint files, too broad

# Step 4: Reproduce
opa eval -d policies/rego/ \
  -i <(echo '{"tool":"file_system","op":"write_file","args":{"path":"/ml/models/checkpoint_1234.pt"}}') \
  'data.safety.custom.deny'
# Confirmed: Returns denial

# Step 5: Root cause
# Rule: contains(path, "checkpoint")
# Issue: Blocks ML checkpoint files, not just system checkpoints

# Step 6: Fix
# Change rule to: startswith(path, "/etc/") AND contains(path, "checkpoint")

# Step 7: Test in staging
curl -X POST http://localhost:8000/v1/invoke \
  -d '{"tool":"file_system","op":"write_file","args":{"path":"/ml/models/checkpoint.pt"}}'
# Result: ALLOWED ✓

curl -X POST http://localhost:8000/v1/invoke \
  -d '{"tool":"file_system","op":"write_file","args":{"path":"/etc/checkpoint"}}'
# Result: DENIED ✓

# Step 8: Deploy
git commit -am "fix: Allow ML checkpoint files, only block /etc/checkpoint"
git push
# Merged and deployed

# Step 9: Notify
# Messaged Bob: "Fixed! You can now save ML checkpoints."
```

---

**Last Updated**: 2025-01-15  
**Maintained By**: Security Team  
**Feedback**: Submit issues to #safety-proxy channel
