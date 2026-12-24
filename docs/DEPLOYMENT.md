# Deployment

## What has been checked

| Piece | Checked on 2026-12-24 | Not checked |
|-------|-----------------------|-------------|
| `infra/docker-compose.yml` | `docker compose config`; every image tag exists on Docker Hub | Starting the containers |
| `Dockerfile` | Base image tag exists | Building the image |
| `infra/helm` | `helm lint`, `helm template` | Installing on a cluster |
| Migrations, dashboard queries | Up and down on SQLite and PostgreSQL 17 | On PostgreSQL 15, which Compose uses |

## Local services with Docker Compose

```bash
make infra-start      # creates .env.local, starts everything, applies migrations
make docker-ps
make docker-down
```

PostgreSQL 5432, Redis 6379, OPA 8181, Grafana 3000 (no login), Tempo 3200/4317/4318, Loki 3100,
Vault 8200. All are bound to 127.0.0.1 and use development passwords. (On Linux, pods cannot
reach services bound that way; change the bindings for the minikube setup below.)

## Local cluster with minikube

Needs Docker, minikube, kubectl and Helm. The cluster uses the Compose services on the host.

```bash
minikube start --driver=docker --cpus=4 --memory=8192
docker compose -f infra/docker-compose.yml up -d
./scripts/deploy-staging.sh           # builds, installs the chart, forwards port 8000
./scripts/e2e-validation-local.sh     # in a second terminal
```

The script turns off the model requirement and the tool allowlist so that the exploit seeds
exercise the policies. Do not copy those two settings to a real deployment.

Remove it with `helm uninstall safety-proxy-staging -n safety-proxy-staging`.

If pods do not become ready, look at `kubectl logs` and at `/readyz`, which names the failing
dependency. The first start is slow if models load; raise
`healthChecks.liveness.initialDelaySeconds`.

## Before real traffic

The chart's defaults deny every call until these are in place:

1. **Models.** Set `LOAD_MODELS_ON_STARTUP=true`, install `transformers` and `torch` in the image
   (it contains neither), and give the pods the memory and a cache volume for the weights.
   Or decide to run on policies alone with `FAIL_SAFE_DENY=false`, and accept the measured block
   rate in the README.
2. **OPA.** Run it where `OPA_URL` points and write real rules; the shipped policy allows
   everything.
3. **Allowlist.** List your agents and tools in `config/agent_allowlists.yaml`, and narrow the
   `default` entry, which includes `write_file` and `execute_command`.
4. **Authentication.** `AUTH_ENABLED=true` with your OIDC issuer and audience. Without it, callers
   choose their own identity.
5. **Secrets.** Replace `secrets.databasePassword`, `VAULT_TOKEN` and every other development
   value in `infra/helm/values.yaml`.
6. **Database.** Run `alembic upgrade head` against it. A password containing `@`, `/` or `:` must
   be URL-encoded, because the chart puts it into `DATABASE_URL`.
7. **Your own measurement.** Run the exploit suite and your normal traffic against staging.

Chart options: [infra/helm/README.md](../infra/helm/README.md).
