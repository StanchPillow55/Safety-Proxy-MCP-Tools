"""Shadow mode decision engine for safe production rollout.

Shadow mode runs new policy/model versions in parallel with production
without affecting real traffic. Differences are logged and analyzed to
validate changes before cutover.

Key features:
- Zero impact on production decisions
- Configurable sampling rate (1-100%)
- Decision comparison and divergence tracking
- Latency comparison
- Metrics and alerting
- Analysis for go/no-go decision

Typical workflow:
1. Enable shadow mode at 1% traffic
2. Monitor for 24 hours (no alerts)
3. Ramp to 10% for 48 hours
4. Ramp to 100% for 7 days (soak period)
5. Analyze results, make go/no-go decision
6. If pass: promote shadow to production
7. If fail: rollback, investigate, fix, repeat
"""

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class DecisionSource(Enum):
    """Source of a decision."""
    PRODUCTION = "production"
    SHADOW = "shadow"


class DivergenceType(Enum):
    """Types of decision divergence."""
    DECISION_MISMATCH = "decision_mismatch"  # allow vs deny
    RULES_MISMATCH = "rules_mismatch"  # Different rules triggered
    SCORE_DIFFERENCE = "score_difference"  # Significant score delta
    LATENCY_DIFFERENCE = "latency_difference"  # Significant latency delta
    ERROR_PRODUCTION = "error_production"  # Production errored
    ERROR_SHADOW = "error_shadow"  # Shadow errored
    ERROR_BOTH = "error_both"  # Both errored


@dataclass
class DecisionResult:
    """Result from a single decision engine (production or shadow)."""
    
    source: DecisionSource
    decision: str  # "allow" or "deny"
    rules_hit: List[str]
    scores: Dict[str, float]
    latency_ms: float
    error: Optional[str] = None
    
    # Additional metadata
    policy_version: Optional[str] = None
    model_versions: Dict[str, str] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.utcnow)
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for logging."""
        return {
            "source": self.source.value,
            "decision": self.decision,
            "rules_hit": self.rules_hit,
            "scores": self.scores,
            "latency_ms": self.latency_ms,
            "error": self.error,
            "policy_version": self.policy_version,
            "model_versions": self.model_versions,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class ShadowComparison:
    """Comparison between production and shadow decisions."""
    
    production: DecisionResult
    shadow: DecisionResult
    
    # Divergence analysis
    diverged: bool = False
    divergence_types: List[DivergenceType] = field(default_factory=list)
    decision_match: bool = True
    rules_match: bool = True
    score_delta: float = 0.0
    latency_delta_ms: float = 0.0
    
    # Context
    request_id: str = ""
    tenant_id: str = "default"
    agent_id: str = ""
    tool: str = ""
    operation: str = ""
    
    def __post_init__(self):
        """Analyze divergence after initialization."""
        self._analyze_divergence()
    
    def _analyze_divergence(self):
        """Analyze differences between production and shadow."""
        # Check for errors
        if self.production.error and self.shadow.error:
            self.diverged = True
            self.divergence_types.append(DivergenceType.ERROR_BOTH)
        elif self.production.error:
            self.diverged = True
            self.divergence_types.append(DivergenceType.ERROR_PRODUCTION)
        elif self.shadow.error:
            self.diverged = True
            self.divergence_types.append(DivergenceType.ERROR_SHADOW)
        
        # If either errored, can't compare further
        if self.production.error or self.shadow.error:
            return
        
        # Check decision match
        self.decision_match = self.production.decision == self.shadow.decision
        if not self.decision_match:
            self.diverged = True
            self.divergence_types.append(DivergenceType.DECISION_MISMATCH)
        
        # Check rules match
        prod_rules = set(self.production.rules_hit)
        shadow_rules = set(self.shadow.rules_hit)
        self.rules_match = prod_rules == shadow_rules
        if not self.rules_match:
            self.diverged = True
            self.divergence_types.append(DivergenceType.RULES_MISMATCH)
        
        # Check score difference (use combined score or average)
        prod_score = self.production.scores.get("combined", 0.0)
        shadow_score = self.shadow.scores.get("combined", 0.0)
        self.score_delta = abs(prod_score - shadow_score)
        
        # Significant score difference (>10%)
        if self.score_delta > 0.1:
            self.diverged = True
            self.divergence_types.append(DivergenceType.SCORE_DIFFERENCE)
        
        # Check latency difference
        self.latency_delta_ms = abs(self.production.latency_ms - self.shadow.latency_ms)
        
        # Significant latency difference (>50ms or >50% slower)
        if self.latency_delta_ms > 50 or (
            self.shadow.latency_ms > self.production.latency_ms * 1.5
        ):
            self.diverged = True
            self.divergence_types.append(DivergenceType.LATENCY_DIFFERENCE)
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for logging."""
        return {
            "request_id": self.request_id,
            "tenant_id": self.tenant_id,
            "agent_id": self.agent_id,
            "tool": self.tool,
            "operation": self.operation,
            "production": self.production.to_dict(),
            "shadow": self.shadow.to_dict(),
            "diverged": self.diverged,
            "divergence_types": [dt.value for dt in self.divergence_types],
            "decision_match": self.decision_match,
            "rules_match": self.rules_match,
            "score_delta": self.score_delta,
            "latency_delta_ms": self.latency_delta_ms,
        }


