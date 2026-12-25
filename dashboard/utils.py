"""
Utility functions for Safety-Proxy dashboard.

Provides health checks, database access, secret redaction, and data formatting.
"""

import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import pandas as pd
from sqlalchemy import String, case, cast, create_engine, func, text
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).parent.parent))

from proxy.models import Decision

# Proxy configuration
PROXY_URL = os.getenv("PROXY_URL", "http://127.0.0.1:8000")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./decisions.db")  # the proxy's own default

# Secret patterns to redact
SECRET_PATTERNS = [
    (r"sk_live_\w+", "sk_live_REDACTED"),
    (r"sk_test_\w+", "sk_test_REDACTED"),
    (r"ghp_\w+", "ghp_REDACTED"),
    (r"gho_\w+", "gho_REDACTED"),
    (r"\b[A-Z0-9]{20}\b", "AWS_KEY_REDACTED"),  # AWS access keys
    (r"AIza[0-9A-Za-z_-]{35}", "GOOGLE_API_KEY_REDACTED"),
    (r"ya29\.[0-9A-Za-z_-]+", "GOOGLE_OAUTH_REDACTED"),
    (r"[0-9]{4}-[0-9]{4}-[0-9]{4}-[0-9]{4}", "XXXX-XXXX-XXXX-XXXX"),  # Credit cards
    (r"\b[0-9]{3}-[0-9]{2}-[0-9]{4}\b", "XXX-XX-XXXX"),  # SSN
    (r'"password"\s*:\s*"[^"]*"', '"password": "REDACTED"'),
    (r'"api_key"\s*:\s*"[^"]*"', '"api_key": "REDACTED"'),
    (r'"secret"\s*:\s*"[^"]*"', '"secret": "REDACTED"'),
    (r'"token"\s*:\s*"[^"]*"', '"token": "REDACTED"'),
]


def redact_secrets(text: str) -> str:
    """Redact secrets and sensitive data from text."""
    if not isinstance(text, str):
        text = str(text)

    for pattern, replacement in SECRET_PATTERNS:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

    return text


