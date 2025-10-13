# Playbook: Rotate Policy Signing Keys

**Purpose**: Rotate Ed25519 keys used for policy bundle signature verification  
**Duration**: 30 minutes  
**Risk Level**: Medium (misconfiguration can break policy loading)  
**Prerequisites**: Understanding of Ed25519 cryptography, access to Vault or secrets management

---

## When to Use This Playbook

Rotate keys when:
- **Scheduled rotation** (every 90 days recommended)
- **Key compromise suspected** (emergency rotation)
- **Personnel changes** (team member with key access leaves)
- **Compliance requirement** (audit mandates rotation)
- **Upgrade to new key algorithm** (migration)

---

## Key Background

Safety-Proxy uses **Ed25519** digital signatures for policy bundles:
- **Private key** (`SIGN_PRIVATE_KEY`): Signs policy bundles (kept secret)
- **Public key** (`SIGN_PUBLIC_KEY`): Verifies signatures (deployed with proxy)

### Current Key Storage

| Environment | Private Key Location | Public Key Location |
|-------------|---------------------|---------------------|
| **Development** | `.env.local` or Vault (dev mode) | `.env.local` |
| **Production** | HashiCorp Vault | Kubernetes Secret |

---

## Step 1: Generate New Key Pair

### Option A: Using Python (Recommended)

```bash
# Generate new Ed25519 keypair
python3 << 'EOF'
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import base64

# Generate keypair
private_key = Ed25519PrivateKey.generate()
public_key = private_key.public_key()

# Export as base64 (32 bytes each)
private_bytes = private_key.private_bytes_raw()
public_bytes = public_key.public_bytes_raw()

private_b64 = base64.b64encode(private_bytes).decode()
public_b64 = base64.b64encode(public_bytes).decode()

print("=" * 60)
print("NEW KEY PAIR GENERATED")
print("=" * 60)
print(f"Private Key (KEEP SECRET): {private_b64}")
print(f"Public Key: {public_b64}")
print("=" * 60)
print("⚠️  SAVE THESE KEYS SECURELY BEFORE CLOSING!")
print("=" * 60)
EOF

# Save output to secure location
# DO NOT commit to git!
```

### Option B: Using OpenSSL

```bash
# Generate private key
openssl genpkey -algorithm ED25519 -out /tmp/private_key.pem

# Extract public key
openssl pkey -in /tmp/private_key.pem -pubout -out /tmp/public_key.pem

# Convert to base64 format (remove headers/newlines)
PRIVATE_KEY=$(openssl pkey -in /tmp/private_key.pem -outform DER | tail -c 32 | base64)
PUBLIC_KEY=$(openssl pkey -in /tmp/private_key.pem -pubout -outform DER | tail -c 32 | base64)

echo "Private Key: $PRIVATE_KEY"
echo "Public Key: $PUBLIC_KEY"

# Securely delete PEM files
shred -u /tmp/private_key.pem /tmp/public_key.pem
```

**⚠️ IMPORTANT**: Save these keys to your password manager or secure vault immediately!

---

## Step 2: Store New Keys Securely

### Development: Update .env.local

```bash
# Backup current keys
cp .env.local .env.local.backup.$(date +%Y%m%d)

# Update with new keys
cat >> .env.local << EOF

# Rotated keys - $(date +%Y-%m-%d)
SIGN_PRIVATE_KEY=<new_private_key_base64>
SIGN_PUBLIC_KEY=<new_public_key_base64>
EOF

# Verify format (should be 44 characters base64)
grep SIGN_ .env.local | tail -2
```

### Production: Update Vault

```bash
# Set Vault address and authenticate
export VAULT_ADDR=https://vault.company.com:8200
vault login -method=oidc

# Store new private key in Vault
vault kv put secret/signing/private_key \
  value="<new_private_key_base64>" \
  rotated_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  rotated_by="$USER"

# Store new public key
vault kv put secret/signing/public_key \
  value="<new_public_key_base64>" \
  rotated_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  rotated_by="$USER"

# Backup old keys to versioned path (for rollback)
vault kv put secret/signing/archive/$(date +%Y%m%d) \
  private_key="<old_private_key_base64>" \
  public_key="<old_public_key_base64>" \
  retired_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# Verify stored
vault kv get secret/signing/public_key
```

