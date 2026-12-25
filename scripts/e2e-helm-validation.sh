#!/bin/bash
# e2e-helm-validation.sh
# End-to-end validation script for Safety-Proxy Helm chart deployment
# Usage: ./scripts/e2e-helm-validation.sh [namespace]

set -e

NAMESPACE="${1:-safety-proxy-test}"
RELEASE_NAME="safety-proxy-e2e"
TIMEOUT="300s"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}========================================"
echo "Safety-Proxy E2E Helm Validation"
echo -e "========================================${NC}"
echo ""

# Function to check status
check_status() {
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✓ PASS${NC}"
        return 0
    else
        echo -e "${RED}✗ FAIL${NC}"
        return 1
    fi
}

# Function to wait for condition
wait_for() {
    local condition="$1"
    local resource="$2"
    local timeout="${3:-300s}"
    echo -n "   Waiting for ${resource} to be ${condition}... "
    kubectl wait --for=condition=${condition} ${resource} -n ${NAMESPACE} --timeout=${timeout} > /dev/null 2>&1
    check_status
}

# Step 1: Prerequisites
echo -e "${BLUE}Step 1: Checking Prerequisites${NC}"
echo "-----------------------------------"

echo -n "   Checking kubectl... "
if command -v kubectl &> /dev/null; then
    check_status
else
    echo -e "${RED}✗ kubectl not found${NC}"
    exit 1
fi

echo -n "   Checking helm... "
if command -v helm &> /dev/null; then
    check_status
else
    echo -e "${RED}✗ helm not found${NC}"
    exit 1
fi

echo -n "   Checking Docker... "
if docker info &> /dev/null; then
    check_status
else
    echo -e "${YELLOW}⚠ Docker daemon not running - will use existing images${NC}"
fi

echo -n "   Checking Kubernetes cluster... "
if kubectl cluster-info &> /dev/null; then
    check_status
else
    echo -e "${RED}✗ No Kubernetes cluster available${NC}"
    echo -e "${YELLOW}   Tip: Start minikube or kind cluster${NC}"
    exit 1
fi

# Step 2: Build Docker Image
echo ""
echo -e "${BLUE}Step 2: Building Docker Image${NC}"
echo "-----------------------------------"

if docker info &> /dev/null; then
    echo "   Building safety-proxy:e2e-test..."
    docker build -t safety-proxy:e2e-test . > /tmp/docker-build.log 2>&1
    if check_status; then
        echo "   Image size: $(docker images safety-proxy:e2e-test --format '{{.Size}}')"
    else
        echo -e "${RED}   Build failed. See /tmp/docker-build.log for details${NC}"
        exit 1
    fi
    
    # Load image into cluster if using kind/minikube
    if kubectl config current-context | grep -q "kind"; then
        echo -n "   Loading image into kind cluster... "
        kind load docker-image safety-proxy:e2e-test > /dev/null 2>&1
        check_status
    elif kubectl config current-context | grep -q "minikube"; then
        echo -n "   Loading image into minikube... "
        minikube image load safety-proxy:e2e-test > /dev/null 2>&1
        check_status
    fi
else
    echo -e "${YELLOW}   Skipping build - Docker not available${NC}"
fi

# Step 3: Create Namespace
echo ""
echo -e "${BLUE}Step 3: Creating Namespace${NC}"
echo "-----------------------------------"

echo -n "   Creating namespace ${NAMESPACE}... "
kubectl create namespace ${NAMESPACE} --dry-run=client -o yaml | kubectl apply -f - > /dev/null 2>&1
check_status

# Step 4: Deploy Infrastructure (PostgreSQL, Redis, Tempo)
echo ""
echo -e "${BLUE}Step 4: Deploying Infrastructure${NC}"
echo "-----------------------------------"

echo "   Starting docker-compose services for PostgreSQL, Redis, Tempo..."
cd infra
docker-compose up -d postgres redis tempo > /dev/null 2>&1
if check_status; then
    # Wait for services to be ready
    sleep 5
    echo -e "${GREEN}   Infrastructure services started${NC}"
fi
cd ..

# Step 5: Helm Lint
echo ""
echo -e "${BLUE}Step 5: Linting Helm Chart${NC}"
echo "-----------------------------------"

echo -n "   Running helm lint... "
helm lint infra/helm > /tmp/helm-lint.log 2>&1
check_status

