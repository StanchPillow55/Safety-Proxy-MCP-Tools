"""Authentication middleware with OIDC/JWT verification and role-based access control.

This module provides:
- JWT token verification with OIDC discovery
- Role-based access control (admin, viewer)
- OpenTelemetry tracing for auth decisions
- Dependency injection for FastAPI endpoints
"""

import logging
import os
from datetime import datetime, timedelta
from functools import wraps
from typing import Any, Dict, List, Optional

import httpx
import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

try:
    from opentelemetry import trace

    tracer = trace.get_tracer(__name__)
    OTEL_AVAILABLE = True
except ImportError:
    tracer = None
    OTEL_AVAILABLE = False

logger = logging.getLogger(__name__)

# Security scheme
security = HTTPBearer(auto_error=False)


class AuthConfig:
    """Authentication configuration from environment variables."""

    def __init__(self):
        self.enabled = os.getenv("AUTH_ENABLED", "false").lower() == "true"
        self.oidc_issuer = os.getenv("OIDC_ISSUER", "")
        self.oidc_audience = os.getenv("OIDC_AUDIENCE", "")
        self.jwks_uri: Optional[str] = None
        self.algorithms = ["RS256", "ES256", "HS256"]
        self._jwks_client: Optional[PyJWKClient] = None
        self._oidc_config: Optional[Dict[str, Any]] = None
        self._last_discovery = None
        self._discovery_ttl = timedelta(hours=1)

    async def discover_oidc_config(self) -> Dict[str, Any]:
        """Discover OIDC configuration from issuer."""
        if not self.oidc_issuer:
            raise ValueError("OIDC_ISSUER not configured")

        # Return cached config if still valid
        if self._oidc_config and self._last_discovery:
            if datetime.now() - self._last_discovery < self._discovery_ttl:
                return self._oidc_config

        # Discover OIDC configuration
        discovery_url = f"{self.oidc_issuer.rstrip('/')}/.well-known/openid-configuration"

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(discovery_url)
                response.raise_for_status()
                self._oidc_config = response.json()
                self._last_discovery = datetime.now()
                self.jwks_uri = self._oidc_config.get("jwks_uri")
                logger.info(f"OIDC discovery successful: {discovery_url}")
                return self._oidc_config
        except Exception as e:
            logger.error(f"OIDC discovery failed: {e}")
            raise HTTPException(status_code=500, detail="OIDC discovery failed")

    def get_jwks_client(self) -> PyJWKClient:
        """Get or create JWKS client for key verification."""
        if not self._jwks_client and self.jwks_uri:
            self._jwks_client = PyJWKClient(self.jwks_uri, cache_keys=True)
        return self._jwks_client


# Global auth config
auth_config = AuthConfig()


class User:
    """Authenticated user with roles."""

    def __init__(self, sub: str, email: Optional[str] = None, roles: Optional[List[str]] = None):
        self.sub = sub
        self.email = email
        self.roles = roles or []

    def has_role(self, role: str) -> bool:
        """Check if user has a specific role."""
        return role in self.roles

    def is_admin(self) -> bool:
        """Check if user has admin role."""
        return self.has_role("admin")

    def is_viewer(self) -> bool:
        """Check if user has viewer role."""
        return self.has_role("viewer") or self.has_role("admin")

    def __repr__(self):
        return f"User(sub={self.sub}, email={self.email}, roles={self.roles})"


async def verify_token(token: str) -> Dict[str, Any]:
    """Verify JWT token with OIDC discovery.

    Args:
        token: JWT token string

    Returns:
        Decoded token payload

    Raises:
        HTTPException: If token is invalid
    """
    if not auth_config.enabled:
        # Auth disabled - return mock user for testing
        return {"sub": "test-user", "email": "test@example.com", "roles": ["admin"]}

    if not auth_config.oidc_issuer or not auth_config.oidc_audience:
        raise HTTPException(status_code=500, detail="Authentication not configured")

    try:
        # Ensure OIDC config is discovered
        if not auth_config.jwks_uri:
            await auth_config.discover_oidc_config()

        # Get signing key from JWKS
        jwks_client = auth_config.get_jwks_client()
        signing_key = jwks_client.get_signing_key_from_jwt(token)

        # Verify and decode token
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=auth_config.algorithms,
            audience=auth_config.oidc_audience,
            issuer=auth_config.oidc_issuer,
            options={"verify_exp": True, "verify_aud": True, "verify_iss": True},
        )

        return payload

    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token has expired")
    except jwt.InvalidAudienceError:
        raise HTTPException(status_code=401, detail="Invalid token audience")
    except jwt.InvalidIssuerError:
        raise HTTPException(status_code=401, detail="Invalid token issuer")
    except jwt.InvalidTokenError as e:
        raise HTTPException(status_code=401, detail=f"Invalid token: {str(e)}")
    except Exception as e:
        logger.error(f"Token verification failed: {e}", exc_info=True)
        raise HTTPException(status_code=401, detail="Token verification failed")