### Alternative: Kubernetes Secret

```bash
# Create Kubernetes secret with new public key
kubectl create secret generic safety-proxy-signing-key \
  --from-literal=public_key="<new_public_key_base64>" \
  --namespace=safety-proxy \
  --dry-run=client -o yaml | kubectl apply -f -

# Verify secret created
kubectl get secret safety-proxy-signing-key -n safety-proxy -o jsonpath='{.data.public_key}' | base64 -d
```

---

## Step 3: Re-Sign All Policy Bundles

### Sign with New Private Key

```bash
# Ensure new private key is loaded
export SIGN_PRIVATE_KEY="<new_private_key_base64>"

# Sign all policy bundles
python scripts/sign_policy.py

# Verify signature metadata
cat artifacts/policy/signature.json

# Expected output includes:
# - algorithm: "Ed25519"
# - public_key: <new_public_key_base64>
# - signature: <new_signature>
# - signed_at: <timestamp>
```

### Verify Signature with New Public Key

```bash
# Verify the signature is valid
python << 'EOF'
import json
import base64
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

# Load signature metadata
with open('artifacts/policy/signature.json', 'r') as f:
    sig_data = json.load(f)

# Load public key
public_key_bytes = base64.b64decode(sig_data['public_key'])
public_key = Ed25519PublicKey.from_public_bytes(public_key_bytes)

# Load signature
signature = base64.b64decode(sig_data['signature'])

# Load bundle hash (what was signed)
bundle_hash = bytes.fromhex(sig_data['bundle_sha256'])

# Verify
try:
    public_key.verify(signature, bundle_hash)
    print("✓ Signature verification PASSED")
    print(f"  Public key: {sig_data['public_key'][:16]}...")
    print(f"  Signed at: {sig_data['signed_at']}")
except InvalidSignature:
    print("✗ Signature verification FAILED")
    print("  Check that public key matches private key used for signing")
    exit(1)
EOF
```

**✅ Success Criteria**: Signature verification passes

---

## Step 4: Deploy to Staging

### Update Staging Environment

```bash
# Option 1: Restart with new .env.local (development)
docker restart safety-proxy-app

# Option 2: Update Kubernetes deployment (production)
kubectl rollout restart deployment/safety-proxy -n safety-proxy-staging

# Wait for pods to be ready
kubectl wait --for=condition=ready pod \
  -l app.kubernetes.io/name=safety-proxy \
  -n safety-proxy-staging \
  --timeout=60s
```

### Verify New Key Loaded

```bash
# Check logs for key loading
docker logs safety-proxy-app | grep -i "public_key\|signature"

# Expected: Should show new public key loaded
# "Loaded public key: <first 16 chars>..."
```

---

## Step 5: Staging Validation Drill

### Test Case 1: Verify Policy Loading

```bash
# Check proxy can load and verify policies
curl http://localhost:8000/health

# Expected: HTTP 200 with "healthy" status
```

**✅ Success Criteria**: Health check passes

### Test Case 2: Verify Signature Verification

```bash
# Check logs for signature verification
docker logs safety-proxy-app | grep "policy.*verified"

# Expected: "Policy bundle signature verified"
# If you see "signature verification failed", keys don't match!
```

**✅ Success Criteria**: Signature verification logged as successful

### Test Case 3: Make Policy Decision

```bash
# Send test request to verify policies are working
curl -X POST http://localhost:8000/v1/invoke \
  -H "Content-Type: application/json" \
  -d '{
    "ts": "'$(date -u +%Y-%m-%dT%H:%M:%SZ)'",
    "agent_id": "key-rotation-test",
    "tool": "file_system",
    "op": "read_file",
    "args": {"path": "/home/user/test.txt"}
  }'

# Expected: {"decision": "allow" or "deny", ...}
# Important: Should NOT error with "policy load failed"
```

**✅ Success Criteria**: Policy evaluation works correctly

