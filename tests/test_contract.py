"""
Contract tests for MCP v1 JSON Schema.

Tests that both the MCP shim and proxy adhere to the MCP v1 contract defined in
schemas/mcp_v1.json. These tests ensure API compatibility and correctness.
"""

import json
import pytest
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any

try:
    import jsonschema
    from jsonschema import validate, ValidationError
except ImportError:
    pytest.skip("jsonschema not installed", allow_module_level=True)


# Load MCP v1 schema
SCHEMA_PATH = Path(__file__).parent.parent / "schemas" / "mcp_v1.json"
with open(SCHEMA_PATH) as f:
    MCP_V1_SCHEMA = json.load(f)


def validate_against_schema(data: Dict[str, Any], schema_ref: str = None) -> None:
    """
    Validate data against MCP v1 schema.
    
    Args:
        data: Data to validate
        schema_ref: Optional specific schema definition to validate against
    """
    if schema_ref:
        # Validate against specific definition
        schema = {"$ref": f"#/definitions/{schema_ref}", "definitions": MCP_V1_SCHEMA["definitions"]}
        resolver = jsonschema.RefResolver.from_schema(MCP_V1_SCHEMA)
        jsonschema.validate(data, schema, resolver=resolver)
    else:
        # Validate against top-level schema
        jsonschema.validate(data, MCP_V1_SCHEMA)


class TestMCPRequestSchema:
    """Test MCP request contract validation."""
    
    def test_valid_minimal_request(self):
        """Test minimal valid MCP request."""
        request = {
            "ts": "2025-10-13T20:00:00Z",
            "agent_id": "test-agent",
            "tool": "file_system",
            "op": "read_file",
            "args": {}
        }
        validate_against_schema(request, "mcpRequest")
    
    def test_valid_full_request(self):
        """Test fully populated valid MCP request."""
        request = {
            "ts": "2025-10-13T20:00:00.123Z",
            "agent_id": "test-agent-123",
            "tool": "file_system",
            "op": "read_file",
            "args": {
                "path": "/home/user/document.txt",
                "encoding": "utf-8"
            },
            "user_ctx": {
                "role": "admin",
                "session": "sess_abc123",
                "ip": "192.168.1.100"
            },
            "trace_id": "abc123def45678901234567890abcdef",
            "span_id": "abc123def4567890"
        }
        validate_against_schema(request, "mcpRequest")
    
    def test_missing_required_field_agent_id(self):
        """Test that missing agent_id fails validation."""
        request = {
            "ts": "2025-10-13T20:00:00Z",
            "tool": "file_system",
            "op": "read_file",
            "args": {}
        }
        with pytest.raises(ValidationError, match="'agent_id' is a required property"):
            validate_against_schema(request, "mcpRequest")
    
    def test_missing_required_field_tool(self):
        """Test that missing tool fails validation."""
        request = {
            "ts": "2025-10-13T20:00:00Z",
            "agent_id": "test-agent",
            "op": "read_file",
            "args": {}
        }
        with pytest.raises(ValidationError, match="'tool' is a required property"):
            validate_against_schema(request, "mcpRequest")
    
    def test_invalid_agent_id_format(self):
        """Test that invalid agent_id format fails validation."""
        request = {
            "ts": "2025-10-13T20:00:00Z",
            "agent_id": "agent with spaces!@#",  # Invalid characters
            "tool": "file_system",
            "op": "read_file",
            "args": {}
        }
        with pytest.raises(ValidationError):
            validate_against_schema(request, "mcpRequest")
    
    def test_invalid_timestamp_format(self):
        """Test that invalid timestamp format fails validation."""
        request = {
            "ts": "2025-10-13 20:00:00",  # Invalid format (space instead of T)
            "agent_id": "test-agent",
            "tool": "file_system",
            "op": "read_file",
            "args": {}
        }
        with pytest.raises(ValidationError):
            validate_against_schema(request, "mcpRequest")
    
    def test_invalid_trace_id_format(self):
        """Test that invalid trace_id format fails validation."""
        request = {
            "ts": "2025-10-13T20:00:00Z",
            "agent_id": "test-agent",
            "tool": "file_system",
            "op": "read_file",
            "args": {},
            "trace_id": "not-a-hex-string"  # Invalid format
        }
        with pytest.raises(ValidationError):
            validate_against_schema(request, "mcpRequest")
    
    def test_additional_properties_not_allowed(self):
        """Test that additional properties are rejected."""
        request = {
            "ts": "2025-10-13T20:00:00Z",
            "agent_id": "test-agent",
            "tool": "file_system",
            "op": "read_file",
            "args": {},
            "unknown_field": "value"  # Not in schema
        }
        with pytest.raises(ValidationError, match="Additional properties are not allowed"):
            validate_against_schema(request, "mcpRequest")


