"""
Tests for admin policy testing and validation endpoints.
"""
import pytest
import json
from fastapi.testclient import TestClient
from unittest.mock import Mock, patch, MagicMock


@pytest.fixture
def mock_policy_manager():
    """Mock policy manager for testing."""
    with patch('proxy.policy_manager.get_policy_manager') as mock:
        manager = Mock()
        manager.get_bundle_hash.return_value = "test_bundle_sha256_hash"
        manager.get_rego_files.return_value = []
        manager.get_dsl_files.return_value = []
        mock.return_value = manager
        yield manager


@pytest.fixture
def mock_combiner():
    """Mock DecisionCombiner for testing."""
    with patch('proxy.combiner.DecisionCombiner') as mock_class:
        # Create a mock instance
        mock_instance = Mock()
        
        # Create a mock decision object with real values (not MagicMocks)
        decision = Mock(spec=['allow', 'rationale', 'rules_hit', 'risk'])
        decision.allow = True
        decision.rationale = "Test rationale"
        decision.rules_hit = []
        decision.risk = 0.1  # Real float, not MagicMock
        
        # Make the combine method return our decision
        mock_instance.combine.return_value = decision
        
        # Make the class constructor return our instance
        mock_class.return_value = mock_instance
        
        yield mock_class


@pytest.fixture
def mock_dsl_evaluate():
    """Mock DSL evaluate function."""
    with patch('proxy.dsl.dsl_evaluate') as mock:
        mock.return_value = {
            "deny": False,
            "owasp_categories": []
        }
        yield mock


@pytest.fixture
def client():
    """Create test client."""
    from proxy.main import app
    return TestClient(app)


