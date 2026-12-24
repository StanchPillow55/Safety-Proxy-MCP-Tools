# Container security

`./scripts/validate-docker-security.sh` checks the points marked *; with Docker running it also
builds the image and checks its user.

| Measure | Where |
|---------|-------|
| The proxy runs as the user `safetyproxy`, not root * | `Dockerfile`; the chart sets UID 1000 |
| Build tools stay out of the final image * | Two-stage `Dockerfile` |
| No privilege escalation * | `no-new-privileges` on every Compose service; `allowPrivilegeEscalation: false` in the chart |
| Only listed system calls * | `infra/seccomp-profile.json`, for PostgreSQL and Redis; the chart uses `RuntimeDefault` |
| Read-only filesystem | PostgreSQL, Redis, and the proxy in the chart |
| Images have a version tag * | `Dockerfile`, `infra/docker-compose.yml` |
| Development services are not on the network | Compose ports are bound to 127.0.0.1 |

Tags can be moved. For a deployment, pin the digest you tested:

```bash
docker pull postgres:15-alpine
docker inspect postgres:15-alpine --format '{{index .RepoDigests 0}}'
```

The Compose file is for development: fixed passwords, a Grafana without login, and Vault in dev
mode with a known root token.

Scan before you deploy, for example with `trivy image --severity HIGH,CRITICAL safety-proxy:latest`.
The release workflow does this too; see [SECURITY.md](SECURITY.md).
