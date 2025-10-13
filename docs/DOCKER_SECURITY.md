# Docker Security Guide

This document describes the security hardening measures implemented in Safety-Proxy's Docker infrastructure.

## Overview

Safety-Proxy implements defense-in-depth security for containerized deployments with the following key features:

- ✅ **Non-root containers** - All services run as unprivileged users
- ✅ **Seccomp syscall filtering** - Restricts kernel syscall access to reduce attack surface
- ✅ **Multi-stage builds** - Separates build-time and runtime dependencies
- ✅ **Pinned base images** - Uses SHA256 digests for reproducibility and supply chain security
- ✅ **Read-only filesystems** - Prevents runtime modifications where possible
- ✅ **No-new-privileges** - Prevents privilege escalation
- ✅ **Vulnerability scanning** - Regular image scanning with Docker Scan/Trivy

## Security Features

### 1. Non-Root User Configuration

All containers run as non-root users to minimize the impact of container breakout vulnerabilities.

**Dockerfile Configuration:**

```dockerfile
# Create non-root user
RUN groupadd -r safetyproxy && useradd -r -g safetyproxy safetyproxy

# Set ownership
COPY --chown=safetyproxy:safetyproxy . .

# Switch to non-root user
USER safetyproxy
```

**Docker Compose Configuration:**

| Service | User | UID:GID |
|---------|------|---------|
| postgres | postgres | default |
| redis | redis | default |
| grafana | grafana | 472:472 |
| tempo | tempo | 10001:10001 |
| loki | loki | 10001:10001 |
| vault | vault | 100:1000 (default) |

### 2. Seccomp Security Profiles

Seccomp (Secure Computing Mode) restricts the syscalls a container can make to the kernel.

**Profile Location:** `infra/seccomp-profile.json`

**Default Policy:** Deny all syscalls by default (`SCMP_ACT_ERRNO`)

**Allowed Syscalls:** Only essential syscalls for Python, PostgreSQL, Redis, and network operations are whitelisted:
- File I/O: `open`, `read`, `write`, `close`, `stat`, etc.
- Network: `socket`, `bind`, `connect`, `accept`, `listen`, etc.
- Process management: `fork`, `execve`, `clone`, `wait4`, etc.
- Memory: `mmap`, `munmap`, `brk`, `mprotect`, etc.
- Time: `gettimeofday`, `clock_gettime`, `nanosleep`, etc.

**Blocked Dangerous Syscalls:**
- `reboot`
- `swapon`/`swapoff`
- `mount`/`umount`
- `kexec_load`
- `ptrace` (prevents process inspection/debugging)
- `process_vm_readv`/`process_vm_writev`

**Applied To:**
- PostgreSQL container
- Redis container
- Safety-Proxy application container (when deployed)

### 3. Multi-Stage Docker Builds

The Dockerfile uses multi-stage builds to minimize the final image size and attack surface.

**Stage 1: Builder**
- Includes build tools (gcc, g++, make)
- Installs Python dependencies
- Creates virtual environment

**Stage 2: Runtime**
- Only includes runtime dependencies
- No build tools or compilers
- Minimal base image (python:3.11-slim)

**Benefits:**
- Smaller final image (build tools excluded)
- Reduced attack surface
- Faster deployment and scanning

### 4. Pinned Base Images

All base images are pinned using SHA256 digests to ensure:
- **Reproducibility** - Same build results every time
- **Supply chain security** - Protection against image tampering
- **Known vulnerability state** - Clear baseline for security scanning

**Pinned Images:**

| Image | SHA256 Digest (example) | Notes |
|-------|------------------------|-------|
| python:3.11-slim | `8d1ab1abc6b80e79...` | Builder and runtime stages |
| postgres:15-alpine | `6b9c49d1fbc6e55d...` | Database |
| redis:7-alpine | `c3a9bfc4f8b1c3d3...` | Caching |
| grafana/grafana | `a8b9c7d8e9f0a1b2...` | Dashboards |
| grafana/tempo | `b7c8d9e0f1a2b3c4...` | Tracing |
| grafana/loki | `c9d0e1f2a3b4c5d6...` | Log aggregation |
| hashicorp/vault | `d1e2f3a4b5c6d7e8...` | Secret management |

**Updating Digests:**

To update to a new image version:

```bash
# Pull the latest image
docker pull postgres:15-alpine

# Get the SHA256 digest
docker inspect postgres:15-alpine --format='{{index .RepoDigests 0}}'

# Update docker-compose.yml with the new digest
# Example: postgres@sha256:abc123...
```

### 5. Read-Only Filesystems