class TestPolicyTestEndpoint:
    """Tests for /admin/policy/test endpoint."""
    
    def test_empty_envelopes_returns_400(self, client):
        """Test that empty sample_envelopes returns 400."""
        response = client.post(
            "/admin/policy/test",
            json={}
        )
        assert response.status_code == 400
        assert "sample_envelopes" in response.json()["error"]
    
    def test_missing_envelopes_returns_400(self, client):
        """Test that missing sample_envelopes returns 400."""
        response = client.post(
            "/admin/policy/test",
            json={"sample_envelopes": []}
        )
        assert response.status_code == 400
    
    def test_successful_test_with_allow_cases(
        self, 
        client, 
        mock_policy_manager,
        mock_combiner,
        mock_dsl_evaluate
    ):
        """Test successful policy test with allowed cases."""
        # Setup mock decision to allow
        decision = Mock()
        decision.allow = True
        decision.rationale = "Policy allows this operation"
        decision.rules_hit = []
        decision.risk = 0.1
        mock_combiner.return_value.combine.return_value = decision
        
        response = client.post(
            "/admin/policy/test",
            json={
                "sample_envelopes": [
                    {
                        "context": {"tool": "list_files"},
                        "input": {"path": "/home/user"}
                    },
                    {
                        "context": {"tool": "read_file"},
                        "input": {"path": "/home/user/doc.txt"}
                    }
                ]
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Check basic structure
        assert data["success"] is True
        assert "timestamp" in data
        assert "bundle_hash" in data
        assert data["bundle_hash"] == "test_bundle_sha256_hash"
        
        # Check summary
        assert data["summary"]["total_envelopes"] == 2
        assert data["summary"]["allowed"] == 2
        assert data["summary"]["denied"] == 0
        assert data["summary"]["allow_rate"] == 1.0
        
        # Check risk statistics
        assert "risk_statistics" in data
        assert "rule_frequency" in data
        
        # Check results
        assert len(data["results"]) == 2
        assert all(r["allow"] for r in data["results"])
    
    def test_successful_test_with_deny_cases(
        self,
        client,
        mock_policy_manager,
        mock_combiner,
        mock_dsl_evaluate
    ):
        """Test successful policy test with denied cases."""
        # Setup mock decision to deny
        decision = Mock()
        decision.allow = False
        decision.rationale = "Policy denies this operation"
        decision.rules_hit = ["DSL:critical_path_write", "OPA:deny_system_access"]
        decision.risk = 0.9
        mock_combiner.return_value.combine.return_value = decision
        
        response = client.post(
            "/admin/policy/test",
            json={
                "sample_envelopes": [
                    {
                        "context": {"tool": "delete_file"},
                        "input": {"path": "/etc/passwd"}
                    }
                ]
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Check summary
        assert data["summary"]["total_envelopes"] == 1
        assert data["summary"]["allowed"] == 0
        assert data["summary"]["denied"] == 1
        assert data["summary"]["allow_rate"] == 0.0
        
        # Check denies by rule
        assert len(data["denies_by_rule"]) == 2
        rule_names = [r["rule"] for r in data["denies_by_rule"]]
        assert "DSL:critical_path_write" in rule_names
        assert "OPA:deny_system_access" in rule_names
        
        # Check rule frequency
        assert len(data["rule_frequency"]) == 2
        for rule_freq in data["rule_frequency"]:
            assert rule_freq["count"] == 1
            assert rule_freq["frequency"] == 1.0
    
    def test_risk_statistics_calculation(
        self,
        client,
        mock_policy_manager,
        mock_combiner,
        mock_dsl_evaluate
    ):
        """Test that risk statistics are calculated correctly."""
        # Return different risk scores for each envelope
        risk_scores = [0.1, 0.3, 0.5, 0.7, 0.9]
        
        call_count = [0]
        
        def mock_combine(*args, **kwargs):
            decision = Mock()
            decision.allow = True
            decision.rationale = "Test"
            decision.rules_hit = []
            decision.risk = risk_scores[call_count[0]]
            call_count[0] += 1
            return decision
        
        mock_combiner.return_value.combine = mock_combine
        
        response = client.post(
            "/admin/policy/test",
            json={
                "sample_envelopes": [
                    {"context": {"tool": f"tool_{i}"}, "input": {}}
                    for i in range(5)
                ]
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Check risk statistics
        risk_stats = data["risk_statistics"]
        assert risk_stats["min"] == 0.1
        assert risk_stats["max"] == 0.9
        assert risk_stats["mean"] == 0.5
        assert risk_stats["median"] == 0.5
        assert risk_stats["p50"] == 0.5
        assert risk_stats["p95"] >= 0.7
        assert risk_stats["p99"] >= 0.7
    
    def test_owasp_categories_tracking(
        self,
        client,
        mock_policy_manager,
        mock_combiner,
        mock_dsl_evaluate
    ):
        """Test that OWASP categories are tracked correctly."""
        # Mock DSL to return OWASP categories
        mock_dsl_evaluate.return_value = {
            "deny": False,
            "owasp_categories": ["A01:2021-Broken Access Control", "A03:2021-Injection"]
        }
        
        response = client.post(
            "/admin/policy/test",
            json={
                "sample_envelopes": [
                    {"context": {"tool": "test"}, "input": {}},
                    {"context": {"tool": "test2"}, "input": {}}
                ]
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Check OWASP categories
        owasp_cats = data["owasp_categories_hit"]
        assert len(owasp_cats) == 2
        
        cat_names = [c["category"] for c in owasp_cats]
        assert "A01:2021-Broken Access Control" in cat_names
        assert "A03:2021-Injection" in cat_names
        
        # Both should have count of 2 (tracked in both envelopes)
        for cat in owasp_cats:
            assert cat["count"] == 2
    
    def test_error_handling_for_invalid_envelope(
        self,
        client,
        mock_policy_manager,
        mock_combiner,
        mock_dsl_evaluate
    ):
        """Test error handling when envelope evaluation fails."""
        # Make combiner raise an error
        mock_combiner.return_value.combine.side_effect = Exception("Test error")
        
        response = client.post(
            "/admin/policy/test",
            json={
                "sample_envelopes": [
                    {"context": {"tool": "test"}, "input": {}}
                ]
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should still return but with error in results
        assert len(data["results"]) == 1
        assert "error" in data["results"][0]
        assert data["results"][0]["allow"] is False


class TestPolicyValidateEndpoint:
    """Tests for /admin/policy/validate endpoint."""
    
    def test_missing_policy_type_returns_400(self, client):
        """Test that missing policy_type returns 400."""
        response = client.post(
            "/admin/policy/validate",
            json={"policy_content": "test"}
        )
        assert response.status_code == 400
        assert "policy_type" in response.json()["error"]
    
    def test_invalid_policy_type_returns_400(self, client):
        """Test that invalid policy_type returns 400."""
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "invalid",
                "policy_content": "test"
            }
        )
        assert response.status_code == 400
        assert "policy_type" in response.json()["error"]
    
    def test_missing_policy_content_returns_400(self, client):
        """Test that missing policy_content returns 400."""
        response = client.post(
            "/admin/policy/validate",
            json={"policy_type": "dsl"}
        )
        assert response.status_code == 400
        assert "policy_content" in response.json()["error"]
    
    def test_valid_dsl_policy_syntax(self, client):
        """Test validation of valid DSL policy."""
        dsl_policy = """
def evaluate(context, data):
    tool = context.get("tool", "")
    if tool == "delete_file":
        return {"deny": True, "reason": "Deletes not allowed"}
    return {"deny": False}
"""
        
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": dsl_policy
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["success"] is True
        assert data["policy_type"] == "dsl"
        assert data["syntax_valid"] is True
        assert len(data["validation_errors"]) == 0
    
    def test_invalid_dsl_syntax(self, client):
        """Test validation of invalid DSL syntax."""
        dsl_policy = """
def evaluate(context, data):
    if missing_colon
        return {"deny": True}
"""
        
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": dsl_policy
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["success"] is False
        assert data["syntax_valid"] is False
        assert len(data["validation_errors"]) > 0
        assert "Syntax error" in data["validation_errors"][0]
    
    def test_dsl_missing_evaluate_function(self, client):
        """Test that DSL without evaluate function fails validation."""
        dsl_policy = """
def some_other_function():
    return True
"""
        
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": dsl_policy
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["success"] is False
        assert any("evaluate" in err for err in data["validation_errors"])
    
    def test_dsl_with_sample_envelopes(self, client):
        """Test DSL validation with sample envelope testing."""
        dsl_policy = """
def evaluate(context, data):
    tool = context.get("tool", "")
    path = data.get("path", "")
    
    if "/etc" in path:
        return {"deny": True, "reason": "System path access denied"}
    return {"deny": False}
"""
        
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": dsl_policy,
                "sample_envelopes": [
                    {
                        "context": {"tool": "read_file"},
                        "input": {"path": "/home/user/doc.txt"}
                    },
                    {
                        "context": {"tool": "read_file"},
                        "input": {"path": "/etc/passwd"}
                    }
                ]
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["success"] is True
        assert data["test_results"] is not None
        assert len(data["test_results"]) == 2
        
        # First envelope should succeed (not /etc path)
        assert data["test_results"][0]["success"] is True
        assert data["test_results"][0]["result"]["deny"] is False
        
        # Second envelope should deny (/etc path)
        assert data["test_results"][1]["success"] is True
        assert data["test_results"][1]["result"]["deny"] is True
    
    def test_dsl_test_execution_error(self, client):
        """Test handling of runtime errors during DSL test execution."""
        dsl_policy = """
def evaluate(context, data):
    # This will raise KeyError on missing 'required_field'
    return {"deny": data["required_field"] == "bad"}
"""
        
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "dsl",
                "policy_content": dsl_policy,
                "sample_envelopes": [
                    {
                        "context": {"tool": "test"},
                        "input": {}  # Missing 'required_field'
                    }
                ]
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Syntax should be valid
        assert data["syntax_valid"] is True
        
        # But test execution should fail
        assert data["test_results"] is not None
        assert len(data["test_results"]) == 1
        assert data["test_results"][0]["success"] is False
        assert "error" in data["test_results"][0]
    
    @patch('subprocess.run')
    def test_valid_rego_policy_syntax(self, mock_subprocess, client):
        """Test validation of valid Rego policy."""
        # Mock successful OPA validation
        mock_result = Mock()
        mock_result.returncode = 0
        mock_result.stderr = ""
        mock_subprocess.return_value = mock_result
        
        rego_policy = """
package example

default allow = false

allow {
    input.tool == "list_files"
}
"""
        
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "rego",
                "policy_content": rego_policy
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["success"] is True
        assert data["policy_type"] == "rego"
        assert data["syntax_valid"] is True
        assert len(data["validation_errors"]) == 0
    
    @patch('subprocess.run')
    def test_invalid_rego_syntax(self, mock_subprocess, client):
        """Test validation of invalid Rego syntax."""
        # Mock failed OPA validation
        mock_result = Mock()
        mock_result.returncode = 1
        mock_result.stderr = "rego_parse_error: unexpected token"
        mock_subprocess.return_value = mock_result
        
        rego_policy = """
package example

default allow = false

allow {
    invalid syntax here
}
"""
        
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "rego",
                "policy_content": rego_policy
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["success"] is False
        assert data["syntax_valid"] is False
        assert len(data["validation_errors"]) > 0
        assert "OPA validation failed" in data["validation_errors"][0]
    
    @patch('subprocess.run')
    def test_rego_opa_not_found(self, mock_subprocess, client):
        """Test handling when OPA binary is not found."""
        # Mock FileNotFoundError
        mock_subprocess.side_effect = FileNotFoundError()
        
        rego_policy = """
package example
default allow = false
"""
        
        response = client.post(
            "/admin/policy/validate",
            json={
                "policy_type": "rego",
                "policy_content": rego_policy
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should report that OPA is not available
        assert data["success"] is False
        assert any("OPA binary not found" in err for err in data["validation_errors"])


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