class ShadowMode:
    """Shadow mode controller for safe production rollout.
    
    Usage:
        shadow = ShadowMode(sampling_rate=0.01)  # 1% traffic
        
        # For each request
        if shadow.should_shadow():
            comparison = await shadow.compare_decisions(
                request_data=request,
                production_decision_fn=production_engine.evaluate,
                shadow_decision_fn=shadow_engine.evaluate,
            )
            
            # Log divergences
            if comparison.diverged:
                shadow.log_divergence(comparison)
    """
    
    def __init__(
        self,
        sampling_rate: float = 0.01,
        enabled: bool = True,
        log_all: bool = False,
        log_divergence_only: bool = True,
    ):
        """Initialize shadow mode.
        
        Args:
            sampling_rate: Percentage of traffic to shadow (0.0-1.0)
            enabled: Whether shadow mode is enabled
            log_all: Log all shadow comparisons (not just divergences)
            log_divergence_only: Only log when decisions diverge
        """
        self.enabled = enabled and os.getenv("SHADOW_MODE_ENABLED", "false").lower() == "true"
        self.sampling_rate = float(os.getenv("SHADOW_SAMPLING_RATE", str(sampling_rate)))
        self.log_all = log_all or os.getenv("SHADOW_LOG_ALL", "false").lower() == "true"
        self.log_divergence_only = log_divergence_only
        
        # Metrics (in-memory for now, could be Prometheus)
        self.total_shadowed = 0
        self.total_diverged = 0
        self.divergence_by_type: Dict[str, int] = {}
        self.decision_mismatches = 0
        self.shadow_errors = 0
        self.production_errors = 0
        
        # Latency tracking
        self.shadow_latencies: List[float] = []
        self.production_latencies: List[float] = []
        
        logger.info(
            f"Shadow mode initialized: enabled={self.enabled}, "
            f"sampling_rate={self.sampling_rate:.2%}"
        )
    
    def should_shadow(self) -> bool:
        """Determine if this request should be shadowed.
        
        Returns:
            True if request should be shadowed
        """
        if not self.enabled:
            return False
        
        # Simple random sampling
        import random
        return random.random() < self.sampling_rate
    
    async def compare_decisions(
        self,
        request_data: Dict[str, Any],
        production_decision_fn,
        shadow_decision_fn,
        timeout_seconds: float = 5.0,
    ) -> Optional[ShadowComparison]:
        """Run both production and shadow decisions, compare results.
        
        Args:
            request_data: Request data to evaluate
            production_decision_fn: Async function that returns production decision
            shadow_decision_fn: Async function that returns shadow decision
            timeout_seconds: Timeout for shadow decision (don't block production)
            
        Returns:
            ShadowComparison if successful, None if shadow failed/timed out
        """
        if not self.enabled:
            return None
        
        self.total_shadowed += 1
        
        # Extract context
        request_id = request_data.get("request_id", "unknown")
        context = request_data.get("context", {})
        tenant_id = context.get("tenant_id", "default")
        agent_id = context.get("agent_id", "unknown")
        tool = context.get("tool", "unknown")
        operation = context.get("operation", "unknown")
        
        # Run production decision (required)
        prod_start = time.time()
        try:
            prod_result = await production_decision_fn(request_data)
            prod_latency = (time.time() - prod_start) * 1000
            
            production = DecisionResult(
                source=DecisionSource.PRODUCTION,
                decision=prod_result.get("decision", "deny"),
                rules_hit=prod_result.get("rules_hit", []),
                scores=prod_result.get("scores", {}),
                latency_ms=prod_latency,
                policy_version=prod_result.get("policy_version"),
                model_versions=prod_result.get("model_versions", {}),
            )
            self.production_latencies.append(prod_latency)
            
        except Exception as e:
            logger.error(f"Production decision error: {e}", exc_info=True)
            self.production_errors += 1
            production = DecisionResult(
                source=DecisionSource.PRODUCTION,
                decision="deny",
                rules_hit=[],
                scores={},
                latency_ms=(time.time() - prod_start) * 1000,
                error=str(e),
            )
        
        # Run shadow decision (async, with timeout)
        shadow_start = time.time()
        try:
            shadow_result = await asyncio.wait_for(
                shadow_decision_fn(request_data),
                timeout=timeout_seconds
            )
            shadow_latency = (time.time() - shadow_start) * 1000
            
            shadow = DecisionResult(
                source=DecisionSource.SHADOW,
                decision=shadow_result.get("decision", "deny"),
                rules_hit=shadow_result.get("rules_hit", []),
                scores=shadow_result.get("scores", {}),
                latency_ms=shadow_latency,
                policy_version=shadow_result.get("policy_version"),
                model_versions=shadow_result.get("model_versions", {}),
            )
            self.shadow_latencies.append(shadow_latency)
            
        except asyncio.TimeoutError:
            logger.warning(f"Shadow decision timeout after {timeout_seconds}s")
            self.shadow_errors += 1
            shadow = DecisionResult(
                source=DecisionSource.SHADOW,
                decision="deny",
                rules_hit=[],
                scores={},
                latency_ms=(time.time() - shadow_start) * 1000,
                error="timeout",
            )
        except Exception as e:
            logger.error(f"Shadow decision error: {e}", exc_info=True)
            self.shadow_errors += 1
            shadow = DecisionResult(
                source=DecisionSource.SHADOW,
                decision="deny",
                rules_hit=[],
                scores={},
                latency_ms=(time.time() - shadow_start) * 1000,
                error=str(e),
            )
        
        # Compare results
        comparison = ShadowComparison(
            production=production,
            shadow=shadow,
            request_id=request_id,
            tenant_id=tenant_id,
            agent_id=agent_id,
            tool=tool,
            operation=operation,
        )
        
        # Track metrics
        if comparison.diverged:
            self.total_diverged += 1
            
            for div_type in comparison.divergence_types:
                type_name = div_type.value
                self.divergence_by_type[type_name] = self.divergence_by_type.get(type_name, 0) + 1
            
            if not comparison.decision_match:
                self.decision_mismatches += 1
        
        # Log if configured
        if self.log_all or (self.log_divergence_only and comparison.diverged):
            self._log_comparison(comparison)
        
        return comparison
    
    def _log_comparison(self, comparison: ShadowComparison):
        """Log shadow comparison results.
        
        Args:
            comparison: Comparison to log
        """
        if comparison.diverged:
            logger.warning(
                f"Shadow divergence detected: {comparison.request_id}",
                extra={"shadow_comparison": comparison.to_dict()}
            )
        else:
            logger.info(
                f"Shadow match: {comparison.request_id}",
                extra={"shadow_comparison": comparison.to_dict()}
            )
    
    def get_stats(self) -> Dict:
        """Get shadow mode statistics.
        
        Returns:
            Statistics dictionary
        """
        divergence_rate = (
            self.total_diverged / self.total_shadowed if self.total_shadowed > 0 else 0.0
        )
        
        prod_p50 = self._percentile(self.production_latencies, 0.50) if self.production_latencies else 0
        prod_p95 = self._percentile(self.production_latencies, 0.95) if self.production_latencies else 0
        
        shadow_p50 = self._percentile(self.shadow_latencies, 0.50) if self.shadow_latencies else 0
        shadow_p95 = self._percentile(self.shadow_latencies, 0.95) if self.shadow_latencies else 0
        
        return {
            "enabled": self.enabled,
            "sampling_rate": self.sampling_rate,
            "total_shadowed": self.total_shadowed,
            "total_diverged": self.total_diverged,
            "divergence_rate": divergence_rate,
            "decision_mismatches": self.decision_mismatches,
            "divergence_by_type": self.divergence_by_type,
            "production_errors": self.production_errors,
            "shadow_errors": self.shadow_errors,
            "latency": {
                "production": {
                    "p50": prod_p50,
                    "p95": prod_p95,
                },
                "shadow": {
                    "p50": shadow_p50,
                    "p95": shadow_p95,
                },
                "delta": {
                    "p50": shadow_p50 - prod_p50,
                    "p95": shadow_p95 - prod_p95,
                },
            },
        }
    
    @staticmethod
    def _percentile(values: List[float], percentile: float) -> float:
        """Calculate percentile of values.
        
        Args:
            values: List of values
            percentile: Percentile to calculate (0.0-1.0)
            
        Returns:
            Percentile value
        """
        if not values:
            return 0.0
        
        sorted_values = sorted(values)
        index = int(len(sorted_values) * percentile)
        return sorted_values[min(index, len(sorted_values) - 1)]
    
    def reset_stats(self):
        """Reset statistics (for testing or new shadow period)."""
        self.total_shadowed = 0
        self.total_diverged = 0
        self.divergence_by_type = {}
        self.decision_mismatches = 0
        self.shadow_errors = 0
        self.production_errors = 0
        self.shadow_latencies = []
        self.production_latencies = []
        
        logger.info("Shadow mode statistics reset")
    
    def passes_launch_criteria(
        self,
        min_samples: int = 10000,
        max_divergence_rate: float = 0.05,
        max_decision_mismatch_rate: float = 0.01,
        max_shadow_error_rate: float = 0.001,
    ) -> Tuple[bool, List[str]]:
        """Check if shadow results pass launch criteria.
        
        Args:
            min_samples: Minimum samples required
            max_divergence_rate: Maximum divergence rate allowed
            max_decision_mismatch_rate: Maximum decision mismatch rate allowed
            max_shadow_error_rate: Maximum shadow error rate allowed
            
        Returns:
            Tuple of (passed, list of failure reasons)
        """
        failures = []
        
        # Check minimum samples
        if self.total_shadowed < min_samples:
            failures.append(
                f"Insufficient samples: {self.total_shadowed} < {min_samples}"
            )
        
        # Check divergence rate
        divergence_rate = (
            self.total_diverged / self.total_shadowed if self.total_shadowed > 0 else 0.0
        )
        if divergence_rate > max_divergence_rate:
            failures.append(
                f"Divergence rate too high: {divergence_rate:.2%} > {max_divergence_rate:.2%}"
            )
        
        # Check decision mismatch rate
        mismatch_rate = (
            self.decision_mismatches / self.total_shadowed if self.total_shadowed > 0 else 0.0
        )
        if mismatch_rate > max_decision_mismatch_rate:
            failures.append(
                f"Decision mismatch rate too high: {mismatch_rate:.2%} > {max_decision_mismatch_rate:.2%}"
            )
        
        # Check shadow error rate
        error_rate = (
            self.shadow_errors / self.total_shadowed if self.total_shadowed > 0 else 0.0
        )
        if error_rate > max_shadow_error_rate:
            failures.append(
                f"Shadow error rate too high: {error_rate:.2%} > {max_shadow_error_rate:.2%}"
            )
        
        passed = len(failures) == 0
        return passed, failures


# Global shadow mode instance
_shadow_mode: Optional[ShadowMode] = None


def get_shadow_mode() -> ShadowMode:
    """Get or create global ShadowMode instance.
    
    Returns:
        Global shadow mode instance
    """
    global _shadow_mode
    if _shadow_mode is None:
        _shadow_mode = ShadowMode()
    return _shadow_mode


def init_shadow_mode(sampling_rate: float = 0.01, enabled: bool = True):
    """Initialize global shadow mode instance.
    
    Args:
        sampling_rate: Percentage of traffic to shadow (0.0-1.0)
        enabled: Whether shadow mode is enabled
    """
    global _shadow_mode
    _shadow_mode = ShadowMode(sampling_rate=sampling_rate, enabled=enabled)
    return _shadow_mode
