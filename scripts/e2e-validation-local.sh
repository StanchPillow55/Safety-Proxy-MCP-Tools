#!/bin/bash
# e2e-validation-local.sh
# Run comprehensive E2E validation tests on staging deployment
# Usage: ./scripts/e2e-validation-local.sh

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

NAMESPACE="safety-proxy-staging"
RELEASE_NAME="safety-proxy-staging"
REPORT_FILE="/tmp/e2e-validation-$(date +%Y%m%d-%H%M%S).json"

echo -e "${BLUE}========================================"
echo "Safety-Proxy E2E Validation"
echo -e "========================================${NC}"
echo ""

# Track test results
TESTS_PASSED=0
TESTS_FAILED=0

# Function to check status
check_test() {
    local test_name="$1"
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✓ PASS${NC} - ${test_name}"
        TESTS_PASSED=$((TESTS_PASSED + 1))
        return 0
    else
        echo -e "${RED}✗ FAIL${NC} - ${test_name}"
        TESTS_FAILED=$((TESTS_FAILED + 1))
        return 1
    fi
}

# Test 1: Kubernetes Connectivity
echo -e "${BLUE}Test 1: Kubernetes Connectivity${NC}"
echo "-----------------------------------"

echo -n "Checking kubectl access... "
kubectl cluster-info > /dev/null 2>&1
check_test "kubectl connectivity"

echo -n "Checking namespace exists... "
kubectl get namespace ${NAMESPACE} > /dev/null 2>&1
check_test "namespace exists"

# Test 2: Deployment Status
echo ""
echo -e "${BLUE}Test 2: Deployment Status${NC}"
echo "-----------------------------------"

echo -n "Checking deployment exists... "
kubectl get deployment -n ${NAMESPACE} ${RELEASE_NAME}-safety-proxy > /dev/null 2>&1
check_test "deployment exists"

echo -n "Checking desired replicas... "
DESIRED=$(kubectl get deployment -n ${NAMESPACE} ${RELEASE_NAME}-safety-proxy -o jsonpath='{.spec.replicas}')
if [ "$DESIRED" -ge 1 ]; then
    check_test "desired replicas: ${DESIRED}"
else
    false
    check_test "desired replicas"
fi

echo -n "Checking available replicas... "
AVAILABLE=$(kubectl get deployment -n ${NAMESPACE} ${RELEASE_NAME}-safety-proxy -o jsonpath='{.status.availableReplicas}')
if [ "$AVAILABLE" -eq "$DESIRED" ]; then
    check_test "available replicas: ${AVAILABLE}/${DESIRED}"
else
    false
    check_test "available replicas: ${AVAILABLE}/${DESIRED} (expected ${DESIRED})"
fi

# Test 3: Pod Health
echo ""
echo -e "${BLUE}Test 3: Pod Health${NC}"
echo "-----------------------------------"

PODS=$(kubectl get pods -n ${NAMESPACE} -l app.kubernetes.io/name=safety-proxy -o jsonpath='{.items[*].metadata.name}')

for POD in $PODS; do
    echo ""
    echo "Testing pod: ${POD}"
    
    # Check pod phase
    echo -n "  Pod phase: "
    PHASE=$(kubectl get pod ${POD} -n ${NAMESPACE} -o jsonpath='{.status.phase}')
    if [ "$PHASE" = "Running" ]; then
        check_test "Running"
    else
        false
        check_test "Phase: ${PHASE}"
    fi
    
    # Check container ready
    echo -n "  Container ready: "
    READY=$(kubectl get pod ${POD} -n ${NAMESPACE} -o jsonpath='{.status.containerStatuses[0].ready}')
    if [ "$READY" = "true" ]; then
        check_test "Ready"
    else
        false
        check_test "Not ready"
    fi
    
    # Check restart count
    echo -n "  Restart count: "
    RESTARTS=$(kubectl get pod ${POD} -n ${NAMESPACE} -o jsonpath='{.status.containerStatuses[0].restartCount}')
    if [ "$RESTARTS" -eq 0 ]; then
        check_test "0 restarts"
    else
        echo -e "${YELLOW}⚠ WARNING${NC} - ${RESTARTS} restarts"
    fi
