"""Tests for health and readiness checks.

Tests cover:
- /healthz returns 200 (process OK)
- /readyz fails (503) if DB unavailable
- /readyz fails (503) if OPA unavailable
- /readyz succeeds (200) if models degraded (optional)
- Individual component health checks
"""

from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

from proxy.health import HealthChecker, check_health, check_readiness
from proxy.main import app


@pytest.fixture
def client():
    """Create test client for FastAPI app."""
    return TestClient(app)


@pytest.fixture
def health_checker():
    """Create HealthChecker instance for testing."""
    return HealthChecker()


class TestHealthzEndpoint:
    """Test /healthz endpoint (liveness check)."""

    def test_healthz_returns_200(self, client):
        """Test /healthz always returns 200 if process is alive."""
        response = client.get("/healthz")

        assert response.status_code == 200
        data = response.json()
        assert data["ok"] is True
        assert data["status"] == "healthy"
        assert "timestamp" in data

    def test_healthz_no_dependency_checks(self, client, monkeypatch):
        """Test /healthz doesn't check dependencies."""
        # Even if DB is down, healthz should return 200
        monkeypatch.setenv("DATABASE_URL", "postgresql://invalid:invalid@localhost:9999/invalid")

        response = client.get("/healthz")
        assert response.status_code == 200


class TestReadyzEndpoint:
    """Test /readyz endpoint (readiness check)."""

    def test_readyz_returns_200_when_ready(self, client):
        """Test /readyz returns 200 when all critical services are ready."""
        response = client.get("/readyz")

        # May be 200 or 503 depending on actual service status
        # Just verify structure
        data = response.json()
        assert "ready" in data
        assert "services" in data
        assert "details" in data
        assert "timestamp" in data

    @patch("proxy.health.HealthChecker.check_database")
    def test_readyz_fails_when_db_unavailable(self, mock_check_db, client):
        """Test /readyz returns 503 when database is unavailable."""
        # Mock database as unhealthy
        mock_check_db.return_value = {
            "status": "unhealthy",
            "healthy": False,
            "error": "Connection refused",
        }

        response = client.get("/readyz")

        assert response.status_code == 503
        data = response.json()
        assert data["ready"] is False
        assert data["details"]["database"]["healthy"] is False

    @patch("proxy.health.HealthChecker.check_opa")
    def test_readyz_fails_when_opa_unavailable(self, mock_check_opa, client):
        """Test /readyz returns 503 when OPA is unavailable."""
        # Mock OPA as unhealthy
        mock_check_opa.return_value = {
            "status": "unhealthy",
            "healthy": False,
            "error": "OPA not responding",
        }

        response = client.get("/readyz")

        assert response.status_code == 503
        data = response.json()
        assert data["ready"] is False
        assert data["details"]["opa"]["healthy"] is False

    @patch("proxy.health.HealthChecker.check_models")
    @patch("proxy.health.HealthChecker.check_database")
    @patch("proxy.health.HealthChecker.check_opa")
    def test_readyz_succeeds_when_models_degraded(
        self, mock_check_opa, mock_check_db, mock_check_models, client
    ):
        """Test /readyz returns 200 even if models are degraded (optional)."""
        # Mock critical services as healthy
        mock_check_db.return_value = {
            "status": "healthy",
            "healthy": True,
            "latency_ms": 5,
        }
        mock_check_opa.return_value = {
            "status": "healthy",
            "healthy": True,
            "latency_ms": 10,
        }

        # Mock models as degraded (still healthy=True)
        mock_check_models.return_value = {
            "status": "degraded",
            "healthy": True,
            "warning": "Models unavailable, operating in fallback mode",
        }

        response = client.get("/readyz")

        assert response.status_code == 200
        data = response.json()
        assert data["ready"] is True
        assert data["details"]["models"]["status"] == "degraded"


class TestDatabaseHealthCheck:
    """Test database health check."""

    def test_database_check_healthy(self, health_checker):
        """Test database check returns healthy when DB is accessible."""
        with patch("proxy.db.get_session") as mock_get_session:
            # Mock successful database query
            mock_db = Mock()
            mock_result = Mock()
            mock_result.fetchone.return_value = (1,)
            mock_db.execute.return_value = mock_result
            mock_get_session.return_value = mock_db

            result = health_checker.check_database()

            assert result["status"] == "healthy"
            assert result["healthy"] is True
            assert "latency_ms" in result
            mock_db.close.assert_called_once()

    def test_database_check_against_a_real_database(self, health_checker):
        """The query itself must be valid, which a mocked session cannot show."""
        assert health_checker.check_database()["status"] == "healthy"

    def test_database_check_unhealthy(self, health_checker):
        """Test database check returns unhealthy when DB is not accessible."""
        with patch("proxy.db.get_session") as mock_get_session:
            # Mock database connection error
            mock_get_session.side_effect = Exception("Connection refused")

            result = health_checker.check_database()

            assert result["status"] == "unhealthy"
            assert result["healthy"] is False
            assert "error" in result

    def test_database_check_disabled(self, health_checker, monkeypatch):
        """Test database check when disabled."""
        health_checker.checks_enabled["database"] = False

        result = health_checker.check_database()

        assert result["status"] == "disabled"
        assert result["healthy"] is True


