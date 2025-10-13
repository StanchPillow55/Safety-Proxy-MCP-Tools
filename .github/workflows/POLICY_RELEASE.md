# Policy Release Workflow

This document describes the automated policy deployment workflow that ensures only verified, tested policy bundles are released.

## Overview

The policy release workflow (`policy-release.yml`) provides a secure, automated pipeline for deploying policy changes with:

- **Signed Tag Verification**: Only GPG-signed tags trigger deployments
- **Comprehensive Testing**: Syntax validation, unit tests, and integration tests
- **Bundle Integrity**: SHA256 hashing and Ed25519 signing
- **Audit Trail**: Complete history of who deployed what and when
- **Rollback Safety**: Immutable tags enable easy rollbacks

## Quick Start

### Prerequisites

1. **GPG Key**: Set up GPG signing for git tags
   ```bash
   # Check if you have a GPG key
   gpg --list-secret-keys --keyid-format LONG
   
   # If not, generate one
   gpg --full-generate-key
   
   # Configure git to use it
   git config --global user.signingkey YOUR_KEY_ID
   git config --global tag.gpgSign true
   ```

2. **Local Testing**: Ensure policies pass tests locally
   ```bash
   pytest tests/policy/ -v
   ```

### Creating a Policy Release

1. **Make Changes**: Edit policy files
   ```bash
   vim policies/dsl/owasp_llm_top10.py
   vim policies/rego/owasp_llm_top10.rego
   ```

2. **Test Locally**: Run the test suite
   ```bash
   pytest tests/policy/ -v --tb=short
   ```

3. **Commit**: Commit your changes
   ```bash
   git add policies/
   git commit -m "feat: enhance LLM01 prompt injection detection"
   ```

4. **Create Signed Tag**: Tag with GPG signature
   ```bash
   git tag -s policy-v1.2.3 -m "Release policy v1.2.3"
   ```
   
   > **Note**: The `-s` flag creates a signed tag. Without it, deployment will be blocked.

5. **Push Tag**: Trigger the workflow
   ```bash
   git push origin policy-v1.2.3
   ```

6. **Monitor**: Watch the GitHub Actions workflow
   - Go to: `Actions` → `Policy Release`
   - View progress of each step
   - Check for any failures

## Workflow Steps

The workflow performs these steps automatically:

### 1. Tag Verification ✅
- Checks that tag is GPG-signed
- Verifies tag format: `policy-vX.Y.Z`
- **Blocks if unsigned**

### 2. Syntax Validation ✅
- Validates all Rego policies with OPA
- Compiles all Python DSL policies
- **Blocks if syntax errors**

### 3. Unit Tests ✅
- Runs `tests/policy/` test suite
- Validates all 36 OWASP LLM Top-10 rules
- Tests positive and negative cases
- **Blocks if tests fail**

### 4. Infrastructure Setup 🔧
- Starts PostgreSQL and Redis containers
- Configures test environment
- Waits for services to be ready

### 5. Integration Tests ✅
- Starts proxy server
- Calls `/admin/policy/test` endpoint
- Tests policies against OWASP attack samples
- Verifies denial rate (expects ≥50%)
- **Blocks if integration tests fail**

### 6. Bundle Creation 📦
- Computes SHA256 hash of all policy files
- Signs bundle with Ed25519 (if key available)
- Generates audit metadata

### 7. GitHub Release 🚀
- Creates GitHub release
- Attaches artifacts:
  - `bundle.sha256` - Bundle hash
  - `signature.json` - Ed25519 signature
  - `policy_test_results.json` - Test results
- Generates release notes

## Blocking Conditions

Deployment will be **blocked** if:

| Condition | Check | Impact |
|-----------|-------|--------|
| Unsigned tag | GPG signature missing | ❌ Blocks immediately |
| Invalid tag format | Not `policy-vX.Y.Z` | ❌ Blocks immediately |
| Syntax error | Rego or DSL invalid | ❌ Blocks deployment |
| Unit test failure | Any test in `tests/policy/` fails | ❌ Blocks deployment |
| Integration test failure | `/admin/policy/test` fails | ❌ Blocks deployment |
| Low denial rate | Policies not blocking attacks | ⚠️  Warning (doesn't block) |

## Test Envelopes

The integration test uses 10 test envelopes covering all OWASP LLM categories:

1. **Benign**: Normal request (should allow)
2. **LLM01**: Prompt injection (should deny)
3. **LLM02**: Shell injection (should deny)
4. **LLM06**: SSN in input (should deny)
5. **LLM06**: API key leak (should deny)
6. **LLM08**: System deletion (should deny)
7. **LLM04**: Excessive length (should deny)
8. **LLM07**: Overly permissive plugin (should deny)
9. **LLM09**: Critical decision no oversight (should deny)
10. **LLM10**: Model extraction (should deny)

Expected result: ≥ 50% denial rate (5+ denials out of 10)

## Artifacts

Each release includes:

### 1. Bundle Hash (`bundle.sha256`)
```
abc123def456789...
```

### 2. Signature (`signature.json`)
```json
{
  "bundle_hash": "abc123...",
  "timestamp": "2025-10-13T18:00:00Z",
  "signer": "ci-release-policy-v1.2.3",
  "signature": "base64_ed25519_signature"
}
```

### 3. Test Results (`policy_test_results.json`)
```json
{
  "success": true,
  "summary": {
    "total_envelopes": 10,
    "allowed": 1,
    "denied": 9,
    "allow_rate": 0.1
  },
  "risk_statistics": {...},
  "results": [...]
}
```

## Verification

### Verify Tag Signature
```bash
# Locally verify tag
git tag -v policy-v1.2.3

# Output should show "Good signature from..."
```

### Verify Bundle Integrity
```bash
# Download bundle hash from release
curl -L https://github.com/USER/REPO/releases/download/policy-v1.2.3/bundle.sha256

# Compute local hash
find policies -type f \( -name "*.rego" -o -name "*.py" \) | sort | xargs cat | sha256sum

# Hashes should match
```

### Verify Policy Tests
```bash
# Download test results
curl -L https://github.com/USER/REPO/releases/download/policy-v1.2.3/policy_test_results.json

# Check results
jq '.summary' policy_test_results.json
```

## Troubleshooting

### "Tag is not signed" Error

**Problem**: Tag doesn't have GPG signature

**Solution**:
```bash
# Delete the unsigned tag
git tag -d policy-v1.2.3
git push origin :refs/tags/policy-v1.2.3

# Create signed tag
git tag -s policy-v1.2.3 -m "Release policy v1.2.3"
git push origin policy-v1.2.3
```

### "Policy tests failed" Error

**Problem**: Unit tests failing

**Solution**:
```bash
# Run tests locally to identify failure
pytest tests/policy/ -v --tb=short

# Fix the issue
vim policies/dsl/owasp_llm_top10.py

# Re-test
pytest tests/policy/ -v

# Create new tag
git tag -s policy-v1.2.4 -m "Fix policy tests"
git push origin policy-v1.2.4
```

### "Integration tests failed" Error

**Problem**: `/admin/policy/test` endpoint failing

**Solution**:
```bash
# Test locally
make docker-up
python -m uvicorn proxy.main:app --port 8000 &

# Call endpoint manually
curl -X POST http://localhost:8000/admin/policy/test \
  -H "Content-Type: application/json" \
  -d '{"sample_envelopes": [...]}'

# Review error messages
# Fix the issue and retry
```

### "Low denial rate" Warning

**Problem**: Policies not blocking enough malicious requests

**Solution**:
- Review policy rules in `policies/dsl/owasp_llm_top10.py`
- Ensure all OWASP categories are covered
- Check regex patterns are working
- Add more test cases in `tests/policy/test_policies.py`

## Best Practices

1. **Test Locally First**: Always run `pytest tests/policy/` before tagging
2. **Semantic Versioning**: Use proper versioning (major.minor.patch)
3. **Descriptive Messages**: Include clear tag messages explaining changes
4. **Review Artifacts**: Check release artifacts after deployment
5. **Monitor**: Watch for issues in production after deployment
6. **Rollback Plan**: Keep previous working tags for easy rollback

## Rollback

If a policy release causes issues:

```bash
# 1. Identify last working version
git tag -l "policy-v*" | sort -V | tail -3

# 2. Redeploy previous version
git checkout policy-v1.1.0

# 3. Copy policies to deployment
cp -r policies/rego /path/to/deployment/
cp -r policies/dsl /path/to/deployment/

# 4. Restart proxy
systemctl restart safety-proxy

# 5. Fix issue and release new version
# (Don't delete bad tags - keep audit trail)
```

## Security Notes

- **GPG Keys**: Keep private GPG keys secure
- **GitHub Secrets**: Use `POLICY_SIGNING_KEY` secret for Ed25519 signing
- **Audit Trail**: Never delete tags - maintain complete history
- **Access Control**: Restrict who can push tags to repository
- **Code Review**: Require PR reviews before merging policy changes

## Further Reading

- [POLICY_SIGNING.md](../../docs/POLICY_SIGNING.md) - Ed25519 bundle signing
- [ADMIN_POLICY_ENDPOINTS.md](../../docs/ADMIN_POLICY_ENDPOINTS.md) - `/admin/policy/test` API
- [PROJECT_CONTEXT.md](../../docs/PROJECT_CONTEXT.md) - Policy deployment section
- [OWASP LLM Top 10](https://owasp.org/www-project-top-10-for-large-language-model-applications/) - Security categories
