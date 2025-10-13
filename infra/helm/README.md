# Safety-Proxy Helm Chart

This Helm chart deploys Safety-Proxy with multi-replica configuration for high availability.

## Prerequisites

- Kubernetes 1.19+
- Helm 3.0+
- Metrics Server (for HPA)
- At least 3 worker nodes (recommended for pod anti-affinity)

## Installation

### Basic Installation

```bash
helm install safety-proxy . \
  --namespace safety-proxy \
  --create-namespace
```

### Production Installation

```bash
helm install safety-proxy . \
  --namespace safety-proxy \
  --create-namespace \
  --set replicaCount=5 \
  --set resources.limits.cpu=3000m \
  --set resources.limits.memory=6Gi \
  --set autoscaling.maxReplicas=20 \
  --set ingress.enabled=true \
  --set ingress.hosts[0].host=safety-proxy.example.com
```

### Install with Custom Values File

```bash
# Create custom values
cat > my-values.yaml <<EOF
replicaCount: 5
autoscaling:
  enabled: true
  minReplicas: 5
  maxReplicas: 20
resources:
  limits:
    cpu: 3000m
    memory: 6Gi
  requests:
    cpu: 1500m
    memory: 3Gi
env:
  DATABASE_URL: "postgresql://user:pass@prod-db:5432/safetyproxy"
  REDIS_URL: "redis://prod-redis:6379/0"
  OTEL_EXPORTER_OTLP_ENDPOINT: "http://prod-tempo:4318"
EOF

helm install safety-proxy . \
  --namespace safety-proxy \
  --create-namespace \
  --values my-values.yaml
```

## Upgrade

```bash
helm upgrade safety-proxy . \
  --namespace safety-proxy \
  --wait --timeout 5m
```

## Uninstall

```bash
helm uninstall safety-proxy --namespace safety-proxy
```

## Configuration

### Key Parameters

| Parameter | Description | Default |
|-----------|-------------|---------|
| `replicaCount` | Number of replicas | `3` |
| `autoscaling.enabled` | Enable HPA | `true` |
| `autoscaling.minReplicas` | Minimum replicas | `3` |
| `autoscaling.maxReplicas` | Maximum replicas | `10` |
| `podDisruptionBudget.enabled` | Enable PDB | `true` |
| `podDisruptionBudget.minAvailable` | Minimum pods during disruption | `2` |
| `resources.limits.cpu` | CPU limit | `2000m` |
| `resources.limits.memory` | Memory limit | `4Gi` |
| `resources.requests.cpu` | CPU request | `1000m` |
| `resources.requests.memory` | Memory request | `2Gi` |

### High Availability Configuration

The chart is configured for ≥99.5% availability at 200 rps:

- **3 replicas minimum**: Ensures service availability during pod disruptions
- **Pod Disruption Budget**: Maintains at least 2 healthy pods
- **Rolling updates**: Zero downtime with `maxUnavailable: 0`
- **Pod anti-affinity**: Spreads pods across nodes
- **Health checks**: Readiness and liveness probes ensure traffic only goes to healthy pods
- **HPA**: Auto-scales based on CPU/memory to handle load spikes

### Environment Variables

All environment variables can be customized via `values.yaml`:

```yaml
env:
  PROXY_HOST: "0.0.0.0"
  PROXY_PORT: "8000"
  PROXY_LOG_LEVEL: "INFO"
  DATABASE_URL: "postgresql://..."
  REDIS_URL: "redis://..."
  OTEL_EXPORTER_OTLP_ENDPOINT: "http://tempo:4318"
  # ... see values.yaml for full list
```

### Secrets Management

For production, use Kubernetes secrets or external secret managers:

```bash
# Create secret
kubectl create secret generic safety-proxy-secrets \
  --namespace safety-proxy \
  --from-literal=database-password=secure-password \
  --from-literal=vault-token=hvs.xxx \
  --from-literal=slack-webhook=https://hooks.slack.com/...

# Reference in values
helm install safety-proxy . \
  --namespace safety-proxy \
  --set secrets.databasePassword="secret-value" \
  --set secrets.vaultToken="secret-value"
```

