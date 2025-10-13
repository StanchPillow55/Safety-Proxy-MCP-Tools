# Security Policy

## Overview

Safety-Proxy implements a comprehensive security posture with automated vulnerability scanning, software bill of materials (SBOM) generation, and cryptographic signing of all container images.

## Security Guarantees

Every release of Safety-Proxy provides:

1. **📋 Software Bill of Materials (SBOM)** - Complete inventory of all software components
2. **🔍 Vulnerability Scanning** - Automated CVE detection with Trivy
3. **🔐 Cryptographic Signing** - Container images signed with Cosign
4. **❌ Zero HIGH/CRITICAL CVEs** - Release blocked if vulnerabilities found
5. **📝 Attestations** - Verifiable build and security metadata

## Reporting Security Issues

**Please do not report security vulnerabilities through public GitHub issues.**

Instead, please report them via email to: [security@your-domain.com](mailto:security@your-domain.com)

You should receive a response within 48 hours. If for some reason you do not, please follow up via email to ensure we received your original message.

Please include:
- Type of issue (e.g., buffer overflow, SQL injection, cross-site scripting, etc.)
- Full paths of source file(s) related to the manifestation of the issue
- Location of the affected source code (tag/branch/commit or direct URL)
- Any special configuration required to reproduce the issue
- Step-by-step instructions to reproduce the issue
- Proof-of-concept or exploit code (if possible)
- Impact of the issue, including how an attacker might exploit it

## Supported Versions

We provide security updates for the following versions:

| Version | Supported          |
| ------- | ------------------ |
| latest  | :white_check_mark: |
| 1.x.x   | :white_check_mark: |
| < 1.0   | :x:                |

## Release Security Process

### 1. SBOM Generation (Syft)

