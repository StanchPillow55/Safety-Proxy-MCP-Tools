# Safety-Proxy Runbook

Operational guide for secret management and egress filtering.

## Secret Management (Vault)

### Overview
- Secrets loaded from HashiCorp Vault, not environment variables
- Prevents hardcoded secrets and exposure in logs
- Supports mock mode for development

### Configuration
```bash
# Production
VAULT_ADDR=https://vault.example.com:8200
VAULT_TOKEN=<token>
USE_MOCK_VAULT=false

# Development
VAULT_ADDR=http://localhost:8200
VAULT_TOKEN=dev-root-token
```

### Secret Paths
- `database/password` - Database password
- `slack/webhook_url` - Slack webhook
- `signing/private_key` - Ed25519 signing key
- `signing/public_key` - Ed25519 verification key

### Usage
```python
from proxy.secrets import get_secret, SecretPaths
password = get_secret(SecretPaths.DB_PASSWORD)
```

## Egress Filtering

### Overview
- Restricts outbound connections to approved destinations
- Blocks all other egress with audit logging
- Automatically allows: OTLP, Postgres, Redis, Slack, Vault

### Configuration
```bash
EGRESS_FILTER_ENABLED=true
EGRESS_ALLOWED_HOSTS=api.example.com
EGRESS_ALLOWED_PATTERNS=.*\.internal
```

### Blocked Egress Logging
```json
{
  "event": "egress_blocked",
  "host": "blocked-site.com",
  "port": 443,
  "reason": "blocked_host:blocked-site.com:443",
  "trace_id": "abc-123"
}
```

## Operations

### Start Infrastructure
```bash
cd infra/
docker-compose up -d
```

### Store Secrets in Vault
```bash
export VAULT_ADDR=http://localhost:8200
export VAULT_TOKEN=dev-root-token

vault kv put secret/database password="secure-password"
vault kv put secret/slack webhook_url="https://hooks.slack.com/..."
```

### Secret Scanning
```bash
# Verify no hardcoded secrets
gitleaks detect --source . --verbose
# Expected: 0 secrets found
```

## Troubleshooting

### Vault Connection Failed
1. Check Vault is running: `curl http://localhost:8200/v1/sys/health`
2. Verify `VAULT_ADDR` and `VAULT_TOKEN`
3. Falls back to MockVaultClient automatically

### Egress Blocked Unexpectedly
1. Add to allowlist: `export EGRESS_ALLOWED_HOSTS="api.example.com"`
2. Or use pattern: `export EGRESS_ALLOWED_PATTERNS=".*\.example\.com"`
3. Restart application

## Security Incidents

### Secret Exposure
1. Rotate all secrets immediately
2. Revoke exposed Vault tokens
3. Update secrets in Vault
4. Restart services

### Unauthorized Egress
1. Check logs: `grep "egress_blocked" /var/log/safety-proxy.log`
2. Find trace_id and correlate with decision logs
3. Review policy violations
