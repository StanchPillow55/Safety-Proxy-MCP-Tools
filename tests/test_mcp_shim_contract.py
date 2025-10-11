"""
Contract tests for MCP shim with immutability guarantees.

Tests cover:
- Fake proxy server for isolated testing
- 100% immutability verification (hash pre/post args)
- Header propagation (trace_id)
- Proxy response schema conformance
- No in-place mutation of envelopes
- Cumulative history tracking
"""
import pytest
import json
import hashlib
from typing import Dict, Any
from unittest.mock import Mock, patch

# Import Flask for fake proxy server
from flask import Flask, request, jsonify

# Import modules to test
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from langchain_shim import (
        LangChainShim,
        PolicyDenied,
        ImmutableEnvelope,
        compute_args_hash
    )
except ImportError:
    # Try alternative import
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "langchain_shim",
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "mcp-shim", "langchain_shim.py")
    )
    langchain_shim = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(langchain_shim)
    
    LangChainShim = langchain_shim.LangChainShim
    PolicyDenied = langchain_shim.PolicyDenied
    ImmutableEnvelope = langchain_shim.ImmutableEnvelope
    compute_args_hash = langchain_shim.compute_args_hash


class FakeProxyServer:
    """Fake Safety-Proxy server for contract testing."""
    
    def __init__(self):
        self.app = Flask(__name__)
        self.call_history = []
        self.allow_all = True
        self.deny_rules = []
        
        # Register routes
        @self.app.route("/mcp/call", methods=["POST"])
        def mcp_call():
            # Record call
            payload = request.json
            headers = dict(request.headers)
            
            self.call_history.append({
                "payload": payload,
                "headers": headers
            })
            
            # Generate trace_id
            trace_id = f"trace-{len(self.call_history)}"
            
            # Check if should deny
            if not self.allow_all:
                return jsonify({
                    "allow": False,
                    "rationale": ["Policy denied"],
                    "rules_hit": self.deny_rules,
                    "risk": 0.9,
                    "trace_id": trace_id
                }), 403
            
            # Allow response
            response = jsonify({
                "allow": True,
                "rationale": [],
                "rules_hit": [],
                "risk": 0.1,
                "trace_id": trace_id
            })
            
            response.headers["X-Trace-ID"] = trace_id
            
            return response, 200
    
    def set_deny_mode(self, rules=None):
        """Set proxy to deny mode."""
        self.allow_all = False
        self.deny_rules = rules or ["test_deny_rule"]
    
    def set_allow_mode(self):
        """Set proxy to allow mode."""
        self.allow_all = True
        self.deny_rules = []
    
    def get_calls(self):
        """Get recorded calls."""
        return self.call_history
    
    def clear_history(self):
        """Clear call history."""
        self.call_history = []


@pytest.fixture
def fake_proxy():
    """Fixture providing a fake proxy server."""
    server = FakeProxyServer()
    server.app.testing = True
    return server


@pytest.fixture
def fake_proxy_client(fake_proxy):
    """Fixture providing a test client for fake proxy."""
    return fake_proxy.app.test_client()