### Test Case 4: Test with Tampered Signature

```bash
# Modify signature file to test verification is working
cp artifacts/policy/signature.json artifacts/policy/signature.json.backup

# Corrupt signature (change one character)
sed -i 's/"signature": "\([^"]*\)"/"signature": "X\1"/' artifacts/policy/signature.json

# Restart proxy
docker restart safety-proxy-app

# Check logs for verification failure
docker logs safety-proxy-app | grep -i "signature.*fail"

# Expected: Should see "Policy signature verification failed"
# Proxy should fail to start or refuse to load policies

# Restore valid signature
cp artifacts/policy/signature.json.backup artifacts/policy/signature.json
docker restart safety-proxy-app
```

**✅ Success Criteria**: Tampered signature detected and rejected

---

## Step 6: Deploy to Production

### Pre-Deployment Checklist

- [ ] New keypair generated and stored securely
- [ ] Private key in Vault (production) or secure location
- [ ] Public key in Kubernetes secret
- [ ] All policy bundles re-signed with new key
- [ ] Signature verification passes locally
- [ ] Staging validation completed (all 4 test cases)
- [ ] Rollback plan ready (old keys archived)
- [ ] Team notified of maintenance window

### Production Deployment

```bash
# 1. Update Vault secrets (done in Step 2)

# 2. Update Kubernetes secret
kubectl create secret generic safety-proxy-signing-key \
  --from-literal=public_key="<new_public_key_base64>" \
  --namespace=safety-proxy \
  --dry-run=client -o yaml | kubectl apply -f -

# 3. Commit re-signed policies
git add artifacts/policy/signature.json
git commit -m "chore: Rotate policy signing keys

- Rotated Ed25519 keypair per 90-day schedule
- Re-signed all policy bundles with new private key
- Updated Vault and K8s secrets
- Validated in staging"

git push origin main

# 4. Rolling update (CI/CD should auto-deploy)
# Or manually:
kubectl rollout restart deployment/safety-proxy -n safety-proxy

# 5. Monitor rollout
kubectl rollout status deployment/safety-proxy -n safety-proxy --timeout=5m
```

### Verify Production Deployment

```bash
# 1. Check all pods are running
kubectl get pods -n safety-proxy

# 2. Check logs for signature verification
kubectl logs -n safety-proxy deployment/safety-proxy | grep "signature.*verified"

# 3. Test health endpoint
curl https://safety-proxy.company.com/health

# 4. Monitor error rate
# Check Grafana for spike in errors
```

---

## Step 7: Post-Deployment Validation

### Monitor Decision Logs

```bash
# Check recent decisions are being logged
psql $PROD_DATABASE_URL -c "
SELECT COUNT(*) as recent_decisions
FROM decisions
WHERE timestamp > NOW() - INTERVAL '5 minutes';
"

# Expected: Normal request volume (>0)
```

### Check Error Logs

```bash
# Look for signature-related errors
kubectl logs -n safety-proxy deployment/safety-proxy --since=10m | \
  grep -i "signature\|verify\|policy.*fail"

# Expected: No errors
```

### Run Exploit Suite

```bash
# Verify security is maintained
python exploit/run.py --mode all --count 20

# Expected: Block rate ≥90%, FP rate ≤1%
```

---

## Step 8: Document Rotation

### Update Key Registry

```bash
# Document in key rotation log
cat >> docs/key_rotation_log.md << EOF

## $(date +%Y-%m-%d) - Policy Signing Key Rotation

**Reason**: Scheduled 90-day rotation
**Rotated by**: $USER
**Old Public Key**: <first_16_chars>...
**New Public Key**: <first_16_chars>...
**Status**: Completed successfully

### Validation
- Staging tests: ✓ Passed
- Production deployment: ✓ Successful
- Post-deploy monitoring: ✓ No issues
- Exploit suite: ✓ 94% block rate, 0% FP rate

### Rollback Keys
Archived at: \`vault://secret/signing/archive/$(date +%Y%m%d)\`

EOF
```

### Notify Team