## Testing

### Verify Deployment

```bash
# Check all resources
kubectl get all -n safety-proxy

# Check pod distribution across nodes
kubectl get pods -n safety-proxy -o wide

# Check HPA status
kubectl get hpa -n safety-proxy

# Check PDB
kubectl get pdb -n safety-proxy
```

### Test High Availability

See `docs/RUNBOOK.md` for comprehensive pod disruption tests including:

1. Single pod deletion (validates PDB)
2. Rolling update (validates zero-downtime)
3. High load with pod disruption (validates 99.5% availability)
4. Chaos engineering with random pod deletion

### Load Testing

```bash
# Test at 200 rps for 5 minutes
kubectl run load-test --rm -i --restart=Never \
  --image=curlimages/curl -n safety-proxy -- sh -c "
  for i in \$(seq 1 60000); do
    curl -s http://safety-proxy:8000/health > /dev/null
    sleep 0.005
  done
"
```

## Monitoring

### Prometheus Metrics

Pods are annotated for Prometheus scraping:

```yaml
podAnnotations:
  prometheus.io/scrape: "true"
  prometheus.io/port: "8000"
  prometheus.io/path: "/metrics"
```

### Grafana Dashboards

If using the included infrastructure stack:

```bash
kubectl port-forward -n safety-proxy svc/grafana 3000:3000
```

Open http://localhost:3000 and view:
- Request rates and latency
- Pod resource utilization
- HPA scaling events
- Distributed traces via Tempo

## Troubleshooting

### Pods Not Starting

```bash
# Check events
kubectl describe pods -n safety-proxy

# Check logs
kubectl logs -n safety-proxy -l app.kubernetes.io/name=safety-proxy
```

### HPA Not Scaling

```bash
# Verify metrics server
kubectl get deployment metrics-server -n kube-system

# Check HPA status
kubectl describe hpa safety-proxy -n safety-proxy
```

### PDB Blocking Node Drain

```bash
# Check PDB status
kubectl get pdb safety-proxy -n safety-proxy

# Describe to see violations
kubectl describe pdb safety-proxy -n safety-proxy
```

See `docs/RUNBOOK.md` for detailed troubleshooting procedures.

## Architecture

```
┌─────────────────────────────────────────────┐
│           Ingress (optional)                │
└──────────────────┬──────────────────────────┘
                   │
┌──────────────────▼──────────────────────────┐
│           Service (ClusterIP)               │
│         Load balances to pods               │
└──────────────────┬──────────────────────────┘
                   │
        ┌──────────┼──────────┐
        │          │          │
   ┌────▼───┐ ┌───▼────┐ ┌──▼─────┐
   │ Pod 1  │ │ Pod 2  │ │ Pod 3  │
   │ Node A │ │ Node B │ │ Node C │
   └────┬───┘ └───┬────┘ └──┬─────┘
        │         │          │
        └─────────┴──────────┘
                  │
     ┌────────────┼────────────┐
     │            │            │
┌────▼───┐  ┌────▼────┐  ┌───▼────┐
│Postgres│  │  Redis  │  │ Tempo  │
└────────┘  └─────────┘  └────────┘
```

- **Pod Anti-Affinity**: Spreads pods across nodes
- **HPA**: Scales 3-10 replicas (3-20 if configured)
- **PDB**: Maintains minimum 2 pods during disruptions
- **Health Checks**: Routes traffic only to ready pods

## Values Reference

See `values.yaml` for the complete list of configurable parameters.

Key sections:
- `replicaCount`: Static replica count (overridden by HPA)
- `image`: Container image configuration
- `service`: Service type and ports
- `ingress`: Ingress configuration
- `resources`: CPU/memory limits and requests
- `autoscaling`: HPA configuration
- `podDisruptionBudget`: PDB settings
- `healthChecks`: Liveness and readiness probes
- `updateStrategy`: Rolling update configuration
- `affinity`: Pod anti-affinity rules
- `env`: Environment variables
- `secrets`: Secret references
- `volumes`: Volume mounts

## License

See the main project repository for license information.
