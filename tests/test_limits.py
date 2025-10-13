"""Tests for request limits, rate limiting, and tool allowlists.

Tests cover:
- Body size limits (413 Payload Too Large)
- Per-agent rate limiting with Redis token bucket (429 Too Many Requests)
- Tool allowlist enforcement (403 Forbidden)
"""

import json
import time
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

from proxy.config import LimitsConfig
from proxy.main import app


@pytest.fixture
def client():
    """Create test client for FastAPI app."""
    return TestClient(app)


@pytest.fixture
def mock_redis():
    """Mock Redis client for rate limiting tests."""
    mock = Mock()
    mock.ping.return_value = True
    mock.pipeline.return_value = mock
    mock.hmget.return_value = [None, None]
    mock.hmset.return_value = True
    mock.expire.return_value = True
    mock.execute.return_value = [[None, None], True]
    return mock


class TestBodySizeLimit:
    """Test body size limit enforcement (413 Payload Too Large)."""

    def test_body_size_within_limit(self, client):
        """Test request with body size within limit is allowed."""
        payload = {
            "request_id": "test-1",
            "context": {"agent_id": "test-agent", "tool": "read_file", "op": "read"},
            "input": {"path": "/test/file.txt"},
        }

        # This should succeed (body is small)
        response = client.post("/mcp/call", json=payload)
        # May fail for other reasons, but not 413
        assert response.status_code != 413

    def test_body_size_exceeds_limit(self, client, monkeypatch):
        """Test request with body size exceeding limit returns 413."""
        # Set very small limit
        monkeypatch.setenv("MAX_BODY_BYTES", "100")

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        # Create large payload
        payload = {
            "request_id": "test-2",
            "context": {"agent_id": "test-agent", "tool": "read_file", "op": "read"},
            "input": {"data": "x" * 1000},  # Large data to exceed 100 bytes
        }

        response = client.post(
            "/mcp/call",
            json=payload,
            headers={"Content-Length": str(len(json.dumps(payload)))},
        )

        assert response.status_code == 413
        data = response.json()
        assert data["error"] == "Payload Too Large"
        assert "max_bytes" in data
        assert "actual_bytes" in data

    def test_body_size_check_uses_content_length(self, client, monkeypatch):
        """Test body size check uses Content-Length header."""
        monkeypatch.setenv("MAX_BODY_BYTES", "500")

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        payload = {
            "request_id": "test-3",
            "context": {"agent_id": "test-agent", "tool": "read_file", "op": "read"},
            "input": {"data": "test"},
        }

        # Fake a large Content-Length header
        response = client.post(
            "/mcp/call", json=payload, headers={"Content-Length": "10000"}
        )

        assert response.status_code == 413
        data = response.json()
        assert data["actual_bytes"] == 10000


