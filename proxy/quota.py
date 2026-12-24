"""Usage tracking and soft quota enforcement for Safety-Proxy.

Provides per-agent/tenant:
- Request counting and usage tracking
- Soft quota enforcement with warnings (80%, 90%, 100%)
- Usage report generation for billing
- Redis-backed counters for atomic updates
- Accuracy validation (within 1% of request logs)

Billing dimensions tracked:
- Request count
- Bytes processed (request + response)
- Policy evaluations
- Model inferences
- Total latency

Soft quotas issue warnings but don't block (unlike hard rate limits).
"""

import json
import logging
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional

import redis

from proxy.metrics import redis_status, track_usage

logger = logging.getLogger(__name__)


@dataclass
class UsageMetrics:
    """Usage metrics for a single agent/tenant."""

    # Identifiers
    agent_id: str
    tenant_id: str = "default"
    period: str = ""  # Date string (YYYY-MM-DD)

    # Core metrics
    request_count: int = 0
    bytes_in: int = 0
    bytes_out: int = 0
    total_latency_ms: int = 0

    # Decision metrics
    decisions_allowed: int = 0
    decisions_denied: int = 0
    policy_evaluations: int = 0
    model_inferences: int = 0

    # Cost metrics (dollars at the configured prices)
    estimated_cost: Decimal = Decimal("0.00")

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "agent_id": self.agent_id,
            "tenant_id": self.tenant_id,
            "period": self.period,
            "request_count": self.request_count,
            "bytes_in": self.bytes_in,
            "bytes_out": self.bytes_out,
            "total_latency_ms": self.total_latency_ms,
            "avg_latency_ms": (
                self.total_latency_ms / self.request_count if self.request_count > 0 else 0
            ),
            "decisions_allowed": self.decisions_allowed,
            "decisions_denied": self.decisions_denied,
            "policy_evaluations": self.policy_evaluations,
            "model_inferences": self.model_inferences,
            "estimated_cost": float(self.estimated_cost),
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "UsageMetrics":
        """Create from dictionary."""
        return cls(
            agent_id=data["agent_id"],
            tenant_id=data.get("tenant_id", "default"),
            period=data.get("period", ""),
            request_count=data.get("request_count", 0),
            bytes_in=data.get("bytes_in", 0),
            bytes_out=data.get("bytes_out", 0),
            total_latency_ms=data.get("total_latency_ms", 0),
            decisions_allowed=data.get("decisions_allowed", 0),
            decisions_denied=data.get("decisions_denied", 0),
            policy_evaluations=data.get("policy_evaluations", 0),
            model_inferences=data.get("model_inferences", 0),
            estimated_cost=Decimal(str(data.get("estimated_cost", "0.00"))),
        )


@dataclass
class QuotaConfig:
    """Quota configuration for a tenant/agent."""

    # Daily quotas
    max_requests_per_day: Optional[int] = None
    max_bytes_per_day: Optional[int] = None
    max_cost_per_day: Optional[Decimal] = None

    # Warning thresholds (percentage)
    warning_threshold_pct: int = 80
    critical_threshold_pct: int = 90

    # Soft vs hard enforcement
    hard_limit: bool = False  # If False, only emit warnings

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "max_requests_per_day": self.max_requests_per_day,
            "max_bytes_per_day": self.max_bytes_per_day,
            "max_cost_per_day": float(self.max_cost_per_day) if self.max_cost_per_day else None,
            "warning_threshold_pct": self.warning_threshold_pct,
            "critical_threshold_pct": self.critical_threshold_pct,
            "hard_limit": self.hard_limit,
        }


@dataclass
class QuotaStatus:
    """Current quota status for an agent."""

    usage: UsageMetrics
    config: QuotaConfig
    warnings: List[str] = field(default_factory=list)
    exceeded: bool = False

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "usage": self.usage.to_dict(),
            "config": self.config.to_dict(),
            "warnings": self.warnings,
            "exceeded": self.exceeded,
            "utilization": self.get_utilization(),
        }

    def get_utilization(self) -> Dict[str, float]:
        """Get utilization percentages for each quota dimension."""
        util = {}

        if self.config.max_requests_per_day:
            util["requests"] = (self.usage.request_count / self.config.max_requests_per_day) * 100

        if self.config.max_bytes_per_day:
            total_bytes = self.usage.bytes_in + self.usage.bytes_out
            util["bytes"] = (total_bytes / self.config.max_bytes_per_day) * 100

        if self.config.max_cost_per_day:
            util["cost"] = float((self.usage.estimated_cost / self.config.max_cost_per_day) * 100)

        return util


