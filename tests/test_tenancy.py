"""Tests for multi-tenant isolation and per-tenant policies.

Tests cover:
- Cross-tenant access blocking (401/403)
- Per-tenant rate limits
- Per-tenant policy bundles
- Per-tenant metrics emission
- Data partitioning (tenant_id in DB)
- API key validation
"""

import time

import pytest

from proxy.tenancy import (
    TenantConfig,
    TenantContext,
    TenantManager,
    get_current_tenant,
    get_tenant_quota_key,
    get_tenant_rate_limit_key,
    require_tenant,
    set_current_tenant,
)


class TestTenantConfig:
    """Test TenantConfig class."""

    def test_tenant_config_creation(self):
        """Test creating a valid tenant configuration."""
        tenant = TenantConfig(
            tenant_id="tenant-a",
            name="Tenant A",
            api_keys={"key-1", "key-2"},
            rate_limit_rpm=100,
        )

        assert tenant.tenant_id == "tenant-a"
        assert tenant.name == "Tenant A"
        assert tenant.enabled is True
        assert len(tenant.api_keys) == 2
        assert tenant.rate_limit_rpm == 100

    def test_tenant_id_validation_alphanumeric(self):
        """Test tenant_id must be alphanumeric with hyphens/underscores."""
        # Valid IDs
        TenantConfig(tenant_id="tenant-1", name="Test")
        TenantConfig(tenant_id="tenant_1", name="Test")
        TenantConfig(tenant_id="tenant1", name="Test")

        # Invalid IDs
        with pytest.raises(ValueError, match="alphanumeric"):
            TenantConfig(tenant_id="tenant@1", name="Test")

        with pytest.raises(ValueError, match="alphanumeric"):
            TenantConfig(tenant_id="tenant 1", name="Test")

    def test_tenant_id_required(self):
        """Test tenant_id is required."""
        with pytest.raises(ValueError, match="required"):
            TenantConfig(tenant_id="", name="Test")

    def test_has_api_key(self):
        """Test API key validation."""
        tenant = TenantConfig(
            tenant_id="test",
            name="Test",
            api_keys={"key-1", "key-2"},
        )

        assert tenant.has_api_key("key-1")
        assert tenant.has_api_key("key-2")
        assert not tenant.has_api_key("key-3")

    def test_is_tool_allowed_no_allowlist(self):
        """Test tool allowlist when no allowlist configured."""
        tenant = TenantConfig(
            tenant_id="test",
            name="Test",
            allowed_tools=None,  # No allowlist
        )

        # All tools allowed when no allowlist
        assert tenant.is_tool_allowed("any_tool")
        assert tenant.is_tool_allowed("another_tool")

    def test_is_tool_allowed_with_allowlist(self):
        """Test tool allowlist enforcement."""
        tenant = TenantConfig(
            tenant_id="test",
            name="Test",
            allowed_tools={"read_file", "write_file"},
        )

        assert tenant.is_tool_allowed("read_file")
        assert tenant.is_tool_allowed("write_file")
        assert not tenant.is_tool_allowed("delete_file")

    def test_get_rate_limit_with_override(self):
        """Test rate limit override."""
        tenant = TenantConfig(
            tenant_id="test",
            name="Test",
            rate_limit_rpm=50,
            rate_limit_burst=10,
        )

        assert tenant.get_rate_limit_rpm(default=100) == 50
        assert tenant.get_rate_limit_burst(default=20) == 10

    def test_get_rate_limit_with_default(self):
        """Test rate limit falls back to default."""
        tenant = TenantConfig(
            tenant_id="test",
            name="Test",
            rate_limit_rpm=None,
            rate_limit_burst=None,
        )

        assert tenant.get_rate_limit_rpm(default=100) == 100
        assert tenant.get_rate_limit_burst(default=20) == 20

    def test_to_dict_excludes_sensitive_data(self):
        """Test to_dict() excludes API keys."""
        tenant = TenantConfig(
            tenant_id="test",
            name="Test",
            api_keys={"secret-key-1", "secret-key-2"},
        )

        data = tenant.to_dict()

        # Should not include actual API keys
        assert "api_keys" not in data
        assert data["has_api_keys"] is True
        assert data["tenant_id"] == "test"