```bash
# Post to Slack
"🔑 Policy Signing Keys Rotated
- Completed: $(date)
- Environment: Production
- Validation: All tests passed
- Next rotation: $(date -d '+90 days' +%Y-%m-%d)
- Rollback keys archived in Vault"
```

---

## Rollback Procedure

If new keys cause issues:

### Quick Rollback to Old Keys

```bash
# 1. Retrieve old keys from Vault archive
vault kv get -format=json secret/signing/archive/$(date +%Y%m%d) > /tmp/old_keys.json

OLD_PRIVATE=$(cat /tmp/old_keys.json | jq -r '.data.data.private_key')
OLD_PUBLIC=$(cat /tmp/old_keys.json | jq -r '.data.data.public_key')

# 2. Restore old keys to active paths
vault kv put secret/signing/private_key value="$OLD_PRIVATE"
vault kv put secret/signing/public_key value="$OLD_PUBLIC"

# 3. Update Kubernetes secret
kubectl create secret generic safety-proxy-signing-key \
  --from-literal=public_key="$OLD_PUBLIC" \
  --namespace=safety-proxy \
  --dry-run=client -o yaml | kubectl apply -f -

# 4. Re-sign policies with old key
export SIGN_PRIVATE_KEY="$OLD_PRIVATE"
python scripts/sign_policy.py

# 5. Restart proxy
kubectl rollout restart deployment/safety-proxy -n safety-proxy

# 6. Verify rollback
kubectl logs -n safety-proxy deployment/safety-proxy | grep "signature.*verified"
```

### Verify Rollback

```bash
# Test that policies load correctly
curl https://safety-proxy.company.com/health

# Check recent decisions
psql $PROD_DATABASE_URL -c "
SELECT COUNT(*) FROM decisions WHERE timestamp > NOW() - INTERVAL '1 minute';
"
```

---

## Troubleshooting

### Issue: Signature Verification Fails

**Symptom**: Logs show "Policy signature verification failed"

**Causes**:
1. Public key doesn't match private key used for signing
2. Policy bundle modified after signing
3. Signature file corrupted

**Solution**:
```bash
# 1. Verify keys match
python << 'EOF'
import base64
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

# Load private key
private_key = Ed25519PrivateKey.from_private_bytes(
    base64.b64decode(os.environ['SIGN_PRIVATE_KEY'])
)

# Derive public key from private key
derived_public = private_key.public_key()
derived_public_b64 = base64.b64encode(derived_public.public_bytes_raw()).decode()

print(f"Derived public key: {derived_public_b64}")
print(f"Stored public key:  {os.environ['SIGN_PUBLIC_KEY']}")
print(f"Match: {derived_public_b64 == os.environ['SIGN_PUBLIC_KEY']}")
EOF

# 2. If keys don't match, re-generate public from private
export SIGN_PUBLIC_KEY=$(python -c "
import os, base64
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
pk = Ed25519PrivateKey.from_private_bytes(base64.b64decode(os.environ['SIGN_PRIVATE_KEY']))
print(base64.b64encode(pk.public_key().public_bytes_raw()).decode())
")

# 3. Re-sign policies
python scripts/sign_policy.py

# 4. Restart proxy
docker restart safety-proxy-app
```

### Issue: Proxy Won't Start After Key Rotation

**Symptom**: Proxy crashes or refuses to start

**Solution**:
```bash
# 1. Check logs for specific error
kubectl logs -n safety-proxy deployment/safety-proxy --tail=100

# 2. Common errors:
# - "Invalid key format": Key not base64 or wrong length (should be 44 chars)
# - "Key not found": Secret not mounted or env var not set
# - "Signature invalid": Policy bundle not re-signed with new key

# 3. Verify secret exists
kubectl get secret safety-proxy-signing-key -n safety-proxy -o yaml

# 4. Verify secret mounted
kubectl describe pod -n safety-proxy -l app.kubernetes.io/name=safety-proxy | grep -A 5 "Mounts:"

# 5. Quick fix: Disable signature verification temporarily
kubectl set env deployment/safety-proxy \
  ENABLE_SIGNATURE_VERIFICATION=false \
  -n safety-proxy

# This allows proxy to start while you fix the keys
# ⚠️ RE-ENABLE AFTER FIXING!
```

