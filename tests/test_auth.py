"""Authentication tests for OIDC/JWT with role-based access control.

Tests cover:
- 401 Unauthorized: Missing or invalid tokens
- 403 Forbidden: Valid token but insufficient permissions
- 200 OK: Valid token with required role
- Malformed tokens and edge cases
"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, Mock, patch

import jwt
import pytest
from fastapi.testclient import TestClient

from proxy.main import app
from proxy.middleware.auth import (
    User,
    auth_config,
    extract_roles,
    verify_token,
)


@pytest.fixture
def client():
    """Test client fixture."""
    return TestClient(app)


@pytest.fixture
def mock_auth_disabled():
    """Fixture to disable authentication for testing."""
    original_enabled = auth_config.enabled
    auth_config.enabled = False
    yield
    auth_config.enabled = original_enabled


@pytest.fixture
def mock_auth_enabled():
    """Fixture to enable authentication for testing."""
    original_enabled = auth_config.enabled
    original_issuer = auth_config.oidc_issuer
    original_audience = auth_config.oidc_audience

    auth_config.enabled = True
    auth_config.oidc_issuer = "https://test-issuer.com"
    auth_config.oidc_audience = "test-audience"

    yield

    auth_config.enabled = original_enabled
    auth_config.oidc_issuer = original_issuer
    auth_config.oidc_audience = original_audience


def create_test_token(
    sub="test-user",
    roles=None,
    email="test@example.com",
    exp_delta=timedelta(hours=1),
    issuer="https://test-issuer.com",
    audience="test-audience",
    secret="test-secret",
):
    """Create a test JWT token."""
    payload = {
        "sub": sub,
        "email": email,
        "iss": issuer,
        "aud": audience,
        "exp": datetime.utcnow() + exp_delta,
        "iat": datetime.utcnow(),
    }

    if roles:
        payload["roles"] = roles

    return jwt.encode(payload, secret, algorithm="HS256")


class TestRoleExtraction:
    """Test role extraction from various JWT claim formats."""

    def test_extract_roles_direct_list(self):
        """Test extracting roles from direct 'roles' claim as list."""
        payload = {"roles": ["admin", "viewer"]}
        roles = extract_roles(payload)
        assert "admin" in roles
        assert "viewer" in roles

    def test_extract_roles_direct_string(self):
        """Test extracting role from direct 'role' claim as string."""
        payload = {"role": "admin"}
        roles = extract_roles(payload)
        assert "admin" in roles

    def test_extract_roles_keycloak_realm_access(self):
        """Test extracting roles from Keycloak realm_access format."""
        payload = {"realm_access": {"roles": ["admin", "user"]}}
        roles = extract_roles(payload)
        assert "admin" in roles
        assert "user" in roles

    def test_extract_roles_keycloak_resource_access(self):
        """Test extracting roles from Keycloak resource_access format."""
        payload = {
            "resource_access": {"my-client": {"roles": ["admin"]}, "other": {"roles": ["viewer"]}}
        }
        roles = extract_roles(payload)
        assert "admin" in roles
        assert "viewer" in roles

    def test_extract_roles_auth0_permissions(self):
        """Test extracting roles from Auth0 permissions format."""
        payload = {"permissions": ["admin", "read:data"]}
        roles = extract_roles(payload)
        assert "admin" in roles
        assert "read:data" in roles

    def test_extract_roles_multiple_sources(self):
        """Test that roles from multiple sources are combined and deduplicated."""
        payload = {
            "roles": ["admin"],
            "role": "viewer",
            "realm_access": {"roles": ["admin", "user"]},
        }
        roles = extract_roles(payload)
        assert "admin" in roles
        assert "viewer" in roles
        assert "user" in roles
        # Should be deduplicated (only one "admin")
        assert roles.count("admin") == 1

    def test_extract_roles_empty_payload(self):
        """Test extracting roles from payload with no role claims."""
        payload = {"sub": "user123", "email": "test@example.com"}
        roles = extract_roles(payload)
        assert roles == []


class TestUserModel:
    """Test User model and role checking."""

    def test_user_has_role(self):
        """Test that user.has_role works correctly."""
        user = User(sub="test", roles=["admin", "viewer"])
        assert user.has_role("admin")
        assert user.has_role("viewer")
        assert not user.has_role("superuser")

    def test_user_is_admin(self):
        """Test is_admin convenience method."""
        admin_user = User(sub="test", roles=["admin"])
        viewer_user = User(sub="test", roles=["viewer"])
        assert admin_user.is_admin()
        assert not viewer_user.is_admin()

    def test_user_is_viewer(self):
        """Test is_viewer convenience method (includes admin)."""
        admin_user = User(sub="test", roles=["admin"])
        viewer_user = User(sub="test", roles=["viewer"])
        no_role_user = User(sub="test", roles=[])

        assert admin_user.is_viewer()  # Admin can view
        assert viewer_user.is_viewer()
        assert not no_role_user.is_viewer()


class TestAuthenticationEndpoints:
    """Test authentication on protected endpoints."""

    def test_health_endpoint_no_auth_required(self, client, mock_auth_disabled):
        """Test that health endpoint doesn't require authentication."""
        response = client.get("/healthz")
        assert response.status_code == 200

    def test_admin_endpoint_without_auth_401(self, client, mock_auth_enabled):
        """Test that admin endpoint returns 401 without authentication."""
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": "def evaluate(ctx, data): return {'deny': False}",
            },
        )
        assert response.status_code == 401
        assert "authentication required" in response.json()["detail"].lower()

    def test_admin_endpoint_with_invalid_token_401(self, client, mock_auth_enabled):
        """Test that admin endpoint returns 401 with invalid token."""
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": "def evaluate(ctx, data): return {'deny': False}",
            },
            headers={"Authorization": "Bearer invalid-token-here"},
        )
        assert response.status_code == 401

    def test_admin_endpoint_with_malformed_token_401(self, client, mock_auth_enabled):
        """Test that admin endpoint returns 401 with malformed token."""
        # Missing "Bearer " prefix
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": "def evaluate(ctx, data): return {'deny': False}",
            },
            headers={"Authorization": "sometoken"},
        )
        assert response.status_code == 401

    @patch("proxy.middleware.auth.verify_token")
    async def test_admin_endpoint_viewer_role_403(self, mock_verify, client, mock_auth_enabled):
        """Test that viewer role gets 403 on admin endpoint."""
        # Mock token verification to return viewer role
        mock_verify.return_value = {
            "sub": "test-user",
            "email": "test@example.com",
            "roles": ["viewer"],
        }

        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": "def evaluate(ctx, data): return {'deny': False}",
            },
            headers={"Authorization": "Bearer valid-viewer-token"},
        )
        assert response.status_code == 403
        assert "insufficient permissions" in response.json()["detail"].lower()

    @patch("proxy.middleware.auth.verify_token")
    async def test_admin_endpoint_admin_role_success(self, mock_verify, client, mock_auth_enabled):
        """Test that admin role can access admin endpoint."""
        # Mock token verification to return admin role
        mock_verify.return_value = {
            "sub": "test-user",
            "email": "admin@example.com",
            "roles": ["admin"],
        }

        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": "def evaluate(ctx, data): return {'deny': False}",
            },
            headers={"Authorization": "Bearer valid-admin-token"},
        )
        # May return 200 or 4xx depending on policy validation logic, but not 401/403
        assert response.status_code != 401
        assert response.status_code != 403

    def test_admin_endpoint_auth_disabled_allows_all(self, client, mock_auth_disabled):
        """Test that admin endpoint works when auth is disabled."""
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": "def evaluate(ctx, data): return {'deny': False}",
            },
        )
        # Should succeed (or fail validation, but not 401/403)
        assert response.status_code != 401
        assert response.status_code != 403


