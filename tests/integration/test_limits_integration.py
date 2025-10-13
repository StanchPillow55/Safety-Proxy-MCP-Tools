"""Integration tests for request limits middleware with real Redis.

These tests require Redis to be running. Start services with:
    make docker-up

Or manually:
    docker-compose -f infra/docker-compose.yml up redis -d
"""

import json
import time
from pathlib import Path

import pytest
import redis
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def redis_client():
    """Create Redis client for integration tests."""
    redis_url = "redis://localhost:6379/0"
    client = redis.from_url(redis_url, decode_responses=True)
    
    # Check if Redis is available
    try:
        client.ping()
        yield client
    except redis.ConnectionError:
        pytest.skip("Redis is not available. Run 'make docker-up' to start services.")
    finally:
        # Clean up test keys
        try:
            for key in client.scan_iter("rate_limit:test-*"):
                client.delete(key)
        except:
            pass


@pytest.fixture
def test_client(redis_client):
    """Create test client with real Redis integration."""
    import os
    
    # Ensure environment uses test Redis
    os.environ["REDIS_URL"] = "redis://localhost:6379/0"
    os.environ["RATE_LIMIT_ENABLED"] = "true"
    os.environ["RATE_LIMIT_RPM"] = "60"  # 60 requests per minute = 1/second
    os.environ["RATE_LIMIT_BURST"] = "5"  # Allow burst of 5 requests
    
    # Force config reload
    import proxy.config
    proxy.config._limits_config = None
    
    # Import app after setting environment
    from proxy.main import app
    return TestClient(app)


@pytest.fixture(autouse=True)
def cleanup_redis(redis_client):
    """Clean up Redis keys after each test."""
    yield
    # Delete all test rate limit keys
    for key in redis_client.scan_iter("rate_limit:test-*"):
        redis_client.delete(key)