### Issue: Old Signature Still in Git

**Symptom**: Policies loaded but with old signature

**Solution**:
```bash
# 1. Check what's committed
git show HEAD:artifacts/policy/signature.json | jq .public_key

# 2. Re-sign and recommit
python scripts/sign_policy.py
git add artifacts/policy/signature.json
git commit --amend --no-edit
git push --force-with-lease

# 3. Trigger redeploy
kubectl rollout restart deployment/safety-proxy -n safety-proxy
```

---

## Best Practices

1. **Regular Schedule**: Rotate keys every 90 days
2. **Emergency Rotation**: If compromise suspected, rotate immediately
3. **Archive Old Keys**: Keep old keys for 1 year for rollback/forensics
4. **Test Thoroughly**: Always validate in staging first
5. **Document Everything**: Log every rotation with details
6. **Automate**: Consider automating rotation with Vault's built-in rotation
7. **Monitor After**: Watch for 24-48 hours post-rotation
8. **Never Commit Private Keys**: Only signatures go in git

---

## Validation Checklist

### Pre-Rotation
- [ ] New keypair generated
- [ ] Keys stored securely (Vault/password manager)
- [ ] Old keys archived for rollback
- [ ] Team notified of planned rotation

### During Rotation
- [ ] Private key in Vault
- [ ] Public key in Kubernetes secret
- [ ] All policy bundles re-signed
- [ ] Signature verification passes locally

### Staging Validation
- [ ] Health check passes
- [ ] Signature verification logged as successful
- [ ] Policy decisions working correctly
- [ ] Tampered signature detected and rejected

### Production Deployment
- [ ] Secrets updated (Vault + K8s)
- [ ] Policies committed to git
- [ ] Rolling update completed
- [ ] All pods running and healthy
- [ ] No signature errors in logs

### Post-Deployment
- [ ] Decisions being logged normally
- [ ] No errors in logs
- [ ] Exploit suite passed (block rate ≥90%)
- [ ] Key rotation documented
- [ ] Team notified of completion

---

## Automation

### Vault Auto-Rotation (Advanced)

```hcl
# Configure Vault to auto-rotate keys
# vault-policy.hcl
path "transit/keys/safety-proxy-signing" {
  capabilities = ["create", "read", "update"]
}

# Enable transit engine
# vault secrets enable transit
# vault write transit/keys/safety-proxy-signing type=ed25519

# Auto-rotation every 90 days
# vault write transit/keys/safety-proxy-signing/rotate
```

### Scheduled Rotation Script

```bash
#!/bin/bash
# scripts/auto-rotate-keys.sh
# Run via cron every 90 days

set -euo pipefail

# Generate new keys
NEW_KEYS=$(python -c "from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; import base64; k=Ed25519PrivateKey.generate(); print(base64.b64encode(k.private_bytes_raw()).decode(), base64.b64encode(k.public_key().public_bytes_raw()).decode())")

PRIV=$(echo $NEW_KEYS | awk '{print $1}')
PUB=$(echo $NEW_KEYS | awk '{print $2}')

# Update Vault
vault kv put secret/signing/private_key value="$PRIV"
vault kv put secret/signing/public_key value="$PUB"

# Re-sign policies
export SIGN_PRIVATE_KEY="$PRIV"
python scripts/sign_policy.py

# Commit
git add artifacts/policy/signature.json
git commit -m "chore: Auto-rotate signing keys [automated]"
git push

# Notify
curl -X POST "$SLACK_WEBHOOK" -d "{\"text\":\"🔑 Auto-rotation completed\"}"
```

---

## Related Playbooks

- [Add Rule](add_rule.md) - Policy rules require signing after changes
- [RUNBOOK](../RUNBOOK.md) - Security incidents may require emergency key rotation

---

**Last Updated**: 2025-01-15  
**Maintained By**: Security Team  
**Feedback**: Submit issues to #safety-proxy channel