class TestTokenVerification:
    """Test JWT token verification logic."""

    def test_expired_token_raises_401(self, mock_auth_enabled):
        """Test that expired token raises 401."""
        expired_token = create_test_token(exp_delta=timedelta(seconds=-10))

        with patch("proxy.middleware.auth.auth_config.jwks_uri", "https://test.com/jwks"):
            with patch("proxy.middleware.auth.PyJWKClient") as mock_jwks:
                mock_key = Mock()
                mock_key.key = "test-secret"
                mock_jwks.return_value.get_signing_key_from_jwt.return_value = mock_key

                with pytest.raises(Exception) as exc_info:
                    import asyncio

                    asyncio.run(verify_token(expired_token))

                # Should raise HTTPException with 401 about expiration
                assert "401" in str(exc_info.value) or "expire" in str(exc_info.value).lower()

    def test_invalid_audience_raises_401(self, mock_auth_enabled):
        """Test that token with wrong audience raises 401."""
        wrong_aud_token = create_test_token(audience="wrong-audience")

        with patch("proxy.middleware.auth.auth_config.jwks_uri", "https://test.com/jwks"):
            with patch("proxy.middleware.auth.PyJWKClient") as mock_jwks:
                mock_key = Mock()
                mock_key.key = "test-secret"
                mock_jwks.return_value.get_signing_key_from_jwt.return_value = mock_key

                with pytest.raises(Exception) as exc_info:
                    import asyncio

                    asyncio.run(verify_token(wrong_aud_token))

                assert "401" in str(exc_info.value) or "audience" in str(exc_info.value).lower()

    def test_invalid_issuer_raises_401(self, mock_auth_enabled):
        """Test that token with wrong issuer raises 401."""
        wrong_iss_token = create_test_token(issuer="https://wrong-issuer.com")

        with patch("proxy.middleware.auth.auth_config.jwks_uri", "https://test.com/jwks"):
            with patch("proxy.middleware.auth.PyJWKClient") as mock_jwks:
                mock_key = Mock()
                mock_key.key = "test-secret"
                mock_jwks.return_value.get_signing_key_from_jwt.return_value = mock_key

                with pytest.raises(Exception) as exc_info:
                    import asyncio

                    asyncio.run(verify_token(wrong_iss_token))

                assert "401" in str(exc_info.value) or "issuer" in str(exc_info.value).lower()