class TestRateLimiting:
    """Test per-agent rate limiting with Redis token bucket (429 Too Many Requests)."""

    @patch("redis.from_url")
    def test_rate_limit_allows_initial_requests(self, mock_redis_from_url, client, monkeypatch):
        """Test rate limiter allows requests within limit."""
        # Configure low rate limit for testing
        monkeypatch.setenv("RATE_LIMIT_RPM", "10")
        monkeypatch.setenv("RATE_LIMIT_BURST", "5")

        mock_redis = Mock()
        mock_redis.ping.return_value = True
        mock_redis_from_url.return_value = mock_redis

        # Mock token bucket with plenty of tokens
        mock_pipeline = Mock()
        mock_pipeline.hmget.return_value = mock_pipeline
        mock_pipeline.expire.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [["5.0", str(time.time())], True]
        mock_redis.pipeline.return_value = mock_pipeline
        mock_redis.hmset.return_value = True
        mock_redis.expire.return_value = True

        # Force config and middleware reload
        import proxy.config

        proxy.config._limits_config = None

        payload = {
            "request_id": "test-rate-1",
            "context": {"agent_id": "test-agent", "tool": "read_file", "op": "read"},
            "input": {"path": "/test"},
        }

        response = client.post("/mcp/call", json=payload)
        # Should not be rate limited
        assert response.status_code != 429

    @patch("redis.from_url")
    def test_rate_limit_blocks_excess_requests(self, mock_redis_from_url, client, monkeypatch):
        """Test rate limiter blocks requests exceeding limit."""
        monkeypatch.setenv("RATE_LIMIT_RPM", "10")
        monkeypatch.setenv("RATE_LIMIT_BURST", "5")

        mock_redis = Mock()
        mock_redis.ping.return_value = True
        mock_redis_from_url.return_value = mock_redis

        # Mock token bucket with insufficient tokens
        mock_pipeline = Mock()
        mock_pipeline.hmget.return_value = mock_pipeline
        mock_pipeline.expire.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [["0.5", str(time.time())], True]
        mock_redis.pipeline.return_value = mock_pipeline

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        payload = {
            "request_id": "test-rate-2",
            "context": {
                "agent_id": "rate-limited-agent",
                "tool": "read_file",
                "op": "read",
            },
            "input": {"path": "/test"},
        }

        response = client.post("/mcp/call", json=payload)

        assert response.status_code == 429
        data = response.json()
        assert data["error"] == "Too Many Requests"
        assert "retry_after" in data
        assert "limit" in data
        assert "Retry-After" in response.headers

    @patch("redis.from_url")
    def test_rate_limit_per_agent(self, mock_redis_from_url, client, monkeypatch):
        """Test rate limiting is per-agent (different agents have separate buckets)."""
        monkeypatch.setenv("RATE_LIMIT_RPM", "10")
        monkeypatch.setenv("RATE_LIMIT_BURST", "5")

        mock_redis = Mock()
        mock_redis.ping.return_value = True
        mock_redis_from_url.return_value = mock_redis

        # Both agents have full buckets
        mock_pipeline = Mock()
        mock_pipeline.hmget.return_value = mock_pipeline
        mock_pipeline.expire.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [["5.0", str(time.time())], True]
        mock_redis.pipeline.return_value = mock_pipeline
        mock_redis.hmset.return_value = True
        mock_redis.expire.return_value = True

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        # Agent 1 makes request
        payload1 = {
            "request_id": "test-1",
            "context": {"agent_id": "agent-1", "tool": "read_file", "op": "read"},
            "input": {"path": "/test"},
        }
        response1 = client.post("/mcp/call", json=payload1)

        # Agent 2 makes request
        payload2 = {
            "request_id": "test-2",
            "context": {"agent_id": "agent-2", "tool": "read_file", "op": "read"},
            "input": {"path": "/test"},
        }
        response2 = client.post("/mcp/call", json=payload2)

        # Both should succeed (separate buckets)
        assert response1.status_code != 429
        assert response2.status_code != 429

    def test_rate_limit_disabled(self, client, monkeypatch):
        """Test rate limiting can be disabled."""
        monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        payload = {
            "request_id": "test-disabled",
            "context": {"agent_id": "any-agent", "tool": "read_file", "op": "read"},
            "input": {"path": "/test"},
        }

        response = client.post("/mcp/call", json=payload)
        # Should never be rate limited
        assert response.status_code != 429


class TestToolAllowlists:
    """Test tool allowlist enforcement per agent (403 Forbidden)."""

    def test_allowed_tool_succeeds(self, client, tmp_path, monkeypatch):
        """Test request with allowed tool is permitted."""
        # Create allowlist config
        allowlist_file = tmp_path / "allowlist.yaml"
        allowlist_file.write_text(
            """
agents:
  - agent_id: test-agent
    allowed_tools:
      - read_file
      - list_files
"""
        )

        monkeypatch.setenv("AGENT_ALLOWLIST_PATH", str(allowlist_file))
        monkeypatch.setenv("ALLOWLIST_ENABLED", "true")

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        payload = {
            "request_id": "test-allowed",
            "context": {"agent_id": "test-agent", "tool": "read_file", "op": "read"},
            "input": {"path": "/test"},
        }

        response = client.post("/mcp/call", json=payload)
        # Should not be blocked by allowlist
        assert response.status_code != 403

    def test_disallowed_tool_blocked(self, client, tmp_path, monkeypatch):
        """Test request with disallowed tool returns 403."""
        # Create allowlist config
        allowlist_file = tmp_path / "allowlist.yaml"
        allowlist_file.write_text(
            """
agents:
  - agent_id: restricted-agent
    allowed_tools:
      - read_file
      - list_files
"""
        )

        monkeypatch.setenv("AGENT_ALLOWLIST_PATH", str(allowlist_file))
        monkeypatch.setenv("ALLOWLIST_ENABLED", "true")

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        payload = {
            "request_id": "test-disallowed",
            "context": {
                "agent_id": "restricted-agent",
                "tool": "delete_file",  # Not in allowlist
                "op": "delete",
            },
            "input": {"path": "/important"},
        }

        response = client.post("/mcp/call", json=payload)

        assert response.status_code == 403
        data = response.json()
        assert data["error"] == "Forbidden"
        assert "not in the allowlist" in data["message"]
        assert data["agent_id"] == "restricted-agent"
        assert data["tool"] == "delete_file"

    def test_agent_without_allowlist_allowed(self, client, tmp_path, monkeypatch):
        """Test agent without specific allowlist uses default or allows all."""
        # Create allowlist with only specific agents
        allowlist_file = tmp_path / "allowlist.yaml"
        allowlist_file.write_text(
            """
agents:
  - agent_id: restricted-agent
    allowed_tools:
      - read_file
"""
        )

        monkeypatch.setenv("AGENT_ALLOWLIST_PATH", str(allowlist_file))
        monkeypatch.setenv("ALLOWLIST_ENABLED", "true")

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        payload = {
            "request_id": "test-unlisted",
            "context": {
                "agent_id": "unlisted-agent",  # Not in config
                "tool": "any_tool",
                "op": "execute",
            },
            "input": {},
        }

        response = client.post("/mcp/call", json=payload)
        # Should not be blocked (no allowlist for this agent)
        assert response.status_code != 403

    def test_allowlist_disabled(self, client, monkeypatch):
        """Test tool allowlists can be disabled."""
        monkeypatch.setenv("ALLOWLIST_ENABLED", "false")

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        payload = {
            "request_id": "test-disabled",
            "context": {"agent_id": "any-agent", "tool": "any_tool", "op": "execute"},
            "input": {},
        }

        response = client.post("/mcp/call", json=payload)
        # Should never be blocked by allowlist
        assert response.status_code != 403

    def test_default_allowlist(self, client, tmp_path, monkeypatch):
        """Test default allowlist applies to agents without specific config."""
        allowlist_file = tmp_path / "allowlist.yaml"
        allowlist_file.write_text(
            """
agents:
  - agent_id: default
    allowed_tools:
      - read_file
      - list_files
  - agent_id: special-agent
    allowed_tools:
      - delete_file
"""
        )

        monkeypatch.setenv("AGENT_ALLOWLIST_PATH", str(allowlist_file))
        monkeypatch.setenv("ALLOWLIST_ENABLED", "true")

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        # Random agent should use default allowlist
        payload_allowed = {
            "request_id": "test-default-allowed",
            "context": {"agent_id": "random-agent", "tool": "read_file", "op": "read"},
            "input": {},
        }
        response_allowed = client.post("/mcp/call", json=payload_allowed)
        assert response_allowed.status_code != 403

        # Random agent should be blocked for non-default tools
        payload_blocked = {
            "request_id": "test-default-blocked",
            "context": {"agent_id": "random-agent", "tool": "delete_file", "op": "delete"},
            "input": {},
        }
        response_blocked = client.post("/mcp/call", json=payload_blocked)
        assert response_blocked.status_code == 403


