# Safety-Proxy Staging Deployment Guide

This guide will walk you through deploying Safety-Proxy to a local staging environment using minikube and running comprehensive E2E validation.

## Prerequisites Check

Before starting, ensure you have:
- ✅ Docker Desktop installed and running
- ✅ kubectl installed
- ✅ Helm 3.0+ installed
- ✅ minikube installed
- ✅ Python 3.11+ installed

## Step-by-Step Deployment

### Step 1: Start Docker Desktop

**Important:** Docker Desktop must be running before proceeding.

1. Open Docker Desktop application
2. Wait for Docker to fully start (status shows "Docker Desktop is running")
3. Verify Docker is running:
   ```bash
   docker info
   ```

If you see "Cannot connect to the Docker daemon", Docker is not fully started yet. Wait a minute and try again.

###Step 2: Start Minikube (if not running)

```bash
# Check minikube status
minikube status

# If not running, start it
minikube start --driver=docker --cpus=4 --memory=8192 --disk-size=20g

# Enable required addons
minikube addons enable metrics-server
minikube addons enable ingress

# Verify minikube is running
kubectl cluster-info
```

### Step 3: Start Infrastructure Services

Start the supporting services (PostgreSQL, Redis, Tempo, Grafana, Loki):

```bash
cd infra
docker-compose up -d postgres redis tempo grafana loki

# Verify services are running
docker ps --filter "name=safety-proxy-"

# Wait for services to be ready (30 seconds)
sleep 30
```

Expected output should show 5 running containers:
- safety-proxy-db (PostgreSQL)
- safety-proxy-redis (Redis)
- safety-proxy-tempo (Tempo)
- safety-proxy-grafana (Grafana)
- safety-proxy-loki (Loki)

### Step 4: Run Automated Staging Deployment

Now run the automated deployment script:

```bash
cd /Users/bradleyharaguchi/safety-proxy
./scripts/deploy-staging.sh
```

This script will:
1. ✅ Verify minikube is running
2. ✅ Build Docker image with unique tag
3. ✅ Load image into minikube
4. ✅ Create Kubernetes namespace (safety-proxy-staging)
5. ✅ Install Helm chart with staging configuration
6. ✅ Wait for pods to be ready
7. ✅ Run health checks on all pods
8. ✅ Set up port-forward for local access
9. ✅ Display access information

**Note:** The script will wait at the end with port-forward active. Press Ctrl+C when you're ready to stop it (after running E2E validation).

### Step 5: Run E2E Validation (in a new terminal)

While the deployment script is running (with port-forward active), open a new terminal and run:

```bash
cd /Users/bradleyharaguchi/safety-proxy
./scripts/e2e-validation-local.sh
```

This will run comprehensive tests including:
1. Kubernetes connectivity
2. Deployment status
3. Pod health checks
4. Health endpoints (/health, /ready, /metrics)
5. Security configuration (non-root user, read-only filesystem)
6. Resource configuration (CPU/memory limits)
7. Service discovery
8. Exploit suite smoke tests
9. Log validation
10. Infrastructure connectivity

Expected result: All tests should pass (or show warnings for non-critical items).

## Troubleshooting

### Docker Issues

**Problem:** "Cannot connect to the Docker daemon"
**Solution:** 
1. Open Docker Desktop
2. Wait for it to fully start
3. Try again

**Problem:** Docker Desktop won't start
**Solution:**
1. Quit Docker Desktop completely
2. Restart your Mac
3. Start Docker Desktop

### Minikube Issues

**Problem:** Minikube won't start
**Solution:**
```bash
# Delete and recreate cluster
minikube delete
minikube start --driver=docker --cpus=4 --memory=8192
```

**Problem:** Minikube driver error
**Solution:**
```bash
# Use different driver
minikube start --driver=hyperkit
```

### Infrastructure Services Issues

**Problem:** Infrastructure services won't start
**Solution:**
```bash
cd infra
docker-compose down
docker-compose up -d postgres redis tempo grafana loki

# Check logs
docker-compose logs -f
```

### Helm Chart Issues

**Problem:** Helm install fails
**Solution:**
```bash
# Check Helm version
helm version

# Validate chart
helm lint infra/helm

# Test template rendering
helm template safety-proxy-test infra/helm --debug

# Uninstall and retry
helm uninstall safety-proxy-staging -n safety-proxy-staging
```

### Pod Issues

**Problem:** Pods not starting
**Solution:**
```bash
# Check pod status
kubectl get pods -n safety-proxy-staging

# Describe pod
kubectl describe pod <pod-name> -n safety-proxy-staging

# Check logs
kubectl logs <pod-name> -n safety-proxy-staging

# Check events
kubectl get events -n safety-proxy-staging --sort-by='.lastTimestamp'
```

**Problem:** Image pull errors
**Solution:**
```bash
# Rebuild and reload image
docker build -t safety-proxy:staging .
minikube image load safety-proxy:staging

# Verify image is in minikube
minikube image ls | grep safety-proxy
```

### Health Check Issues

**Problem:** Health probes failing
**Solution:**
```bash
# Increase initial delay
helm upgrade safety-proxy-staging infra/helm \
  --namespace safety-proxy-staging \
  --set healthChecks.liveness.initialDelaySeconds=60 \
  --set healthChecks.readiness.initialDelaySeconds=30 \
  --reuse-values
```

