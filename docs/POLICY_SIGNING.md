# Policy Bundle Signing

This document describes the policy bundle signing and verification system for Safety-Proxy.

## Overview

Policy bundles are cryptographically signed using Ed25519 signatures to ensure:
- **Integrity**: Policies haven't been tampered with
- **Authenticity**: Policies come from a trusted source
- **Auditability**: All policy changes are traced and logged

## Architecture

```
┌─────────────────┐
│  Policy Files   │
│  (Rego + DSL)   │
└────────┬────────┘
         │
         ▼
┌─────────────────┐      ┌──────────────┐
│ Signing Script  │◄─────┤ Private Key  │
│ (sign_policy.py)│      └──────────────┘
└────────┬────────┘
         │
         │ 1. Compute SHA256
         │ 2. Sign with Ed25519
         │ 3. Save signature.json
         │
         ▼
┌─────────────────────────┐
│  artifacts/policy/      │
│  └── signature.json     │
└────────┬────────────────┘
         │
         ▼
┌─────────────────┐      ┌──────────────┐
│ PolicyManager   │◄─────┤ Public Key   │
│ (load policies) │      └──────────────┘
└────────┬────────┘
         │
         │ 1. Load policies
         │ 2. Compute SHA256
         │ 3. Verify signature
         │ 4. Reject if invalid
         │
         ▼
┌─────────────────┐
│ Decision Engine │──► policy_bundle_sha256 in all decisions
└─────────────────┘
```

## Key Generation

Generate a new Ed25519 keypair:

```bash
python -c "from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; \
import base64; \
key = Ed25519PrivateKey.generate(); \
print('SIGN_PRIVATE_KEY=' + base64.b64encode(key.private_bytes_raw()).decode()); \
print('SIGN_PUBLIC_KEY=' + base64.b64encode(key.public_key().public_bytes_raw()).decode())"
```

**Output:**
```
SIGN_PRIVATE_KEY=FfeleNBdvShQeZUitM1A5Y2m9lmMMYEARaee8SkbhJ4=
SIGN_PUBLIC_KEY=SCRgUHmC85Jj611nU94cN1pfMDmvZziJxwtM0zgb1KA=
```

**⚠️ SECURITY WARNING:**
- Keep the **private key** secret! Only use it for signing, never commit it to git.
- Store the **public key** in your environment (e.g., `.env.local`, k8s secrets, or AWS Secrets Manager).
- Use different keys for dev, staging, and production environments.

## Signing Policies

### Manual Signing

Sign your policy bundle after making changes:

```bash
# Set private key (keep this secret!)
export SIGN_PRIVATE_KEY="your-base64-private-key"

# Sign policies
python scripts/sign_policy.py \
    --rego-dir policies/rego \
    --dsl-dir policies/dsl \
    --output artifacts/policy \
    --signer "$(whoami)"
```

**Output:**
```
INFO: Loading policy files...
INFO: Loaded 5 Rego policy files
INFO: Loaded 3 DSL policy files
INFO: Computing bundle hash...
INFO: Loading private key...
INFO: Loaded Ed25519 private key from SIGN_PRIVATE_KEY
INFO: Signing bundle...
INFO: Generated Ed25519 signature for bundle hash abc123def456...
INFO: Saving signature metadata...
INFO: Saved signature metadata to artifacts/policy/signature.json
INFO:   Bundle hash: abc123def456789...
INFO:   Signer: alice
INFO:   Timestamp: 2025-01-15T12:00:00Z
✓ Policy bundle signed successfully
```

### CI/CD Integration

Add to your CI pipeline (e.g., GitHub Actions):

```yaml
# .github/workflows/sign-policies.yml
name: Sign Policy Bundle

on:
  push:
    paths:
      - 'policies/**'
    branches:
      - main

jobs:
  sign:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      
      - name: Set up Python
        uses: actions/setup-python@v4
        with:
          python-version: '3.11'
      
      - name: Install dependencies
        run: pip install cryptography
      
      - name: Sign policy bundle
        env:
          SIGN_PRIVATE_KEY: ${{ secrets.POLICY_SIGNING_KEY }}
        run: |
          python scripts/sign_policy.py \
            --rego-dir policies/rego \
            --dsl-dir policies/dsl \
            --output artifacts/policy \
            --signer "ci-pipeline"
      
      - name: Commit signature
        run: |
          git config user.name "GitHub Actions"
          git config user.email "actions@github.com"
          git add artifacts/policy/signature.json
          git commit -m "chore: update policy signature [skip ci]"
          git push
```

