# Helm chart

```bash
helm install safety-proxy infra/helm -n safety-proxy --create-namespace -f my-values.yaml
helm upgrade safety-proxy infra/helm -n safety-proxy -f my-values.yaml
helm uninstall safety-proxy -n safety-proxy
```

The chart installs only the proxy. PostgreSQL, Redis, OPA and Tempo must exist already, and the
image must be one you built and pushed.

**With default values the pods deny every call**, and are not ready until the database answers. Read
"Before real traffic" in [docs/DEPLOYMENT.md](../../docs/DEPLOYMENT.md).

| Value | Default |
|-------|---------|
| `image.repository`, `image.tag` | see `values.yaml` |
| `env.*` | Settings from `.env.example`; also database, Redis and OPA hosts |
| `secrets.databasePassword` | A development value. Replace it |
| `replicaCount`, `autoscaling.*` | 3 pods, up to 10 |
| `podDisruptionBudget.minAvailable` | 2 |
| `resources.limits` | 2 CPUs, 4 GiB. LlamaGuard-7b alone needs more memory |
| `ingress.enabled` | `false` |

Do not put real secrets into a values file in git; pass them with `--set` from your secret store.

Checked with `helm lint` and `helm template`. It has not been installed on a cluster.