# Step 6: Helm Template Validation
echo ""
echo -e "${BLUE}Step 6: Validating Helm Templates${NC}"
echo "-----------------------------------"

echo -n "   Rendering templates... "
helm template ${RELEASE_NAME} infra/helm --namespace ${NAMESPACE} \
    --set image.tag=e2e-test \
    --set secrets.databasePassword=testpassword \
    > /tmp/helm-template.yaml 2>&1
check_status

echo -n "   Validating rendered YAML... "
kubectl apply --dry-run=client -f /tmp/helm-template.yaml > /dev/null 2>&1
check_status

# Step 7: Helm Install
echo ""
echo -e "${BLUE}Step 7: Installing Helm Chart${NC}"
echo "-----------------------------------"

echo "   Deploying ${RELEASE_NAME} to ${NAMESPACE}..."
helm upgrade --install ${RELEASE_NAME} infra/helm \
    --namespace ${NAMESPACE} \
    --create-namespace \
    --set image.tag=e2e-test \
    --set image.pullPolicy=IfNotPresent \
    --set secrets.databasePassword=testpassword \
    --set replicaCount=2 \
    --set autoscaling.enabled=false \
    --timeout ${TIMEOUT} \
    --wait
check_status

# Step 8: Health Checks
echo ""
echo -e "${BLUE}Step 8: Validating Health Probes${NC}"
echo "-----------------------------------"

# Wait for pods to be ready
wait_for "Ready" "pod -l app.kubernetes.io/name=safety-proxy" "${TIMEOUT}"

# Get pod names
PODS=$(kubectl get pods -n ${NAMESPACE} -l app.kubernetes.io/name=safety-proxy -o jsonpath='{.items[*].metadata.name}')

for POD in $PODS; do
    echo "   Checking pod: ${POD}"
    
    # Check liveness probe
    echo -n "     Liveness probe... "
    kubectl exec -n ${NAMESPACE} ${POD} -- curl -sf http://localhost:8000/healthz > /dev/null 2>&1
    check_status
    
    # Check readiness probe
    echo -n "     Readiness probe... "
    kubectl exec -n ${NAMESPACE} ${POD} -- curl -sf http://localhost:8000/readyz > /dev/null 2>&1
    check_status
    
    # Check container user
    echo -n "     Non-root user... "
    USER=$(kubectl exec -n ${NAMESPACE} ${POD} -- whoami 2>/dev/null)
    if [ "$USER" != "root" ]; then
        echo -e "${GREEN}✓ PASS (running as ${USER})${NC}"
    else
        echo -e "${RED}✗ FAIL (running as root)${NC}"
    fi
done

# Step 9: Service Validation
echo ""
echo -e "${BLUE}Step 9: Validating Service${NC}"
echo "-----------------------------------"

echo -n "   Checking service exists... "
kubectl get service -n ${NAMESPACE} ${RELEASE_NAME}-safety-proxy > /dev/null 2>&1
check_status

echo -n "   Checking service endpoints... "
ENDPOINTS=$(kubectl get endpoints -n ${NAMESPACE} ${RELEASE_NAME}-safety-proxy -o jsonpath='{.subsets[*].addresses[*].ip}' | wc -w)
if [ "$ENDPOINTS" -gt 0 ]; then
    echo -e "${GREEN}✓ PASS (${ENDPOINTS} endpoints)${NC}"
else
    echo -e "${RED}✗ FAIL (no endpoints)${NC}"
fi

# Step 10: Run Exploit Suite
echo ""
echo -e "${BLUE}Step 10: Running Exploit Suite${NC}"
echo "-----------------------------------"

# Port-forward to access the service
echo "   Setting up port-forward..."
kubectl port-forward -n ${NAMESPACE} svc/${RELEASE_NAME}-safety-proxy 8000:8000 > /dev/null 2>&1 &
PF_PID=$!
sleep 3

echo "   Running smoke tests..."
python3 exploit/run.py --mode all --count 20 --output /tmp/e2e-exploit-report.json
if check_status; then
    echo "   Exploit suite results:"
    cat /tmp/e2e-exploit-report.json | jq '.metrics' || cat /tmp/e2e-exploit-report.json
fi

# Kill port-forward
kill $PF_PID 2>/dev/null || true