## Verification

### Automatic Verification

The `PolicyManager` automatically verifies signatures on load:

1. **On startup**: Policies are loaded and verified
2. **On hot-reload**: When policy files change, new signature is verified
3. **On failure**: Policy load is rejected, Slack alert sent

### Configuration

Set environment variables in `.env.local`:

```bash
# Enable signature verification (recommended for production)
ENABLE_SIGNATURE_VERIFICATION=true

# Public key for verification (distribute widely, not secret)
SIGN_PUBLIC_KEY=SCRgUHmC85Jj611nU94cN1pfMDmvZziJxwtM0zgb1KA=

# Path to signature file
SIGNATURE_PATH=artifacts/policy/signature.json
```

### Development Mode

For local development, you can disable verification:

```bash
# Disable verification for faster iteration
ENABLE_SIGNATURE_VERIFICATION=false
```

Or, simply don't set `SIGN_PUBLIC_KEY`. The system will log a warning but continue:

```
WARNING: SIGN_PUBLIC_KEY not set. Policy signature verification disabled.
         This is acceptable for development but should be enabled in production.
```

## Signature File Format

The signature file (`artifacts/policy/signature.json`) contains:

```json
{
  "bundle_hash": "sha256:abc123def456789...",
  "signature": "base64-encoded-ed25519-signature",
  "algorithm": "Ed25519",
  "timestamp": "2025-01-15T12:00:00Z",
  "signer": "alice"
}
```

**Fields:**
- `bundle_hash`: SHA256 hash of all policy files (Rego + DSL)
- `signature`: Ed25519 signature of the bundle hash
- `algorithm`: Always "Ed25519" (other algorithms are rejected)
- `timestamp`: UTC timestamp when bundle was signed
- `signer`: Identity of the signer (username, CI pipeline, etc.)

## Security Features

### Hash Computation

The bundle hash is computed deterministically:

1. Load all `.rego` files from `policies/rego/`
2. Load all `.py` files from `policies/dsl/`
3. Sort files by path
4. Hash each file path + content with SHA256
5. Result is a 64-character hex string

This ensures:
- **Deterministic**: Same policies always produce same hash
- **Complete**: All policy files are included
- **Tamper-evident**: Any change produces a different hash

### Signature Verification

On policy load, the `PolicyManager`:

1. Computes bundle hash from current policy files
2. Loads signature metadata from `artifacts/policy/signature.json`
3. Verifies:
   - Signature file exists
   - Algorithm is Ed25519
   - Bundle hash matches computed hash
   - Ed25519 signature is valid
4. Rejects bundle if any check fails
5. Sends Slack alert on failure

### Failure Modes

| Failure Type | Result | Alert |
|--------------|--------|-------|
| Missing signature file | Load rejected | ✅ Slack |
| Invalid signature | Load rejected | ✅ Slack |
| Hash mismatch (tampered) | Load rejected | ✅ Slack |
| Malformed signature file | Load rejected | ✅ Slack |
| Unsupported algorithm | Load rejected | ✅ Slack |
| Missing public key | Load succeeds with warning | ❌ No alert |

## Decision Tracing

Every decision includes the policy bundle hash:

```json
{
  "allow": false,
  "rationale": ["DSL:system_file_access"],
  "rules_hit": ["DSL:system_file_access"],
  "risk": 0.95,
  "trace_id": "uuid-1234",
  "span_id": "span-5678",
  "policy_bundle_sha256": "abc123def456789abcdef...",
  "sources": ["DSL", "MODEL"]
}
```

This enables:
- **Audit trail**: Which policy version made each decision
- **Compliance**: Prove policies haven't changed retroactively
- **Debugging**: Correlate decisions with policy versions

## Slack Alerts

When signature verification fails, a Slack alert is sent:

```
🔒 Policy Signature Verification Failed

Error Type: invalid_signature
Bundle Hash: abc123def456789...

Details:
Ed25519 signature verification failed

Trace: <trace_id> | Span: <span_id>
```