class TestImmutability:
    """Test 100% immutability guarantees."""
    
    def test_compute_args_hash_stable(self):
        """Test that args hash is stable across calls."""
        args = {"path": "/tmp/test.txt", "mode": "read"}
        
        hash1 = compute_args_hash(args)
        hash2 = compute_args_hash(args)
        
        assert hash1 == hash2
        assert len(hash1) == 64  # SHA256 hex
    
    def test_compute_args_hash_order_independent(self):
        """Test that hash is order-independent."""
        args1 = {"a": 1, "b": 2, "c": 3}
        args2 = {"c": 3, "a": 1, "b": 2}
        
        hash1 = compute_args_hash(args1)
        hash2 = compute_args_hash(args2)
        
        assert hash1 == hash2
    
    def test_compute_args_hash_detects_mutation(self):
        """Test that hash changes if args are mutated."""
        args = {"path": "/tmp/test.txt"}
        
        hash_before = compute_args_hash(args)
        args["path"] = "/tmp/modified.txt"
        hash_after = compute_args_hash(args)
        
        assert hash_before != hash_after
    
    def test_envelope_args_deep_copied(self):
        """Test that envelope deep copies args."""
        original_args = {"path": "/tmp/test.txt", "nested": {"key": "value"}}
        
        envelope = ImmutableEnvelope(
            tool="test_tool",
            operation="read",
            args=original_args,
            agent_id="test_agent"
        )
        
        # Mutate original
        original_args["path"] = "/tmp/mutated.txt"
        original_args["nested"]["key"] = "mutated"
        
        # Envelope should be unaffected
        envelope_args = envelope.args
        assert envelope_args["path"] == "/tmp/test.txt"
        assert envelope_args["nested"]["key"] == "value"
    
    def test_envelope_args_property_returns_copy(self):
        """Test that envelope.args returns a copy, not reference."""
        envelope = ImmutableEnvelope(
            tool="test_tool",
            operation="read",
            args={"path": "/tmp/test.txt"},
            agent_id="test_agent"
        )
        
        # Get args twice
        args1 = envelope.args
        args2 = envelope.args
        
        # Mutate first copy
        args1["path"] = "/tmp/mutated.txt"
        
        # Second copy should be unaffected
        assert args2["path"] == "/tmp/test.txt"
        
        # Original envelope should be unaffected
        assert envelope.verify_immutability()
    
    def test_envelope_verify_immutability(self):
        """Test envelope immutability verification."""
        envelope = ImmutableEnvelope(
            tool="test_tool",
            operation="read",
            args={"path": "/tmp/test.txt"},
            agent_id="test_agent"
        )
        
        # Should verify as immutable
        assert envelope.verify_immutability()
        
        # Even after getting args multiple times
        _ = envelope.args
        _ = envelope.args
        assert envelope.verify_immutability()
    
    def test_envelope_history_immutable(self):
        """Test that history is immutable."""
        original_history = [{"event": "test"}]
        
        envelope = ImmutableEnvelope(
            tool="test_tool",
            operation="read",
            args={"path": "/tmp/test.txt"},
            agent_id="test_agent",
            history=original_history
        )
        
        # Mutate original history
        original_history.append({"event": "mutated"})
        
        # Envelope history should be unaffected
        envelope_history = envelope.history
        assert len(envelope_history) == 1
        assert envelope_history[0]["event"] == "test"
    
    def test_no_in_place_mutation_during_proxy_call(self):
        """Test that args are not mutated during proxy call."""
        # Mock httpx.Client.post to simulate proxy call
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "allow": True,
            "rationale": [],
            "rules_hit": [],
            "risk": 0.1
        }
        mock_response.headers = {"X-Trace-ID": "test-trace"}
        
        with patch("httpx.Client.post", return_value=mock_response):
            shim = LangChainShim()
            
            # Create tool with mutable args
            tool_args = {"path": "/tmp/test.txt", "data": [1, 2, 3]}
            pre_hash = compute_args_hash(tool_args)
            
            # Create envelope
            envelope = ImmutableEnvelope(
                tool="test_tool",
                operation="read",
                args=tool_args,
                agent_id="test_agent"
            )
            
            # Call proxy
            result = shim._call_proxy(envelope)
            
            # Verify args unchanged
            post_hash = compute_args_hash(tool_args)
            assert pre_hash == post_hash
            
            # Verify envelope still immutable
            assert envelope.verify_immutability()
            
            shim.close()