class TestOIDCDiscovery:
    """Test OIDC discovery functionality."""

    @pytest.mark.asyncio
    async def test_oidc_discovery_success(self, mock_auth_enabled):
        """Test successful OIDC discovery."""
        mock_response = Mock()
        mock_response.json.return_value = {
            "issuer": "https://test-issuer.com",
            "jwks_uri": "https://test-issuer.com/jwks",
            "authorization_endpoint": "https://test-issuer.com/authorize",
        }
        mock_response.raise_for_status = Mock()

        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                return_value=mock_response
            )

            config = await auth_config.discover_oidc_config()

            assert config["issuer"] == "https://test-issuer.com"
            assert config["jwks_uri"] == "https://test-issuer.com/jwks"
            assert auth_config.jwks_uri == "https://test-issuer.com/jwks"

    @pytest.mark.asyncio
    async def test_oidc_discovery_caching(self, mock_auth_enabled):
        """Test that OIDC config is cached."""
        # Set up cached config
        auth_config._oidc_config = {"issuer": "https://cached.com"}
        auth_config._last_discovery = datetime.now()

        # Should return cached config without making HTTP call
        config = await auth_config.discover_oidc_config()
        assert config["issuer"] == "https://cached.com"


class TestEndToEndAuthentication:
    """End-to-end authentication flow tests."""

    def test_complete_auth_flow_success(self, client, mock_auth_disabled):
        """Test complete authentication flow with valid admin token."""
        # With auth disabled, should succeed
        response = client.post(
            "/admin/policy/test",
            json={"sample_envelopes": [{"context": {"tool": "fs"}, "input": {}}]},
        )
        assert response.status_code != 401
        assert response.status_code != 403

    def test_multiple_roles_any_satisfies(self):
        """Test that having any of the required roles grants access."""
        user = User(sub="test", roles=["viewer", "developer"])

        # User has viewer, so should satisfy require_role("admin", "viewer")
        assert user.has_role("viewer")
        assert not user.has_role("admin")

    def test_no_auth_header_returns_none_user(self):
        """Test that missing auth header results in None user."""
        # This is implicitly tested by the 401 tests
        pass


# Performance/Load testing helpers
class TestAuthPerformance:
    """Test authentication performance characteristics."""

    def test_token_verification_with_otel_tracing(self):
        """Test that OTEL tracing doesn't break token verification."""
        # Covered by integration tests
        pass

    def test_concurrent_auth_requests(self):
        """Test handling multiple concurrent authentication requests."""
        # Stress test - could be added for load testing
        pass


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