Services with read-only filesystems and tmpfs mounts for writable directories:

**PostgreSQL:**
```yaml
read_only: true
tmpfs:
  - /tmp
  - /var/run/postgresql
```

**Redis:**
```yaml
read_only: true
tmpfs:
  - /tmp
```

**Benefits:**
- Prevents malware persistence
- Blocks runtime modifications
- Forces attackers to remain in-memory

### 6. No-New-Privileges

All services have `no-new-privileges:true` set, which:
- Prevents setuid/setgid bit exploitation
- Blocks privilege escalation via execve
- Complements non-root user configuration

```yaml
security_opt:
  - no-new-privileges:true
```

## Vulnerability Scanning

### Docker Scan (Snyk)

Docker Desktop includes built-in vulnerability scanning via Snyk.

**Scan the proxy image:**

```bash
# Build the image
docker build -t safety-proxy:latest .

# Scan for vulnerabilities
docker scan safety-proxy:latest

# Scan with JSON output
docker scan --json safety-proxy:latest > scan-results.json
```

**Acceptance Criteria:**
- ✅ Zero critical vulnerabilities
- ✅ Zero high vulnerabilities (or documented exceptions)

### Trivy (Alternative)

Trivy provides comprehensive vulnerability scanning and SBOM generation.

**Install Trivy:**

```bash
# macOS
brew install aquasecurity/trivy/trivy

# Linux
wget -qO - https://aquasecurity.github.io/trivy-repo/deb/public.key | sudo apt-key add -
echo "deb https://aquasecurity.github.io/trivy-repo/deb $(lsb_release -sc) main" | sudo tee -a /etc/apt/sources.list.d/trivy.list
sudo apt-get update && sudo apt-get install trivy
```

**Scan images:**

```bash
# Scan the proxy image
trivy image safety-proxy:latest

# Scan with severity filter (only critical/high)
trivy image --severity CRITICAL,HIGH safety-proxy:latest

# Generate SBOM
trivy image --format cyclonedx safety-proxy:latest > sbom.json

# Scan all docker-compose services
docker-compose -f infra/docker-compose.yml config --images | xargs -I {} trivy image {}
```

### Grype (Alternative)

Another excellent vulnerability scanner from Anchore.

```bash
# Install
brew tap anchore/grype
brew install grype

# Scan
grype safety-proxy:latest
```

## Validation

### Verify Non-Root User

**Check Dockerfile user:**

```bash
# Verify USER directive in Dockerfile
grep "^USER" Dockerfile
# Expected: USER safetyproxy
```

**Check running container:**

```bash
# Start the container
docker run -d --name safety-proxy-test safety-proxy:latest

# Check user inside container
docker exec safety-proxy-test whoami
# Expected: safetyproxy (NOT root)

# Check UID/GID
docker exec safety-proxy-test id
# Expected: uid=999(safetyproxy) gid=999(safetyproxy) groups=999(safetyproxy)

# Cleanup
docker stop safety-proxy-test && docker rm safety-proxy-test
```

**Check docker-compose services:**

```bash
# Start services
docker-compose -f infra/docker-compose.yml up -d

# Check each service
docker exec safety-proxy-db whoami      # Expected: postgres
docker exec safety-proxy-redis whoami   # Expected: redis
docker exec safety-proxy-grafana whoami # Expected: grafana
docker exec safety-proxy-tempo whoami   # Expected: tempo
docker exec safety-proxy-loki whoami    # Expected: loki
```

### Verify Seccomp Profile

**Check if seccomp is active:**

```bash
# Inspect container security settings
docker inspect safety-proxy-db --format='{{.HostConfig.SecurityOpt}}'
# Expected: [no-new-privileges:true seccomp:./seccomp-profile.json]

# Check seccomp mode
docker inspect safety-proxy-db --format='{{.State.SeccompProfile}}'
```

**Test blocked syscalls:**

```bash
# Try to use a blocked syscall (should fail)
docker exec safety-proxy-db sh -c 'reboot 2>&1'
# Expected: Operation not permitted or similar error
```

### Verify Read-Only Filesystem

**Check PostgreSQL:**

```bash
# Try to write to read-only filesystem (should fail)
docker exec safety-proxy-db sh -c 'touch /test-file 2>&1'
# Expected: Read-only file system error

# Verify tmpfs is writable
docker exec safety-proxy-db sh -c 'touch /tmp/test-file && echo "tmpfs works"'
# Expected: tmpfs works
```

### Verify Image Digests

**Check pinned digests:**