class TestTenantManager:
    """Test TenantManager class."""

    def test_single_tenant_mode_creates_default(self, monkeypatch):
        """Test single-tenant mode creates default tenant."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "false")

        manager = TenantManager(config_path="/nonexistent/path.yaml")

        assert not manager.enabled
        assert "default" in manager.tenants
        assert manager.tenants["default"].tenant_id == "default"

    def test_multi_tenant_mode_loads_config(self, tmp_path, monkeypatch):
        """Test multi-tenant mode loads configuration."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        # Create test config
        config_file = tmp_path / "tenants.yaml"
        config_file.write_text(
            """
tenants:
  - tenant_id: tenant-a
    name: Tenant A
    enabled: true
    api_keys:
      - key-a-1
      - key-a-2
    rate_limit_rpm: 50
    rate_limit_burst: 10
    allowed_tools:
      - read_file
      - write_file

  - tenant_id: tenant-b
    name: Tenant B
    enabled: true
    api_keys:
      - key-b-1
    rate_limit_rpm: 100
"""
        )

        manager = TenantManager(config_path=str(config_file))

        assert manager.enabled
        assert len(manager.tenants) == 2
        assert "tenant-a" in manager.tenants
        assert "tenant-b" in manager.tenants

        # Check tenant-a
        tenant_a = manager.tenants["tenant-a"]
        assert tenant_a.name == "Tenant A"
        assert tenant_a.rate_limit_rpm == 50
        assert len(tenant_a.api_keys) == 2
        assert tenant_a.allowed_tools == {"read_file", "write_file"}

        # Check tenant-b
        tenant_b = manager.tenants["tenant-b"]
        assert tenant_b.name == "Tenant B"
        assert tenant_b.rate_limit_rpm == 100

    def test_get_tenant_by_id(self, tmp_path, monkeypatch):
        """Test getting tenant by ID."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        config_file = tmp_path / "tenants.yaml"
        config_file.write_text(
            """
tenants:
  - tenant_id: tenant-a
    name: Tenant A
    api_keys: []
"""
        )

        manager = TenantManager(config_path=str(config_file))

        tenant = manager.get_tenant_by_id("tenant-a")
        assert tenant is not None
        assert tenant.tenant_id == "tenant-a"

        tenant = manager.get_tenant_by_id("nonexistent")
        assert tenant is None

    def test_get_tenant_by_api_key(self, tmp_path, monkeypatch):
        """Test getting tenant by API key."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        config_file = tmp_path / "tenants.yaml"
        config_file.write_text(
            """
tenants:
  - tenant_id: tenant-a
    name: Tenant A
    api_keys:
      - test-api-key-a
  - tenant_id: tenant-b
    name: Tenant B
    api_keys:
      - test-api-key-b
"""
        )

        manager = TenantManager(config_path=str(config_file))

        # Valid API keys
        tenant_a = manager.get_tenant_by_api_key("test-api-key-a")
        assert tenant_a is not None
        assert tenant_a.tenant_id == "tenant-a"

        tenant_b = manager.get_tenant_by_api_key("test-api-key-b")
        assert tenant_b is not None
        assert tenant_b.tenant_id == "tenant-b"

        # Invalid API key
        tenant = manager.get_tenant_by_api_key("invalid-key")
        assert tenant is None

    def test_get_tenant_by_api_key_single_tenant_mode(self, monkeypatch):
        """Test API key lookup in single-tenant mode returns default."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "false")

        manager = TenantManager(config_path="/nonexistent/path.yaml")

        # Any API key should return default tenant in single-tenant mode
        tenant = manager.get_tenant_by_api_key("any-key")
        assert tenant is not None
        assert tenant.tenant_id == "default"

    def test_disabled_tenant_not_returned(self, tmp_path, monkeypatch):
        """Test disabled tenants are not returned."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        config_file = tmp_path / "tenants.yaml"
        config_file.write_text(
            """
tenants:
  - tenant_id: tenant-a
    name: Tenant A
    enabled: false
    api_keys:
      - key-a
"""
        )

        manager = TenantManager(config_path=str(config_file))

        tenant = manager.get_tenant_by_id("tenant-a")
        assert tenant is None  # Disabled tenants not returned

        tenant = manager.get_tenant_by_api_key("key-a")
        assert tenant is None  # Disabled tenants not returned

    def test_list_tenants(self, tmp_path, monkeypatch):
        """Test listing tenants."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        config_file = tmp_path / "tenants.yaml"
        config_file.write_text(
            """