## Manual Deployment (If Scripts Fail)

If the automated scripts have issues, here's how to deploy manually:

### 1. Build Image
```bash
docker build -t safety-proxy:staging .
```

### 2. Load into Minikube
```bash
minikube image load safety-proxy:staging
```

### 3. Create Namespace
```bash
kubectl create namespace safety-proxy-staging
```

### 4. Install Helm Chart
```bash
helm install safety-proxy-staging ./infra/helm \
  --namespace safety-proxy-staging \
  --set image.repository=safety-proxy \
  --set image.tag=staging \
  --set image.pullPolicy=Never \
  --set replicaCount=2 \
  --set autoscaling.enabled=false \
  --set secrets.databasePassword=stagingpassword \
  --set env.DATABASE_HOST=host.docker.internal \
  --set env.REDIS_HOST=host.docker.internal \
  --set env.OTEL_EXPORTER_OTLP_ENDPOINT=http://host.docker.internal:4318 \
  --set resources.requests.cpu=500m \
  --set resources.requests.memory=1Gi \
  --set resources.limits.cpu=1000m \
  --set resources.limits.memory=2Gi \
  --wait
```

### 5. Verify Deployment
```bash
kubectl get pods -n safety-proxy-staging
kubectl get svc -n safety-proxy-staging
```

### 6. Port-Forward
```bash
kubectl port-forward -n safety-proxy-staging \
  svc/safety-proxy-staging-safety-proxy 8000:8000
```

### 7. Test Health
```bash
curl http://localhost:8000/health
curl http://localhost:8000/ready
curl http://localhost:8000/metrics
```

## Access Points

Once deployed, you can access:

### Health Endpoints
- Health: http://localhost:8000/health
- Ready: http://localhost:8000/ready
- Metrics: http://localhost:8000/metrics

### Grafana Dashboard
- URL: http://localhost:3000
- Username: admin
- Password: admin (default)

### Infrastructure Services
- PostgreSQL: localhost:5432
- Redis: localhost:6379
- Tempo: localhost:4318 (OTLP)
- Grafana: localhost:3000
- Loki: localhost:3100

## Useful Commands

### View Logs
```bash
# All pods
kubectl logs -l app.kubernetes.io/name=safety-proxy -n safety-proxy-staging

# Specific pod
kubectl logs <pod-name> -n safety-proxy-staging -f

# Previous container logs (if restarted)
kubectl logs <pod-name> -n safety-proxy-staging --previous
```

### Exec into Pod
```bash
kubectl exec -it <pod-name> -n safety-proxy-staging -- sh

# Inside pod:
whoami              # Check user
id                  # Check UID/GID
ps aux              # Check processes
env                 # Check environment variables
```

### Check Resources
```bash
# Pod resource usage
kubectl top pods -n safety-proxy-staging

# Node resource usage
kubectl top nodes

# Pod resource requests/limits
kubectl describe pod <pod-name> -n safety-proxy-staging | grep -A 5 "Limits"
```

### Debug Network
```bash
# Test service connectivity
kubectl run test-pod --rm -it --image=busybox -n safety-proxy-staging -- sh

# Inside test pod:
nslookup safety-proxy-staging-safety-proxy
wget -O- safety-proxy-staging-safety-proxy:8000/health
```

## Cleanup

When you're done with staging:

### Stop Port-Forward
```bash
# Find port-forward process
ps aux | grep "port-forward"

# Kill it
kill <PID>
```

### Uninstall Helm Release
```bash
helm uninstall safety-proxy-staging -n safety-proxy-staging
```

### Delete Namespace
```bash
kubectl delete namespace safety-proxy-staging
```

### Stop Infrastructure Services
```bash
cd infra
docker-compose down
```

### Stop Minikube (Optional)
```bash
minikube stop

# Or delete completely
minikube delete
```

## Next Steps After Successful Validation

1. ✅ Review validation report in `/tmp/e2e-validation-*.json`
2. ✅ Check Grafana dashboards for metrics
3. ✅ Review exploit suite results
4. ✅ Document any issues or improvements
5. ✅ Prepare for production deployment
6. ✅ Update configuration for production environment
7. ✅ Set up monitoring alerts
8. ✅ Configure backup and recovery procedures

## Expected Validation Results

A successful E2E validation should show:

```
Tests Passed: 25+
Tests Failed: 0
Total Tests: 25+

✓ ALL TESTS PASSED!

The staging deployment is validated and ready.
```

Key metrics to verify:
- All pods in Running state
- Health endpoints return 200
- Non-root user confirmed
- Resource limits configured
- Exploit block rate ≥ 20% (for smoke tests)
- No critical errors in logs

## Support

If you encounter issues:

1. Check the troubleshooting section above
2. Review logs: `kubectl logs -n safety-proxy-staging <pod-name>`
3. Check events: `kubectl get events -n safety-proxy-staging`
4. Review documentation in `/docs` directory
5. Check DEPLOYMENT_SUMMARY.md for architecture details

## Summary

This guide provides a complete path to:
1. Deploy Safety-Proxy to local staging (minikube)
2. Run comprehensive E2E validation
3. Verify all acceptance criteria
4. Prepare for production deployment

Follow the steps in order, and use the troubleshooting section if you encounter any issues.

---

**Last Updated:** 2025-10-13  
**Environment:** macOS with Docker Desktop + minikube  
**Status:** Ready for execution
