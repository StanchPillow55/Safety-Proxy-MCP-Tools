#!/usr/bin/env bash
# Report the health of a running Safety-Proxy and of what it depends on.
#
# Usage: ./scripts/health-check.sh [proxy-url]     (default: $PROXY_URL or http://127.0.0.1:8000)
# Exit codes: 0 ready, 1 running but not ready, 2 not reachable

set -uo pipefail

URL="${1:-${PROXY_URL:-http://127.0.0.1:8000}}"

if ! curl -sf -m 5 "$URL/healthz" > /dev/null; then
    echo "FAIL  no Safety-Proxy answers at $URL/healthz"
    exit 2
fi
echo "OK    proxy is running at $URL"

# /readyz answers 503 with the same body when a required service is down
curl -s -m 15 "$URL/readyz" | python3 -c '
import json, sys

try:
    body = json.load(sys.stdin)
    details = body["details"]
except (ValueError, KeyError, TypeError):
    sys.exit("FAIL  /readyz did not return a readiness report")

for name, check in details.items():
    label = "FAIL" if not check["healthy"] else "WARN" if "warning" in check else "OK"
    note = check.get("warning") or check.get("error") or ""
    status = check["status"]
    print(f"{label:<5} {name}: {status}" + (f" ({note})" if note else ""))

print("Ready" if body["ready"] else "Not ready: a required service is down")
sys.exit(0 if body["ready"] else 1)
'
