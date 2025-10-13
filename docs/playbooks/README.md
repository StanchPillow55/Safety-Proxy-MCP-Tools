# Safety-Proxy Operational Playbooks

Comprehensive, step-by-step guides for common operational tasks. Each playbook includes validated staging drills to ensure procedures work as documented.

---

## Available Playbooks

### 1. [Add Policy Rule](add_rule.md)

**Purpose**: Add a new security rule to block specific threats or behaviors  
**Duration**: 30 minutes  
**Risk Level**: Medium  
**When to use**: Need to block new attack types, enforce security requirements, or add tool-specific restrictions

**Staging Drill Includes**:
- ✅ 4 test cases (benign allow, blocked paths, AWS credentials, false positive check)
- ✅ Performance validation (p95 latency ≤150ms)
- ✅ Security validation (block rate ≥90%, FP rate ≤1%)
- ✅ Full rollback procedure

**Key Steps**:
1. Choose rule language (Rego or Python DSL)
2. Create and test rule locally with OPA
3. Deploy to staging
4. Run validation drill (4 test cases)
5. Monitor performance impact
6. Deploy to production
7. Post-deployment validation

---

### 2. [Tune Alert Threshold](tune_threshold.md)

**Purpose**: Adjust alerting thresholds to reduce noise or catch issues faster  
**Duration**: 15 minutes  
**Risk Level**: Low  
**When to use**: Too many false alarms, missing real incidents, SLO targets changed, or performance characteristics shifted

**Staging Drill Includes**:
- ✅ Verify thresholds loaded correctly
- ✅ Simulate alert triggering conditions
- ✅ Test alert routing to Slack
- ✅ Monitor metrics for 1 hour minimum

**Key Steps**:
1. Analyze current performance (baseline metrics)
2. Determine new threshold values
3. Update configuration (.env.local or Grafana)
4. Apply changes and restart service
5. Run staging validation drill
6. Update Grafana alert rules
7. Document changes and notify team

**Available Thresholds**:
- `ALERT_THRESHOLD_BLOCK_RATE` (default: 0.90)
- `ALERT_THRESHOLD_FP_RATE` (default: 0.01)
- `ALERT_THRESHOLD_LATENCY_MS` (default: 150)
- `MODEL_TIMEOUT_MS` (default: 5000)
- `RATE_LIMIT_RPM` (default: 100)

---

### 3. [Investigate False Positive](investigate_fp.md)

**Purpose**: Debug and resolve cases where legitimate requests are incorrectly blocked  
**Duration**: 20-45 minutes  
**Risk Level**: Low (investigation only)  
**When to use**: Users report being blocked for legitimate actions, FP rate >1%, specific agents consistently blocked

**Staging Drill Includes**:
- ✅ Reproduce false positive in staging
- ✅ Test fix allows legitimate request
- ✅ Verify actual threats still blocked
- ✅ Run full benign suite (no new FPs)
- ✅ Run attack suite (block rate maintained)

**Key Steps**:
1. Gather information from user report
2. Find decision log entry in database
3. Identify which rule triggered
4. Reproduce the issue
5. Analyze root cause
6. Develop solution (more specific rule, allowlist, context check)
7. Test fix in staging (4 test cases)
8. Deploy to production
9. Notify user and monitor

**Common FP Causes**:
- Overly broad pattern matching
- Missing user context checks
- Path prefix collisions
- Incomplete allowlists
- Model misclassification

---

### 4. [Rotate Policy Signing Keys](rotate_keys.md)

**Purpose**: Rotate Ed25519 keys used for policy bundle signature verification  
**Duration**: 30 minutes  
**Risk Level**: Medium  
**When to use**: Scheduled rotation (every 90 days), key compromise suspected, personnel changes, or compliance requirements

**Staging Drill Includes**:
- ✅ Policy loading with new keys
- ✅ Signature verification success
- ✅ Policy decisions working correctly
- ✅ Tampered signature detection

**Key Steps**:
1. Generate new Ed25519 keypair
2. Store keys securely (Vault, K8s secrets)
3. Re-sign all policy bundles
4. Deploy to staging
5. Run validation drill (4 test cases)
6. Deploy to production
7. Post-deployment validation
8. Document rotation

**Security Features**:
- Ed25519 digital signatures
- Private key in HashiCorp Vault (production)
- Public key verification on policy load
- Tamper detection
- Rollback capability with archived keys

---

## Quick Reference Matrix

| Playbook | Duration | Risk | Validation Tests | Rollback Time |
|----------|----------|------|------------------|---------------|
| **Add Rule** | 30 min | Medium | 4 test cases | 5 min |
| **Tune Threshold** | 15 min | Low | 4 test cases | 2 min |
| **Investigate FP** | 20-45 min | Low | 4 test cases | 5 min |
| **Rotate Keys** | 30 min | Medium | 4 test cases | 10 min |

---

## Playbook Structure

All playbooks follow a consistent format:

1. **Purpose & Prerequisites**: What the playbook does and what you need
2. **When to Use**: Specific scenarios for using this playbook
3. **Step-by-Step Instructions**: Detailed commands and explanations
4. **Staging Validation Drill**: Required tests before production deployment
5. **Deployment Procedure**: Production rollout steps
6. **Post-Deployment Validation**: Monitoring and verification
7. **Rollback Procedure**: How to revert if issues occur
8. **Troubleshooting**: Common issues and solutions
9. **Best Practices**: Tips for success
10. **Validation Checklist**: Pre/during/post checklists

---

## Staging Validation Requirements

**Every playbook must pass staging validation before production deployment:**

### Minimum Test Cases

Each playbook includes **4 test cases minimum**:
1. Positive case (should work)
2. Negative case (should fail/block)
3. Edge case (boundary condition)
4. Performance/impact check

### Success Criteria

All validation drills must meet:
- ✅ All test cases pass
- ✅ No errors in logs
- ✅ Performance SLOs maintained (p95 ≤150ms)
- ✅ Security SLOs maintained (block rate ≥90%, FP rate ≤1%)
- ✅ Service remains healthy throughout

### Validation Checklist

**Pre-Deployment**:
- [ ] Staging environment available
- [ ] All dependencies running
- [ ] Test data prepared
- [ ] Rollback plan ready

**During Validation**:
- [ ] All test cases executed
- [ ] Results documented
- [ ] Performance measured
- [ ] Logs checked for errors

**Post-Validation**:
- [ ] All tests passed
- [ ] Metrics within SLOs
- [ ] No unexpected side effects
- [ ] Approved for production

---

## Using These Playbooks

### For New Engineers

1. Start with **[Tune Threshold](tune_threshold.md)** (easiest, lowest risk)
2. Then try **[Investigate FP](investigate_fp.md)** (builds diagnostic skills)
3. Next **[Add Rule](add_rule.md)** (introduces policy authoring)
4. Finally **[Rotate Keys](rotate_keys.md)** (most complex)

### For On-Call Engineers

Keep these playbooks bookmarked for quick reference during incidents. Each provides:
- Copy-paste commands (no typing errors)
- Expected outputs (know what success looks like)
- Troubleshooting steps (when things go wrong)
- Rollback procedures (quick recovery)

### For Security Engineers

Use these to:
- Add new security rules systematically
- Investigate and fix false positives
- Maintain key rotation schedule
- Tune detection thresholds

---

## Best Practices

### 1. Always Use Staging First
Never skip staging validation. Production issues are expensive and risky.

### 2. Follow the Checklist
Each playbook has validation checklists. Check every box before proceeding.

### 3. Document Everything
Record what you did, why you did it, and what the results were.

### 4. Test Rollback
Before deploying to production, verify the rollback procedure works.

### 5. Monitor After Deployment
Watch metrics for 24-48 hours after any production change.

### 6. Keep Playbooks Updated
If you find an issue or improvement, update the playbook immediately.

---

## Validation Results Log

Track playbook validations:

```bash
# Create validation log entry
cat >> docs/playbook_validation_log.md << EOF

## $(date +%Y-%m-%d) - [Playbook Name]

**Engineer**: $USER
**Playbook**: [playbook-name.md](playbook-name.md)
**Environment**: Staging
**Result**: ✅ PASSED / ❌ FAILED

### Test Results
- Test Case 1: ✅
- Test Case 2: ✅
- Test Case 3: ✅
- Test Case 4: ✅

### Metrics
- Performance: p95 latency 95ms (✅ ≤150ms)
- Security: Block rate 94% (✅ ≥90%)
- False Positives: 0% (✅ ≤1%)

### Issues Encountered
- None / [Description of issues and how resolved]

### Notes
- [Any additional observations or recommendations]

EOF
```

---

## Continuous Improvement

### Feedback Process

Found an issue or have a suggestion?

1. **During playbook execution**: Take notes of any problems
2. **After completion**: Submit feedback
3. **Create PR**: Update the playbook with improvements
4. **Review**: Team reviews and merges

### Feedback Channels

- **Slack**: #safety-proxy channel
- **GitHub Issues**: Tag with `playbook` label
- **PR**: Direct playbook updates
- **Team Meetings**: Discuss during retrospectives

---

## Related Documentation

- **[RUNBOOK](../RUNBOOK.md)**: Incident response procedures
- **[SECURITY](../SECURITY.md)**: Security policy and reporting
- **[WARP](../../WARP.md)**: Project overview and development guide
- **[Exploit Suite](../../exploit/README.md)**: Security testing framework

---

## Playbook Maintenance

### Review Schedule

- **Monthly**: Check for outdated commands or links
- **Quarterly**: Validate all staging drills still work
- **After incidents**: Update with lessons learned
- **Version changes**: Update for new Safety-Proxy versions

### Version Control

All playbooks are version controlled in Git:
- Changes go through PR review
- Breaking changes require major version bump
- Backward compatibility maintained when possible

---

## Summary Statistics

| Metric | Value |
|--------|-------|
| **Total Playbooks** | 4 |
| **Total Lines** | 2,519 |
| **Total Test Cases** | 16 (4 per playbook) |
| **Average Duration** | 24 minutes |
| **Coverage** | Policy management, alerting, false positives, key rotation |

---

**Last Updated**: 2025-01-15  
**Maintained By**: Security Team & SRE Team  
**Feedback**: Submit issues to #safety-proxy channel or create GitHub PR