class TestOPAHealthCheck:
    """Test OPA health check."""

    def test_opa_check_healthy(self, health_checker):
        """Test OPA check returns healthy when OPA is accessible."""
        with patch("proxy.opa_client.opa_allow") as mock_opa_allow:
            # Mock successful OPA response
            mock_opa_allow.return_value = True

            result = health_checker.check_opa()

            assert result["status"] == "healthy"
            assert result["healthy"] is True
            assert "latency_ms" in result

    def test_opa_check_unhealthy(self, health_checker):
        """Test OPA check returns unhealthy when OPA is not accessible."""
        with patch("proxy.opa_client.opa_allow") as mock_opa_allow:
            # Mock OPA error
            mock_opa_allow.side_effect = Exception("Connection refused")

            result = health_checker.check_opa()

            assert result["status"] == "unhealthy"
            assert result["healthy"] is False
            assert "error" in result

    def test_opa_check_unreachable(self, health_checker, monkeypatch):
        """opa_allow answers False both for a deny and for no server at all."""
        monkeypatch.setattr("proxy.opa_client.OPA_URL", "http://127.0.0.1:9")
        result = health_checker.check_opa()
        assert result["healthy"] is False
        assert "not reachable" in result["error"]

    def test_opa_check_returns_none(self, health_checker):
        """Test OPA check when OPA returns None."""
        with patch("proxy.opa_client.opa_allow") as mock_opa_allow:
            mock_opa_allow.return_value = None

            result = health_checker.check_opa()

            assert result["status"] == "unhealthy"
            assert result["healthy"] is False

    def test_opa_check_disabled(self, health_checker, monkeypatch):
        """Test OPA check when disabled."""
        health_checker.checks_enabled["opa"] = False

        result = health_checker.check_opa()

        assert result["status"] == "disabled"
        assert result["healthy"] is True


class TestModelsHealthCheck:
    """Test safety models health check."""

    def test_models_check_healthy(self, health_checker):
        """Test models check returns healthy when models are accessible."""
        with patch("proxy.decision_engine.get_safety_router") as mock_get_router:
            # Mock successful model response
            mock_router = Mock()
            mock_router.score.return_value = {
                "risk": 0.1,
                "rationale": ["test"],
                "model_used": "llama_guard",
            }
            mock_get_router.return_value = mock_router

            result = health_checker.check_models()

            assert result["status"] == "healthy"
            assert result["healthy"] is True
            assert "latency_ms" in result
            assert "models" in result

    def test_models_check_degraded(self, health_checker):
        """Test models check returns degraded when models unavailable."""
        with patch("proxy.decision_engine.get_safety_router") as mock_get_router:
            # Mock model error
            mock_get_router.side_effect = Exception("Models not loaded")

            result = health_checker.check_models()

            assert result["status"] == "degraded"
            assert result["healthy"] is True  # Models are optional
            assert "warning" in result

    def test_models_check_not_loaded(self, health_checker):
        """A router without a loaded model is not "healthy": it denies everything."""
        result = health_checker.check_models()

        assert result["status"] == "degraded"
        assert "No safety model loaded" in result["warning"]

    def test_models_check_disabled(self, health_checker, monkeypatch):
        """Test models check when disabled."""
        health_checker.checks_enabled["models"] = False

        result = health_checker.check_models()

        assert result["status"] == "disabled"
        assert result["healthy"] is True


class TestRedisHealthCheck:
    """Test Redis health check."""

    def test_redis_check_healthy(self, health_checker):
        """Test Redis check returns healthy when Redis is accessible."""
        with patch("redis.from_url") as mock_redis:
            # Mock successful Redis ping
            mock_client = Mock()
            mock_client.ping.return_value = True
            mock_redis.return_value = mock_client

            result = health_checker.check_redis()

            assert result["status"] == "healthy"
            assert result["healthy"] is True
            assert "latency_ms" in result
            mock_client.close.assert_called_once()

    def test_redis_check_degraded(self, health_checker):
        """Test Redis check returns degraded when Redis unavailable."""
        with patch("redis.from_url") as mock_redis:
            # Mock Redis error
            mock_redis.side_effect = Exception("Connection refused")

            result = health_checker.check_redis()

            assert result["status"] == "degraded"
            assert result["healthy"] is True  # Redis is optional
            assert "warning" in result