class TestProxiedTool:
    """Test proxied_tool wrapper functionality."""
    
    def test_proxied_tool_calls_proxy_before_tool(self):
        """Test that proxy is called before actual tool."""
        tool_called = False
        
        def test_tool(path: str) -> str:
            nonlocal tool_called
            tool_called = True
            return f"Tool executed: {path}"
        
        # Mock proxy to allow
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "allow": True,
            "rationale": [],
            "rules_hit": [],
            "risk": 0.1
        }
        mock_response.headers = {}
        
        with patch("httpx.Client.post", return_value=mock_response) as mock_post:
            shim = LangChainShim()
            wrapped_tool = shim.proxied_tool(test_tool, "test_tool", "read")
            
            result = wrapped_tool(path="/tmp/test.txt")
            
            # Verify proxy was called
            assert mock_post.called
            
            # Verify tool was executed
            assert tool_called
            assert result == "Tool executed: /tmp/test.txt"
            
            shim.close()
    
    def test_proxied_tool_raises_policy_denied(self):
        """Test that PolicyDenied is raised on deny."""
        def test_tool(path: str) -> str:
            return f"Tool executed: {path}"
        
        # Mock proxy to deny
        mock_response = Mock()
        mock_response.status_code = 403
        mock_response.json.return_value = {
            "allow": False,
            "rationale": ["Path is dangerous"],
            "rules_hit": ["DSL:critical_path"],
            "risk": 0.95
        }
        mock_response.headers = {"X-Trace-ID": "deny-trace"}
        
        with patch("httpx.Client.post", return_value=mock_response):
            shim = LangChainShim()
            wrapped_tool = shim.proxied_tool(test_tool, "test_tool", "delete")
            
            with pytest.raises(PolicyDenied) as exc_info:
                wrapped_tool(path="/etc/passwd")
            
            # Verify exception details
            exc = exc_info.value
            assert exc.tool == "test_tool"
            assert exc.operation == "delete"
            assert "Path is dangerous" in exc.rationale
            assert "DSL:critical_path" in exc.rules_hit
            assert exc.risk_score == 0.95
            assert exc.trace_id == "deny-trace"
            
            shim.close()
    
    def test_proxied_tool_100_percent_immutability(self):
        """Test 100% immutability guarantee throughout tool call."""
        def test_tool(path: str, data: list) -> str:
            # Tool should not mutate args
            return f"Processed {path}"
        
        # Mock proxy to allow
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "allow": True,
            "rationale": [],
            "rules_hit": [],
            "risk": 0.1
        }
        mock_response.headers = {}
        
        with patch("httpx.Client.post", return_value=mock_response):
            shim = LangChainShim()
            wrapped_tool = shim.proxied_tool(test_tool, "test_tool", "process")
            
            # Prepare args
            tool_args = {"path": "/tmp/test.txt", "data": [1, 2, 3]}
            pre_hash = compute_args_hash(tool_args)
            
            # Call wrapped tool
            result = wrapped_tool(**tool_args)
            
            # Verify args unchanged
            post_hash = compute_args_hash(tool_args)
            assert pre_hash == post_hash, "Args were mutated!"
            
            shim.close()


class TestCumulativeHistory:
    """Test cumulative history tracking."""
    
    def test_history_accumulated_across_calls(self):
        """Test that history accumulates across multiple calls."""
        def test_tool(path: str) -> str:
            return f"Processed {path}"
        
        # Mock proxy to always allow
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "allow": True,
            "rationale": [],
            "rules_hit": [],
            "risk": 0.1
        }
        mock_response.headers = {}
        
        with patch("httpx.Client.post", return_value=mock_response):
            shim = LangChainShim()
            wrapped_tool = shim.proxied_tool(test_tool, "test_tool", "process")
            
            # Make multiple calls
            wrapped_tool(path="/tmp/file1.txt")
            wrapped_tool(path="/tmp/file2.txt")
            wrapped_tool(path="/tmp/file3.txt")
            
            # Check history
            history = shim.get_history()
            assert len(history) == 3
            
            # Verify each entry
            assert history[0]["tool"] == "test_tool"
            assert history[0]["allowed"] is True
            assert "args_hash" in history[0]
            
            shim.close()
    
    def test_history_includes_denials(self):
        """Test that history includes denied calls."""
        def test_tool(path: str) -> str:
            return f"Processed {path}"
        
        # Mock proxy responses
        def mock_post_side_effect(*args, **kwargs):
            call_count = mock_post_side_effect.calls
            mock_post_side_effect.calls += 1
            
            mock_response = Mock()
            if call_count == 1:  # Second call gets denied
                mock_response.status_code = 403
                mock_response.json.return_value = {
                    "allow": False,
                    "rationale": ["Denied"],
                    "rules_hit": ["test_rule"],
                    "risk": 0.9
                }
                mock_response.headers = {}
            else:
                mock_response.status_code = 200
                mock_response.json.return_value = {
                    "allow": True,
                    "rationale": [],
                    "rules_hit": [],
                    "risk": 0.1
                }
                mock_response.headers = {}
            
            return mock_response
        
        mock_post_side_effect.calls = 0
        
        with patch("httpx.Client.post", side_effect=mock_post_side_effect):
            shim = LangChainShim()
            wrapped_tool = shim.proxied_tool(test_tool, "test_tool", "process")
            
            # First call succeeds
            wrapped_tool(path="/tmp/allowed.txt")
            
            # Second call denied
            try:
                wrapped_tool(path="/tmp/denied.txt")
            except PolicyDenied:
                pass  # Expected
            
            # Check history
            history = shim.get_history()
            assert len(history) == 2
            
            assert history[0]["allowed"] is True
            assert history[1]["allowed"] is False
            assert history[1]["rationale"] == ["Denied"]
            
            shim.close()
    
    def test_get_history_returns_copy(self):
        """Test that get_history returns a deep copy."""
        shim = LangChainShim()
        
        # Add manual history entry for testing
        shim._history.append({"test": "entry"})
        
        # Get history twice
        history1 = shim.get_history()
        history2 = shim.get_history()
        
        # Mutate first copy
        history1[0]["test"] = "mutated"
        
        # Second copy should be unaffected
        assert history2[0]["test"] == "entry"
        
        # Original history should be unaffected
        assert shim._history[0]["test"] == "entry"
        
        shim.close()


