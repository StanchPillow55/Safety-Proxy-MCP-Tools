"""
Utility functions for Safety-Proxy dashboard.

Provides health checks, database access, secret redaction, and data formatting.
"""

import re
import os
import json
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
import pandas as pd


# Proxy configuration
PROXY_URL = os.getenv("PROXY_URL", "http://127.0.0.1:8000")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy")

# Secret patterns to redact
SECRET_PATTERNS = [
    (r'sk_live_\w+', 'sk_live_REDACTED'),
    (r'sk_test_\w+', 'sk_test_REDACTED'),
    (r'ghp_\w+', 'ghp_REDACTED'),
    (r'gho_\w+', 'gho_REDACTED'),
    (r'\b[A-Z0-9]{20}\b', 'AWS_KEY_REDACTED'),  # AWS access keys
    (r'AIza[0-9A-Za-z_-]{35}', 'GOOGLE_API_KEY_REDACTED'),
    (r'ya29\.[0-9A-Za-z_-]+', 'GOOGLE_OAUTH_REDACTED'),
    (r'[0-9]{4}-[0-9]{4}-[0-9]{4}-[0-9]{4}', 'XXXX-XXXX-XXXX-XXXX'),  # Credit cards
    (r'\b[0-9]{3}-[0-9]{2}-[0-9]{4}\b', 'XXX-XX-XXXX'),  # SSN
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
    sensitive_keys = {'password', 'secret', 'token', 'api_key', 'apikey', 'auth', 'authorization'}
    
    for key, value in data.items():
        if key.lower() in sensitive_keys:
            result[key] = "REDACTED"
        elif isinstance(value, dict):
            result[key] = redact_dict(value)
        elif isinstance(value, list):
            result[key] = [redact_dict(item) if isinstance(item, dict) else redact_secrets(str(item)) for item in value]
        elif isinstance(value, str):
            result[key] = redact_secrets(value)
        else:
            result[key] = value
    
    return result


def check_proxy_health() -> Dict[str, Any]:
    """Check if the safety proxy is healthy."""
    try:
        response = httpx.get(f"{PROXY_URL}/health", timeout=2.0)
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


def get_quick_stats() -> Optional[Dict[str, Any]]:
    """Get quick statistics from the database."""
    try:
        session = get_db_session()
        
        # Get total count
        result = session.execute(text("""
            SELECT 
                COUNT(*) as total,
                SUM(CASE WHEN allow THEN 1 ELSE 0 END) as allows,
                AVG(latency_ms) as avg_latency_ms
            FROM decisions
            WHERE timestamp > NOW() - INTERVAL '24 hours'
        """))
        
        row = result.fetchone()
        session.close()
        
        if row and row[0] > 0:
            return {
                "total": row[0],
                "allow_rate": row[1] / row[0] if row[0] > 0 else 0.0,
                "avg_latency_ms": row[2] or 0.0
            }
        else:
            return {"total": 0, "allow_rate": 0.0, "avg_latency_ms": 0.0}
    except Exception as e:
        print(f"Error getting quick stats: {e}")
        return None


def get_decisions(
    limit: int = 100,
    tool_filter: Optional[str] = None,
    allow_filter: Optional[bool] = None,
    rule_filter: Optional[str] = None,
    hours: int = 24
) -> pd.DataFrame:
    """
    Get decisions from the database with filters.
    
    Returns a DataFrame with redacted secrets.
    """
    try:
        session = get_db_session()
        
        query = """
            SELECT 
                id,
                timestamp,
                agent_id,
                tool,
                op,
                allow,
                rules_hit,
                risk_score,
                latency_ms,
                trace_id,
                span_id
            FROM decisions
            WHERE timestamp > NOW() - INTERVAL :hours HOUR
        """
        
        params = {"hours": hours}
        
        if tool_filter:
            query += " AND tool = :tool"
            params["tool"] = tool_filter
        
        if allow_filter is not None:
            query += " AND allow = :allow"
            params["allow"] = allow_filter
        
        if rule_filter:
            query += " AND :rule = ANY(rules_hit)"
            params["rule"] = rule_filter
        
        query += " ORDER BY timestamp DESC LIMIT :limit"
        params["limit"] = limit
        
        df = pd.read_sql(text(query), session.bind, params=params)
        session.close()
        
        # Redact secrets in agent_id
        if 'agent_id' in df.columns:
            df['agent_id'] = df['agent_id'].apply(redact_secrets)
        
        return df
    except Exception as e:
        print(f"Error getting decisions: {e}")
        return pd.DataFrame()


def get_rule_hit_counts(hours: int = 24) -> pd.DataFrame:
    """Get rule hit counts for charting."""
    try:
        session = get_db_session()
        
        result = session.execute(text("""
            SELECT 
                unnest(rules_hit) as rule,
                COUNT(*) as count,
                SUM(CASE WHEN allow THEN 0 ELSE 1 END) as denies
            FROM decisions
            WHERE timestamp > NOW() - INTERVAL :hours HOUR
            GROUP BY rule
            ORDER BY count DESC
            LIMIT 20
        """), {"hours": hours})
        
        rows = result.fetchall()
        session.close()
        
        if rows:
            return pd.DataFrame(rows, columns=['rule', 'count', 'denies'])
        else:
            return pd.DataFrame(columns=['rule', 'count', 'denies'])
    except Exception as e:
        print(f"Error getting rule hits: {e}")
        return pd.DataFrame(columns=['rule', 'count', 'denies'])


def get_latency_distribution(hours: int = 24) -> pd.DataFrame:
    """Get latency distribution for histogram."""
    try:
        session = get_db_session()
        
        result = session.execute(text("""
            SELECT latency_ms
            FROM decisions
            WHERE timestamp > NOW() - INTERVAL :hours HOUR
              AND latency_ms IS NOT NULL
            ORDER BY latency_ms
        """), {"hours": hours})
        
        rows = result.fetchall()
        session.close()
        
        if rows:
            return pd.DataFrame([r[0] for r in rows], columns=['latency_ms'])
        else:
            return pd.DataFrame(columns=['latency_ms'])
    except Exception as e:
        print(f"Error getting latency distribution: {e}")
        return pd.DataFrame(columns=['latency_ms'])


def search_by_trace_id(trace_id: str) -> List[Dict[str, Any]]:
    """Search decisions and spans by trace_id."""
    try:
        session = get_db_session()
        
        # Get decisions
        result = session.execute(text("""
            SELECT 
                id, timestamp, agent_id, tool, op, allow,
                rules_hit, risk_score, latency_ms, trace_id, span_id
            FROM decisions
            WHERE trace_id = :trace_id
            ORDER BY timestamp
        """), {"trace_id": trace_id})
        
        rows = result.fetchall()
        session.close()
        
        decisions = []
        for row in rows:
            decisions.append({
                "id": row[0],
                "timestamp": row[1].isoformat() if row[1] else None,
                "agent_id": redact_secrets(row[2]),
                "tool": row[3],
                "op": row[4],
                "allow": row[5],
                "rules_hit": row[6],
                "risk_score": row[7],
                "latency_ms": row[8],
                "trace_id": row[9],
                "span_id": row[10]
            })
        
        return decisions
    except Exception as e:
        print(f"Error searching by trace_id: {e}")
        return []


def export_to_csv(df: pd.DataFrame, filename: str = "decisions_export.csv") -> str:
    """Export DataFrame to CSV."""
    df.to_csv(filename, index=False)
    return filename


def export_to_json(df: pd.DataFrame, filename: str = "decisions_export.json") -> str:
    """Export DataFrame to JSON."""
    df.to_json(filename, orient='records', date_format='iso', indent=2)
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


def make_proxy_request(tool: str, op: str, args: Dict[str, Any], agent_id: str = "dashboard_user") -> Dict[str, Any]:
    """Make a request to the safety proxy."""
    try:
        payload = {
            "request_id": f"dashboard_{datetime.now().timestamp()}",
            "input": args,
            "context": {
                "agent_id": agent_id,
                "tool": tool,
                "op": op,
                "rules": {}
            }
        }
        
        response = httpx.post(
            f"{PROXY_URL}/mcp/call",
            json=payload,
            timeout=10.0
        )
        
        if response.status_code == 200:
            data = response.json()
            return {
                "status": "allow",
                "decision": data,
                "trace_id": data.get("trace_id"),
                "rationale": data.get("rationale", "Request allowed")
            }
        elif response.status_code == 403:
            data = response.json()
            return {
                "status": "deny",
                "decision": data,
                "trace_id": data.get("trace_id"),
                "rationale": data.get("reason", "Request denied")
            }
        else:
            return {
                "status": "error",
                "error": f"Status code: {response.status_code}",
                "response": response.text
            }
    except Exception as e:
        return {
            "status": "error",
            "error": str(e)
        }


def test_policy(policy_content: str, test_cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Test a policy against test cases using the /admin/policy/test endpoint."""
    try:
        payload = {
            "policy_content": policy_content,
            "test_cases": test_cases
        }
        
        response = httpx.post(
            f"{PROXY_URL}/admin/policy/test",
            json=payload,
            timeout=30.0
        )
        
        if response.status_code == 200:
            return response.json()
        else:
            return {
                "valid": False,
                "error": f"Status code: {response.status_code}",
                "response": response.text
            }
    except Exception as e:
        return {
            "valid": False,
            "error": str(e)
        }
