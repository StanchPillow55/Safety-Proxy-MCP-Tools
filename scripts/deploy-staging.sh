#!/bin/bash
# deploy-staging.sh
# Deploy Safety-Proxy to staging environment (minikube)
# Usage: ./scripts/deploy-staging.sh

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

NAMESPACE="safety-proxy-staging"
RELEASE_NAME="safety-proxy-staging"
IMAGE_TAG="staging-$(date +%Y%m%d-%H%M%S)"

echo -e "${BLUE}========================================"
echo "Safety-Proxy Staging Deployment"
echo -e "========================================${NC}"
echo ""
echo "Namespace: ${NAMESPACE}"
echo "Release: ${RELEASE_NAME}"
echo "Image Tag: ${IMAGE_TAG}"
echo ""

# Function to check status
check_status() {
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✓ SUCCESS${NC}"
        return 0
    else
        echo -e "${RED}✗ FAILED${NC}"
        return 1
    fi
}

# Step 1: Start Minikube
echo -e "${BLUE}Step 1: Starting Minikube${NC}"
echo "-----------------------------------"

if minikube status | grep -q "Running"; then
    echo -e "${GREEN}✓ Minikube already running${NC}"
else
    echo "Starting minikube cluster..."
    minikube start --driver=docker --cpus=4 --memory=8192 --disk-size=20g
    check_status
fi

# Enable required addons
echo "Enabling minikube addons..."
minikube addons enable metrics-server
minikube addons enable ingress
check_status

# Step 2: Build Docker Image
echo ""
echo -e "${BLUE}Step 2: Building Docker Image${NC}"
echo "-----------------------------------"

echo "Building safety-proxy:${IMAGE_TAG}..."
docker build -t safety-proxy:${IMAGE_TAG} -t safety-proxy:staging .
check_status

IMAGE_SIZE=$(docker images safety-proxy:${IMAGE_TAG} --format "{{.Size}}")
echo "Image size: ${IMAGE_SIZE}"

# Step 3: Load Image into Minikube
echo ""
echo -e "${BLUE}Step 3: Loading Image into Minikube${NC}"
echo "-----------------------------------"

echo "Loading image to minikube..."
minikube image load safety-proxy:${IMAGE_TAG}
check_status

# Step 4: Deploy Infrastructure Services
echo ""
echo -e "${BLUE}Step 4: Deploying Infrastructure${NC}"
echo "-----------------------------------"

# Check if docker-compose services are already running
if docker ps | grep -q "safety-proxy-db"; then
    echo -e "${GREEN}✓ Infrastructure services already running${NC}"
else
    echo "Starting PostgreSQL, Redis, Tempo, Grafana, Loki..."
    cd infra
    docker-compose up -d postgres redis tempo grafana loki
    cd ..
    check_status
    
    echo "Waiting for services to be ready (30 seconds)..."
    sleep 30
fi

# Verify services
echo "Verifying infrastructure services..."
docker ps --filter "name=safety-proxy-" --format "table {{.Names}}\t{{.Status}}" | grep -E "(postgres|redis|tempo|grafana|loki)"

# Step 5: Create Kubernetes Namespace
echo ""
echo -e "${BLUE}Step 5: Creating Kubernetes Namespace${NC}"
echo "-----------------------------------"

kubectl create namespace ${NAMESPACE} --dry-run=client -o yaml | kubectl apply -f -
check_status

# Step 6: Install Helm Chart
echo ""
echo -e "${BLUE}Step 6: Installing Helm Chart${NC}"
echo "-----------------------------------"

# Uninstall previous deployment if exists
if helm list -n ${NAMESPACE} | grep -q ${RELEASE_NAME}; then
    echo "Uninstalling previous deployment..."
    helm uninstall ${RELEASE_NAME} -n ${NAMESPACE}
    sleep 10
fi

echo "Installing ${RELEASE_NAME} to ${NAMESPACE}..."
helm install ${RELEASE_NAME} ./infra/helm \
    --namespace ${NAMESPACE} \
    --set image.repository=safety-proxy \
    --set image.tag=${IMAGE_TAG} \
    --set image.pullPolicy=Never \
    --set replicaCount=2 \
    --set autoscaling.enabled=false \
    --set secrets.databasePassword=stagingpassword \
    --set secrets.slackWebhook="" \
    --set env.DATABASE_HOST=host.docker.internal \
    --set env.REDIS_HOST=host.docker.internal \
    --set env.OTEL_EXPORTER_OTLP_ENDPOINT=http://host.docker.internal:4318 \
    --set env.OPA_URL=http://host.docker.internal:8181 \
    --set-string env.FAIL_SAFE_DENY=false \
    --set-string env.ALLOWLIST_ENABLED=false \
    --set env.PROXY_LOG_LEVEL=DEBUG \
    --set resources.requests.cpu=500m \
    --set resources.requests.memory=1Gi \
    --set resources.limits.cpu=1000m \
    --set resources.limits.memory=2Gi \
    --timeout 5m \
    --wait

check_status

# Step 7: Verify Deployment
echo ""
echo -e "${BLUE}Step 7: Verifying Deployment${NC}"
echo "-----------------------------------"

echo "Waiting for pods to be ready..."
kubectl wait --for=condition=Ready pod -l app.kubernetes.io/name=safety-proxy -n ${NAMESPACE} --timeout=300s
check_status

echo ""
echo "Pod Status:"
kubectl get pods -n ${NAMESPACE} -o wide

echo ""
echo "Service Status:"
kubectl get svc -n ${NAMESPACE}