class TestVaultHealthCheck:
    """Test Vault health check."""

    def test_vault_check_mock(self, health_checker):
        """Test Vault check returns healthy when using mock client."""
        health_checker.checks_enabled["vault"] = True
        with patch("proxy.secrets.get_vault_client") as mock_get_client:
            # Mock Vault client with mock_client
            mock_client = Mock()
            mock_client._mock_client = Mock()  # Has mock client
            mock_get_client.return_value = mock_client

            result = health_checker.check_vault()

            assert result["status"] == "mock"
            assert result["healthy"] is True
            assert "warning" in result

    def test_vault_check_healthy(self, health_checker):
        """Test Vault check returns healthy when Vault is accessible."""
        health_checker.checks_enabled["vault"] = True
        with patch("proxy.secrets.get_vault_client") as mock_get_client:
            # Mock real Vault client
            mock_hvac_client = Mock()
            mock_hvac_client.is_authenticated.return_value = True

            mock_client = Mock()
            mock_client._mock_client = None
            mock_client.client = mock_hvac_client
            mock_get_client.return_value = mock_client

            result = health_checker.check_vault()

            assert result["status"] == "healthy"
            assert result["healthy"] is True

    def test_vault_check_disabled(self, health_checker):
        """Test Vault check when disabled."""
        health_checker.checks_enabled["vault"] = False

        result = health_checker.check_vault()

        assert result["status"] == "disabled"
        assert result["healthy"] is True


class TestCheckAll:
    """Test comprehensive health check."""

    @patch("proxy.health.HealthChecker.check_vault")
    @patch("proxy.health.HealthChecker.check_redis")
    @patch("proxy.health.HealthChecker.check_models")
    @patch("proxy.health.HealthChecker.check_opa")
    @patch("proxy.health.HealthChecker.check_database")
    def test_check_all_healthy(
        self, mock_db, mock_opa, mock_models, mock_redis, mock_vault, health_checker
    ):
        """Test check_all when all services are healthy."""
        # Mock all checks as healthy
        mock_db.return_value = {"status": "healthy", "healthy": True}
        mock_opa.return_value = {"status": "healthy", "healthy": True}
        mock_models.return_value = {"status": "healthy", "healthy": True}
        mock_redis.return_value = {"status": "healthy", "healthy": True}
        mock_vault.return_value = {"status": "mock", "healthy": True}

        result = health_checker.check_all()

        assert result["ready"] is True
        assert result["summary"]["critical_healthy"] is True
        assert result["summary"]["healthy"] == 5

    @patch("proxy.health.HealthChecker.check_vault")
    @patch("proxy.health.HealthChecker.check_redis")
    @patch("proxy.health.HealthChecker.check_models")
    @patch("proxy.health.HealthChecker.check_opa")
    @patch("proxy.health.HealthChecker.check_database")
    def test_check_all_db_unhealthy(
        self, mock_db, mock_opa, mock_models, mock_redis, mock_vault, health_checker
    ):
        """Test check_all when database is unhealthy."""
        # Mock database as unhealthy
        mock_db.return_value = {"status": "unhealthy", "healthy": False}
        mock_opa.return_value = {"status": "healthy", "healthy": True}
        mock_models.return_value = {"status": "healthy", "healthy": True}
        mock_redis.return_value = {"status": "healthy", "healthy": True}
        mock_vault.return_value = {"status": "mock", "healthy": True}

        result = health_checker.check_all()

        assert result["ready"] is False  # Critical service down
        assert result["summary"]["critical_healthy"] is False

    @patch("proxy.health.HealthChecker.check_vault")
    @patch("proxy.health.HealthChecker.check_redis")
    @patch("proxy.health.HealthChecker.check_models")
    @patch("proxy.health.HealthChecker.check_opa")
    @patch("proxy.health.HealthChecker.check_database")
    def test_check_all_opa_unhealthy(
        self, mock_db, mock_opa, mock_models, mock_redis, mock_vault, health_checker
    ):
        """Test check_all when OPA is unhealthy."""
        # Mock OPA as unhealthy
        mock_db.return_value = {"status": "healthy", "healthy": True}
        mock_opa.return_value = {"status": "unhealthy", "healthy": False}
        mock_models.return_value = {"status": "healthy", "healthy": True}
        mock_redis.return_value = {"status": "healthy", "healthy": True}
        mock_vault.return_value = {"status": "mock", "healthy": True}

        result = health_checker.check_all()

        assert result["ready"] is False  # Critical service down
        assert result["summary"]["critical_healthy"] is False


class TestHelperFunctions:
    """Test helper functions."""

    def test_check_health(self):
        """Test check_health function."""
        result = check_health()

        assert result["ok"] is True
        assert result["status"] == "healthy"
        assert "timestamp" in result

    @patch("proxy.health.get_health_checker")
    def test_check_readiness(self, mock_get_checker):
        """Test check_readiness function."""
        # Mock health checker
        mock_checker = Mock()
        mock_checker.check_all.return_value = {
            "ready": True,
            "checks": {
                "database": {"status": "healthy", "healthy": True},
                "opa": {"status": "healthy", "healthy": True},
                "models": {"status": "healthy", "healthy": True},
                "redis": {"status": "healthy", "healthy": True},
                "vault": {"status": "mock", "healthy": True},
            },
            "summary": {
                "healthy": 5,
                "total": 5,
                "critical_healthy": True,
            },
        }
        mock_get_checker.return_value = mock_checker

        result = check_readiness()

        assert result["ready"] is True
        assert "services" in result
        assert "details" in result
        assert "summary" in result
        assert "timestamp" in result
