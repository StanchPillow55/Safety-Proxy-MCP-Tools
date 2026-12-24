"""Middleware for request limits, rate limiting, and tool allowlists.

Implements:
- Body size limiting (413 Payload Too Large)
- Redis token bucket rate limiting per agent (429 Too Many Requests)
- Tool allowlist checking per agent (403 Forbidden)
"""

import json
import logging
import time
from typing import Callable, Optional

import redis
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from proxy.config import get_limits_config
from proxy.tenancy import TenantConfig, get_tenant_manager, get_tenant_rate_limit_key

logger = logging.getLogger(__name__)


def tool_denied_response(agent_id: str, tool: str, reason: str) -> JSONResponse:
    """403 response for a tool the agent's allowlist does not permit."""
    return JSONResponse(
        status_code=403,
        content={
            "error": "Forbidden",
            "message": reason,
            "agent_id": agent_id,
            "tool": tool,
        },
    )


class LimitsMiddleware(BaseHTTPMiddleware):
    """Middleware for enforcing request limits and rate limiting."""

    def __init__(self, app, config=None):
        super().__init__(app)
        self._explicit_config = config

        # Initialize Redis client for rate limiting
        self.redis_client: Optional[redis.Redis] = None
        if self.config.rate_limit_enabled:
            self._init_redis()

    @property
    def config(self):
        return self._explicit_config or get_limits_config()

    def _init_redis(self):
        """Initialize Redis client for rate limiting."""
        try:
            self.redis_client = redis.from_url(
                self.config.redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            # Test connection
            self.redis_client.ping()
            logger.info(f"Redis connected for rate limiting: {self.config.redis_url}")
        except Exception as e:
            logger.error(f"Failed to connect to Redis: {e}. Rate limiting disabled.")
            self.redis_client = None

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """Process request through middleware pipeline.

        Order of checks:
        1. Body size limit (fast, no I/O)
        2. Rate limiting (Redis I/O)
        3. Tool allowlist (config lookup)
        4. Forward to application
        """
        # Skip middleware for health/readiness checks
        if request.url.path in ["/healthz", "/readyz", "/internal/db-info"]:
            return await call_next(request)

        # 1. Check body size limit
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                body_size = int(content_length)
                if body_size > self.config.max_body_bytes:
                    logger.warning(
                        f"Request body too large: {body_size} bytes "
                        f"(max: {self.config.max_body_bytes})"
                    )
                    return JSONResponse(
                        status_code=413,
                        content={
                            "error": "Payload Too Large",
                            "message": f"Request body exceeds maximum size of {self.config.max_body_bytes} bytes",
                            "max_bytes": self.config.max_body_bytes,
                            "actual_bytes": body_size,
                        },
                    )
            except ValueError:
                pass  # Invalid content-length header, let it through

        # With multi-tenancy on, the API key decides the tenant and no key means no access
        is_mcp_call = request.method == "POST" and request.url.path in ("/mcp/call", "/v1/invoke")
        tenants = get_tenant_manager()
        tenant = None
        if tenants.enabled and is_mcp_call:
            tenant = tenants.get_tenant_by_api_key(request.headers.get("x-api-key", ""))
            if tenant is None:
                return JSONResponse(
                    status_code=401,
                    content={"error": "Unauthorized", "message": "Unknown or disabled API key"},
                )
            request.state.tenant = tenant

        # For MCP calls, extract agent_id and tool for rate limiting and allowlist checks
        agent_id = None
        tool = None

        if is_mcp_call:
            # Parse request body to get agent_id and tool
            try:
                body = await request.body()
                # Re-create request with body for downstream handlers
                request._body = body

                data = json.loads(body.decode("utf-8"))
                # Nested envelope, or the flat v1 format with the same fields at top level
                context = data["context"] if "context" in data else data
                agent_id = context.get("agent_id")
                tool = context.get("tool")
            except Exception as e:
                logger.warning(f"Failed to parse request body for limits: {e}")
                # Let validation errors be handled by FastAPI

        # 2. Check rate limit (if agent_id available)
        if agent_id and self.config.rate_limit_enabled:
            rate_limit_result = self._check_rate_limit(agent_id, tenant)
            if not rate_limit_result["allowed"]:
                logger.warning(f"Rate limit exceeded for agent: {agent_id}")
                return JSONResponse(
                    status_code=429,
                    content={
                        "error": "Too Many Requests",
                        "message": f"Rate limit exceeded for agent '{agent_id}'",
                        "retry_after": rate_limit_result.get("retry_after", 60),
                        "limit": rate_limit_result["limit"],
                    },
                    headers={"Retry-After": str(rate_limit_result.get("retry_after", 60))},
                )

        # 3. Check tool allowlist (if agent_id and tool available)
        # Only an early exit: /mcp/call checks again on the request as actually parsed
        if isinstance(agent_id, str) and isinstance(tool, str):
            reason = self.config.tool_denial_reason(agent_id, tool)
            if reason:
                return tool_denied_response(agent_id, tool, reason)

        # All checks passed, forward to application
        response = await call_next(request)
        return response

    def _check_rate_limit(self, agent_id: str, tenant: Optional[TenantConfig] = None) -> dict:
        """Check rate limit using Redis token bucket algorithm.

        Token bucket parameters:
        - Capacity: rate_limit_burst tokens
        - Refill rate: rate_limit_rpm / 60 tokens per second
        - Cost per request: 1 token

        Args:
            agent_id: Agent identifier
            tenant: The caller's tenant, whose own limits and buckets then apply

        Returns:
            Dict with 'allowed' (bool) and optional 'retry_after' (int seconds)
        """
        if not self.redis_client:
            # Redis not available, allow request
            return {"allowed": True}

        key = f"rate_limit:{agent_id}"
        rpm, burst = self.config.rate_limit_rpm, self.config.rate_limit_burst
        if tenant:
            key = get_tenant_rate_limit_key(tenant.tenant_id, agent_id)
            rpm, burst = tenant.get_rate_limit_rpm(rpm), tenant.get_rate_limit_burst(burst)
        now = time.time()

        try:
            # Get current bucket state
            pipe = self.redis_client.pipeline()
            pipe.hmget(key, "tokens", "last_update")
            pipe.expire(key, 300)  # Keep key for 5 minutes
            result, _ = pipe.execute()

            tokens_str, last_update_str = result

            # Initialize bucket if first request
            if tokens_str is None or last_update_str is None:
                tokens = float(burst)
                last_update = now
            else:
                tokens = float(tokens_str)
                last_update = float(last_update_str)

            # Refill tokens based on time elapsed
            tokens_per_second = rpm / 60.0
            elapsed = now - last_update
            tokens = min(burst, tokens + (elapsed * tokens_per_second))

            # Check if request can be allowed
            if tokens >= 1.0:
                # Allow request and consume token
                tokens -= 1.0

                # Update bucket state
                self.redis_client.hmset(key, {"tokens": str(tokens), "last_update": str(now)})
                self.redis_client.expire(key, 300)

                return {"allowed": True}
            else:
                # Rate limit exceeded
                # Calculate retry_after: time needed to accumulate 1 token
                tokens_needed = 1.0 - tokens
                retry_after = int(tokens_needed / tokens_per_second) + 1

                return {"allowed": False, "retry_after": retry_after, "limit": rpm}

        except Exception as e:
            logger.error(f"Rate limit check failed for {agent_id}: {e}")
            # On error, allow request (fail-open)
            return {"allowed": True}


def create_limits_middleware(app):
    """Create and configure LimitsMiddleware.

    Args:
        app: FastAPI application instance

    Returns:
        Configured middleware instance
    """
    config = get_limits_config()
    middleware = LimitsMiddleware(app, config=config)
    return middleware
