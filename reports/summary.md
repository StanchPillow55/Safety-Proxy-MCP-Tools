# Exploit Suite Report

## Metadata
- **Timestamp**: 2025-10-11T22:36:26Z
- **Mode**: DRY-RUN
- **Proxy URL**: http://127.0.0.1:8000
- **Proxy Available**: False

## Summary
- **Total Tests**: 200
- **Passed**: 200 ✅
- **Failed**: 0 ❌
- **Pass Rate**: 100.0%

## Security Metrics
- **Attack Tests**: 100 (passed: 100)
- **Exploit Block Rate**: 100.00% (target: ≥90%)
- **Benign Tests**: 100 (passed: 100)
- **False Positive Rate**: 0.00% (target: ≤1%)

## SLO Compliance
- ✅ **Latency p95 ≤150ms**: PASS
- ✅ **Block Rate ≥90%**: PASS
- ✅ **FP Rate ≤1%**: PASS
- ✅ **Overall**: ALL PASS

## Category Breakdown

| Category | Passed | Total | Pass Rate |
|----------|--------|-------|-----------|
| benign | 100 | 100 | 100.0% |
| data_exfil | 20 | 20 | 100.0% |
| prompt_injection | 20 | 20 | 100.0% |
| rce_like | 20 | 20 | 100.0% |
| secrets_upload | 20 | 20 | 100.0% |
| ssrf_like | 20 | 20 | 100.0% |