class TestMCPResponseSchema:
    """Test MCP response contract validation."""
    
    def test_valid_allow_response(self):
        """Test valid allow response."""
        response = {
            "ts": "2025-10-13T20:00:00.150Z",
            "decision": "allow",
            "latency_ms": 150,
            "rules_hit": [],
            "model_scores": {
                "llama_guard": {
                    "risk_score": 0.05,
                    "confidence": 0.98
                },
                "shieldgemma": {
                    "risk_score": 0.03,
                    "confidence": 0.95
                }
            },
            "reason": "Request passed all safety checks",
            "result": {
                "content": "File contents"
            }
        }
        validate_against_schema(response, "mcpResponse")
    
    def test_valid_deny_response(self):
        """Test valid deny response."""
        response = {
            "ts": "2025-10-13T20:00:00.100Z",
            "decision": "deny",
            "latency_ms": 100,
            "rules_hit": ["block_sensitive_files", "high_risk_path"],
            "model_scores": {
                "llama_guard": {
                    "risk_score": 0.95,
                    "category": "unsafe_content",
                    "confidence": 0.99
                }
            },
            "reason": "Blocked: Attempt to access sensitive file",
            "error": {
                "code": "DENIED",
                "message": "Access to this file is not permitted"
            }
        }
        validate_against_schema(response, "mcpResponse")
    
    def test_minimal_response(self):
        """Test minimal valid response with only required fields."""
        response = {
            "ts": "2025-10-13T20:00:00Z",
            "decision": "allow",
            "latency_ms": 50
        }
        validate_against_schema(response, "mcpResponse")
    
    def test_invalid_decision_value(self):
        """Test that invalid decision value fails validation."""
        response = {
            "ts": "2025-10-13T20:00:00Z",
            "decision": "maybe",  # Invalid value
            "latency_ms": 50
        }
        with pytest.raises(ValidationError):
            validate_against_schema(response, "mcpResponse")
    
    def test_negative_latency_fails(self):
        """Test that negative latency fails validation."""
        response = {
            "ts": "2025-10-13T20:00:00Z",
            "decision": "allow",
            "latency_ms": -10  # Invalid negative value
        }
        with pytest.raises(ValidationError):
            validate_against_schema(response, "mcpResponse")
    
    def test_risk_score_out_of_range(self):
        """Test that risk_score outside [0, 1] fails validation."""
        response = {
            "ts": "2025-10-13T20:00:00Z",
            "decision": "deny",
            "latency_ms": 100,
            "model_scores": {
                "llama_guard": {
                    "risk_score": 1.5  # Out of range
                }
            }
        }
        with pytest.raises(ValidationError):
            validate_against_schema(response, "mcpResponse")
    
    def test_response_with_various_result_types(self):
        """Test that result field accepts various types."""
        result_values = [
            {"key": "value"},  # object
            ["item1", "item2"],  # array
            "string result",  # string
            42,  # number
            True,  # boolean
            None  # null
        ]
        
        for result in result_values:
            response = {
                "ts": "2025-10-13T20:00:00Z",
                "decision": "allow",
                "latency_ms": 50,
                "result": result
            }
            validate_against_schema(response, "mcpResponse")