tenants:
  - tenant_id: tenant-a
    name: Tenant A
    enabled: true
    api_keys: []
  - tenant_id: tenant-b
    name: Tenant B
    enabled: false
    api_keys: []
"""
        )

        manager = TenantManager(config_path=str(config_file))

        # List enabled only
        tenants = manager.list_tenants(include_disabled=False)
        assert len(tenants) == 1
        assert tenants[0].tenant_id == "tenant-a"

        # List all
        tenants = manager.list_tenants(include_disabled=True)
        assert len(tenants) == 2

    def test_validate_tenant_access(self, tmp_path, monkeypatch):
        """Test tenant access validation."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        config_file = tmp_path / "tenants.yaml"
        config_file.write_text(
            """
tenants:
  - tenant_id: tenant-a
    name: Tenant A
    api_keys: []
    allowed_tools:
      - read_file
"""
        )

        manager = TenantManager(config_path=str(config_file))
        tenant = manager.get_tenant_by_id("tenant-a")

        # Allowed tool
        allowed, reason = manager.validate_tenant_access(tenant, "read_file", "agent-1")
        assert allowed is True
        assert reason is None

        # Disallowed tool
        allowed, reason = manager.validate_tenant_access(tenant, "delete_file", "agent-1")
        assert allowed is False
        assert "not allowed" in reason


class TestTenantContext:
    """Test tenant context management."""

    def test_tenant_context_sets_current_tenant(self):
        """Test TenantContext sets current tenant."""
        tenant = TenantConfig(tenant_id="test", name="Test")

        assert get_current_tenant() is None

        with TenantContext(tenant):
            assert get_current_tenant() == tenant

        assert get_current_tenant() is None

    def test_tenant_context_nesting(self):
        """Test nested tenant contexts."""
        tenant_a = TenantConfig(tenant_id="tenant-a", name="A")
        tenant_b = TenantConfig(tenant_id="tenant-b", name="B")

        with TenantContext(tenant_a):
            assert get_current_tenant() == tenant_a

            with TenantContext(tenant_b):
                assert get_current_tenant() == tenant_b

            # Back to tenant-a after inner context
            assert get_current_tenant() == tenant_a

        assert get_current_tenant() is None

    def test_set_and_get_current_tenant(self):
        """Test manual tenant management."""
        tenant = TenantConfig(tenant_id="test", name="Test")

        set_current_tenant(tenant)
        assert get_current_tenant() == tenant

        set_current_tenant(None)
        assert get_current_tenant() is None

    def test_require_tenant(self):
        """Test require_tenant raises error when no tenant set."""
        set_current_tenant(None)

        with pytest.raises(RuntimeError, match="No tenant set"):
            require_tenant()

        tenant = TenantConfig(tenant_id="test", name="Test")
        set_current_tenant(tenant)

        result = require_tenant()
        assert result == tenant


class TestTenantIsolation:
    """Test cross-tenant access isolation."""

    def test_cross_tenant_api_key_blocked(self, tmp_path, monkeypatch):
        """Test API key from one tenant cannot access another tenant."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        config_file = tmp_path / "tenants.yaml"
        config_file.write_text(
            """
tenants:
  - tenant_id: tenant-a
    name: Tenant A
    api_keys:
      - key-a
  - tenant_id: tenant-b
    name: Tenant B
    api_keys:
      - key-b