def redact_dict(data: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively redact secrets from dictionary."""
    if not isinstance(data, dict):
        return data

    result = {}
    sensitive_keys = {"password", "secret", "token", "api_key", "apikey", "auth", "authorization"}

    for key, value in data.items():
        if key.lower() in sensitive_keys:
            result[key] = "REDACTED"
        elif isinstance(value, dict):
            result[key] = redact_dict(value)
        elif isinstance(value, list):
            result[key] = [
                redact_dict(item) if isinstance(item, dict) else redact_secrets(str(item))
                for item in value
            ]
        elif isinstance(value, str):
            result[key] = redact_secrets(value)
        else:
            result[key] = value

    return result


def check_proxy_health() -> Dict[str, Any]:
    """Check if the safety proxy is healthy."""
    try:
        response = httpx.get(f"{PROXY_URL}/healthz", timeout=2.0)
        if response.status_code == 200:
            return {"status": "healthy", "data": response.json()}
        else:
            return {"status": "unhealthy", "error": f"Status code: {response.status_code}"}
    except Exception as e:
        return {"status": "error", "error": str(e)}


def check_db_health() -> Dict[str, Any]:
    """Check if the database is accessible."""
    try:
        engine = create_engine(DATABASE_URL, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "healthy"}
    except Exception as e:
        return {"status": "error", "error": str(e)}


def get_db_session():
    """Get a database session."""
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()


def _to_local_time(ts: datetime) -> datetime:
    """The proxy stores UTC without a zone; people read their own clock."""
    return ts.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)


def _as_dict(row: Decision) -> Dict[str, Any]:
    return {
        "id": row.id,
        "timestamp": _to_local_time(row.ts),
        "agent_id": redact_secrets(row.agent_id or ""),
        "tool": row.tool,
        "op": row.op,
        "allow": bool(row.allow),
        "rules_hit": row.rules_hit or [],
        "risk_score": (row.scores or {}).get("model"),
        "latency_ms": row.latency_ms,
        "trace_id": row.trace_id,
        "span_id": row.span_id,
    }


def _since(hours: int):
    return Decision.ts > datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=hours)


def get_quick_stats() -> Optional[Dict[str, Any]]:
    """Get statistics for the last 24 hours, or None when the database is unavailable."""
    try:
        with get_db_session() as session:
            total, allows, latency = (
                session.query(
                    func.count(),
                    func.sum(case((Decision.allow, 1), else_=0)),
                    func.avg(Decision.latency_ms),
                )
                .filter(_since(24))
                .one()
            )
        return {
            "total": total,
            "allow_rate": allows / total if total else 0.0,
            "avg_latency_ms": float(latency or 0.0),
        }
    except Exception as e:
        print(f"Error getting quick stats: {e}")
        return None


def get_decisions(
    limit: int = 100,
    tool_filter: Optional[str] = None,
    allow_filter: Optional[bool] = None,
    rule_filter: Optional[str] = None,
    hours: int = 24,
) -> pd.DataFrame:
    """
    Get decisions from the database with filters, newest first.

    Returns a DataFrame with redacted secrets.
    """
    try:
        with get_db_session() as session:
            query = session.query(Decision).filter(_since(hours))
            if tool_filter:
                query = query.filter(Decision.tool == tool_filter)
            if allow_filter is not None:
                query = query.filter(Decision.allow == allow_filter)
            if rule_filter:
                # rules_hit is a JSON list; the quotes keep "a" from matching "ab"
                query = query.filter(
                    cast(Decision.rules_hit, String).contains(f'"{rule_filter}"', autoescape=True)
                )
            rows = query.order_by(Decision.ts.desc()).limit(limit).all()
        return pd.DataFrame([_as_dict(row) for row in rows])
    except Exception as e:
        print(f"Error getting decisions: {e}")
        return pd.DataFrame()


def get_rule_hit_counts(hours: int = 24) -> pd.DataFrame:
    """Get the 20 most frequent rules, for charting."""
    counts, denies = Counter(), Counter()
    try:
        with get_db_session() as session:
            for rules, allow in session.query(Decision.rules_hit, Decision.allow).filter(
                _since(hours)
            ):
                counts.update(rules or [])
                if not allow:
                    denies.update(rules or [])
    except Exception as e:
        print(f"Error getting rule hits: {e}")
    return pd.DataFrame(
        [(rule, n, denies[rule]) for rule, n in counts.most_common(20)],
        columns=["rule", "count", "denies"],
    )


def get_latency_distribution(hours: int = 24) -> pd.DataFrame:
    """Get latency distribution for histogram."""
    rows = []
    try:
        with get_db_session() as session:
            rows = (
                session.query(Decision.latency_ms)
                .filter(_since(hours), Decision.latency_ms.isnot(None))
                .all()
            )
    except Exception as e:
        print(f"Error getting latency distribution: {e}")
    return pd.DataFrame([r[0] for r in rows], columns=["latency_ms"])


def search_by_trace_id(trace_id: str) -> List[Dict[str, Any]]:
    """Search decisions by trace_id."""
    try:
        with get_db_session() as session:
            rows = session.query(Decision).filter(Decision.trace_id == trace_id).all()
        return [{**_as_dict(r), "timestamp": _to_local_time(r.ts).isoformat()} for r in rows]
    except Exception as e:
        print(f"Error searching by trace_id: {e}")
        return []


def export_to_csv(df: pd.DataFrame, filename: str = "decisions_export.csv") -> str:
    """Export DataFrame to CSV."""
    df.to_csv(filename, index=False)
    return filename


def export_to_json(df: pd.DataFrame, filename: str = "decisions_export.json") -> str:
    """Export DataFrame to JSON."""
    df.to_json(filename, orient="records", date_format="iso", indent=2)
    return filename


def format_timestamp(dt: datetime) -> str:
    """Format timestamp for display."""
    now = datetime.now()
    diff = now - dt

    if diff < timedelta(minutes=1):
        return f"{int(diff.total_seconds())}s ago"
    elif diff < timedelta(hours=1):
        return f"{int(diff.total_seconds() / 60)}m ago"
    elif diff < timedelta(days=1):
        return f"{int(diff.total_seconds() / 3600)}h ago"
    else:
        return dt.strftime("%Y-%m-%d %H:%M:%S")


def make_proxy_request(
    tool: str, op: str, args: Dict[str, Any], agent_id: str = "dashboard_user"
) -> Dict[str, Any]:
    """Make a request to the safety proxy."""
    try:
        payload = {
            "request_id": f"dashboard_{datetime.now().timestamp()}",
            "input": args,
            "context": {"agent_id": agent_id, "tool": tool, "op": op, "rules": {}},
        }

        response = httpx.post(f"{PROXY_URL}/mcp/call", json=payload, timeout=10.0)

        if response.status_code == 200:
            data = response.json()
            allowed = data.get("allow") is True
            return {
                "status": "allow" if allowed else "deny",
                "decision": data,
                "trace_id": data.get("trace_id"),
                "rationale": "; ".join(data.get("rationale") or []),
            }
        elif response.status_code == 403:
            data = response.json()
            return {
                "status": "deny",
                "decision": data,
                "trace_id": data.get("trace_id"),
                "rationale": data.get("message", "Request denied"),
            }
        else:
            return {
                "status": "error",
                "error": f"Status code: {response.status_code}",
                "response": response.text,
            }
    except Exception as e:
        return {"status": "error", "error": str(e)}


def test_policy(policy_content: str, test_cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Run a DSL policy against test cases with the proxy's /admin/policy/validate endpoint."""
    try:
        response = httpx.post(
            f"{PROXY_URL}/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": policy_content,
                "sample_envelopes": [
                    {"context": case.get("context", {}), "input": case.get("input", {})}
                    for case in test_cases
                ],
            },
            timeout=30.0,
        )
        if response.status_code != 200:
            return {"valid": False, "error": f"HTTP {response.status_code}: {response.text}"}
        data = response.json()
    except Exception as e:
        return {"valid": False, "error": str(e)}

    results = []
    for case_, outcome in zip(test_cases, data.get("test_results") or []):
        actual = outcome.get("result", outcome.get("error"))
        denied = actual.get("deny", False) if isinstance(actual, dict) else None
        results.append(
            {
                "name": case_.get("name", "unnamed"),
                "expected": case_.get("deny"),
                "actual": denied if denied is not None else actual,
                "passed": denied is not None and denied == case_.get("deny"),
            }
        )
    passed = sum(r["passed"] for r in results)
    return {
        "valid": data["success"],
        "error": "; ".join(data.get("validation_errors") or []),
        "results": results,
        "stats": {"total": len(results), "passed": passed, "failed": len(results) - passed},
    }
