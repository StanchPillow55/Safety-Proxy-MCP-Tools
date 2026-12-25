#!/usr/bin/env python3
"""Compare the usage counters in Redis with the decision log in the database.

Every evaluated request should be counted once in each. A difference above 1% for any
agent and day means billing figures cannot be trusted.

Usage:
    python scripts/reconcile_usage.py             # yesterday
    python scripts/reconcile_usage.py --days 7    # the last 7 complete days
    python scripts/reconcile_usage.py --json

Exit codes: 0 all within tolerance, 1 a difference above it, 2 could not compare.
"""

import argparse
import json
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).parent.parent))

from proxy.db import SessionLocal
from proxy.models import Decision
from proxy.quota import UsageTracker, get_usage_tracker

logger = logging.getLogger(__name__)

MAX_VARIANCE_PCT = 1.0


class UsageUnavailableError(RuntimeError):
    """Redis cannot be read, so every counter would look like zero."""


def _tracker() -> UsageTracker:
    tracker = get_usage_tracker()
    if not tracker.enabled or tracker.redis_client is None:
        raise UsageUnavailableError("Usage tracking is off or Redis is unavailable")
    return tracker


def _decisions_on(db, day: date):
    start = datetime(day.year, day.month, day.day)
    return db.query(Decision).filter(Decision.ts >= start, Decision.ts < start + timedelta(days=1))


def reconcile_usage(tenant_id: str, agent_id: str, date_str: str) -> Dict:
    """Compare one agent's request count for one day (YYYY-MM-DD, UTC)."""
    redis_count = _tracker().get_usage(tenant_id, agent_id, date_str).request_count
    with SessionLocal() as db:
        db_count = (
            _decisions_on(db, date.fromisoformat(date_str))
            .filter(Decision.tenant_id == tenant_id, Decision.agent_id == agent_id)
            .count()
        )

    diff = abs(redis_count - db_count)
    if db_count:
        variance_pct = diff / db_count * 100
    else:
        variance_pct = 100.0 if redis_count else 0.0

    return {
        "tenant_id": tenant_id,
        "agent_id": agent_id,
        "date": date_str,
        "redis_count": redis_count,
        "db_count": db_count,
        "diff": diff,
        "variance_pct": round(variance_pct, 2),
        "accuracy_check": "PASS" if variance_pct <= MAX_VARIANCE_PCT else "FAIL",
    }


def _agents_on(day: date) -> Set[Tuple[str, str]]:
    """Every (tenant, agent) that either side saw that day."""
    with SessionLocal() as db:
        agents = {
            (d.tenant_id, d.agent_id)
            for d in _decisions_on(db, day).with_entities(Decision.tenant_id, Decision.agent_id)
        }

    prefix, middle, suffix = "usage:tenant:", ":agent:", f":date:{day.isoformat()}"
    for key in _tracker().redis_client.scan_iter(f"{prefix}*{middle}*{suffix}"):
        tenant_id, _, agent_id = key[len(prefix) : -len(suffix)].partition(middle)
        agents.add((tenant_id, agent_id))
    return agents


def run_reconciliation(days: int = 1, today: Optional[date] = None) -> List[Dict]:
    """Reconcile every agent for the last complete `days` days, oldest first."""
    today = today or datetime.utcnow().date()
    results = []
    for offset in range(days, 0, -1):
        day = today - timedelta(days=offset)
        for tenant_id, agent_id in sorted(_agents_on(day), key=str):
            results.append(reconcile_usage(tenant_id, agent_id, day.isoformat()))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare Redis usage with the decision log")
    parser.add_argument("--days", type=int, default=1, help="Complete days to check (default: 1)")
    parser.add_argument("--json", action="store_true", help="Print the results as JSON")
    args = parser.parse_args()

    try:
        results = run_reconciliation(days=args.days)
    except Exception as e:
        print(f"Could not reconcile: {e}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            print(
                f"{r['accuracy_check']}  {r['date']}  {r['tenant_id']}/{r['agent_id']}  "
                f"redis={r['redis_count']} db={r['db_count']} variance={r['variance_pct']}%"
            )
        if not results:
            print("No usage recorded in this period, nothing to compare")

    return 1 if any(r["accuracy_check"] == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