echo ""
echo "Deployment Status:"
kubectl get deployment -n ${NAMESPACE}

# Step 8: Run Health Checks
echo ""
echo -e "${BLUE}Step 8: Running Health Checks${NC}"
echo "-----------------------------------"

# Get pod names
PODS=$(kubectl get pods -n ${NAMESPACE} -l app.kubernetes.io/name=safety-proxy -o jsonpath='{.items[*].metadata.name}')

for POD in $PODS; do
    echo ""
    echo "Checking pod: ${POD}"
    
    # Check if pod is running
    POD_STATUS=$(kubectl get pod ${POD} -n ${NAMESPACE} -o jsonpath='{.status.phase}')
    echo -n "  Status: ${POD_STATUS} - "
    if [ "$POD_STATUS" = "Running" ]; then
        echo -e "${GREEN}✓${NC}"
    else
        echo -e "${RED}✗${NC}"
    fi
    
    # Check liveness probe
    echo -n "  Liveness probe: "
    if kubectl exec -n ${NAMESPACE} ${POD} -- curl -sf http://localhost:8000/healthz > /dev/null 2>&1; then
        echo -e "${GREEN}✓ PASS${NC}"
    else
        echo -e "${YELLOW}⚠ PENDING (may still be starting)${NC}"
    fi
    
    # Check readiness probe
    echo -n "  Readiness probe: "
    if kubectl exec -n ${NAMESPACE} ${POD} -- curl -sf http://localhost:8000/readyz > /dev/null 2>&1; then
        echo -e "${GREEN}✓ PASS${NC}"
    else
        echo -e "${YELLOW}⚠ PENDING (may still be starting)${NC}"
    fi
    
    # Check user
    echo -n "  Non-root user: "
    USER=$(kubectl exec -n ${NAMESPACE} ${POD} -- whoami 2>/dev/null || echo "unknown")
    if [ "$USER" != "root" ] && [ "$USER" != "unknown" ]; then
        echo -e "${GREEN}✓ ${USER}${NC}"
    else
        echo -e "${YELLOW}⚠ ${USER}${NC}"
    fi
done

# Step 9: Service Connectivity Test
echo ""
echo -e "${BLUE}Step 9: Testing Service Connectivity${NC}"
echo "-----------------------------------"

# Start port-forward in background
echo "Setting up port-forward (port 8000)..."
kubectl port-forward -n ${NAMESPACE} svc/${RELEASE_NAME}-safety-proxy 8000:8000 > /tmp/port-forward.log 2>&1 &
PF_PID=$!
echo "Port-forward PID: ${PF_PID}"

# Wait for port-forward to be ready
sleep 5

# Test health endpoint
echo -n "Testing /healthz endpoint: "
if curl -sf http://localhost:8000/healthz > /dev/null 2>&1; then
    echo -e "${GREEN}✓ PASS${NC}"
    HEALTH_RESPONSE=$(curl -s http://localhost:8000/healthz)
    echo "  Response: ${HEALTH_RESPONSE}"
else
    echo -e "${YELLOW}⚠ Cannot connect yet${NC}"
fi

# Test ready endpoint
echo -n "Testing /readyz endpoint: "
if curl -sf http://localhost:8000/readyz > /dev/null 2>&1; then
    echo -e "${GREEN}✓ PASS${NC}"
    READY_RESPONSE=$(curl -s http://localhost:8000/readyz)
    echo "  Response: ${READY_RESPONSE}"
else
    echo -e "${YELLOW}⚠ Cannot connect yet${NC}"
fi

# Test metrics endpoint
echo -n "Testing /metrics endpoint: "
if curl -sf http://localhost:8000/metrics | head -5 > /dev/null 2>&1; then
    echo -e "${GREEN}✓ PASS${NC}"
    echo "  Sample metrics:"
    curl -s http://localhost:8000/metrics | head -5
else
    echo -e "${YELLOW}⚠ Cannot connect yet${NC}"
fi

# Keep port-forward alive for user access
echo ""
echo -e "${GREEN}========================================"
echo "Staging Deployment Complete!"
echo -e "========================================${NC}"
echo ""
echo "Environment Details:"
echo "  Namespace: ${NAMESPACE}"
echo "  Release: ${RELEASE_NAME}"
echo "  Image: safety-proxy:${IMAGE_TAG}"
echo "  Replicas: 2"
echo "  Port-forward PID: ${PF_PID}"
echo ""
echo "Access the service:"
echo "  Health: http://localhost:8000/healthz"
echo "  Ready: http://localhost:8000/readyz"
echo "  Metrics: http://localhost:8000/metrics"
echo ""
echo "Useful commands:"
echo "  # View logs"
echo "  kubectl logs -f deployment/${RELEASE_NAME}-safety-proxy -n ${NAMESPACE}"
echo ""
echo "  # View pods"
echo "  kubectl get pods -n ${NAMESPACE}"
echo ""
echo "  # Exec into pod"
echo "  kubectl exec -it <pod-name> -n ${NAMESPACE} -- sh"
echo ""
echo "  # Stop port-forward"
echo "  kill ${PF_PID}"
echo ""
echo "  # Uninstall"
echo "  helm uninstall ${RELEASE_NAME} -n ${NAMESPACE}"
echo ""
echo "Next step: Run E2E validation"
echo "  ./scripts/e2e-validation-local.sh"
echo ""
echo "Press Ctrl+C to stop port-forward and exit"
echo ""

# Wait for user to stop
wait $PF_PID
