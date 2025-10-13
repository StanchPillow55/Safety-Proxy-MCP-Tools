#!/bin/bash
# Test script to validate Safety-Proxy Helm chart

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHART_DIR="$SCRIPT_DIR"

echo "=================================================="
echo "Safety-Proxy Helm Chart Validation"
echo "=================================================="

# Check Helm is installed
if ! command -v helm &> /dev/null; then
    echo "❌ Helm is not installed. Please install Helm 3.0+"
    exit 1
fi

echo "✓ Helm is installed: $(helm version --short)"

# Lint the chart
echo ""
echo "Linting chart..."
helm lint "$CHART_DIR"

# Template the chart with default values
echo ""
echo "Templating chart with default values..."
helm template test-release "$CHART_DIR" > /dev/null
echo "✓ Chart templates successfully with default values"

# Template with custom values
echo ""
echo "Templating chart with custom values..."
helm template test-release "$CHART_DIR" \
  --set replicaCount=5 \
  --set autoscaling.maxReplicas=20 \
  --set resources.limits.cpu=3000m > /dev/null
echo "✓ Chart templates successfully with custom values"

# Validate rendered YAML
echo ""
echo "Validating rendered YAML..."
helm template test-release "$CHART_DIR" | kubectl apply --dry-run=client -f - > /dev/null 2>&1
echo "✓ Rendered YAML is valid"

# Check for required resources
echo ""
echo "Checking required resources are present..."
RESOURCES=$(helm template test-release "$CHART_DIR" | grep "^kind:")
echo "$RESOURCES"

# Verify critical resources exist
if echo "$RESOURCES" | grep -q "Deployment"; then
    echo "✓ Deployment found"
else
    echo "❌ Deployment not found"
    exit 1
fi

if echo "$RESOURCES" | grep -q "Service"; then
    echo "✓ Service found"
else
    echo "❌ Service not found"
    exit 1
fi

if echo "$RESOURCES" | grep -q "HorizontalPodAutoscaler"; then
    echo "✓ HorizontalPodAutoscaler found"
else
    echo "❌ HorizontalPodAutoscaler not found"
    exit 1
fi

if echo "$RESOURCES" | grep -q "PodDisruptionBudget"; then
    echo "✓ PodDisruptionBudget found"
else
    echo "❌ PodDisruptionBudget not found"
    exit 1
fi

if echo "$RESOURCES" | grep -q "ServiceAccount"; then
    echo "✓ ServiceAccount found"
else
    echo "❌ ServiceAccount not found"
    exit 1
fi

if echo "$RESOURCES" | grep -q "ConfigMap"; then
    echo "✓ ConfigMap found"
else
    echo "❌ ConfigMap not found"
    exit 1
fi

# Verify high availability settings
echo ""
echo "Verifying high availability settings..."
RENDERED=$(helm template test-release "$CHART_DIR")

# Check replica count
REPLICAS=$(echo "$RENDERED" | grep -A 1 "kind: Deployment" | grep "replicas:" | awk '{print $2}')
if [ -z "$REPLICAS" ]; then
    echo "✓ Replicas managed by HPA (not set in Deployment)"
else
    if [ "$REPLICAS" -ge 3 ]; then
        echo "✓ Replica count is $REPLICAS (≥3)"
    else
        echo "❌ Replica count is $REPLICAS (<3)"
        exit 1
    fi
fi

# Check PDB minAvailable
MIN_AVAILABLE=$(echo "$RENDERED" | grep -A 3 "kind: PodDisruptionBudget" | grep "minAvailable:" | awk '{print $2}')
if [ "$MIN_AVAILABLE" -ge 2 ]; then
    echo "✓ PDB minAvailable is $MIN_AVAILABLE (≥2)"
else
    echo "❌ PDB minAvailable is $MIN_AVAILABLE (<2)"
    exit 1
fi

# Check HPA min replicas
HPA_MIN=$(echo "$RENDERED" | grep -A 3 "kind: HorizontalPodAutoscaler" | grep "minReplicas:" | awk '{print $2}')
if [ "$HPA_MIN" -ge 3 ]; then
    echo "✓ HPA minReplicas is $HPA_MIN (≥3)"
else
    echo "❌ HPA minReplicas is $HPA_MIN (<3)"
    exit 1
fi

# Check rolling update strategy
if echo "$RENDERED" | grep -A 5 "strategy:" | grep -q "maxUnavailable: 0"; then
    echo "✓ Rolling update maxUnavailable is 0"
else
    echo "⚠️  Rolling update maxUnavailable is not 0"
fi

# Check readiness probe
if echo "$RENDERED" | grep -q "readinessProbe:"; then
    echo "✓ Readiness probe configured"
else
    echo "❌ Readiness probe not found"
    exit 1
fi

# Check liveness probe
if echo "$RENDERED" | grep -q "livenessProbe:"; then
    echo "✓ Liveness probe configured"
else
    echo "❌ Liveness probe not found"
    exit 1
fi

# Check pod anti-affinity
if echo "$RENDERED" | grep -q "podAntiAffinity:"; then
    echo "✓ Pod anti-affinity configured"
else
    echo "⚠️  Pod anti-affinity not found"
fi

echo ""
echo "=================================================="
echo "✓ All validation checks passed!"
echo "=================================================="
echo ""
echo "Next steps:"
echo "1. Deploy to Kubernetes: helm install safety-proxy . --namespace safety-proxy --create-namespace"
echo "2. Verify deployment: kubectl get all -n safety-proxy"
echo "3. Run pod disruption tests (see docs/RUNBOOK.md)"
echo ""