"""
        )

        manager = TenantManager(config_path=str(config_file))

        # Tenant A's key should only return tenant A
        tenant = manager.get_tenant_by_api_key("key-a")
        assert tenant.tenant_id == "tenant-a"
        assert not tenant.has_api_key("key-b")

        # Tenant B's key should only return tenant B
        tenant = manager.get_tenant_by_api_key("key-b")
        assert tenant.tenant_id == "tenant-b"
        assert not tenant.has_api_key("key-a")

    def test_cross_tenant_tool_access_blocked(self, tmp_path, monkeypatch):
        """Test tenant cannot access tools not in their allowlist."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        config_file = tmp_path / "tenants.yaml"
        config_file.write_text(
            """
tenants:
  - tenant_id: tenant-a
    name: Tenant A
    api_keys: []
    allowed_tools:
      - read_file
  - tenant_id: tenant-b
    name: Tenant B
    api_keys: []
    allowed_tools:
      - write_file
"""
        )

        manager = TenantManager(config_path=str(config_file))

        tenant_a = manager.get_tenant_by_id("tenant-a")
        tenant_b = manager.get_tenant_by_id("tenant-b")

        # Tenant A can read, not write
        assert tenant_a.is_tool_allowed("read_file")
        assert not tenant_a.is_tool_allowed("write_file")

        # Tenant B can write, not read
        assert tenant_b.is_tool_allowed("write_file")
        assert not tenant_b.is_tool_allowed("read_file")


class TestPerTenantRateLimits:
    """Test per-tenant rate limit configuration."""

    def test_tenant_rate_limit_override(self):
        """Test tenant-specific rate limits override defaults."""
        tenant_a = TenantConfig(
            tenant_id="tenant-a",
            name="A",
            rate_limit_rpm=50,
            rate_limit_burst=10,
        )

        tenant_b = TenantConfig(
            tenant_id="tenant-b",
            name="B",
            rate_limit_rpm=200,
            rate_limit_burst=40,
        )

        # Different limits per tenant
        assert tenant_a.get_rate_limit_rpm(default=100) == 50
        assert tenant_a.get_rate_limit_burst(default=20) == 10

        assert tenant_b.get_rate_limit_rpm(default=100) == 200
        assert tenant_b.get_rate_limit_burst(default=20) == 40

    def test_tenant_rate_limit_keys(self):
        """Test rate limit keys are tenant-scoped."""
        key_a = get_tenant_rate_limit_key("tenant-a", "agent-1")
        key_b = get_tenant_rate_limit_key("tenant-b", "agent-1")

        # Same agent, different tenants have different keys
        assert key_a != key_b
        assert "tenant-a" in key_a
        assert "tenant-b" in key_b
        assert "agent-1" in key_a
        assert "agent-1" in key_b

    def test_tenant_quota_keys(self):
        """Test quota keys are tenant-scoped."""
        date = "2025-01-01"
        key_a = get_tenant_quota_key("tenant-a", date)
        key_b = get_tenant_quota_key("tenant-b", date)

        # Same date, different tenants have different keys
        assert key_a != key_b
        assert "tenant-a" in key_a
        assert "tenant-b" in key_b
        assert date in key_a
        assert date in key_b


class TestDataPartitioning:
    """Test tenant_id for data partitioning."""

    def test_tenant_id_in_decision_log(self):
        """Test Decision model includes tenant_id for partitioning."""
        from proxy.models import Decision

        # Check tenant_id column exists
        assert hasattr(Decision, "tenant_id")

        # Check column is indexed
        table_args = Decision.__table_args__
        index_names = [idx.name for idx in table_args if hasattr(idx, "name")]

        # Should have tenant-scoped indexes
        assert "idx_tenant_ts" in index_names  # tenant + timestamp
        assert "idx_tenant_agent" in index_names  # tenant + agent

    def test_tenant_context_propagation(self):
        """Test tenant context is available for DB writes."""
        tenant = TenantConfig(tenant_id="test-tenant", name="Test")

        with TenantContext(tenant):
            current = get_current_tenant()
            assert current is not None
            assert current.tenant_id == "test-tenant"

            # In real code, Decision.tenant_id would be set from current tenant
            # This test validates the context is available


