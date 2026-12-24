"""
Decision persistence layer for safety-proxy.

Writes decision records to Postgres asynchronously to avoid blocking the request path.
Target: p95 latency <10ms for persistence.
"""

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from typing import Dict, List, Optional

from proxy.db import SessionLocal
from proxy.logging import redact_pii
from proxy.models import Decision

logger = logging.getLogger(__name__)


class DecisionWriter:
    """Async decision writer with connection pooling and batching."""

    def __init__(self, max_workers: Optional[int] = None):
        """Initialize decision writer with thread pool.

        Args:
            max_workers: Number of worker threads for async DB writes.
                         Defaults to 1 for SQLite (single-writer database file)
                         and 4 for PostgreSQL.
        """
        if max_workers is None:
            from proxy.db import get_database_url

            db_url = get_database_url()
            max_workers = 1 if "sqlite" in db_url.lower() else 4
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        self._write_times = []  # Track write latencies for p95 measurement

    def write_decision(
        self,
        agent_id: str,
        tool: str,
        op: str,
        allow: bool,
        rules_hit: List[str],
        scores: Dict[str, float],
        latency_ms: int,
        trace_id: str,
        span_id: str,
        policy_sha: str,
        tenant_id: str = "default",
    ) -> asyncio.Future:
        """Write decision to database asynchronously.

        Returns a Future that can be awaited if needed, but doesn't block.

        Args:
            agent_id: ID of the agent making the request
            tool: Tool name being called
            op: Operation being performed
            allow: Whether the request was allowed
            rules_hit: List of policy rule names that triggered
            scores: Model scores dict (e.g., {"llama_guard": 0.1, "combined": 0.15})
            latency_ms: Decision latency in milliseconds
            trace_id: OTEL trace ID
            span_id: OTEL span ID
            policy_sha: Policy bundle SHA256
            tenant_id: Tenant the agent belongs to

        Returns:
            Future that resolves when write completes
        """
        return self.executor.submit(
            self._write_sync,
            agent_id=agent_id,
            tool=tool,
            op=op,
            allow=allow,
            rules_hit=rules_hit,
            scores=scores,
            latency_ms=latency_ms,
            trace_id=trace_id,
            span_id=span_id,
            policy_sha=policy_sha,
            tenant_id=tenant_id,
        )

    def _write_sync(
        self,
        agent_id: str,
        tool: str,
        op: str,
        allow: bool,
        rules_hit: List[str],
        scores: Dict[str, float],
        latency_ms: int,
        trace_id: str,
        span_id: str,
        policy_sha: str,
        tenant_id: str = "default",
    ) -> Optional[int]:
        """Synchronous write operation (called from thread pool).

        Returns:
            Decision ID if successful, None on error
        """
        start_time = time.time()

        try:
            with get_db_session() as db:
                # Redact PII from all string fields before DB write
                decision = Decision(
                    ts=datetime.utcnow(),
                    agent_id=redact_pii(agent_id) if isinstance(agent_id, str) else agent_id,
                    tool=redact_pii(tool) if isinstance(tool, str) else tool,
                    op=redact_pii(op) if isinstance(op, str) else op,
                    allow=allow,
                    rules_hit=(
                        [redact_pii(r) if isinstance(r, str) else r for r in rules_hit]
                        if rules_hit
                        else []
                    ),
                    scores=scores,
                    latency_ms=latency_ms,
                    trace_id=trace_id,
                    span_id=span_id,
                    policy_sha=policy_sha,
                    tenant_id=tenant_id,
                )
                db.add(decision)
                db.commit()
                db.refresh(decision)

                write_time_ms = (time.time() - start_time) * 1000
                self._write_times.append(write_time_ms)

                # Keep only last 1000 measurements for p95 calculation
                if len(self._write_times) > 1000:
                    self._write_times = self._write_times[-1000:]

                logger.debug(
                    f"Decision written: id={decision.id}, allow={allow}, "
                    f"latency={write_time_ms:.2f}ms"
                )

                return decision.id

        except Exception as e:
            logger.error(f"Failed to write decision: {e}", exc_info=True)
            return None

    def get_p95_latency(self) -> float:
        """Get p95 write latency in milliseconds.

        Returns:
            p95 latency or 0.0 if no data
        """
        if not self._write_times:
            return 0.0

        sorted_times = sorted(self._write_times)
        p95_idx = int(len(sorted_times) * 0.95)
        return sorted_times[p95_idx] if p95_idx < len(sorted_times) else sorted_times[-1]

    def get_stats(self) -> Dict[str, float]:
        """Get write latency statistics.

        Returns:
            Dict with min, max, mean, p50, p95, p99 latencies in ms
        """
        if not self._write_times:
            return {
                "count": 0,
                "min": 0.0,
                "max": 0.0,
                "mean": 0.0,
                "p50": 0.0,
                "p95": 0.0,
                "p99": 0.0,
            }

        sorted_times = sorted(self._write_times)
        count = len(sorted_times)

        return {
            "count": count,
            "min": sorted_times[0],
            "max": sorted_times[-1],
            "mean": sum(sorted_times) / count,
            "p50": sorted_times[int(count * 0.50)],
            "p95": sorted_times[int(count * 0.95)],
            "p99": sorted_times[int(count * 0.99)] if count > 1 else sorted_times[-1],
        }

    def shutdown(self):
        """Shutdown the thread pool gracefully."""
        self.executor.shutdown(wait=True)


@contextmanager
def get_db_session():
    """Context manager for database sessions.

    Yields:
        SQLAlchemy Session
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Global singleton instance
_decision_writer: Optional[DecisionWriter] = None


def get_decision_writer() -> DecisionWriter:
    """Get or create the global DecisionWriter instance.

    Returns:
        DecisionWriter singleton
    """
    global _decision_writer
    if _decision_writer is None:
        _decision_writer = DecisionWriter()
    return _decision_writer