class TestHeaderPropagation:
    """Test trace_id and header propagation."""
    
    def test_trace_id_in_response_headers(self):
        """Test that trace_id is extracted from response headers."""
        # Mock response with trace_id
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "allow": True,
            "rationale": [],
            "rules_hit": [],
            "risk": 0.1
        }
        mock_response.headers = {"X-Trace-ID": "test-trace-12345"}
        
        with patch("httpx.Client.post", return_value=mock_response):
            shim = LangChainShim()
            
            envelope = ImmutableEnvelope(
                tool="test_tool",
                operation="read",
                args={"path": "/tmp/test.txt"},
                agent_id="test_agent"
            )
            
            result = shim._call_proxy(envelope)
            
            # Verify trace_id in result
            assert result["trace_id"] == "test-trace-12345"
            
            shim.close()
    
    def test_agent_id_in_request_headers(self):
        """Test that X-Agent-ID header is sent."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"allow": True}
        mock_response.headers = {}
        
        with patch("httpx.Client.post", return_value=mock_response) as mock_post:
            shim = LangChainShim(agent_id="custom-agent-123")
            
            envelope = ImmutableEnvelope(
                tool="test_tool",
                operation="read",
                args={"path": "/tmp/test.txt"},
                agent_id="custom-agent-123"
            )
            
            shim._call_proxy(envelope)
            
            # Verify headers in call
            call_kwargs = mock_post.call_args[1]
            assert "headers" in call_kwargs
            assert call_kwargs["headers"]["X-Agent-ID"] == "custom-agent-123"
            
            shim.close()


class TestSchemaConformance:
    """Test proxy response schema conformance."""
    
    def test_mcp_payload_schema(self):
        """Test that envelope produces correct MCP payload schema."""
        envelope = ImmutableEnvelope(
            tool="read_file",
            operation="read",
            args={"path": "/tmp/test.txt", "mode": "r"},
            agent_id="test_agent",
            user_ctx={"role": "admin"},
            history=[{"event": "previous_call"}]
        )
        
        payload = envelope.to_mcp_payload()
        
        # Verify schema structure
        assert "context" in payload
        assert "input" in payload
        assert "history" in payload
        
        # Verify context fields
        assert payload["context"]["agent_id"] == "test_agent"
        assert payload["context"]["tool"] == "read_file"
        assert payload["context"]["op"] == "read"
        assert "ts" in payload["context"]
        assert payload["context"]["user_ctx"] == {"role": "admin"}
        
        # Verify input
        assert payload["input"] == {"path": "/tmp/test.txt", "mode": "r"}
        
        # Verify history
        assert len(payload["history"]) == 1
        assert payload["history"][0]["event"] == "previous_call"
    
    def test_proxy_response_schema_allow(self):
        """Test expected schema for allow response."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "allow": True,
            "rationale": [],
            "rules_hit": [],
            "risk": 0.15,
            "trace_id": "trace-123"
        }
        mock_response.headers = {"X-Trace-ID": "trace-123"}
        
        with patch("httpx.Client.post", return_value=mock_response):
            shim = LangChainShim()
            
            envelope = ImmutableEnvelope(
                tool="test_tool",
                operation="read",
                args={"path": "/tmp/test.txt"},
                agent_id="test_agent"
            )
            
            result = shim._call_proxy(envelope)
            
            # Verify response schema
            assert "allow" in result
            assert result["allow"] is True
            assert "rationale" in result
            assert "rules_hit" in result
            assert "risk" in result
            assert "trace_id" in result
            
            shim.close()


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