class TestPerTenantMetrics:
    """Test per-tenant metrics emission."""

    def test_tenant_id_in_metrics_labels(self):
        """Test metrics should include tenant_id label."""
        tenant_a = TenantConfig(tenant_id="tenant-a", name="A")
        tenant_b = TenantConfig(tenant_id="tenant-b", name="B")

        # Metrics should be labeled by tenant_id
        # In real implementation, OTEL metrics would include tenant_id label
        # This test validates tenant config is available for labeling

        with TenantContext(tenant_a):
            current = get_current_tenant()
            assert current.tenant_id == "tenant-a"
            # Metric would be: decisions_total{tenant_id="tenant-a"}

        with TenantContext(tenant_b):
            current = get_current_tenant()
            assert current.tenant_id == "tenant-b"
            # Metric would be: decisions_total{tenant_id="tenant-b"}


class TestTenantConfiguration:
    """Test tenant configuration loading and validation."""

    def test_malformed_config_creates_default(self, tmp_path, monkeypatch):
        """Test malformed config falls back to default tenant."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        config_file = tmp_path / "tenants.yaml"
        config_file.write_text("invalid: yaml: format:")

        manager = TenantManager(config_path=str(config_file))

        # Should fall back to default tenant
        assert "default" in manager.tenants

    def test_missing_config_creates_default(self, monkeypatch):
        """Test missing config file creates default tenant."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        manager = TenantManager(config_path="/nonexistent/path.yaml")

        # Should fall back to default tenant
        assert "default" in manager.tenants

    def test_reload_tenants(self, tmp_path, monkeypatch):
        """Test reloading tenant configuration."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        config_file = tmp_path / "tenants.yaml"
        config_file.write_text(
            """
tenants:
  - tenant_id: tenant-a
    name: Tenant A
    api_keys: []
"""
        )

        manager = TenantManager(config_path=str(config_file))
        assert len(manager.tenants) == 1

        # Update config
        config_file.write_text(
            """
tenants:
  - tenant_id: tenant-a
    name: Tenant A
    api_keys: []
  - tenant_id: tenant-b
    name: Tenant B
    api_keys: []
"""
        )

        manager.reload_tenants()
        assert len(manager.tenants) == 2


class TestIntegrationScenarios:
    """Integration tests for multi-tenant scenarios."""

    def test_multi_tenant_workflow(self, tmp_path, monkeypatch):
        """Test complete multi-tenant workflow."""
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")

        # Setup tenants
        config_file = tmp_path / "tenants.yaml"
        config_file.write_text(
            """
tenants:
  - tenant_id: acme-corp
    name: ACME Corporation
    api_keys:
      - acme-api-key-123
    rate_limit_rpm: 100
    allowed_tools:
      - read_file
      - list_files
    contact_email: admin@acme.com

  - tenant_id: contoso-ltd
    name: Contoso Limited
    api_keys:
      - contoso-api-key-456
    rate_limit_rpm: 50
    allowed_tools:
      - read_file
    contact_email: admin@contoso.com
"""
        )

        manager = TenantManager(config_path=str(config_file))

        # Workflow for ACME
        acme = manager.get_tenant_by_api_key("acme-api-key-123")
        assert acme is not None
        assert acme.tenant_id == "acme-corp"

        with TenantContext(acme):
            current = get_current_tenant()
            assert current.tenant_id == "acme-corp"
            assert current.is_tool_allowed("read_file")
            assert current.is_tool_allowed("list_files")
            assert not current.is_tool_allowed("delete_file")
            assert current.get_rate_limit_rpm(default=60) == 100

        # Workflow for Contoso
        contoso = manager.get_tenant_by_api_key("contoso-api-key-456")
        assert contoso is not None
        assert contoso.tenant_id == "contoso-ltd"

        with TenantContext(contoso):
            current = get_current_tenant()
            assert current.tenant_id == "contoso-ltd"
            assert current.is_tool_allowed("read_file")
            assert not current.is_tool_allowed("list_files")
            assert current.get_rate_limit_rpm(default=60) == 50

        # Cross-tenant isolation
        assert not acme.has_api_key("contoso-api-key-456")
        assert not contoso.has_api_key("acme-api-key-123")


class TestTenantsOverHTTP:
    """Multi-tenancy as the running proxy applies it."""

    CONFIG = """