```bash
# Inspect docker-compose configuration
grep -A1 "image:" infra/docker-compose.yml | grep "@sha256:"
# Should show SHA256 digests for all images

# Verify specific image digest
docker inspect postgres@sha256:6b9c49d1fbc6e55d... --format='{{.Id}}'
```

## CI/CD Integration

### GitHub Actions

Add vulnerability scanning to your CI pipeline:

```yaml
name: Security Scan

on: [push, pull_request]

jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      
      - name: Build Docker image
        run: docker build -t safety-proxy:${{ github.sha }} .
      
      - name: Run Trivy vulnerability scanner
        uses: aquasecurity/trivy-action@master
        with:
          image-ref: 'safety-proxy:${{ github.sha }}'
          format: 'sarif'
          output: 'trivy-results.sarif'
          severity: 'CRITICAL,HIGH'
      
      - name: Upload Trivy results to GitHub Security
        uses: github/codeql-action/upload-sarif@v2
        with:
          sarif_file: 'trivy-results.sarif'
      
      - name: Fail on critical vulnerabilities
        uses: aquasecurity/trivy-action@master
        with:
          image-ref: 'safety-proxy:${{ github.sha }}'
          exit-code: '1'
          severity: 'CRITICAL'
```

## Best Practices

### Development

1. **Always use the provided seccomp profile** in docker-compose configurations
2. **Never run containers as root** unless absolutely necessary
3. **Keep base images updated** - Check for new digests monthly
4. **Scan images regularly** - Before every deployment
5. **Review scan results** - Understand vulnerabilities, not just count them

### Production

1. **Use image digests** - Never use `:latest` tags in production
2. **Enable Docker Content Trust (DCT)** - Sign and verify images
3. **Implement image scanning in CI/CD** - Block builds with critical CVEs
4. **Monitor runtime security** - Use Falco or similar for anomaly detection
5. **Apply least privilege** - Each container should have minimum necessary permissions
6. **Network segmentation** - Use Docker networks to isolate services
7. **Secret management** - Never hardcode secrets, use Vault or similar
8. **Regular updates** - Patch OS and dependencies monthly minimum

### Secrets Management

**Never include secrets in images:**

```bash
# Bad - builds secret into image
COPY .env /app/.env

# Good - mount at runtime
docker run -v /secure/path/.env:/app/.env safety-proxy

# Better - use secret management
docker run --env-file <(vault kv get -format=json secret/app | jq -r '.data')
```

**Use Docker secrets (Swarm) or Kubernetes secrets:**

```yaml
# Docker Swarm example
secrets:
  db_password:
    external: true

services:
  proxy:
    secrets:
      - db_password
```

## Incident Response

### Container Compromise

If you suspect a container has been compromised:

1. **Isolate the container:**
   ```bash
   docker network disconnect safety-proxy-network <container-id>
   ```

2. **Capture forensic data:**
   ```bash
   docker logs <container-id> > incident-logs.txt
   docker inspect <container-id> > incident-inspect.json
   docker diff <container-id> > incident-diff.txt
   ```

3. **Stop and remove:**
   ```bash
   docker stop <container-id>
   docker rm <container-id>
   ```

4. **Rebuild from known-good image:**
   ```bash
   docker-compose -f infra/docker-compose.yml up -d --force-recreate <service-name>
   ```

5. **Review logs in Grafana/Loki** for attack patterns

## Security Checklist

Before deploying to production, verify:

- [ ] All containers run as non-root users
- [ ] Seccomp profiles applied to all services
- [ ] All base images pinned with SHA256 digests
- [ ] No critical vulnerabilities in docker scan
- [ ] Read-only filesystems where applicable
- [ ] No-new-privileges enabled on all services
- [ ] Secrets managed via Vault or secure alternative
- [ ] Multi-stage builds minimize attack surface
- [ ] Health checks configured for all services
- [ ] Resource limits (CPU/memory) configured
- [ ] Logging configured and tested
- [ ] Network policies restrict inter-service communication
- [ ] Backup and recovery procedures tested

## Additional Resources

- [Docker Security Best Practices](https://docs.docker.com/develop/security-best-practices/)
- [CIS Docker Benchmark](https://www.cisecurity.org/benchmark/docker)
- [OWASP Docker Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Docker_Security_Cheat_Sheet.html)
- [Seccomp Profile Generator](https://github.com/docker/labs/tree/master/security/seccomp)
- [Docker Bench Security](https://github.com/docker/docker-bench-security)

## Support

For security concerns or vulnerability reports, see the main `SECURITY.md` file in the docs directory.

## Maintenance

**Last Updated:** 2025-01-03  
**Next Review:** 2025-02-03  
**Owner:** Partner B - DevOps/Security Team
