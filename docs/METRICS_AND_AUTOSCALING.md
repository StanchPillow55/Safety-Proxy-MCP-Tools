# Metrics and Autoscaling Guide

This document describes the Prometheus metrics exposed by Safety-Proxy and how to configure Horizontal Pod Autoscaler (HPA) for optimal scaling based on performance SLOs.

## Table of Contents

- [Overview](#overview)
- [Prometheus Metrics](#prometheus-metrics)
- [Horizontal Pod Autoscaler (HPA)](#horizontal-pod-autoscaler-hpa)
- [SLO Targets](#slo-targets)
- [Setup and Configuration](#setup-and-configuration)
- [Monitoring and Alerting](#monitoring-and-alerting)
- [Troubleshooting](#troubleshooting)

## Overview

Safety-Proxy exposes comprehensive Prometheus metrics on the `/metrics` endpoint for monitoring and autoscaling. These metrics track:

- **Request metrics**: counts, latencies, and error rates
- **Decision metrics**: allow/deny outcomes and risk scores
- **Policy metrics**: evaluation latency and rule hits
- **Model metrics**: inference latency and safety scores
- **System metrics**: resource usage and connection pools

The HPA uses these metrics (via Prometheus Adapter) to automatically scale the proxy based on workload and performance characteristics.

### Key SLO Targets

| Metric | Target | Description |
|--------|--------|-------------|
| **p95 Latency** | ≤ 150ms | 95th percentile request processing time |
| **5xx Error Rate** | < 0.5% | Server error rate |
| **Availability** | ≥ 99.5% | Service uptime |
| **Throughput** | 1k RPS | Target requests per second at peak |

## Prometheus Metrics

### Request Metrics

#### `safety_proxy_requests_total`
Counter tracking total number of MCP requests processed.

**Labels:**
- `status`: HTTP status category (2xx, 4xx, 5xx)
- `decision`: Decision outcome (allow, deny, error)
- `agent_id`: Agent identifier
- `tool`: Tool name
- `operation`: Operation name

**Example:**
```promql
# Total requests per second
rate(safety_proxy_requests_total[5m])

# Error rate by status
rate(safety_proxy_requests_total{status="5xx"}[5m]) / rate(safety_proxy_requests_total[5m])
```

#### `safety_proxy_request_duration_seconds`
Histogram tracking request processing latency in seconds.

**Labels:**
- `status`: HTTP status category
- `decision`: Decision outcome
- `tool`: Tool name

**Buckets:** [0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3, 0.5, 1.0, 2.0, 5.0]

**Example:**
```promql
# p95 latency
histogram_quantile(0.95, rate(safety_proxy_request_duration_seconds_bucket[5m]))

# p99 latency
histogram_quantile(0.99, rate(safety_proxy_request_duration_seconds_bucket[5m]))

# Average latency
rate(safety_proxy_request_duration_seconds_sum[5m]) / rate(safety_proxy_request_duration_seconds_count[5m])
```

#### `safety_proxy_requests_in_flight`
Gauge tracking number of requests currently being processed.

**Example:**
```promql
# Current in-flight requests
safety_proxy_requests_in_flight

# Max in-flight requests over time
max_over_time(safety_proxy_requests_in_flight[5m])
```

#### `safety_proxy_errors_total`
Counter tracking total errors by type and component.

**Labels:**
- `error_type`: Type of error (validation, timeout, internal, etc.)
- `component`: Component where error occurred

**Example:**
```promql
# Error rate by type
rate(safety_proxy_errors_total[5m])
```

### Decision Metrics

#### `safety_proxy_decisions_total`
Counter tracking total decisions by outcome.

**Labels:**
- `decision`: Decision outcome (allow, deny)
- `reason`: Reason for decision
- `agent_id`: Agent identifier

**Example:**
```promql
# Allow vs deny rate
rate(safety_proxy_decisions_total{decision="deny"}[5m]) / rate(safety_proxy_decisions_total[5m])
```

#### `safety_proxy_risk_score`
Histogram tracking risk score distribution (0.0 to 1.0).

**Labels:**
- `decision`: Decision outcome
- `agent_id`: Agent identifier

**Buckets:** [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]

**Example:**
```promql
# Average risk score
rate(safety_proxy_risk_score_sum[5m]) / rate(safety_proxy_risk_score_count[5m])

# p95 risk score
histogram_quantile(0.95, rate(safety_proxy_risk_score_bucket[5m]))
```

### Policy Engine Metrics

#### `safety_proxy_policy_duration_seconds`
Histogram tracking policy evaluation latency.

**Labels:**
- `policy_type`: Type of policy (opa, dsl)
- `result`: Evaluation result (allow, deny, error)

**Buckets:** [0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5]

**Example:**
```promql
# p95 policy latency by type
histogram_quantile(0.95, rate(safety_proxy_policy_duration_seconds_bucket[5m]))
```

#### `safety_proxy_policy_hits_total`
Counter tracking policy rule hits.

**Labels:**
- `policy_type`: Type of policy
- `rule_name`: Name of the rule
- `result`: Rule result (allow, deny)

**Example:**
```promql
# Most frequently hit rules
topk(10, rate(safety_proxy_policy_hits_total[5m]))
```

### Model Metrics

#### `safety_proxy_model_duration_seconds`
Histogram tracking model inference latency.

**Labels:**
- `model_name`: Name of the model (llama_guard, shieldgemma)
- `status`: Inference status (success, timeout, error)

**Buckets:** [0.01, 0.05, 0.1, 0.5, 1.0, 2.0, 5.0, 10.0]

**Example:**
```promql
# p95 model inference latency
histogram_quantile(0.95, rate(safety_proxy_model_duration_seconds_bucket[5m]))
```

#### `safety_proxy_model_score`
Histogram tracking model safety score distribution.

**Labels:**
- `model_name`: Name of the model
- `category`: Risk category

**Example:**
```promql
# Average model score
rate(safety_proxy_model_score_sum[5m]) / rate(safety_proxy_model_score_count[5m])
```

#### `safety_proxy_model_errors_total`
Counter tracking model errors.

**Labels:**
- `model_name`: Name of the model
- `error_type`: Type of error (timeout, load_error, inference_error)

**Example:**
```promql
# Model timeout rate
rate(safety_proxy_model_errors_total{error_type="timeout"}[5m])
```

### System Metrics

#### `safety_proxy_db_connections`
Gauge tracking database connection pool metrics.

**Labels:**
- `state`: Connection state (active, idle)

#### `safety_proxy_redis_status`
Gauge tracking Redis connection status (1=connected, 0=disconnected).

#### `safety_proxy_circuit_breaker_state`
Gauge tracking circuit breaker state.

**Labels:**
- `breaker_name`: Name of the circuit breaker

**Values:** 0=closed, 1=open, 2=half-open

#### `safety_proxy_circuit_breaker_trips_total`
Counter tracking circuit breaker trips.

**Labels:**
- `breaker_name`: Name of the circuit breaker
- `reason`: Reason for trip

### Info Metrics

#### `safety_proxy_info`
Info metric with service metadata (version, environment, service_name).

#### `safety_proxy_policy_bundle`
Info metric with current policy bundle metadata (sha256, loaded_at).

## Horizontal Pod Autoscaler (HPA)

The HPA automatically scales Safety-Proxy deployments based on CPU, memory, and custom Prometheus metrics.

### Basic Configuration (CPU/Memory)

By default, HPA uses CPU and memory utilization:

```yaml
autoscaling:
  enabled: true
  minReplicas: 3
  maxReplicas: 10
  targetCPUUtilizationPercentage: 70
  targetMemoryUtilizationPercentage: 80
```

This configuration scales when:
- CPU usage exceeds 70% on average across pods
- Memory usage exceeds 80% on average across pods

### Advanced Configuration (Custom Metrics)

For SLO-based autoscaling, enable custom metrics (requires Prometheus Adapter):

```yaml
autoscaling:
  customMetrics:
    enabled: true
    
    # Scale when p95 latency exceeds 150ms (0.15s)
    latencyP95TargetSeconds: "0.15"
    
    # Scale when RPS per pod exceeds 100
    requestsPerSecondTarget: "100"
    
    # Scale when 5xx error rate exceeds 0.5%
    errorRatePercentageTarget: "0.005"
```

### Scaling Behavior

The HPA behavior is tuned for responsiveness while avoiding flapping:

```yaml
behavior:
  scaleDown:
    stabilizationWindowSeconds: 300  # Wait 5 min before scaling down
    policies:
      - type: Percent
        value: 50  # Scale down by max 50% at a time
        periodSeconds: 60
  
  scaleUp:
    stabilizationWindowSeconds: 0  # Scale up immediately
    policies:
      - type: Percent
        value: 100  # Can double capacity
        periodSeconds: 30
      - type: Pods
        value: 2  # Or add 2 pods
        periodSeconds: 30
    selectPolicy: Max  # Use whichever policy scales faster
```

**Key characteristics:**
- **Fast scale-up**: Responds immediately to load spikes
- **Slow scale-down**: Waits 5 minutes to avoid thrashing
- **Aggressive scaling**: Can double capacity quickly if needed

## SLO Targets

### Latency SLO: p95 ≤ 150ms at 1k RPS

**Monitoring:**
```promql
histogram_quantile(0.95, 
  rate(safety_proxy_request_duration_seconds_bucket[5m])
)
```

**HPA Trigger:**
```yaml
latencyP95TargetSeconds: "0.15"  # 150ms
```

When p95 latency exceeds 150ms, HPA adds more pods to distribute load.

### Error Rate SLO: < 0.5% 5xx Errors

**Monitoring:**
```promql
(
  rate(safety_proxy_requests_total{status="5xx"}[5m])
  /
  rate(safety_proxy_requests_total[5m])
) * 100
```

**HPA Trigger:**
```yaml
errorRatePercentageTarget: "0.005"  # 0.5%
```

### Availability SLO: ≥ 99.5%

Achieved through:
- **Pod Disruption Budget**: Always keep ≥2 pods running
- **Multi-replica deployment**: Minimum 3 replicas
- **Pod anti-affinity**: Spread pods across nodes
- **Readiness/liveness probes**: Auto-restart unhealthy pods

## Setup and Configuration

### Prerequisites

1. **Kubernetes cluster** with HPA v2 support
2. **Prometheus** installed and scraping `/metrics` endpoint
3. **Prometheus Adapter** (for custom metrics) - optional

### Step 1: Deploy Safety-Proxy

```bash
helm install safety-proxy ./infra/helm \
  -f ./infra/helm/values.yaml \
  --namespace safety-proxy \
  --create-namespace
```

### Step 2: Verify Metrics Endpoint

```bash
# Port-forward to proxy
kubectl port-forward -n safety-proxy svc/safety-proxy 8000:8000

# Check metrics endpoint
curl http://localhost:8000/metrics
```

You should see Prometheus-formatted metrics output.

### Step 3: Configure Prometheus Scraping

Add ServiceMonitor or pod annotations for Prometheus scraping:

```yaml
# Already configured in values.yaml
podAnnotations:
  prometheus.io/scrape: "true"
  prometheus.io/port: "8000"
  prometheus.io/path: "/metrics"
```

Or enable ServiceMonitor:

```yaml
monitoring:
  serviceMonitor:
    enabled: true
    interval: 30s
    scrapeTimeout: 10s
```

### Step 4: Enable Custom Metrics (Optional)

Install Prometheus Adapter:

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install prometheus-adapter prometheus-community/prometheus-adapter \
  --namespace monitoring \
  --create-namespace
```

Configure adapter to expose custom metrics:

```yaml
# prometheus-adapter-values.yaml
rules:
  custom:
    - seriesQuery: 'safety_proxy_request_duration_seconds_bucket'
      resources:
        overrides:
          namespace: {resource: "namespace"}
          pod: {resource: "pod"}
      name:
        matches: "^safety_proxy_request_duration_seconds_bucket$"
        as: "safety_proxy_request_duration_seconds_p95"
      metricsQuery: 'histogram_quantile(0.95, rate(safety_proxy_request_duration_seconds_bucket[5m]))'
    
    - seriesQuery: 'safety_proxy_requests_total'
      resources:
        overrides:
          namespace: {resource: "namespace"}
          pod: {resource: "pod"}
      name:
        matches: "^safety_proxy_requests_total$"
        as: "safety_proxy_requests_per_second"
      metricsQuery: 'rate(safety_proxy_requests_total[5m])'
    
    - seriesQuery: 'safety_proxy_requests_total{status="5xx"}'
      resources:
        overrides:
          namespace: {resource: "namespace"}
          pod: {resource: "pod"}
      name:
        matches: ".*"
        as: "safety_proxy_5xx_error_rate"
      metricsQuery: 'rate(safety_proxy_requests_total{status="5xx"}[5m]) / rate(safety_proxy_requests_total[5m])'
```

Apply the configuration:

```bash
helm upgrade prometheus-adapter prometheus-community/prometheus-adapter \
  -f prometheus-adapter-values.yaml \
  --namespace monitoring
```

### Step 5: Enable Custom Metrics in HPA

Update Helm values:

```yaml
autoscaling:
  customMetrics:
    enabled: true
```

Upgrade the deployment:

```bash
helm upgrade safety-proxy ./infra/helm \
  -f ./infra/helm/values.yaml \
  --namespace safety-proxy
```

### Step 6: Verify HPA

```bash
# Check HPA status
kubectl get hpa -n safety-proxy

# Describe HPA for detailed metrics
kubectl describe hpa safety-proxy -n safety-proxy

# Watch HPA autoscaling in action
kubectl get hpa -n safety-proxy -w
```

## Monitoring and Alerting

### Grafana Dashboards

Import the Safety-Proxy dashboard (if available) or create custom dashboards with these panels:

**1. Request Rate**
```promql
rate(safety_proxy_requests_total[5m])
```

**2. Latency Percentiles**
```promql
histogram_quantile(0.50, rate(safety_proxy_request_duration_seconds_bucket[5m]))  # p50
histogram_quantile(0.95, rate(safety_proxy_request_duration_seconds_bucket[5m]))  # p95
histogram_quantile(0.99, rate(safety_proxy_request_duration_seconds_bucket[5m]))  # p99
```

**3. Error Rate**
```promql
(rate(safety_proxy_requests_total{status="5xx"}[5m]) / rate(safety_proxy_requests_total[5m])) * 100
```

**4. Decision Outcomes**
```promql
rate(safety_proxy_decisions_total{decision="allow"}[5m])
rate(safety_proxy_decisions_total{decision="deny"}[5m])
```

### Alerting Rules

Create Prometheus alerting rules for SLO violations:

```yaml
# prometheus-alerts.yaml
groups:
  - name: safety-proxy-slos
    rules:
      # Latency SLO breach
      - alert: HighLatency
        expr: |
          histogram_quantile(0.95,
            rate(safety_proxy_request_duration_seconds_bucket[5m])
          ) > 0.15
        for: 5m
        labels:
          severity: warning
          component: safety-proxy
        annotations:
          summary: "Safety-Proxy p95 latency exceeds 150ms"
          description: "Current p95 latency: {{ $value | humanizeDuration }}"
      
      # Error rate SLO breach
      - alert: HighErrorRate
        expr: |
          (
            rate(safety_proxy_requests_total{status="5xx"}[5m])
            / rate(safety_proxy_requests_total[5m])
          ) > 0.005
        for: 5m
        labels:
          severity: critical
          component: safety-proxy
        annotations:
          summary: "Safety-Proxy 5xx error rate exceeds 0.5%"
          description: "Current error rate: {{ $value | humanizePercentage }}"
      
      # Model timeout rate
      - alert: HighModelTimeoutRate
        expr: |
          rate(safety_proxy_model_errors_total{error_type="timeout"}[5m]) > 0.1
        for: 5m
        labels:
          severity: warning
          component: safety-proxy
        annotations:
          summary: "Safety-Proxy model timeout rate is high"
          description: "Model {{ $labels.model_name }} timeout rate: {{ $value }}/s"
      
      # Circuit breaker open
      - alert: CircuitBreakerOpen
        expr: |
          safety_proxy_circuit_breaker_state > 0
        for: 1m
        labels:
          severity: warning
          component: safety-proxy
        annotations:
          summary: "Circuit breaker {{ $labels.breaker_name }} is open"
          description: "Circuit breaker has tripped due to failures"
```

## Troubleshooting

### HPA Not Scaling

**Issue:** HPA doesn't scale despite high load.

**Debug:**
```bash
# Check HPA status
kubectl describe hpa safety-proxy -n safety-proxy

# Check if metrics are available
kubectl get --raw /apis/custom.metrics.k8s.io/v1beta1 | jq .

# Check if metrics show up
kubectl get --raw "/apis/custom.metrics.k8s.io/v1beta1/namespaces/safety-proxy/pods/*/safety_proxy_request_duration_seconds_p95" | jq .
```

**Solutions:**
- Ensure Prometheus is scraping metrics correctly
- Verify Prometheus Adapter is running and configured
- Check adapter logs: `kubectl logs -n monitoring deployment/prometheus-adapter`
- Verify custom metrics are registered: `kubectl get apiservices | grep custom.metrics`

### Metrics Not Appearing

**Issue:** `/metrics` endpoint returns empty or error.

**Debug:**
```bash
# Check if metrics module initialized
kubectl logs -n safety-proxy deployment/safety-proxy | grep "metrics"

# Port-forward and test locally
kubectl port-forward -n safety-proxy deployment/safety-proxy 8000:8000
curl http://localhost:8000/metrics
```

**Solutions:**
- Ensure `prometheus-client` is installed: `pip install prometheus-client==0.19.0`
- Check for import errors in logs
- Verify `init_metrics()` is called during startup

### High Latency Despite Scaling

**Issue:** Latency remains high even after scaling up.

**Debug:**
```bash
# Check pod resource usage
kubectl top pods -n safety-proxy

# Check if pods are ready
kubectl get pods -n safety-proxy

# Check for model timeouts
kubectl logs -n safety-proxy deployment/safety-proxy | grep timeout
```

**Solutions:**
- Increase CPU/memory limits if pods are resource-constrained
- Check if models are timing out (increase `MODEL_TIMEOUT_MS`)
- Verify database connection pool isn't exhausted
- Check if OPA policy evaluation is slow

### Flapping (Rapid Scale Up/Down)

**Issue:** HPA scales up and down rapidly.

**Debug:**
```bash
# Watch HPA decisions
kubectl get hpa -n safety-proxy -w

# Check scaling events
kubectl describe hpa safety-proxy -n safety-proxy | grep -A 20 Events
```

**Solutions:**
- Increase `scaleDown.stabilizationWindowSeconds` (default: 300s)
- Adjust metric targets to have more headroom
- Use percentage-based scaling policies instead of pod count

## Best Practices

1. **Start with CPU/memory autoscaling** before enabling custom metrics
2. **Monitor SLO compliance** continuously using Grafana dashboards
3. **Set conservative thresholds** initially, then tune based on observed behavior
4. **Use pod disruption budgets** to maintain availability during scaling
5. **Test scaling behavior** under load using load tests
6. **Alert on SLO violations** to catch issues before users are impacted
7. **Review HPA events** regularly to understand scaling patterns
8. **Keep metrics cardinality low** to avoid overwhelming Prometheus
9. **Use summary metrics** for high-cardinality data when possible
10. **Document scaling decisions** and tuning in runbooks

## Additional Resources

- [Kubernetes HPA Documentation](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)
- [Prometheus Best Practices](https://prometheus.io/docs/practices/)
- [Prometheus Adapter](https://github.com/kubernetes-sigs/prometheus-adapter)
- Safety-Proxy WARP.md - Project overview and SLO targets
- MULTI_REPLICA_SUMMARY.md - Multi-replica deployment guide