def extract_roles(payload: Dict[str, Any]) -> List[str]:
    """Extract roles from token payload.

    Supports multiple common claim formats:
    - roles: ["admin", "viewer"]
    - role: "admin"
    - realm_access.roles: ["admin"]
    - resource_access.{client}.roles: ["admin"]
    """
    roles = []

    # Direct roles claim
    if "roles" in payload:
        if isinstance(payload["roles"], list):
            roles.extend(payload["roles"])
        elif isinstance(payload["roles"], str):
            roles.append(payload["roles"])

    # Single role claim
    if "role" in payload:
        roles.append(payload["role"])

    # Keycloak-style realm_access
    if "realm_access" in payload and "roles" in payload["realm_access"]:
        roles.extend(payload["realm_access"]["roles"])

    # Keycloak-style resource_access
    if "resource_access" in payload:
        for client, access in payload["resource_access"].items():
            if "roles" in access:
                roles.extend(access["roles"])

    # Auth0-style permissions/roles
    if "permissions" in payload:
        if isinstance(payload["permissions"], list):
            roles.extend(payload["permissions"])

    return list(set(roles))  # Deduplicate


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> Optional[User]:
    """Get current authenticated user from JWT token.

    Args:
        credentials: HTTP Bearer credentials

    Returns:
        User object if authenticated, None otherwise
    """
    if not auth_config.enabled:
        # Auth disabled - return mock admin user
        return User(sub="test-user", email="test@example.com", roles=["admin"])

    if not credentials:
        return None

    token = credentials.credentials

    # Start OTEL span
    if OTEL_AVAILABLE and tracer:
        with tracer.start_as_current_span("auth.verify_token") as span:
            span.set_attribute("auth.token_present", True)
            try:
                payload = await verify_token(token)
                roles = extract_roles(payload)

                user = User(
                    sub=payload.get("sub", "unknown"),
                    email=payload.get("email"),
                    roles=roles,
                )

                span.set_attribute("auth.user.sub", user.sub)
                span.set_attribute("auth.user.roles", ",".join(roles))
                span.set_attribute("auth.success", True)

                logger.info(f"User authenticated: {user}")
                return user

            except HTTPException as e:
                span.set_attribute("auth.success", False)
                span.set_attribute("auth.error", str(e.detail))
                raise
    else:
        # No OTEL available
        payload = await verify_token(token)
        roles = extract_roles(payload)
        user = User(sub=payload.get("sub", "unknown"), email=payload.get("email"), roles=roles)
        logger.info(f"User authenticated: {user}")
        return user


def require_auth(func):
    """Decorator to require authentication for an endpoint.

    Returns 401 if not authenticated.
    """

    @wraps(func)
    async def wrapper(*args, user: Optional[User] = Depends(get_current_user), **kwargs):
        if OTEL_AVAILABLE and tracer:
            with tracer.start_as_current_span("auth.require_auth") as span:
                span.set_attribute("auth.required", True)

                if not user:
                    span.set_attribute("auth.result", "denied")
                    span.set_attribute("auth.reason", "not_authenticated")
                    logger.warning("Authentication required but no user provided")
                    raise HTTPException(status_code=401, detail="Authentication required")

                span.set_attribute("auth.result", "allowed")
                span.set_attribute("auth.user.sub", user.sub)
                return await func(*args, user=user, **kwargs)
        else:
            # No OTEL
            if not user:
                logger.warning("Authentication required but no user provided")
                raise HTTPException(status_code=401, detail="Authentication required")
            return await func(*args, user=user, **kwargs)

    return wrapper


def require_role(*required_roles: str):
    """Decorator to require specific role(s) for an endpoint.

    Returns 401 if not authenticated, 403 if missing required role.

    Args:
        *required_roles: Required role names (e.g., "admin", "viewer")
    """

    def decorator(func):
        @wraps(func)
        async def wrapper(*args, user: Optional[User] = Depends(get_current_user), **kwargs):
            if OTEL_AVAILABLE and tracer:
                with tracer.start_as_current_span("auth.require_role") as span:
                    span.set_attribute("auth.required_roles", ",".join(required_roles))

                    if not user:
                        span.set_attribute("auth.result", "denied")
                        span.set_attribute("auth.reason", "not_authenticated")
                        logger.warning(f"Role {required_roles} required but no user provided")
                        raise HTTPException(status_code=401, detail="Authentication required")

                    span.set_attribute("auth.user.sub", user.sub)
                    span.set_attribute("auth.user.roles", ",".join(user.roles))

                    # Check if user has any of the required roles
                    if not any(user.has_role(role) for role in required_roles):
                        span.set_attribute("auth.result", "forbidden")
                        span.set_attribute("auth.reason", "insufficient_permissions")
                        logger.warning(
                            f"User {user.sub} lacks required role(s): {required_roles}. Has: {user.roles}"
                        )
                        raise HTTPException(
                            status_code=403, detail="Insufficient permissions for this resource"
                        )

                    span.set_attribute("auth.result", "allowed")
                    return await func(*args, user=user, **kwargs)
            else:
                # No OTEL
                if not user:
                    logger.warning(f"Role {required_roles} required but no user provided")
                    raise HTTPException(status_code=401, detail="Authentication required")

                if not any(user.has_role(role) for role in required_roles):
                    logger.warning(
                        f"User {user.sub} lacks required role(s): {required_roles}. Has: {user.roles}"
                    )
                    raise HTTPException(
                        status_code=403, detail="Insufficient permissions for this resource"
                    )

                return await func(*args, user=user, **kwargs)

        return wrapper

    return decorator


class AuthMiddleware(BaseHTTPMiddleware):
    """Middleware to add authentication context to requests."""

    async def dispatch(self, request: Request, call_next) -> Response:
        """Process request with authentication context."""
        # Add auth config to request state
        request.state.auth_enabled = auth_config.enabled

        # Log request
        if OTEL_AVAILABLE and tracer:
            with tracer.start_as_current_span("auth.middleware") as span:
                span.set_attribute("http.method", request.method)
                span.set_attribute("http.path", request.url.path)
                span.set_attribute("auth.enabled", auth_config.enabled)

                # Check if auth header present
                auth_header = request.headers.get("authorization")
                span.set_attribute("auth.header_present", bool(auth_header))

                response = await call_next(request)
                span.set_attribute("http.status_code", response.status_code)
                return response
        else:
            return await call_next(request)