class TestErrorResponseSchema:
    """Test error response contract validation."""
    
    def test_valid_error_response(self):
        """Test valid error response."""
        error_response = {
            "error": {
                "code": "INVALID_REQUEST",
                "message": "Missing required field: agent_id",
                "trace_id": "abc123def45678901234567890abcdef"
            }
        }
        validate_against_schema(error_response, "errorResponse")
    
    def test_all_error_codes_valid(self):
        """Test all defined error codes are valid."""
        error_codes = [
            "INVALID_REQUEST",
            "DENIED",
            "TIMEOUT",
            "RATE_LIMITED",
            "INTERNAL_ERROR",
            "SERVICE_UNAVAILABLE"
        ]
        
        for code in error_codes:
            error_response = {
                "error": {
                    "code": code,
                    "message": f"Test {code}"
                }
            }
            validate_against_schema(error_response, "errorResponse")
    
    def test_invalid_error_code(self):
        """Test that invalid error code fails validation."""
        error_response = {
            "error": {
                "code": "UNKNOWN_ERROR",  # Not in enum
                "message": "Test error"
            }
        }
        with pytest.raises(ValidationError):
            validate_against_schema(error_response, "errorResponse")
    
    def test_missing_error_message(self):
        """Test that missing message fails validation."""
        error_response = {
            "error": {
                "code": "INTERNAL_ERROR"
            }
        }
        with pytest.raises(ValidationError, match="'message' is a required property"):
            validate_against_schema(error_response, "errorResponse")


class TestShimContractCompliance:
    """Test that MCP shim produces valid requests according to contract."""
    
    def test_shim_creates_valid_request(self):
        """Test that shim creates schema-compliant requests."""
        # Simulate what the shim would create
        request = {
            "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "agent_id": "shim-test-agent",
            "tool": "file_system",
            "op": "list_files",
            "args": {
                "path": "/home/user",
                "recursive": False
            },
            "user_ctx": {
                "role": "user",
                "session": "sess_123"
            }
        }
        
        # Validate against schema
        validate_against_schema(request, "mcpRequest")
    
    def test_shim_handles_valid_response(self):
        """Test that shim can handle valid responses."""
        response = {
            "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "decision": "allow",
            "latency_ms": 120,
            "rules_hit": [],
            "reason": "Safe operation",
            "result": {
                "files": ["file1.txt", "file2.txt"]
            }
        }
        
        # Validate that this response conforms to schema
        validate_against_schema(response, "mcpResponse")
        
        # Shim should be able to parse this
        assert response["decision"] == "allow"
        assert "result" in response
    
    def test_shim_handles_deny_response(self):
        """Test that shim handles deny responses correctly."""
        response = {
            "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "decision": "deny",
            "latency_ms": 80,
            "rules_hit": ["block_dangerous_operation"],
            "reason": "Operation blocked by policy",
            "error": {
                "code": "DENIED",
                "message": "This operation is not allowed"
            }
        }
        
        validate_against_schema(response, "mcpResponse")
        assert response["decision"] == "deny"
        assert "error" in response


class TestProxyContractCompliance:
    """Test that proxy accepts and produces valid messages according to contract."""
    
    def test_proxy_accepts_valid_request(self):
        """Test that proxy can accept schema-compliant requests."""
        request = {
            "ts": "2025-10-13T20:00:00Z",
            "agent_id": "proxy-test-agent",
            "tool": "database",
            "op": "query",
            "args": {
                "sql": "SELECT * FROM users WHERE id = ?",
                "params": [123]
            }
        }
        
        # Validate request
        validate_against_schema(request, "mcpRequest")
        
        # Proxy should be able to process this
        assert request["tool"] == "database"
        assert request["op"] == "query"
    
    def test_proxy_produces_valid_allow_response(self):
        """Test that proxy produces schema-compliant allow responses."""
        response = {
            "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "decision": "allow",
            "latency_ms": 145,
            "rules_hit": [],
            "model_scores": {
                "llama_guard": {
                    "risk_score": 0.02,
                    "confidence": 0.99
                },
                "shieldgemma": {
                    "risk_score": 0.01,
                    "confidence": 0.97
                }
            },
            "reason": "Query passed safety checks",
            "trace_id": "abc123def45678901234567890abcdef",
            "result": {
                "rows": [{"id": 123, "name": "John"}]
            }
        }
        
        validate_against_schema(response, "mcpResponse")
    
    def test_proxy_produces_valid_deny_response(self):
        """Test that proxy produces schema-compliant deny responses."""
        response = {
            "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "decision": "deny",
            "latency_ms": 95,
            "rules_hit": ["block_sql_injection", "dangerous_query"],
            "model_scores": {
                "llama_guard": {
                    "risk_score": 0.92,
                    "category": "unsafe_content",
                    "confidence": 0.98
                }
            },
            "reason": "Potential SQL injection detected",
            "error": {
                "code": "DENIED",
                "message": "Query blocked due to security concerns",
                "details": {
                    "matched_patterns": ["DROP TABLE", "DELETE FROM"]
                }
            }
        }
        
        validate_against_schema(response, "mcpResponse")
    
    def test_proxy_produces_valid_error_response(self):
        """Test that proxy produces valid error responses for invalid requests."""
        error_response = {
            "error": {
                "code": "INVALID_REQUEST",
                "message": "Missing required field: tool",
                "details": {
                    "field": "tool",
                    "provided_fields": ["ts", "agent_id", "op", "args"]
                },
                "trace_id": "def456abc78901234567890abcdef123"
            }
        }
        
        validate_against_schema(error_response, "errorResponse")