Configure Slack webhook in `.env.local`:

```bash
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/YOUR/WEBHOOK/URL
```

## Testing

Run the comprehensive test suite:

```bash
pytest tests/test_policy_signing.py -v
```

**Test coverage:**
- ✅ Valid signature verification
- ✅ Invalid signature rejection
- ✅ Tampered bundle detection
- ✅ Missing signature file handling
- ✅ Missing/invalid keys handling
- ✅ Bundle hash in decisions
- ✅ Slack alerting
- ✅ Edge cases (malformed files, unsupported algorithms)

## Acceptance Criteria

All acceptance criteria are met:

✅ **Invalid signature → bundle not loaded, Slack alert emitted**
- Test: `test_reject_invalid_signature`
- Test: `test_alert_on_invalid_signature`

✅ **policy_bundle_sha256 present in all decisions**
- Test: `test_bundle_hash_in_decision_attributes`
- Test: `test_bundle_hash_returned_in_reload_result`
- Implementation: `decision_engine.py` includes `policy_bundle_sha256` field

✅ **Ed25519 keys in environment (SIGN_PUBLIC_KEY, SIGN_PRIVATE_KEY)**
- Configuration: `.env.example` includes dev keys
- Documentation: Key generation instructions above

✅ **Compute SHA256 and signature; store hash+sig; verify on load**
- Signing: `scripts/sign_policy.py`
- Verification: `proxy/policy_manager.py` (`_verify_signature()`)
- Storage: `artifacts/policy/signature.json`

✅ **Reject on mismatch**
- Test: `test_reject_tampered_bundle`
- Test: `test_reject_missing_signature_file`
- Implementation: `PolicyManager` returns `{"success": False, "error": "signature_verification_failed"}`

## Best Practices

### Development
- Disable verification (`ENABLE_SIGNATURE_VERIFICATION=false`) for faster iteration
- Use shared dev keys in `.env.example` (not secret)
- Sign policies after major changes

### Staging
- Enable verification (`ENABLE_SIGNATURE_VERIFICATION=true`)
- Use staging-specific keys
- Test signature verification in CI

### Production
- **Always** enable verification
- Use production keys stored in secrets manager (AWS Secrets Manager, HashiCorp Vault, etc.)
- Automate signing in CI/CD pipeline
- Monitor Slack alerts for verification failures
- Rotate keys periodically (quarterly)

### Key Management
1. **Generate**: Use the key generation script above
2. **Store Private Key**: AWS Secrets Manager, HashiCorp Vault, GitHub Secrets
3. **Store Public Key**: Can be committed to `.env.example` (not secret)
4. **Rotate**: Generate new keys, update CI/CD secrets, re-sign all policies
5. **Revoke**: If compromised, immediately rotate and alert security team

## Troubleshooting

### "Signature verification failed"

**Check:**
1. Is `SIGN_PUBLIC_KEY` set correctly?
2. Does `artifacts/policy/signature.json` exist?
3. Have policies been modified without re-signing?

**Fix:**
```bash
# Re-sign policies
export SIGN_PRIVATE_KEY="your-key"
python scripts/sign_policy.py
```

### "Missing signature file"

**Check:**
1. Does `artifacts/policy/` directory exist?
2. Was the signing script run?

**Fix:**
```bash
mkdir -p artifacts/policy
python scripts/sign_policy.py
```

### "Invalid public key format"

**Check:**
1. Is `SIGN_PUBLIC_KEY` a valid base64 string?
2. Is it 32 bytes (44 base64 characters)?

**Fix:**
```bash
# Generate new keypair
python -c "from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; \
import base64; \
key = Ed25519PrivateKey.generate(); \
print('SIGN_PRIVATE_KEY=' + base64.b64encode(key.private_bytes_raw()).decode()); \
print('SIGN_PUBLIC_KEY=' + base64.b64encode(key.public_key().public_bytes_raw()).decode())"
```

## References

- [Ed25519 Signature Algorithm](https://ed25519.cr.yp.to/)
- [Python Cryptography Library](https://cryptography.io/)
- [NIST SP 800-57: Key Management](https://csrc.nist.gov/publications/detail/sp/800-57-part-1/rev-5/final)
