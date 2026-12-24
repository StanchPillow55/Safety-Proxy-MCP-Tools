"""Health and readiness checks for Safety Proxy.

Provides comprehensive health checks for:
- Database connectivity
- OPA policy engine
- Safety models (Llama-Guard, ShieldGemma)
- Redis (optional)
- Vault (optional)
"""

import logging
import os
from datetime import datetime
from typing import Dict, Optional

from sqlalchemy import text

logger = logging.getLogger(__name__)


class HealthChecker:
    """Performs health checks on various system components."""

    def __init__(self):
        self.checks_enabled = {
            "database": True,
            "opa": os.getenv("OPA_ENABLED", "true").lower() == "true",
            "models": os.getenv("MODELS_ENABLED", "true").lower() == "true",
            "redis": os.getenv("REDIS_ENABLED", "true").lower() == "true",
            "vault": os.getenv("VAULT_ENABLED", "false").lower() == "true",
        }

    def check_database(self) -> Dict[str, any]:
        """Check database connectivity and health.

        Returns:
            Dict with status, latency, and error info
        """
        if not self.checks_enabled["database"]:
            return {"status": "disabled", "healthy": True}

        start = datetime.utcnow()
        try:
            from proxy.db import get_session

            db = get_session()
            # Execute simple query
            result = db.execute(text("SELECT 1 as health_check"))
            row = result.fetchone()

            # Check if we got expected result
            if row and row[0] == 1:
                db.close()
                latency_ms = int((datetime.utcnow() - start).total_seconds() * 1000)
                return {
                    "status": "healthy",
                    "healthy": True,
                    "latency_ms": latency_ms,
                }
            else:
                db.close()
                return {
                    "status": "unhealthy",
                    "healthy": False,
                    "error": "Unexpected query result",
                }

        except Exception as e:
            logger.error(f"Database health check failed: {e}")
            return {
                "status": "unhealthy",
                "healthy": False,
                "error": str(e)[:200],  # Truncate long errors
            }

    def check_opa(self) -> Dict[str, any]:
        """Check OPA policy engine availability.

        Returns:
            Dict with status and error info
        """
        if not self.checks_enabled["opa"]:
            return {"status": "disabled", "healthy": True}

        start = datetime.utcnow()
        try:
            from proxy.opa_client import opa_allow, opa_reachable

            # Test with simple payload
            test_payload = {
                "context": {
                    "agent_id": "health_check",
                    "tool": "test",
                    "op": "health_check",
                },
                "input": {},
            }

            # OPA should return a boolean or dict
            result = opa_allow(test_payload)

            latency_ms = int((datetime.utcnow() - start).total_seconds() * 1000)

            # opa_allow also answers False when OPA cannot be reached, so tell those apart
            if result is False and not opa_reachable():
                return {
                    "status": "unhealthy",
                    "healthy": False,
                    "error": "OPA is not reachable, so every request is denied",
                }

            # If we got a response (even if deny), OPA is working
            if result is not None:
                return {
                    "status": "healthy",
                    "healthy": True,
                    "latency_ms": latency_ms,
                }
            else:
                return {
                    "status": "unhealthy",
                    "healthy": False,
                    "error": "OPA returned None",
                }

        except Exception as e:
            logger.error(f"OPA health check failed: {e}")
            return {
                "status": "unhealthy",
                "healthy": False,
                "error": str(e)[:200],
            }

    def check_models(self) -> Dict[str, any]:
        """Check safety models availability.

        Returns:
            Dict with status for each model and overall health
        """
        if not self.checks_enabled["models"]:
            return {"status": "disabled", "healthy": True}

        start = datetime.utcnow()
        try:
            from proxy.decision_engine import FAIL_SAFE_DENY, get_safety_router

            # The router that serves requests, so this reports what they will meet
            router = get_safety_router()
            if not router.has_loaded_model():
                return {
                    "status": "degraded",
                    "healthy": True,
                    "warning": (
                        "No safety model loaded, so every request is denied"
                        if FAIL_SAFE_DENY
                        else "No safety model loaded, policies alone decide (FAIL_SAFE_DENY=false)"
                    ),
                }

            # Test with simple payload
            test_payload = {
                "text": "This is a health check test",
                "args": {},
            }

            result = router.score(test_payload)

            latency_ms = int((datetime.utcnow() - start).total_seconds() * 1000)

            # Check if we got a valid result
            if result and "risk" in result:
                return {
                    "status": "healthy",
                    "healthy": True,
                    "latency_ms": latency_ms,
                    "models": {
                        "llama_guard": result.get("model_used") == "llama_guard"
                        or result.get("llama_guard_available", True),
                        "shieldgemma": result.get("model_used") == "shieldgemma"
                        or result.get("shieldgemma_available", True),
                    },
                }
            else:
                return {
                    "status": "degraded",
                    "healthy": True,  # Models can operate in fallback mode
                    "warning": "Models may be in fallback mode",
                }

        except Exception as e:
            logger.error(f"Models health check failed: {e}")
            # Models are optional, so don't fail readiness
            return {
                "status": "degraded",
                "healthy": True,
                "error": str(e)[:200],
                "warning": "Models unavailable, operating in fallback mode",
            }

    def check_redis(self) -> Dict[str, any]:
        """Check Redis connectivity (optional).

        Returns:
            Dict with status and error info
        """
        if not self.checks_enabled["redis"]:
            return {"status": "disabled", "healthy": True}

        start = datetime.utcnow()
        try:
            import redis

            redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
            client = redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)

            # Ping Redis
            client.ping()
            client.close()

            latency_ms = int((datetime.utcnow() - start).total_seconds() * 1000)

            return {
                "status": "healthy",
                "healthy": True,
                "latency_ms": latency_ms,
            }

        except Exception as e:
            logger.warning(f"Redis health check failed: {e}")
            # Redis is optional for rate limiting, don't fail readiness
            return {
                "status": "degraded",
                "healthy": True,
                "error": str(e)[:200],
                "warning": "Redis unavailable, rate limiting disabled",
            }

    def check_vault(self) -> Dict[str, any]:
        """Check Vault connectivity (optional).

        Returns:
            Dict with status and error info
        """
        if not self.checks_enabled["vault"]:
            return {"status": "disabled", "healthy": True}

        start = datetime.utcnow()
        try:
            from proxy.secrets import get_vault_client

            client = get_vault_client()

            # If using mock client, return healthy
            if client._mock_client:
                return {
                    "status": "mock",
                    "healthy": True,
                    "warning": "Using mock Vault client",
                }

            # Test if authenticated
            if client.client and client.client.is_authenticated():
                latency_ms = int((datetime.utcnow() - start).total_seconds() * 1000)
                return {
                    "status": "healthy",
                    "healthy": True,
                    "latency_ms": latency_ms,
                }
            else:
                return {
                    "status": "unhealthy",
                    "healthy": False,
                    "error": "Vault not authenticated",
                }

        except Exception as e:
            logger.warning(f"Vault health check failed: {e}")
            # Vault is optional with mock fallback
            return {
                "status": "degraded",
                "healthy": True,
                "error": str(e)[:200],
                "warning": "Vault unavailable, using fallback",
            }

    def check_all(self) -> Dict[str, any]:
        """Run all health checks.

        Returns:
            Dict with all check results and overall status
        """
        checks = {
            "database": self.check_database(),
            "opa": self.check_opa(),
            "models": self.check_models(),
            "redis": self.check_redis(),
            "vault": self.check_vault(),
        }

        # Determine overall readiness
        # Critical: database, OPA
        # Optional: models (can use fallback), redis (rate limiting), vault (mock mode)
        critical_healthy = checks["database"]["healthy"] and checks["opa"]["healthy"]

        # Count healthy vs unhealthy
        healthy_count = sum(1 for check in checks.values() if check["healthy"])
        total_count = len(checks)

        return {
            "ready": critical_healthy,
            "checks": checks,
            "summary": {
                "healthy": healthy_count,
                "total": total_count,
                "critical_healthy": critical_healthy,
            },
        }


# Global health checker instance
_health_checker: Optional[HealthChecker] = None


def get_health_checker() -> HealthChecker:
    """Get or create global HealthChecker instance."""
    global _health_checker
    if _health_checker is None:
        _health_checker = HealthChecker()
    return _health_checker


def check_health() -> Dict[str, any]:
    """Simple health check - process is alive.

    Returns:
        Dict with basic health info
    """
    return {
        "ok": True,
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat() + "Z",
    }


def check_readiness() -> Dict[str, any]:
    """Comprehensive readiness check.

    Checks all critical components:
    - Database
    - OPA
    - Models (degraded ok)
    - Redis (optional)
    - Vault (optional)

    Returns:
        Dict with readiness status and component details
    """
    checker = get_health_checker()
    result = checker.check_all()

    return {
        "ready": result["ready"],
        "services": {name: check["status"] for name, check in result["checks"].items()},
        "details": result["checks"],
        "summary": result["summary"],
        "timestamp": datetime.utcnow().isoformat() + "Z",
    }
