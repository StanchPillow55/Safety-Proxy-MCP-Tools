#!/bin/bash
# validate-docker-security.sh
# Validates Docker security configuration for Safety-Proxy
# Usage: ./scripts/validate-docker-security.sh

set -e

echo "========================================"
echo "Safety-Proxy Docker Security Validation"
echo "========================================"
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Track overall status
FAILED=0

# Function to check status
check_status() {
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✓ PASS${NC}"
    else
        echo -e "${RED}✗ FAIL${NC}"
        FAILED=1
    fi
}

# Function to check expected output
check_output() {
    local result="$1"
    local expected="$2"
    if [[ "$result" == *"$expected"* ]]; then
        echo -e "${GREEN}✓ PASS${NC}"
    else
        echo -e "${RED}✗ FAIL${NC} - Expected: $expected, Got: $result"
        FAILED=1
    fi
}

echo "1. Validating Dockerfile Configuration"
echo "---------------------------------------"

# Check for USER directive
echo -n "   Checking non-root user in Dockerfile... "
grep -q "^USER safetyproxy" Dockerfile
check_status

# Check for pinned base images
echo -n "   Checking pinned base images... "
grep -q "@sha256:" Dockerfile
check_status

# Check for multi-stage build
echo -n "   Checking multi-stage build... "
grep -q "FROM.*as builder" Dockerfile
check_status

echo ""
echo "2. Validating Seccomp Profile"
echo "------------------------------"

# Check if seccomp profile exists
echo -n "   Checking seccomp profile exists... "
[ -f "infra/seccomp-profile.json" ]
check_status

# Validate JSON syntax
echo -n "   Validating seccomp JSON syntax... "
python3 -m json.tool infra/seccomp-profile.json > /dev/null 2>&1
check_status

# Check for default deny policy
echo -n "   Checking default deny policy... "
grep -q '"defaultAction": "SCMP_ACT_ERRNO"' infra/seccomp-profile.json
check_status

echo ""
echo "3. Validating Docker Compose Configuration"
echo "-------------------------------------------"

# Check for pinned images in docker-compose
echo -n "   Checking pinned images in docker-compose... "
grep -q "@sha256:" infra/docker-compose.yml
check_status

# Check for security_opt
echo -n "   Checking security_opt configuration... "
grep -q "no-new-privileges:true" infra/docker-compose.yml
check_status

# Check for non-root users
echo -n "   Checking user configuration... "
grep -q "user:" infra/docker-compose.yml
check_status

echo ""
echo "4. Validating Running Containers (if available)"
echo "------------------------------------------------"

# Check if Docker daemon is running
if ! docker info > /dev/null 2>&1; then
    echo -e "${YELLOW}⚠ Docker daemon not running - skipping container checks${NC}"
else
    # Try to build the image
    echo "   Building Safety-Proxy image..."
    if docker build -t safety-proxy-test:latest . > /dev/null 2>&1; then
        echo -e "   ${GREEN}✓ Image built successfully${NC}"
        
        # Run container temporarily
        echo "   Starting test container..."
        CONTAINER_ID=$(docker run -d safety-proxy-test:latest sleep 60)
        
        if [ -n "$CONTAINER_ID" ]; then
            # Check user
            echo -n "   Checking container runs as non-root... "
            USER=$(docker exec $CONTAINER_ID whoami)
            check_output "$USER" "safetyproxy"
            
            # Check UID
            echo -n "   Checking UID is not 0... "
            UID=$(docker exec $CONTAINER_ID id -u)
            if [ "$UID" != "0" ]; then
                echo -e "${GREEN}✓ PASS${NC} (UID: $UID)"
            else
                echo -e "${RED}✗ FAIL${NC} - Running as root!"
                FAILED=1
            fi
            
            # Cleanup
            docker stop $CONTAINER_ID > /dev/null 2>&1
            docker rm $CONTAINER_ID > /dev/null 2>&1
            docker rmi safety-proxy-test:latest > /dev/null 2>&1
        fi
    else
        echo -e "   ${YELLOW}⚠ Could not build image - skipping container checks${NC}"
    fi
    
    # Check docker-compose services if running
    if docker ps --format '{{.Names}}' | grep -q "safety-proxy-db"; then
        echo ""
        echo "   Checking running docker-compose services..."
        
        # Check postgres
        echo -n "   PostgreSQL user: "
        PGUSER=$(docker exec safety-proxy-db whoami 2>/dev/null || echo "not-running")
        check_output "$PGUSER" "postgres"
        
        # Check redis
        echo -n "   Redis user: "
        REDISUSER=$(docker exec safety-proxy-redis whoami 2>/dev/null || echo "not-running")
        check_output "$REDISUSER" "redis"
        
        # Check security options
        echo -n "   PostgreSQL security options: "
        SECOPTS=$(docker inspect safety-proxy-db --format='{{.HostConfig.SecurityOpt}}' 2>/dev/null || echo "[]")
        if [[ "$SECOPTS" == *"no-new-privileges"* ]]; then
            echo -e "${GREEN}✓ PASS${NC}"
        else
            echo -e "${RED}✗ FAIL${NC} - no-new-privileges not set"
            FAILED=1
        fi
    fi
fi

echo ""
echo "5. Documentation Validation"
echo "---------------------------"

# Check if security documentation exists
echo -n "   Checking DOCKER_SECURITY.md exists... "
[ -f "docs/DOCKER_SECURITY.md" ]
check_status

# Check documentation completeness
echo -n "   Checking documentation completeness... "
if grep -q "Non-Root User Configuration" docs/DOCKER_SECURITY.md && \
   grep -q "Seccomp Security Profiles" docs/DOCKER_SECURITY.md && \
   grep -q "Pinned Base Images" docs/DOCKER_SECURITY.md; then
    echo -e "${GREEN}✓ PASS${NC}"
else
    echo -e "${RED}✗ FAIL${NC} - Missing sections"
    FAILED=1
fi

echo ""
echo "========================================"
echo "Validation Summary"
echo "========================================"

if [ $FAILED -eq 0 ]; then
    echo -e "${GREEN}✓ All security validations passed!${NC}"
    echo ""
    echo "Acceptance Criteria:"
    echo "  ✓ Non-root user configured in Dockerfile"
    echo "  ✓ Multi-stage builds implemented"
    echo "  ✓ Seccomp profile created and configured"
    echo "  ✓ Base images pinned with SHA256 digests"
    echo "  ✓ Security documentation complete"
    echo ""
    exit 0
else
    echo -e "${RED}✗ Some validations failed - please review${NC}"
    echo ""
    echo "Please fix the failed checks and run this script again."
    echo ""
    exit 1
fi
