#!/usr/bin/env bash
# Check that this machine has what Safety-Proxy needs. Installs nothing.
#
# Usage: ./scripts/check-dependencies.sh
# Set PYTHON to check another interpreter (default: python3).
# Exit codes: 0 everything required is present, 1 something required is missing

set -uo pipefail
cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-python3}"
missing=0

if ! command -v "$PYTHON" > /dev/null; then
    echo "MISS  $PYTHON (required)"
    exit 1
fi

"$PYTHON" - << 'PY' || missing=1
import re
import sys
from importlib.metadata import PackageNotFoundError, version

ok = sys.version_info >= (3, 11)
print(f"{'OK  ' if ok else 'MISS'}  Python {sys.version.split()[0]} (3.11 or newer required)")

for line in open("requirements.txt"):
    requirement = line.split("#")[0].strip()
    if not requirement:
        continue
    name = re.match(r"[A-Za-z0-9._-]+", requirement).group()
    pinned = requirement.partition("==")[2]
    try:
        installed = version(name)
    except PackageNotFoundError:
        print(f"MISS  {requirement} (required; pip install -r requirements.txt)")
        ok = False
        continue
    if pinned and installed != pinned:
        print(f"MISS  {name} {installed} is installed, requirements.txt wants {pinned}")
        ok = False
    else:
        print(f"OK    {name} {installed}")

for name, purpose in [
    ("transformers", "loading the safety models"),
    ("torch", "loading the safety models"),
    ("mcp", "the MCP gateway"),
]:
    try:
        print(f"OK    {name} {version(name)} (optional: {purpose})")
    except PackageNotFoundError:
        print(f"NONE  {name} (optional: {purpose})")

sys.exit(0 if ok else 1)
PY

for tool in docker opa helm; do
    case $tool in
        docker) purpose="the local Postgres, Redis, OPA and Grafana stack" ;;
        opa) purpose="Rego policy tests and validation" ;;
        helm) purpose="Kubernetes deployment" ;;
    esac
    if command -v "$tool" > /dev/null; then
        echo "OK    $tool (optional: $purpose)"
    else
        echo "NONE  $tool (optional: $purpose)"
    fi
done
if command -v docker > /dev/null && ! docker info > /dev/null 2>&1; then
    echo "NOTE  docker is installed but its daemon is not running"
fi

exit $missing
