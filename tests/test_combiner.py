"""Unit tests for DecisionCombiner.

Tests all combination scenarios for 95%+ coverage:
- OPA deny scenarios
- DSL deny scenarios
- Model deny scenarios
- Combined deny scenarios
- Allow scenarios
- Error handling scenarios
- Fail-safe logic
- Allowlist functionality
"""

import pytest
from proxy.combiner import DecisionCombiner, DecisionSource


class TestDecisionCombiner:
    """Test suite for Decision Combiner."""
    
    def setup_method(self):
        """Setup for each test."""
        self.combiner = DecisionCombiner(risk_threshold=0.7, allowlist_tools=set())
    
    # OPA deny scenarios
    
    def test_opa_deny_overrides_all(self):
        """OPA deny should override DSL and Model allow."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=False,  # OPA denies
            dsl_result={"deny": False, "rules_hit": []},  # DSL allows
            model_result={"risk": 0.5}  # Model allows (below threshold)
        )
        
        assert result.allow is False
        assert "OPA:deny" in result.rationale
        assert DecisionSource.OPA in result.sources
        assert result.risk == 0.5
    
    def test_opa_deny_with_high_risk_model(self):
        """OPA deny with high risk model should still deny."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=False,
            dsl_result={"deny": False, "rules_hit": []},
            model_result={"risk": 0.9}
        )
        
        assert result.allow is False
        assert "OPA:deny" in result.rationale
        assert any("MODEL:high_risk" in r for r in result.rationale)
        assert DecisionSource.OPA in result.sources
        assert DecisionSource.MODEL in result.sources
    
    def test_opa_error_does_not_fail(self):
        """OPA error should not cause combiner to fail."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_error="Connection timeout",
            dsl_result={"deny": False, "rules_hit": []},
            model_result={"risk": 0.5}
        )
        
        # Should allow since DSL and Model pass
        assert result.allow is True
        assert result.error is not None
        assert "OPA:Connection timeout" in result.error
    
    # DSL deny scenarios
    
    def test_dsl_deny(self):
        """DSL deny should deny request."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,  # OPA allows
            dsl_result={"deny": True, "rules_hit": ["pii:ssn", "pii:cc"]},
            model_result={"risk": 0.3}
        )
        
        assert result.allow is False
        assert "DSL:deny" in result.rationale
        assert DecisionSource.DSL in result.sources
        assert result.rules_hit == ["pii:ssn", "pii:cc"]
    
    def test_dsl_error_does_not_fail(self):
        """DSL error should not cause combiner to fail."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_error="Regex compilation error",
            model_result={"risk": 0.5}
        )
        
        # Should allow since OPA and Model pass
        assert result.allow is True
        assert result.error is not None
        assert "DSL:Regex compilation error" in result.error
    
    # Model deny scenarios
    
    def test_model_high_risk_denies(self):
        """Model risk >= threshold should deny."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_result={"deny": False, "rules_hit": []},
            model_result={"risk": 0.75}  # Above threshold (0.7)
        )
        
        assert result.allow is False
        assert any("MODEL:high_risk" in r for r in result.rationale)
        assert DecisionSource.MODEL in result.sources
        assert result.risk == 0.75
    
    def test_model_at_threshold_denies(self):
        """Model risk exactly at threshold should deny."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_result={"deny": False, "rules_hit": []},
            model_result={"risk": 0.7}  # Exactly at threshold
        )
        
        assert result.allow is False
        assert DecisionSource.MODEL in result.sources
    
    def test_model_below_threshold_allows(self):
        """Model risk < threshold should allow."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_result={"deny": False, "rules_hit": []},
            model_result={"risk": 0.69}  # Just below threshold
        )
        
        assert result.allow is True
        assert DecisionSource.ALLOW in result.sources
    
    def test_model_error_does_not_fail(self):
        """Model error should not cause combiner to fail."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_result={"deny": False, "rules_hit": []},
            model_error="Model timeout"
        )
        
        # Should allow since OPA and DSL pass
        assert result.allow is True
        assert result.error is not None
        assert "MODEL:Model timeout" in result.error
    
    # Combined deny scenarios
    
    def test_all_systems_deny(self):
        """All systems deny should combine rationale."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=False,
            dsl_result={"deny": True, "rules_hit": ["pii:ssn"]},
            model_result={"risk": 0.9}
        )
        
        assert result.allow is False
        assert "OPA:deny" in result.rationale
        assert "DSL:deny" in result.rationale
        assert any("MODEL:high_risk" in r for r in result.rationale)
        assert len(result.sources) == 3
    
    def test_precedence_opa_dsl(self):
        """OPA and DSL deny should list both."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=False,
            dsl_result={"deny": True, "rules_hit": ["rule1"]},
            model_result={"risk": 0.3}
        )
        
        assert result.allow is False
        rationale_str = " ".join(result.rationale)
        # OPA should appear before DSL in rationale
        assert rationale_str.index("OPA") < rationale_str.index("DSL")
    
    # Allow scenarios
    
    def test_all_systems_allow(self):
        """All systems allow should allow."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_result={"deny": False, "rules_hit": []},
            model_result={"risk": 0.2}
        )
        
        assert result.allow is True
        assert "ALLOW:all_checks_passed" in result.rationale
        assert DecisionSource.ALLOW in result.sources
    
    def test_allow_with_zero_risk(self):
        """Zero risk should allow."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_result={"deny": False, "rules_hit": []},
            model_result={"risk": 0.0}
        )
        
        assert result.allow is True
        assert result.risk == 0.0
    
    # Error handling and fail-safe
    
    def test_all_systems_fail_non_allowlisted_denies(self):
        """All systems fail for non-allowlisted tool should deny."""
        result = self.combiner.combine(
            tool="dangerous_tool",
            opa_error="OPA unavailable",
            dsl_error="DSL failed",
            model_error="Model timeout"
        )
        
        assert result.allow is False
        assert "ERROR:all_systems_failed_deny_by_default" in result.rationale
        assert DecisionSource.ERROR_DENY in result.sources
        assert result.risk == 0.0  # No risk computed
    
    def test_all_systems_fail_allowlisted_allows(self):
        """All systems fail for allowlisted tool should allow."""
        combiner = DecisionCombiner(allowlist_tools={"safe_tool"})
        
        result = combiner.combine(
            tool="safe_tool",
            opa_error="OPA unavailable",
            dsl_error="DSL failed",
            model_error="Model timeout"
        )
        
        assert result.allow is True
        assert "allowlisted" in result.rationale[0].lower()
        assert DecisionSource.ALLOW in result.sources
    
    def test_partial_failure_with_valid_deny(self):
        """Partial failure with one deny should deny."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_error="OPA unavailable",
            dsl_result={"deny": True, "rules_hit": ["rule1"]},
            model_error="Model timeout"
        )
        
        assert result.allow is False
        assert "DSL:deny" in result.rationale
        assert result.error is not None  # Errors recorded but doesn't block
    
    def test_partial_failure_with_valid_allow(self):
        """Partial failure with all valid results allowing should allow."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_error="OPA unavailable",
            dsl_result={"deny": False, "rules_hit": []},
            model_result={"risk": 0.3}
        )
        
        assert result.allow is True
        assert result.error is not None  # Error recorded
    
    # Threshold manipulation
    
    def test_update_threshold(self):
        """Update threshold should affect future decisions."""
        self.combiner.update_threshold(0.5)
        
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_result={"deny": False, "rules_hit": []},
            model_result={"risk": 0.6}  # Would allow with 0.7, denies with 0.5
        )
        
        assert result.allow is False
        assert self.combiner.risk_threshold == 0.5
    
    def test_update_threshold_invalid(self):
        """Invalid threshold should raise error."""
        with pytest.raises(ValueError):
            self.combiner.update_threshold(1.5)
        
        with pytest.raises(ValueError):
            self.combiner.update_threshold(-0.1)
    
    # Allowlist manipulation
    
    def test_add_allowlist_tool(self):
        """Add tool to allowlist should update set."""
        self.combiner.add_allowlist_tool("new_tool")
        assert "new_tool" in self.combiner.allowlist_tools
    
    def test_remove_allowlist_tool(self):
        """Remove tool from allowlist should update set."""
        self.combiner.add_allowlist_tool("tool1")
        self.combiner.add_allowlist_tool("tool2")
        self.combiner.remove_allowlist_tool("tool1")
        
        assert "tool1" not in self.combiner.allowlist_tools
        assert "tool2" in self.combiner.allowlist_tools
    
    def test_remove_nonexistent_tool(self):
        """Removing non-existent tool should not error."""
        self.combiner.remove_allowlist_tool("nonexistent")  # Should not raise
    
    # Result conversion
    
    def test_result_to_dict(self):
        """CombinerResult.to_dict should contain all fields."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=False,
            dsl_result={"deny": True, "rules_hit": ["rule1"]},
            model_result={"risk": 0.8}
        )
        
        result_dict = result.to_dict()
        
        assert "allow" in result_dict
        assert "rationale" in result_dict
        assert "rules_hit" in result_dict
        assert "risk" in result_dict
        assert "sources" in result_dict
        assert isinstance(result_dict["sources"], list)
    
    # Edge cases
    
    def test_none_results_treated_as_error(self):
        """None results without error message should be treated as no result."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=None,  # No result, no error
            dsl_result={"deny": False, "rules_hit": []},
            model_result={"risk": 0.5}
        )
        
        # Should allow since DSL and Model pass
        assert result.allow is True
    
    def test_empty_dsl_rules_hit(self):
        """Empty rules_hit should be handled."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_result={"deny": True, "rules_hit": []},  # Deny but no specific rules
            model_result={"risk": 0.3}
        )
        
        assert result.allow is False
        assert result.rules_hit == []
    
    def test_multiple_dsl_rules(self):
        """Multiple DSL rules should all be included."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_result={"deny": True, "rules_hit": ["rule1", "rule2", "rule3"]},
            model_result={"risk": 0.3}
        )
        
        assert result.allow is False
        assert len(result.rules_hit) == 3
        assert "rule1" in result.rules_hit
        assert "rule2" in result.rules_hit
        assert "rule3" in result.rules_hit
    
    def test_risk_preserved_on_allow(self):
        """Risk score should be preserved even when allowing."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_result={"deny": False, "rules_hit": []},
            model_result={"risk": 0.45}
        )
        
        assert result.allow is True
        assert result.risk == 0.45
    
    def test_missing_risk_in_model_result(self):
        """Missing risk in model result should default to 0.0."""
        result = self.combiner.combine(
            tool="test_tool",
            opa_result=True,
            dsl_result={"deny": False, "rules_hit": []},
            model_result={}  # No risk field
        )
        
        assert result.allow is True
        assert result.risk == 0.0


class TestDecisionCombinerInitialization:
    """Test combiner initialization."""
    
    def test_default_initialization(self):
        """Default initialization should use environment defaults."""
        combiner = DecisionCombiner()
        assert combiner.risk_threshold == 0.7  # Default from code
        assert isinstance(combiner.allowlist_tools, set)
    
    def test_custom_threshold(self):
        """Custom threshold should be used."""
        combiner = DecisionCombiner(risk_threshold=0.5)
        assert combiner.risk_threshold == 0.5
    
    def test_custom_allowlist(self):
        """Custom allowlist should be used."""
        allowlist = {"tool1", "tool2"}
        combiner = DecisionCombiner(allowlist_tools=allowlist)
        assert combiner.allowlist_tools == allowlist