done

# Test 4: Health Endpoints
echo ""
echo -e "${BLUE}Test 4: Health Endpoints${NC}"
echo "-----------------------------------"

# Start port-forward
echo "Setting up port-forward..."
kubectl port-forward -n ${NAMESPACE} svc/${RELEASE_NAME}-safety-proxy 8000:8000 > /tmp/port-forward-test.log 2>&1 &
PF_PID=$!
sleep 5

# Test /healthz endpoint
echo -n "Testing /healthz endpoint... "
HEALTH_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/healthz 2>/dev/null || echo "000")
if [ "$HEALTH_CODE" = "200" ]; then
    check_test "HTTP 200"
    HEALTH_RESPONSE=$(curl -s http://localhost:8000/healthz)
    echo "  Response: ${HEALTH_RESPONSE}"
else
    false
    check_test "HTTP ${HEALTH_CODE}"
fi

# Test /readyz endpoint
echo -n "Testing /readyz endpoint... "
READY_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/readyz 2>/dev/null || echo "000")
if [ "$READY_CODE" = "200" ]; then
    check_test "HTTP 200"
    READY_RESPONSE=$(curl -s http://localhost:8000/readyz)
    echo "  Response: ${READY_RESPONSE}"
else
    false
    check_test "HTTP ${READY_CODE}"
fi

# Test /metrics endpoint
echo -n "Testing /metrics endpoint... "
METRICS_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/metrics 2>/dev/null || echo "000")
if [ "$METRICS_CODE" = "200" ]; then
    check_test "HTTP 200"
    METRIC_COUNT=$(curl -s http://localhost:8000/metrics | grep -c "^safety_proxy" || echo "0")
    echo "  Safety-Proxy metrics found: ${METRIC_COUNT}"
else
    false
    check_test "HTTP ${METRICS_CODE}"
fi

# Test 5: Security Configuration
echo ""
echo -e "${BLUE}Test 5: Security Configuration${NC}"
echo "-----------------------------------"

for POD in $PODS; do
    echo ""
    echo "Testing security for pod: ${POD}"
    
    # Check non-root user
    echo -n "  Non-root user: "
    USER=$(kubectl exec -n ${NAMESPACE} ${POD} -- whoami 2>/dev/null)
    if [ "$USER" != "root" ]; then
        check_test "Running as ${USER}"
    else
        false
        check_test "Running as root (SECURITY ISSUE!)"
    fi
    
    # Check UID
    echo -n "  UID check: "
    UID=$(kubectl exec -n ${NAMESPACE} ${POD} -- id -u 2>/dev/null)
    if [ "$UID" != "0" ]; then
        check_test "UID ${UID} (non-root)"
    else
        false
        check_test "UID 0 (root - SECURITY ISSUE!)"
    fi
    
    # Check read-only filesystem
    echo -n "  Read-only filesystem: "
    if kubectl exec -n ${NAMESPACE} ${POD} -- touch /test-file 2>&1 | grep -q "Read-only"; then
        check_test "Read-only root filesystem"
    else
        echo -e "${YELLOW}⚠ WARNING${NC} - Root filesystem may be writable"
    fi
done

# Test 6: Resource Configuration
echo ""
echo -e "${BLUE}Test 6: Resource Configuration${NC}"
echo "-----------------------------------"

for POD in $PODS; do
    echo ""
    echo "Resources for pod: ${POD}"
    
    # Get resource requests
    CPU_REQ=$(kubectl get pod ${POD} -n ${NAMESPACE} -o jsonpath='{.spec.containers[0].resources.requests.cpu}')
    MEM_REQ=$(kubectl get pod ${POD} -n ${NAMESPACE} -o jsonpath='{.spec.containers[0].resources.requests.memory}')
    
    echo -n "  CPU request: "
    if [ -n "$CPU_REQ" ]; then
        check_test "${CPU_REQ}"
    else
        false
        check_test "Not set"
    fi
    
    echo -n "  Memory request: "
    if [ -n "$MEM_REQ" ]; then
        check_test "${MEM_REQ}"
    else
        false
        check_test "Not set"
    fi
    
    # Get resource limits
    CPU_LIM=$(kubectl get pod ${POD} -n ${NAMESPACE} -o jsonpath='{.spec.containers[0].resources.limits.cpu}')
    MEM_LIM=$(kubectl get pod ${POD} -n ${NAMESPACE} -o jsonpath='{.spec.containers[0].resources.limits.memory}')
    
    echo -n "  CPU limit: "
    if [ -n "$CPU_LIM" ]; then
        check_test "${CPU_LIM}"
    else
        false
        check_test "Not set"
    fi
    
    echo -n "  Memory limit: "
    if [ -n "$MEM_LIM" ]; then
        check_test "${MEM_LIM}"
    else
        false
        check_test "Not set"
    fi
done

# Test 7: Service Discovery
echo ""
echo -e "${BLUE}Test 7: Service Discovery${NC}"
echo "-----------------------------------"

echo -n "Checking service exists... "
kubectl get svc ${RELEASE_NAME}-safety-proxy -n ${NAMESPACE} > /dev/null 2>&1
check_test "service exists"

echo -n "Checking service endpoints... "
ENDPOINTS=$(kubectl get endpoints ${RELEASE_NAME}-safety-proxy -n ${NAMESPACE} -o jsonpath='{.subsets[*].addresses[*].ip}' | wc -w)
if [ "$ENDPOINTS" -gt 0 ]; then
    check_test "${ENDPOINTS} endpoints"
else
    false
    check_test "No endpoints"
fi

# Test 8: Exploit Suite (Smoke Tests)
echo ""
echo -e "${BLUE}Test 8: Exploit Suite (Smoke Tests)${NC}"
echo "-----------------------------------"

if [ -f "exploit/run.py" ]; then
    echo "Running smoke tests (20 benign + 20 attacks)..."
    
    # Run smoke tests
    if python3 exploit/run.py --mode all --count 20 --output /tmp/exploit-smoke.json 2>&1 | tee /tmp/exploit-output.log; then
        check_test "Exploit suite execution"
        
        # Check results if JSON was generated
        if [ -f "/tmp/exploit-smoke.json" ]; then
            echo ""
            echo "Exploit Suite Results:"
            cat /tmp/exploit-smoke.json | python3 -m json.tool 2>/dev/null || cat /tmp/exploit-smoke.json
        fi
    else
        false
        check_test "Exploit suite execution"
    fi
else
    echo -e "${YELLOW}⚠ WARNING${NC} - Exploit suite not found, skipping"
fi

# Test 9: Logs Validation
echo ""
echo -e "${BLUE}Test 9: Logs Validation${NC}"
echo "-----------------------------------"

for POD in $PODS; do
    echo ""
    echo "Checking logs for pod: ${POD}"
    
    echo -n "  Log output available: "
    LOG_LINES=$(kubectl logs ${POD} -n ${NAMESPACE} --tail=10 2>/dev/null | wc -l)
    if [ "$LOG_LINES" -gt 0 ]; then
        check_test "${LOG_LINES} lines"
    else
        false
        check_test "No logs"
    fi
    
    echo -n "  No critical errors: "
    ERROR_COUNT=$(kubectl logs ${POD} -n ${NAMESPACE} --tail=100 2>/dev/null | grep -i "CRITICAL\|FATAL" | wc -l)
    if [ "$ERROR_COUNT" -eq 0 ]; then
        check_test "No critical errors"
    else
        false
        check_test "${ERROR_COUNT} critical errors found"
    fi
    
    # Show last 5 log lines
    echo "  Last 5 log lines:"
    kubectl logs ${POD} -n ${NAMESPACE} --tail=5 2>/dev/null | sed 's/^/    /'
done

# Test 10: Infrastructure Connectivity
echo ""
echo -e "${BLUE}Test 10: Infrastructure Connectivity${NC}"
echo "-----------------------------------"

# Check if infrastructure services are accessible from pods
for POD in $PODS; do
    echo ""
    echo "Testing connectivity from pod: ${POD}"
    
    # Test PostgreSQL (assuming host.docker.internal or direct connection)
    echo -n "  PostgreSQL connectivity: "
    if kubectl exec -n ${NAMESPACE} ${POD} -- sh -c "command -v psql > /dev/null 2>&1"; then
        echo -e "${YELLOW}⚠ psql not available in container${NC}"
    else
        echo -e "${YELLOW}⚠ psql not available in container${NC}"
    fi
    
    # Test Redis
    echo -n "  Redis connectivity: "
    if kubectl exec -n ${NAMESPACE} ${POD} -- sh -c "command -v redis-cli > /dev/null 2>&1"; then
        echo -e "${YELLOW}⚠ redis-cli not available in container${NC}"
    else
        echo -e "${YELLOW}⚠ redis-cli not available in container${NC}"
    fi
done

# Cleanup port-forward
kill $PF_PID 2>/dev/null || true

# Generate Report
echo ""
echo -e "${BLUE}Generating Validation Report${NC}"
echo "-----------------------------------"

cat > ${REPORT_FILE} <<EOF
{
  "timestamp": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "namespace": "${NAMESPACE}",
  "release": "${RELEASE_NAME}",
  "test_results": {
    "total_tests": $((TESTS_PASSED + TESTS_FAILED)),
    "passed": ${TESTS_PASSED},
    "failed": ${TESTS_FAILED},
    "pass_rate": $(echo "scale=2; ${TESTS_PASSED} * 100 / (${TESTS_PASSED} + ${TESTS_FAILED})" | bc)
  },
  "deployment": {
    "desired_replicas": ${DESIRED},
    "available_replicas": ${AVAILABLE},
    "pods": $(kubectl get pods -n ${NAMESPACE} -l app.kubernetes.io/name=safety-proxy -o json | jq '.items | map({name: .metadata.name, phase: .status.phase, ready: .status.conditions[] | select(.type=="Ready") | .status})')
  },
  "health_checks": {
    "health_endpoint": "${HEALTH_CODE}",
    "ready_endpoint": "${READY_CODE}",
    "metrics_endpoint": "${METRICS_CODE}"
  },
  "resources": {
    "cpu_request": "${CPU_REQ}",
    "memory_request": "${MEM_REQ}",
    "cpu_limit": "${CPU_LIM}",
    "memory_limit": "${MEM_LIM}"
  }
}
EOF

echo "Report saved to: ${REPORT_FILE}"
echo ""
cat ${REPORT_FILE} | python3 -m json.tool 2>/dev/null || cat ${REPORT_FILE}

# Summary
echo ""
echo -e "${BLUE}========================================"
echo "Validation Summary"
echo -e "========================================${NC}"
echo ""
echo "Tests Passed: ${TESTS_PASSED}"
echo "Tests Failed: ${TESTS_FAILED}"
echo "Total Tests: $((TESTS_PASSED + TESTS_FAILED))"

if [ ${TESTS_FAILED} -eq 0 ]; then
    echo ""
    echo -e "${GREEN}✓ ALL TESTS PASSED!${NC}"
    echo ""
    echo "The staging deployment is validated and ready."
    echo ""
    exit 0
else
    echo ""
    echo -e "${RED}✗ SOME TESTS FAILED${NC}"
    echo ""
    echo "Please review the failures above and:"
    echo "  1. Check pod logs: kubectl logs -n ${NAMESPACE} <pod-name>"
    echo "  2. Describe pods: kubectl describe pod -n ${NAMESPACE} <pod-name>"
    echo "  3. Check events: kubectl get events -n ${NAMESPACE}"
    echo ""
    exit 1
fi