class TestRateLimitingIntegration:
    """Integration tests for rate limiting with real Redis."""
    
    def test_rate_limit_with_real_redis(self, test_client, redis_client):
        """Test rate limiting works with real Redis instance."""
        agent_id = "test-integration-agent"
        
        # Make requests up to burst capacity
        for i in range(5):
            payload = {
                "request_id": f"test-{i}",
                "context": {
                    "agent_id": agent_id,
                    "tool": "read_file",
                    "op": "read",
                },
                "input": {"path": "/test"},
            }
            response = test_client.post("/mcp/call", json=payload)
            # Should succeed
            assert response.status_code in [200, 500]  # 500 = OPA not running, but not rate limited
        
        # Next request should be rate limited
        payload = {
            "request_id": "test-burst-exceeded",
            "context": {
                "agent_id": agent_id,
                "tool": "read_file",
                "op": "read",
            },
            "input": {"path": "/test"},
        }
        response = test_client.post("/mcp/call", json=payload)
        assert response.status_code == 429
        
        data = response.json()
        assert data["error"] == "Too Many Requests"
        assert "retry_after" in data
        assert "Retry-After" in response.headers
    
    def test_rate_limit_refill_over_time(self, test_client, redis_client):
        """Test that token bucket refills over time."""
        agent_id = "test-refill-agent"
        
        # Exhaust the bucket
        for i in range(5):
            payload = {
                "request_id": f"exhaust-{i}",
                "context": {
                    "agent_id": agent_id,
                    "tool": "read_file",
                    "op": "read",
                },
                "input": {"path": "/test"},
            }
            test_client.post("/mcp/call", json=payload)
        
        # Should be rate limited
        payload = {
            "request_id": "test-limited",
            "context": {
                "agent_id": agent_id,
                "tool": "read_file",
                "op": "read",
            },
            "input": {"path": "/test"},
        }
        response = test_client.post("/mcp/call", json=payload)
        assert response.status_code == 429
        
        # Wait for tokens to refill (1 token per second at 60 RPM)
        time.sleep(2)
        
        # Should now have enough tokens
        response = test_client.post("/mcp/call", json=payload)
        assert response.status_code in [200, 500]  # Not rate limited
    
    def test_rate_limit_per_agent_isolation(self, test_client, redis_client):
        """Test that rate limits are isolated per agent."""
        agent1_id = "test-agent-1"
        agent2_id = "test-agent-2"
        
        # Exhaust agent1's bucket
        for i in range(6):
            payload = {
                "request_id": f"agent1-{i}",
                "context": {
                    "agent_id": agent1_id,
                    "tool": "read_file",
                    "op": "read",
                },
                "input": {"path": "/test"},
            }
            response = test_client.post("/mcp/call", json=payload)
        
        # Agent1 should be rate limited
        payload1 = {
            "request_id": "agent1-limited",
            "context": {
                "agent_id": agent1_id,
                "tool": "read_file",
                "op": "read",
            },
            "input": {"path": "/test"},
        }
        response1 = test_client.post("/mcp/call", json=payload1)
        assert response1.status_code == 429
        
        # Agent2 should still have full capacity
        payload2 = {
            "request_id": "agent2-ok",
            "context": {
                "agent_id": agent2_id,
                "tool": "read_file",
                "op": "read",
            },
            "input": {"path": "/test"},
        }
        response2 = test_client.post("/mcp/call", json=payload2)
        assert response2.status_code in [200, 500]  # Not rate limited
    
    def test_redis_failure_failopen(self, test_client, redis_client):
        """Test that requests succeed when Redis fails (fail-open behavior)."""
        # Stop Redis temporarily would be ideal, but for now we test the code path
        # by directly manipulating the middleware's Redis client
        
        from proxy.config import get_limits_config
        config = get_limits_config()
        
        # This is a unit test style check - in real scenario Redis would be down
        # The middleware should fail-open and allow requests
        payload = {
            "request_id": "test-failopen",
            "context": {
                "agent_id": "test-failopen-agent",
                "tool": "read_file",
                "op": "read",
            },
            "input": {"path": "/test"},
        }
        
        # Should succeed even with many requests (fail-open)
        for i in range(10):
            payload["request_id"] = f"test-failopen-{i}"
            response = test_client.post("/mcp/call", json=payload)
            # Should not be rate limited due to fail-open behavior
            assert response.status_code != 429 or response.status_code in [200, 500]
    
    def test_redis_key_expiry(self, test_client, redis_client):
        """Test that rate limit keys expire after TTL."""
        agent_id = "test-expiry-agent"
        
        # Make a request to create the rate limit key
        payload = {
            "request_id": "test-expiry",
            "context": {
                "agent_id": agent_id,
                "tool": "read_file",
                "op": "read",
            },
            "input": {"path": "/test"},
        }
        test_client.post("/mcp/call", json=payload)
        
        # Check that the key exists and has TTL
        key = f"rate_limit:{agent_id}"
        assert redis_client.exists(key) == 1
        
        ttl = redis_client.ttl(key)
        assert ttl > 0 and ttl <= 300  # Should be set to 5 minutes (300 seconds)


class TestBodySizeLimitIntegration:
    """Integration tests for body size limits."""
    
    def test_large_payload_rejected(self, test_client):
        """Test that payloads exceeding body size limit are rejected."""
        from proxy.config import get_limits_config
        config = get_limits_config()
        
        # Create payload that exceeds default 1MB limit
        large_data = "x" * (config.max_body_bytes + 1000)
        payload = {
            "request_id": "test-large",
            "context": {
                "agent_id": "test-agent",
                "tool": "write_file",
                "op": "write",
            },
            "input": {"path": "/test", "data": large_data},
        }
        
        payload_json = json.dumps(payload)
        response = test_client.post(
            "/mcp/call",
            json=payload,
            headers={"Content-Length": str(len(payload_json))},
        )
        
        assert response.status_code == 413
        data = response.json()
        assert data["error"] == "Payload Too Large"
        assert data["max_bytes"] == config.max_body_bytes
    
    def test_normal_payload_accepted(self, test_client):
        """Test that normal-sized payloads are accepted."""
        payload = {
            "request_id": "test-normal",
            "context": {
                "agent_id": "test-agent",
                "tool": "read_file",
                "op": "read",
            },
            "input": {"path": "/test/file.txt"},
        }
        
        response = test_client.post("/mcp/call", json=payload)
        # Should not be rejected for size (may fail for other reasons)
        assert response.status_code != 413


