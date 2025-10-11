# Safety-Proxy Operational Runbook

## Quick Reference

| Component | Command | Expected Result |
|-----------|---------|-----------------|
| Start Infrastructure | `make infra-start` | All services healthy |
| Check Status | `make docker-ps` | 6 services running |
| View Logs | `make docker-logs` | Realtime service logs |
| Run Migrations | `make migrate` | Migrations applied |
| Start Proxy | `python proxy_server.py` | Server on port 8000 |
| Health Check | `curl localhost:8000/health` | {"status": "ok"} |

---

## Deployment

### Production Deployment via Docker

```bash
# Pull latest release from GHCR
docker pull ghcr.io/stanchpillow55/safety-proxy:latest

# Run with environment
docker run -d \
  --name safety-proxy \
  -p 8000:8000 \
  --env-file .env.production \
  ghcr.io/stanchpillow55/safety-proxy:latest
```

### Kubernetes Deployment

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: safety-proxy
spec:
  replicas: 3
  selector:
    matchLabels:
      app: safety-proxy
  template:
    metadata:
      labels:
        app: safety-proxy
    spec:
      containers:
      - name: safety-proxy
        image: ghcr.io/stanchpillow55/safety-proxy:latest
        ports:
        - containerPort: 8000
        env:
        - name: DATABASE_URL
          valueFrom:
            secretKeyRef:
              name: safety-proxy-secrets
              key: database-url
        livenessProbe:
          httpGet:
            path: /health
            port: 8000
          initialDelaySeconds: 30
          periodSeconds: 10
        readinessProbe:
          httpGet:
            path: /health
            port: 8000
          initialDelaySeconds: 10
          periodSeconds: 5
```

---

## Monitoring

### Key Metrics

| Metric | Threshold | Action |
|--------|-----------|--------|
| Exploit block rate | <90% | Investigate policy drift |
| False positive rate | >1% | Review and tune policies |
| Latency p95 | >150ms | Scale or optimize |
| Error rate | >1% | Check logs and dependencies |

### Grafana Dashboards

Access at `http://localhost:3000` (or your Grafana URL)

---

## Troubleshooting

### Service Won't Start

**Diagnosis:**
```bash
docker logs safety-proxy
make docker-logs
```

**Resolution:**
```bash
# Check port availability
lsof -ti:8000

# Verify database
docker exec safety-proxy-db pg_isready -U safetyproxy
```

### High Latency

**Resolution:**
```bash
# Scale horizontally
kubectl scale deployment safety-proxy --replicas=5

# Increase model timeout in .env
MODEL_TIMEOUT_MS=10000
```

---

## Incident Response

### P0: Service Down
1. Check health endpoint
2. View logs
3. Restart service
4. Escalate if not resolved in 5 minutes

### P1: SLO Violation
1. Run exploit suite
2. Check recent policy changes
3. Rollback if needed

---

## Maintenance

### Daily
- Review Grafana dashboards
- Check error logs
- Verify SLO compliance

### Weekly
- Run full exploit suite
- Review denied requests

### Monthly
- Database cleanup
- Security updates

---

## Security Checklist

- [ ] API keys rotated quarterly
- [ ] TLS certificates up to date
- [ ] Dependencies scanned
- [ ] SBOM generated
- [ ] Access logs enabled
- [ ] Secrets not in logs

---

## References

- API Documentation: `docs/API.md`
- Demo Guide: `docs/DEMO.md`
- CI/CD: `docs/CI_CD.md`