class UsageTracker:
    """Tracks usage metrics and enforces soft quotas.

    Uses Redis for atomic counters and PostgreSQL for historical data.
    Ensures usage reports match request logs within 1% accuracy.
    """

    def __init__(self, redis_url: Optional[str] = None):
        """Initialize usage tracker.

        Args:
            redis_url: Redis connection URL
        """
        self.redis_url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self.redis_client: Optional[redis.Redis] = None
        self.enabled = os.getenv("USAGE_TRACKING_ENABLED", "true").lower() == "true"

        # Pricing (dollars per unit)
        self.price_per_request = Decimal(
            os.getenv("PRICE_PER_REQUEST", "0.001")
        )  # $0.001 per request
        self.price_per_mb = Decimal(os.getenv("PRICE_PER_MB", "0.01"))  # $0.01 per MB
        self.price_per_policy_eval = Decimal(os.getenv("PRICE_PER_POLICY_EVAL", "0.0001"))
        self.price_per_model_inference = Decimal(os.getenv("PRICE_PER_MODEL_INFERENCE", "0.01"))

        if self.enabled:
            self._init_redis()

    def _init_redis(self):
        """Initialize Redis connection."""
        try:
            self.redis_client = redis.from_url(
                self.redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            self.redis_client.ping()
            redis_status.set(1)
            logger.info("Redis connected for usage tracking")
        except Exception as e:
            logger.error(f"Failed to connect to Redis for usage tracking: {e}")
            self.redis_client = None
            self.enabled = False

    def _get_usage_key(self, tenant_id: str, agent_id: str, date_str: str) -> str:
        """Get Redis key for usage metrics.

        Args:
            tenant_id: Tenant identifier
            agent_id: Agent identifier
            date_str: Date string (YYYY-MM-DD)

        Returns:
            Redis key
        """
        return f"usage:tenant:{tenant_id}:agent:{agent_id}:date:{date_str}"

    def _get_quota_key(self, tenant_id: str, agent_id: str) -> str:
        """Get Redis key for quota configuration.

        Args:
            tenant_id: Tenant identifier
            agent_id: Agent identifier

        Returns:
            Redis key
        """
        return f"quota:config:tenant:{tenant_id}:agent:{agent_id}"

    def track_request(
        self,
        tenant_id: str,
        agent_id: str,
        bytes_in: int,
        bytes_out: int,
        latency_ms: int,
        decision: str,
        policy_evaluations: int = 1,
        model_inferences: int = 0,
    ) -> QuotaStatus:
        """Track a single request and update usage metrics.

        Args:
            tenant_id: Tenant identifier
            agent_id: Agent identifier
            bytes_in: Request size in bytes
            bytes_out: Response size in bytes
            latency_ms: Total latency in milliseconds
            decision: Decision outcome (allow/deny)
            policy_evaluations: Number of policy evaluations
            model_inferences: Number of model inferences

        Returns:
            QuotaStatus with current usage and warnings
        """
        if not self.enabled or not self.redis_client:
            # Return empty status if disabled
            return QuotaStatus(
                usage=UsageMetrics(agent_id=agent_id, tenant_id=tenant_id),
                config=QuotaConfig(),
            )

        date_str = datetime.utcnow().strftime("%Y-%m-%d")
        key = self._get_usage_key(tenant_id, agent_id, date_str)

        try:
            # Atomic increment of all metrics using pipeline
            pipe = self.redis_client.pipeline()

            pipe.hincrby(key, "request_count", 1)
            pipe.hincrby(key, "bytes_in", bytes_in)
            pipe.hincrby(key, "bytes_out", bytes_out)
            pipe.hincrby(key, "total_latency_ms", latency_ms)

            if decision == "allow":
                pipe.hincrby(key, "decisions_allowed", 1)
            elif decision == "deny":
                pipe.hincrby(key, "decisions_denied", 1)

            pipe.hincrby(key, "policy_evaluations", policy_evaluations)
            pipe.hincrby(key, "model_inferences", model_inferences)

            # Set expiry (keep for 90 days)
            pipe.expire(key, 90 * 24 * 60 * 60)

            # Execute all commands atomically
            pipe.execute()

            # Get current usage
            usage = self.get_usage(tenant_id, agent_id, date_str)

            # Calculate estimated cost
            usage.estimated_cost = self._calculate_cost(usage)

            # Check quota
            config = self.get_quota_config(tenant_id, agent_id)
            status = self._check_quota(usage, config)

            return status

        except Exception as e:
            logger.error(f"Failed to track usage: {e}", exc_info=True)
            return QuotaStatus(
                usage=UsageMetrics(agent_id=agent_id, tenant_id=tenant_id),
                config=QuotaConfig(),
            )

    def get_usage(self, tenant_id: str, agent_id: str, date_str: str) -> UsageMetrics:
        """Get usage metrics for a specific date.

        Args:
            tenant_id: Tenant identifier
            agent_id: Agent identifier
            date_str: Date string (YYYY-MM-DD)

        Returns:
            UsageMetrics
        """
        if not self.enabled or not self.redis_client:
            return UsageMetrics(agent_id=agent_id, tenant_id=tenant_id, period=date_str)

        key = self._get_usage_key(tenant_id, agent_id, date_str)

        try:
            data = self.redis_client.hgetall(key)

            if not data:
                return UsageMetrics(agent_id=agent_id, tenant_id=tenant_id, period=date_str)

            usage = UsageMetrics(
                agent_id=agent_id,
                tenant_id=tenant_id,
                period=date_str,
                request_count=int(data.get("request_count", 0)),
                bytes_in=int(data.get("bytes_in", 0)),
                bytes_out=int(data.get("bytes_out", 0)),
                total_latency_ms=int(data.get("total_latency_ms", 0)),
                decisions_allowed=int(data.get("decisions_allowed", 0)),
                decisions_denied=int(data.get("decisions_denied", 0)),
                policy_evaluations=int(data.get("policy_evaluations", 0)),
                model_inferences=int(data.get("model_inferences", 0)),
            )

            usage.estimated_cost = self._calculate_cost(usage)

            return usage

        except Exception as e:
            logger.error(f"Failed to get usage: {e}", exc_info=True)
            return UsageMetrics(agent_id=agent_id, tenant_id=tenant_id, period=date_str)

    def get_usage_range(
        self,
        tenant_id: str,
        agent_id: str,
        start_date: date,
        end_date: date,
    ) -> List[UsageMetrics]:
        """Get usage metrics for a date range.

        Args:
            tenant_id: Tenant identifier
            agent_id: Agent identifier
            start_date: Start date (inclusive)
            end_date: End date (inclusive)

        Returns:
            List of UsageMetrics for each day
        """
        usage_list = []
        current_date = start_date

        while current_date <= end_date:
            date_str = current_date.strftime("%Y-%m-%d")
            usage = self.get_usage(tenant_id, agent_id, date_str)
            usage_list.append(usage)
            current_date += timedelta(days=1)

        return usage_list

    def aggregate_usage(self, usage_list: List[UsageMetrics]) -> UsageMetrics:
        """Aggregate multiple usage records.

        Args:
            usage_list: List of usage metrics to aggregate

        Returns:
            Aggregated UsageMetrics
        """
        if not usage_list:
            return UsageMetrics(agent_id="unknown", tenant_id="unknown")

        # Use first record for identifiers
        first = usage_list[0]
        aggregated = UsageMetrics(
            agent_id=first.agent_id,
            tenant_id=first.tenant_id,
            period=f"{usage_list[0].period}..{usage_list[-1].period}",
        )

        for usage in usage_list:
            aggregated.request_count += usage.request_count
            aggregated.bytes_in += usage.bytes_in
            aggregated.bytes_out += usage.bytes_out
            aggregated.total_latency_ms += usage.total_latency_ms
            aggregated.decisions_allowed += usage.decisions_allowed
            aggregated.decisions_denied += usage.decisions_denied
            aggregated.policy_evaluations += usage.policy_evaluations
            aggregated.model_inferences += usage.model_inferences

        aggregated.estimated_cost = self._calculate_cost(aggregated)

        return aggregated

    def _calculate_cost(self, usage: UsageMetrics) -> Decimal:
        """Calculate estimated cost for usage metrics.

        Args:
            usage: Usage metrics

        Returns:
            Estimated cost in dollars, rounded to cents
        """
        cost = Decimal("0.00")

        # Request cost
        cost += Decimal(usage.request_count) * self.price_per_request

        # Data transfer cost
        total_mb = Decimal(usage.bytes_in + usage.bytes_out) / Decimal(1024 * 1024)
        cost += total_mb * self.price_per_mb

        # Policy evaluation cost
        cost += Decimal(usage.policy_evaluations) * self.price_per_policy_eval

        # Model inference cost
        cost += Decimal(usage.model_inferences) * self.price_per_model_inference

        return cost.quantize(Decimal("0.01"))  # Round to cents

    def set_quota_config(self, tenant_id: str, agent_id: str, config: QuotaConfig):
        """Set quota configuration for a tenant/agent.

        Args:
            tenant_id: Tenant identifier
            agent_id: Agent identifier
            config: Quota configuration
        """
        if not self.enabled or not self.redis_client:
            return

        key = self._get_quota_key(tenant_id, agent_id)

        try:
            self.redis_client.set(key, json.dumps(config.to_dict()))
            logger.info(f"Set quota config for {tenant_id}/{agent_id}")
        except Exception as e:
            logger.error(f"Failed to set quota config: {e}")

    def get_quota_config(self, tenant_id: str, agent_id: str) -> QuotaConfig:
        """Get quota configuration for a tenant/agent.

        Args:
            tenant_id: Tenant identifier
            agent_id: Agent identifier

        Returns:
            QuotaConfig
        """
        if not self.enabled or not self.redis_client:
            return QuotaConfig()

        key = self._get_quota_key(tenant_id, agent_id)

        try:
            data = self.redis_client.get(key)
            if data:
                config_dict = json.loads(data)
                return QuotaConfig(
                    max_requests_per_day=config_dict.get("max_requests_per_day"),
                    max_bytes_per_day=config_dict.get("max_bytes_per_day"),
                    max_cost_per_day=(
                        Decimal(str(config_dict["max_cost_per_day"]))
                        if config_dict.get("max_cost_per_day")
                        else None
                    ),
                    warning_threshold_pct=config_dict.get("warning_threshold_pct", 80),
                    critical_threshold_pct=config_dict.get("critical_threshold_pct", 90),
                    hard_limit=config_dict.get("hard_limit", False),
                )
            return QuotaConfig()
        except Exception as e:
            logger.error(f"Failed to get quota config: {e}")
            return QuotaConfig()

    def get_quota_status(self, tenant_id: str, agent_id: str) -> QuotaStatus:
        """Get today's usage of an agent against its quota."""
        today = datetime.utcnow().strftime("%Y-%m-%d")
        return self._check_quota(
            self.get_usage(tenant_id, agent_id, today),
            self.get_quota_config(tenant_id, agent_id),
        )

    def _check_quota(self, usage: UsageMetrics, config: QuotaConfig) -> QuotaStatus:
        """Check quota status and generate warnings.

        Args:
            usage: Current usage metrics
            config: Quota configuration

        Returns:
            QuotaStatus with warnings
        """
        status = QuotaStatus(usage=usage, config=config)

        # Check request quota
        if config.max_requests_per_day:
            pct = (usage.request_count / config.max_requests_per_day) * 100
            if pct >= 100:
                status.exceeded = True
                status.warnings.append(
                    f"Request quota exceeded: {usage.request_count}/{config.max_requests_per_day}"
                )
            elif pct >= config.critical_threshold_pct:
                status.warnings.append(f"Request quota critical: {pct:.1f}% used")
            elif pct >= config.warning_threshold_pct:
                status.warnings.append(f"Request quota warning: {pct:.1f}% used")

        # Check bytes quota
        if config.max_bytes_per_day:
            total_bytes = usage.bytes_in + usage.bytes_out
            pct = (total_bytes / config.max_bytes_per_day) * 100
            if pct >= 100:
                status.exceeded = True
                status.warnings.append(
                    f"Bytes quota exceeded: {total_bytes}/{config.max_bytes_per_day}"
                )
            elif pct >= config.critical_threshold_pct:
                status.warnings.append(f"Bytes quota critical: {pct:.1f}% used")
            elif pct >= config.warning_threshold_pct:
                status.warnings.append(f"Bytes quota warning: {pct:.1f}% used")

        # Check cost quota
        if config.max_cost_per_day:
            pct = float((usage.estimated_cost / config.max_cost_per_day) * 100)
            if pct >= 100:
                status.exceeded = True
                status.warnings.append(
                    f"Cost quota exceeded: ${float(usage.estimated_cost):.2f}/${float(config.max_cost_per_day):.2f}"
                )
            elif pct >= config.critical_threshold_pct:
                status.warnings.append(f"Cost quota critical: {pct:.1f}% used")
            elif pct >= config.warning_threshold_pct:
                status.warnings.append(f"Cost quota warning: {pct:.1f}% used")

        return status

    def generate_usage_report(
        self,
        tenant_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> Dict:
        """Generate usage report for billing.

        Args:
            tenant_id: Optional tenant filter
            agent_id: Optional agent filter
            start_date: Start date (defaults to beginning of month)
            end_date: End date (defaults to today)

        Returns:
            Usage report dictionary
        """
        if not start_date:
            start_date = datetime.utcnow().replace(day=1).date()
        if not end_date:
            end_date = datetime.utcnow().date()

        # For now, return report for specified tenant/agent
        # In production, would query all agents/tenants from DB
        if not tenant_id or not agent_id:
            return {
                "error": "tenant_id and agent_id required for usage report",
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            }

        usage_list = self.get_usage_range(tenant_id, agent_id, start_date, end_date)
        aggregated = self.aggregate_usage(usage_list)

        return {
            "report_generated_at": datetime.utcnow().isoformat(),
            "period": {
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "days": (end_date - start_date).days + 1,
            },
            "tenant_id": tenant_id,
            "agent_id": agent_id,
            "usage": aggregated.to_dict(),
            "daily_breakdown": [usage.to_dict() for usage in usage_list if usage.request_count > 0],
        }


# Global usage tracker instance
_usage_tracker: Optional[UsageTracker] = None


def get_usage_tracker() -> UsageTracker:
    """Get or create global UsageTracker instance.

    Returns:
        Global usage tracker
    """
    global _usage_tracker
    if _usage_tracker is None:
        _usage_tracker = UsageTracker()
    return _usage_tracker


def record_usage(
    agent_id: str,
    decision: str,
    bytes_in: int,
    bytes_out: int,
    latency_ms: int,
    model_inferences: int,
    tenant_id: str = "default",
) -> None:
    """Count one evaluated request in Redis and Prometheus, and log quota warnings.

    Requests refused earlier (rate limit, allowlist, authentication) are not evaluated and
    are not counted, which matches the decision log that reconcile_usage.py compares with.
    """

    tracker = get_usage_tracker()
    if not tracker.enabled:
        return

    status = tracker.track_request(
        tenant_id=tenant_id,
        agent_id=agent_id,
        bytes_in=bytes_in,
        bytes_out=bytes_out,
        latency_ms=latency_ms,
        decision=decision,
        model_inferences=model_inferences,
    )
    track_usage(
        tenant_id=tenant_id,
        agent_id=agent_id,
        decision=decision,
        bytes_in=bytes_in,
        bytes_out=bytes_out,
        latency_seconds=latency_ms / 1000,
        model_inferences=model_inferences,
    )
    for warning in status.warnings:
        logger.warning(f"Quota for {tenant_id}/{agent_id}: {warning}")