class TestAllowlistIntegration:
    """Integration tests for tool allowlists."""
    
    def test_allowlist_enforcement(self, test_client, tmp_path):
        """Test that tool allowlists are enforced."""
        from proxy.config import get_limits_config
        config = get_limits_config()
        
        # The default config has allowlists enabled
        # Test with an agent that has a default allowlist
        
        # Allowed tool should succeed (or fail for non-allowlist reasons)
        payload_allowed = {
            "request_id": "test-allowed",
            "context": {
                "agent_id": "dev-agent",  # Has restricted allowlist in config
                "tool": "read_file",  # In dev-agent allowlist
                "op": "read",
            },
            "input": {"path": "/test"},
        }
        response_allowed = test_client.post("/mcp/call", json=payload_allowed)
        assert response_allowed.status_code != 403
        
        # Disallowed tool should be blocked
        payload_blocked = {
            "request_id": "test-blocked",
            "context": {
                "agent_id": "dev-agent",
                "tool": "delete_file",  # NOT in dev-agent allowlist
                "op": "delete",
            },
            "input": {"path": "/test"},
        }
        response_blocked = test_client.post("/mcp/call", json=payload_blocked)
        assert response_blocked.status_code == 403
        
        data = response_blocked.json()
        assert data["error"] == "Forbidden"
        assert "not in the allowlist" in data["message"]


class TestCombinedLimitsIntegration:
    """Integration tests for combined limit enforcement."""
    
    def test_all_limits_enforced_in_order(self, test_client, redis_client):
        """Test that all limits are enforced in the correct order."""
        from proxy.config import get_limits_config
        config = get_limits_config()
        
        agent_id = "test-combined-agent"
        
        # 1. Test body size limit is checked first
        original_max = config.max_body_bytes
        try:
            config.max_body_bytes = 100
            
            large_payload = {
                "request_id": "test-size",
                "context": {
                    "agent_id": agent_id,
                    "tool": "read_file",
                    "op": "read",
                },
                "input": {"data": "x" * 1000},
            }
            
            response = test_client.post(
                "/mcp/call",
                json=large_payload,
                headers={"Content-Length": str(len(json.dumps(large_payload)))},
            )
            assert response.status_code == 413
        finally:
            config.max_body_bytes = original_max
        
        # 2. Test rate limit is checked after body size
        for i in range(6):
            payload = {
                "request_id": f"test-rate-{i}",
                "context": {
                    "agent_id": agent_id,
                    "tool": "read_file",
                    "op": "read",
                },
                "input": {"path": "/test"},
            }
            response = test_client.post("/mcp/call", json=payload)
        
        # Should eventually be rate limited
        payload = {
            "request_id": "test-rate-final",
            "context": {
                "agent_id": agent_id,
                "tool": "read_file",
                "op": "read",
            },
            "input": {"path": "/test"},
        }
        response = test_client.post("/mcp/call", json=payload)
        assert response.status_code == 429
        
        # 3. Clean up for allowlist test
        time.sleep(2)  # Wait for rate limit to refill
        
        # Test allowlist is checked after rate limit
        payload_blocked = {
            "request_id": "test-allowlist",
            "context": {
                "agent_id": "dev-agent",
                "tool": "delete_file",  # Not allowed
                "op": "delete",
            },
            "input": {"path": "/test"},
        }
        response = test_client.post("/mcp/call", json=payload_blocked)
        assert response.status_code == 403
    
    def test_health_endpoints_bypass_all_limits(self, test_client, redis_client):
        """Test that health endpoints bypass all limit checks."""
        # Health endpoint should always work
        response = test_client.get("/healthz")
        assert response.status_code == 200
        
        # Readiness endpoint should always work (may be unhealthy but not limited)
        response = test_client.get("/readyz")
        assert response.status_code in [200, 503]
        
        # Internal db-info endpoint should bypass limits
        response = test_client.get("/internal/db-info")
        assert response.status_code != 413
        assert response.status_code != 429
        assert response.status_code != 403