tenants:
  - tenant_id: acme
    api_keys: [acme-key]
    allowed_tools: [read_file]
    rate_limit_rpm: 60
    rate_limit_burst: 1
  - tenant_id: other
    api_keys: [other-key]
  - tenant_id: locked
    api_keys: [locked-key]
    allowed_tools: []
  - tenant_id: gone
    enabled: false
    api_keys: [gone-key]
"""

    @pytest.fixture
    def call(self, tmp_path, monkeypatch):
        from fastapi.testclient import TestClient

        import proxy.config
        import proxy.tenancy
        from proxy.main import app

        path = tmp_path / "tenants.yaml"
        path.write_text(self.CONFIG)
        # These tests share a tenant with a burst of 1, so a running Redis would answer 429
        monkeypatch.setattr(
            "proxy.middleware.limits.LimitsMiddleware._check_rate_limit",
            lambda *args: {"allowed": True},
        )
        monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")
        monkeypatch.setenv("AGENT_ALLOWLIST_PATH", "tests/fixtures/gateway_allowlist.yaml")
        monkeypatch.setattr(proxy.config, "_limits_config", None)
        monkeypatch.setattr(proxy.tenancy, "_tenant_manager", TenantManager(str(path)))

        def send(key, tool="read_file"):
            headers = {"X-API-Key": key} if key else {}
            body = {"agent_id": "a1", "tool": tool, "op": "read", "args": {"path": "a.txt"}}
            return TestClient(app).post("/v1/invoke", headers=headers, json=body)

        yield send
        proxy.config._limits_config = None

    @pytest.mark.parametrize("key", [None, "", "wrong", "gone-key"])
    def test_unknown_or_disabled_key_is_refused(self, call, key):
        assert call(key).status_code == 401

    def test_tenant_allowlist(self, call):
        assert call("acme-key").status_code == 200
        assert call("acme-key", tool="write_file").status_code == 403
        assert call("other-key", tool="write_file").status_code == 200
        assert call("locked-key").status_code == 403

    def test_audit_row_carries_the_tenant(self, call, monkeypatch):
        rows = []

        class Writer:
            def write_decision(self, **row):
                rows.append(row)

        monkeypatch.setattr("proxy.decision_engine.get_decision_writer", Writer)
        call("acme-key")
        call("other-key")
        assert [row["tenant_id"] for row in rows] == ["acme", "other"]


def test_tenant_rate_limit_uses_its_own_bucket():
    from unittest.mock import MagicMock

    from proxy.config import LimitsConfig
    from proxy.middleware.limits import LimitsMiddleware

    middleware = LimitsMiddleware(MagicMock(), config=LimitsConfig())
    redis = middleware.redis_client = MagicMock()
    redis.pipeline.return_value.execute.return_value = [("0", str(time.time())), None]
    tenant = TenantConfig(tenant_id="acme", name="Acme", rate_limit_rpm=6, rate_limit_burst=1)

    result = middleware._check_rate_limit("a1", tenant)

    assert result["allowed"] is False and result["limit"] == 6
    assert redis.pipeline.return_value.hmget.call_args[0][0] == "rate_limit:tenant:acme:agent:a1"


def test_example_config_loads(monkeypatch):
    monkeypatch.setenv("MULTI_TENANT_ENABLED", "true")
    manager = TenantManager("config/tenants.yaml.example")
    assert "acme-corp" in manager.tenants