Every release automatically generates a Software Bill of Materials (SBOM) using [Syft](https://github.com/anchore/syft).

**Formats provided:**
- **SPDX JSON** (`sbom-spdx.json`) - Industry standard format
- **SPDX SPDX** (`sbom-spdx.spdx`) - Tagged format
- **CycloneDX JSON** (`sbom-cyclonedx.json`) - Alternative standard
- **CycloneDX XML** (`sbom-cyclonedx.xml`) - XML format

**SBOM includes:**
- All Python packages and their versions
- Operating system packages
- License information
- Package relationships and dependencies
- Cryptographic hashes

#### Viewing SBOMs

```bash
# Download SBOM from release
curl -LO https://github.com/YOUR_ORG/safety-proxy/releases/download/v1.0.0/sbom-spdx.json

# View with jq
cat sbom-spdx.json | jq .

# Convert to human-readable format
syft convert sbom-spdx.json -o table
```

### 2. Vulnerability Scanning (Trivy)

All container images are scanned with [Trivy](https://github.com/aquasecurity/trivy) before release.

**Scan coverage:**
- Operating system packages
- Application dependencies (Python, npm, etc.)
- Known CVEs from multiple databases
- Configuration issues
- Secret scanning

**Release blocking policy:**
- ❌ **CRITICAL** vulnerabilities - Release blocked
- ❌ **HIGH** vulnerabilities - Release blocked
- ⚠️ **MEDIUM** vulnerabilities - Allowed with warning
- ✅ **LOW** vulnerabilities - Allowed

#### Vulnerability Reports

Each release includes three Trivy reports:

1. **trivy-report.json** - Full machine-readable report
2. **trivy-report.txt** - Human-readable summary
3. **trivy-report.sarif** - GitHub Security integration (SARIF format)

#### Viewing Vulnerability Reports

```bash
# Download report from release
curl -LO https://github.com/YOUR_ORG/safety-proxy/releases/download/v1.0.0/trivy-report.json

# View summary
cat trivy-report.json | jq '.Results[].Vulnerabilities[] | select(.Severity=="HIGH" or .Severity=="CRITICAL")'

# View by package
cat trivy-report.json | jq '.Results[].Vulnerabilities[] | {Package: .PkgName, Vulnerability: .VulnerabilityID, Severity: .Severity}'
```

#### GitHub Security Integration

Trivy reports are automatically uploaded to GitHub Security (Code Scanning):
- View in: **Security** → **Code scanning** → **Trivy container scan**
- Alerts created for all vulnerabilities
- Integration with Dependabot for automated updates

### 3. Container Image Signing (Cosign)

All container images are signed using [Cosign](https://github.com/sigstore/cosign) with keyless signing (OIDC).

**Signing method:** Keyless (OIDC via GitHub Actions)
- No private keys to manage
- Signatures stored in transparency log
- Verifiable with public certificate

**What is signed:**
- Container image digest
- Build metadata
- GitHub workflow identity

#### Verifying Signatures

**Prerequisites:**
```bash
# Install Cosign
brew install cosign

# Or download from https://github.com/sigstore/cosign/releases
```

**Verify a release:**
```bash
# Get the image digest from release notes
IMAGE="ghcr.io/YOUR_ORG/safety-proxy@sha256:abc123..."

# Verify signature
cosign verify \
  --certificate-identity-regexp=".*" \
  --certificate-oidc-issuer-regexp=".*" \
  $IMAGE

# Expected output:
# Verification for ghcr.io/YOUR_ORG/safety-proxy@sha256:abc123...
# The following checks were performed on each of these signatures:
#   - The cosign claims were validated
#   - Existence of the claims in the transparency log was verified offline
#   - The code-signing certificate was verified using trusted certificate authority certificates
```

**Advanced verification with specific identity:**
```bash
# Verify signed by GitHub Actions from this repo
cosign verify \
  --certificate-identity="https://github.com/YOUR_ORG/safety-proxy/.github/workflows/release.yml@refs/tags/v1.0.0" \
  --certificate-oidc-issuer="https://token.actions.githubusercontent.com" \
  $IMAGE
```

#### Signature Details

Each signature includes:
- **Certificate** - Contains GitHub workflow identity
- **Signature** - Cryptographic proof of authenticity
- **Transparency Log Entry** - Immutable record in Rekor

View signature details:
```bash
# Download and inspect signature
cosign download signature $IMAGE | jq .
```

### 4. Image Digests

Every release records the exact content-addressable digest of the container image.

**Why digests matter:**
- Tags can be overwritten, digests cannot
- Guarantee you're running the exact bits that were scanned and signed
- Enable reproducible deployments

#### Using Digests

**Download by digest (recommended):**
```bash
# From release notes or image-digest.txt
docker pull ghcr.io/YOUR_ORG/safety-proxy@sha256:abc123def456...
```

**Verify digest matches:**
```bash
# Get digest of local image
docker inspect ghcr.io/YOUR_ORG/safety-proxy:v1.0.0 | jq -r '.[0].RepoDigests[0]'

# Compare with published digest in release
curl -sL https://github.com/YOUR_ORG/safety-proxy/releases/download/v1.0.0/image-digest.txt
```

### 5. Release Attestation

Each release includes a comprehensive attestation file (`release-attestation.json`) with:

```json
{
  "version": "1.0",
  "release": {
    "tag": "v1.0.0",
    "commit": "abc123...",
    "timestamp": "2025-10-13T20:00:00Z"
  },
  "image": {
    "registry": "ghcr.io",
    "repository": "YOUR_ORG/safety-proxy",
    "digest": "sha256:abc123...",
    "tags": ["v1.0.0", "1.0", "1", "latest"]
  },
  "security": {
    "sbom": {
      "spdx": "sbom-spdx.json",
      "cyclonedx": "sbom-cyclonedx.json"
    },
    "scan": {
      "tool": "trivy",
      "report": "trivy-report.json",
      "sarif": "trivy-report.sarif"
    },
    "signature": {
      "tool": "cosign",
      "method": "keyless",
      "verified": true
    }
  },
  "compliance": {
    "vulnerabilities": {
      "critical": 0,
      "high": 0,
      "status": "passed"
    }
  }
}
```

## Security Best Practices

### For Users

1. **Always verify signatures:**
   ```bash
   cosign verify --certificate-identity-regexp=".*" --certificate-oidc-issuer-regexp=".*" IMAGE
   ```

2. **Use digests in production:**
   ```yaml
   # Good: Uses digest
   image: ghcr.io/YOUR_ORG/safety-proxy@sha256:abc123...
   
   # Avoid: Tags can be overwritten
   image: ghcr.io/YOUR_ORG/safety-proxy:latest
   ```

3. **Review SBOMs before deployment:**
   ```bash
   # Check for known vulnerable packages
   cat sbom-spdx.json | jq '.packages[] | select(.name=="urllib3")'
   ```

4. **Monitor security advisories:**
   - Watch the [GitHub Security Advisories](https://github.com/YOUR_ORG/safety-proxy/security/advisories)
   - Subscribe to release notifications

5. **Keep images updated:**
   - Regular updates include security patches
   - Automated scanning runs on every release

### For Contributors

1. **Keep dependencies updated:**
   ```bash
   pip list --outdated
   pip install -U package-name
   ```

2. **Run security checks locally:**
   ```bash
   # Scan for vulnerabilities
   pip install safety
   safety check
   
   # Check for secrets
   pip install detect-secrets
   detect-secrets scan
   ```

3. **Follow secure coding practices:**
   - Input validation
   - Parameterized queries
   - Secure defaults
   - Principle of least privilege

4. **Review dependency changes:**
   ```bash
   # Before updating requirements.txt
   pip install pip-audit
   pip-audit
   ```

## Security Architecture

### Defense in Depth

Safety-Proxy implements multiple layers of security:

1. **Network Layer:**
   - Rate limiting (Redis)
   - IP allowlisting
   - TLS/HTTPS enforcement

2. **Application Layer:**
   - Input validation (Pydantic)
   - Policy enforcement (OPA Rego + DSL)
   - Safety models (Llama-Guard, ShieldGemma)

3. **Data Layer:**
   - Secret redaction
   - PII masking
   - Audit logging (PostgreSQL)

4. **Infrastructure Layer:**
   - Container isolation
   - Minimal base images
   - Non-root user execution

### Threat Model

**In Scope:**
- Malicious MCP tool calls
- Policy bypass attempts
- Model evasion attacks
- SQL injection
- XSS attacks
- DOS attacks

**Out of Scope:**
- Physical access to servers
- Social engineering
- Insider threats (assumes trusted operators)

## Compliance

### Standards

- **SLSA Level 3** (planned) - Build provenance and signing
- **SBOM** - Software Bill of Materials (SPDX, CycloneDX)
- **CVE Scanning** - Automated vulnerability detection
- **Supply Chain Security** - Signed artifacts with transparency log

### Audit Trail

Every release provides:
- Build logs (GitHub Actions)
- SBOM (Syft)
- Vulnerability scan (Trivy SARIF)
- Signature transparency log (Rekor)
- Image digest record

## Security Tools

| Tool | Purpose | Documentation |
|------|---------|---------------|
| **Syft** | SBOM Generation | https://github.com/anchore/syft |
| **Trivy** | Vulnerability Scanning | https://github.com/aquasecurity/trivy |
| **Cosign** | Image Signing | https://github.com/sigstore/cosign |
| **OPA** | Policy Enforcement | https://www.openpolicyagent.org/ |
| **Llama-Guard** | Safety Model | https://huggingface.co/meta-llama/LlamaGuard-7b |
| **ShieldGemma** | Safety Model | https://huggingface.co/google/shieldgemma-2b |

## FAQ

### Q: How do I know a release is legitimate?

**A:** Verify the Cosign signature:
```bash
cosign verify --certificate-identity-regexp=".*" --certificate-oidc-issuer-regexp=".*" IMAGE
```

### Q: What if I find a vulnerability?

**A:** Report it to security@your-domain.com (see "Reporting Security Issues" above)

### Q: Can I use my own signing keys?

**A:** Yes, you can fork the repo and modify `.github/workflows/release.yml` to use your own Cosign keys instead of keyless signing.

### Q: How often are images scanned?

**A:** Every release is scanned. Additionally, you can rescan images anytime:
```bash
trivy image ghcr.io/YOUR_ORG/safety-proxy:latest
```

### Q: What CVE databases are used?

**A:** Trivy uses:
- NVD (National Vulnerability Database)
- GitHub Security Advisories
- GHSA (GitHub Advisory Database)
- Red Hat Security Data
- Alpine SecDB
- Debian Security Tracker
- And many more...

### Q: Is keyless signing secure?

**A:** Yes! Keyless signing (OIDC) provides:
- No private keys to leak
- Transparency via Rekor log
- Certificate includes GitHub workflow identity
- Verifiable by anyone

See: https://docs.sigstore.dev/cosign/overview/

## Resources

- [Sigstore Documentation](https://docs.sigstore.dev/)
- [SLSA Framework](https://slsa.dev/)
- [SPDX Specification](https://spdx.dev/specifications/)
- [CycloneDX Specification](https://cyclonedx.org/specification/overview/)
- [Trivy Documentation](https://aquasecurity.github.io/trivy/)
- [Syft Documentation](https://github.com/anchore/syft)
- [GitHub Security Best Practices](https://docs.github.com/en/code-security)

## Contact

- **Security Issues:** security@your-domain.com
- **General Questions:** GitHub Discussions
- **Bug Reports:** GitHub Issues (non-security)

---

Last updated: 2025-10-13
