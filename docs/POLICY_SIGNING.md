# Policy signing

The files in `policies/rego` and `policies/dsl` can be signed with an Ed25519 key. When the proxy
has the public key, it denies **every** call unless those files match their signature.

Every decision carries `policy_bundle_sha256`, the hash of those files, with or without signing.
The built-in rules in `proxy/dsl.py` are program code, not part of the signed files. Neither is
what a separate OPA server has loaded; sign and verify that where you deploy OPA.

## Create keys

```bash
python -c "from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; import base64
k = Ed25519PrivateKey.generate()
print('SIGN_PRIVATE_KEY=' + base64.b64encode(k.private_bytes_raw()).decode())
print('SIGN_PUBLIC_KEY=' + base64.b64encode(k.public_key().public_bytes_raw()).decode())"
```

Keep the private key in a secret store. Use different keys for each environment.

## Sign

```bash
SIGN_PRIVATE_KEY=... python scripts/sign_policy.py
```

This writes `artifacts/policy/signature.json`, which git ignores: ship it with the deployment. Sign
again after every change to a policy file. File paths are part of the hash, so sign from the
repository root, where the proxy runs too.

The Policy Release workflow signs the bundle with the repository secret `POLICY_SIGNING_KEY`.

## Verify

| Setting | Default | Meaning |
|---------|---------|---------|
| `SIGN_PUBLIC_KEY` | none | Turns verification on |
| `SIGNATURE_PATH` | `artifacts/policy/signature.json` | Signature file |
| `ENABLE_SIGNATURE_VERIFICATION` | `true` | `false` ignores signatures although a key is set |

The proxy verifies at its first decision and whenever a policy file changes.

| Situation | Result |
|-----------|--------|
| Valid signature | Normal decisions |
| Missing, malformed or wrong signature, or changed files | Denied, `ERROR:policy_signature_invalid`; Slack alert if `SLACK_WEBHOOK_URL` is set |
| `SIGN_PUBLIC_KEY` cannot be read | Denied, the same rationale |
| No `SIGN_PUBLIC_KEY` | Not verified, a warning in the log |

Tests: `tests/test_policy_signing.py`, `tests/test_strict_defaults.py`. To replace a key, see
[playbooks/rotate_keys.md](playbooks/rotate_keys.md).