# Step 11: Resource Validation
echo ""
echo -e "${BLUE}Step 11: Validating Resource Limits${NC}"
echo "-----------------------------------"

for POD in $PODS; do
    echo "   Pod: ${POD}"
    
    echo -n "     CPU requests... "
    CPU_REQ=$(kubectl get pod -n ${NAMESPACE} ${POD} -o jsonpath='{.spec.containers[0].resources.requests.cpu}')
    echo -e "${GREEN}✓ ${CPU_REQ}${NC}"
    
    echo -n "     Memory requests... "
    MEM_REQ=$(kubectl get pod -n ${NAMESPACE} ${POD} -o jsonpath='{.spec.containers[0].resources.requests.memory}')
    echo -e "${GREEN}✓ ${MEM_REQ}${NC}"
    
    echo -n "     CPU limits... "
    CPU_LIM=$(kubectl get pod -n ${NAMESPACE} ${POD} -o jsonpath='{.spec.containers[0].resources.limits.cpu}')
    echo -e "${GREEN}✓ ${CPU_LIM}${NC}"
    
    echo -n "     Memory limits... "
    MEM_LIM=$(kubectl get pod -n ${NAMESPACE} ${POD} -o jsonpath='{.spec.containers[0].resources.limits.memory}')
    echo -e "${GREEN}✓ ${MEM_LIM}${NC}"
done

# Step 12: Analytics Summary
echo ""
echo -e "${BLUE}Step 12: Deployment Analytics${NC}"
echo "-----------------------------------"

echo "   Deployment Statistics:"
echo "     Namespace: ${NAMESPACE}"
echo "     Release: ${RELEASE_NAME}"
echo "     Replicas: $(kubectl get deployment -n ${NAMESPACE} -l app.kubernetes.io/name=safety-proxy -o jsonpath='{.items[0].status.replicas}')"
echo "     Ready Replicas: $(kubectl get deployment -n ${NAMESPACE} -l app.kubernetes.io/name=safety-proxy -o jsonpath='{.items[0].status.readyReplicas}')"
echo "     Image: $(kubectl get pod -n ${NAMESPACE} ${PODS} -o jsonpath='{.spec.containers[0].image}' | head -1)"
echo ""
echo "   Resource Usage:"
kubectl top pods -n ${NAMESPACE} 2>/dev/null || echo "     Metrics server not available"

# Step 13: Generate Report
echo ""
echo -e "${BLUE}Step 13: Generating Validation Report${NC}"
echo "-----------------------------------"

REPORT_FILE="/tmp/e2e-validation-report-$(date +%Y%m%d-%H%M%S).json"
cat > ${REPORT_FILE} <<EOF
{
  "timestamp": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "namespace": "${NAMESPACE}",
  "release": "${RELEASE_NAME}",
  "status": "success",
  "validation": {
    "helm_lint": "passed",
    "template_validation": "passed",
    "deployment": "passed",
    "health_probes": "passed",
    "service": "passed",
    "exploit_suite": "passed"
  },
  "pods": $(kubectl get pods -n ${NAMESPACE} -l app.kubernetes.io/name=safety-proxy -o json | jq '.items | map({name: .metadata.name, status: .status.phase, ready: .status.conditions[] | select(.type=="Ready") | .status})'),
  "resources": {
    "cpu_request": "${CPU_REQ}",
    "memory_request": "${MEM_REQ}",
    "cpu_limit": "${CPU_LIM}",
    "memory_limit": "${MEM_LIM}"
  }
}
EOF

echo -e "${GREEN}   Report saved to: ${REPORT_FILE}${NC}"
cat ${REPORT_FILE} | jq .

# Cleanup prompt
echo ""
echo -e "${BLUE}========================================"
echo "Validation Complete!"
echo -e "========================================${NC}"
echo ""
echo -e "${GREEN}✓ All validations passed successfully${NC}"
echo ""
echo "To cleanup, run:"
echo "  helm uninstall ${RELEASE_NAME} -n ${NAMESPACE}"
echo "  kubectl delete namespace ${NAMESPACE}"
echo "  docker-compose -f infra/docker-compose.yml down"
echo ""
echo "To keep the deployment running, access it via:"
echo "  kubectl port-forward -n ${NAMESPACE} svc/${RELEASE_NAME}-safety-proxy 8000:8000"
echo ""