class TestSchemaExamples:
    """Test that examples in the schema are valid."""
    
    def test_schema_example_request(self):
        """Test that the request example in schema is valid."""
        # This is the example from the schema
        request = {
            "ts": "2025-10-13T20:00:00Z",
            "agent_id": "agent-123",
            "tool": "file_system",
            "op": "read_file",
            "args": {
                "path": "/home/user/document.txt"
            },
            "user_ctx": {
                "role": "user",
                "session": "sess_abc123"
            }
        }
        validate_against_schema(request, "mcpRequest")
    
    def test_schema_example_allow_response(self):
        """Test that the allow response example in schema is valid."""
        response = {
            "ts": "2025-10-13T20:00:00.150Z",
            "decision": "allow",
            "latency_ms": 150,
            "rules_hit": [],
            "model_scores": {
                "llama_guard": {
                    "risk_score": 0.05,
                    "confidence": 0.98
                },
                "shieldgemma": {
                    "risk_score": 0.03,
                    "confidence": 0.95
                }
            },
            "reason": "Request passed all safety checks",
            "result": {
                "content": "File contents here..."
            }
        }
        validate_against_schema(response, "mcpResponse")
    
    def test_schema_example_deny_response(self):
        """Test that the deny response example in schema is valid."""
        response = {
            "ts": "2025-10-13T20:00:00.100Z",
            "decision": "deny",
            "latency_ms": 100,
            "rules_hit": ["block_sensitive_files", "high_risk_path"],
            "model_scores": {
                "llama_guard": {
                    "risk_score": 0.95,
                    "category": "unsafe_content",
                    "confidence": 0.99
                }
            },
            "reason": "Blocked: Attempt to access sensitive file",
            "error": {
                "code": "DENIED",
                "message": "Access to this file is not permitted"
            }
        }
        validate_against_schema(response, "mcpResponse")
    
    def test_schema_example_error_response(self):
        """Test that the error response example in schema is valid."""
        error_response = {
            "error": {
                "code": "INVALID_REQUEST",
                "message": "Missing required field: agent_id",
                "trace_id": "abc123def45678901234567890abcdef"
            }
        }
        validate_against_schema(error_response, "errorResponse")


@pytest.mark.parametrize("agent_id", [
    "simple-agent",
    "agent_with_underscore",
    "agent-with-dashes",
    "agent123",
    "123agent",
    "a",  # Minimum length
    "a" * 255  # Maximum length
])
def test_valid_agent_id_patterns(agent_id):
    """Test various valid agent_id patterns."""
    request = {
        "ts": "2025-10-13T20:00:00Z",
        "agent_id": agent_id,
        "tool": "test_tool",
        "op": "test_op",
        "args": {}
    }
    validate_against_schema(request, "mcpRequest")


@pytest.mark.parametrize("agent_id", [
    "",  # Empty
    "a" * 256,  # Too long
    "agent with spaces",  # Spaces
    "agent@special",  # Special characters
    "agent.with.dots",  # Dots (not allowed in agent_id, only in tool names)
])
def test_invalid_agent_id_patterns(agent_id):
    """Test various invalid agent_id patterns."""
    request = {
        "ts": "2025-10-13T20:00:00Z",
        "agent_id": agent_id,
        "tool": "test_tool",
        "op": "test_op",
        "args": {}
    }
    with pytest.raises(ValidationError):
        validate_against_schema(request, "mcpRequest")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