class TestCombinedLimits:
    """Test interaction of multiple limits."""

    def test_body_size_checked_before_rate_limit(self, client, monkeypatch):
        """Test body size is checked before rate limiting."""
        monkeypatch.setenv("MAX_BODY_BYTES", "100")

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        # Create oversized payload
        payload = {
            "request_id": "test-order",
            "context": {"agent_id": "test-agent", "tool": "read_file", "op": "read"},
            "input": {"data": "x" * 1000},
        }

        response = client.post(
            "/mcp/call",
            json=payload,
            headers={"Content-Length": str(len(json.dumps(payload)))},
        )

        # Should get 413, not 429
        assert response.status_code == 413

    def test_health_endpoints_bypass_limits(self, client, monkeypatch):
        """Test health/readiness endpoints bypass all limits."""
        # Set very restrictive limits
        monkeypatch.setenv("MAX_BODY_BYTES", "1")
        monkeypatch.setenv("RATE_LIMIT_RPM", "1")

        # Force config reload
        import proxy.config

        proxy.config._limits_config = None

        # Health and readiness should always work
        health_response = client.get("/healthz")
        assert health_response.status_code == 200

        ready_response = client.get("/readyz")
        assert ready_response.status_code in [200, 503]  # May be unhealthy, but not limited


class TestConfiguration:
    """Test configuration loading and validation."""

    def test_limits_config_defaults(self):
        """Test LimitsConfig has sensible defaults."""
        import os

        # Clear env vars
        for var in [
            "MAX_BODY_BYTES",
            "RATE_LIMIT_RPM",
            "RATE_LIMIT_BURST",
            "ALLOWLIST_ENABLED",
        ]:
            os.environ.pop(var, None)

        config = LimitsConfig()

        assert config.max_body_bytes == 1048576  # 1MB
        assert config.rate_limit_rpm == 100
        assert config.rate_limit_burst == 20
        assert config.allowlist_enabled is True

    def test_config_reload_allowlists(self, tmp_path):
        """Test allowlists can be reloaded without restart."""
        import os

        allowlist_file = tmp_path / "allowlist.yaml"
        allowlist_file.write_text(
            """
agents:
  - agent_id: test-agent
    allowed_tools:
      - read_file
"""
        )

        os.environ["AGENT_ALLOWLIST_PATH"] = str(allowlist_file)
        config = LimitsConfig()

        # Initial load
        assert config.is_tool_allowed("test-agent", "read_file") is True
        assert config.is_tool_allowed("test-agent", "delete_file") is False

        # Update config file
        allowlist_file.write_text(
            """
agents:
  - agent_id: test-agent
    allowed_tools:
      - read_file
      - delete_file
"""
        )

        # Reload
        config.reload_allowlists()

        # Now delete_file should be allowed
        assert config.is_tool_allowed("test-agent", "delete_file") is True
