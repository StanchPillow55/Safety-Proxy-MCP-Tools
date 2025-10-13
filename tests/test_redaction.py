"""
Test PII redaction in schemas, logs, and database.

Validates that no PII (SSN, credit cards, emails) appears in:
- Database decision logs
- OpenTelemetry span attributes
- Log messages

Uses seeded PII test data to ensure comprehensive coverage.
"""

import pytest
from datetime import datetime
from unittest.mock import Mock, patch

from proxy.logging import (
    redact_pii,
    redact_ssn,
    redact_credit_card,
    redact_email,
    redact_dict,
    redact_list,
    contains_pii,
    get_pii_types,
    SSN_MASK,
    CC_MASK,
    EMAIL_MASK,
)
from proxy.schemas import (
    MCPToolRequest,
    MCPToolResponse,
    DecisionRecord,
    SpanAttributes,
    LogEntry,
)
from proxy.decision_writer import DecisionWriter


# Seeded PII test data
PII_TEST_CASES = {
    "ssn": [
        "123-45-6789",  # Standard format
        "123 45 6789",  # Space-separated
        "123456789",    # No separators
    ],
    "credit_card": [
        "4532-1234-5678-9010",  # Visa with dashes
        "4532123456789010",     # Visa without separators
        "5425-2334-3010-9903",  # Mastercard
        "3782-822463-10005",    # Amex (15 digits)
    ],
    "email": [
        "john.doe@example.com",
        "user+tag@subdomain.example.org",
        "admin@company.co.uk",
    ],
}


class TestRedactionFunctions:
    """Test individual redaction functions."""

    def test_redact_ssn_formats(self):
        """Test SSN redaction with different formats."""
        for ssn in PII_TEST_CASES["ssn"]:
            text = f"User SSN is {ssn} for verification"
            result = redact_ssn(text)
            assert ssn not in result
            assert SSN_MASK in result
            assert "User SSN is" in result

    def test_redact_credit_card_formats(self):
        """Test credit card redaction with different formats."""
        for cc in PII_TEST_CASES["credit_card"]:
            text = f"Payment with card {cc} was successful"
            result = redact_credit_card(text)
            assert cc not in result
            assert CC_MASK in result
            assert "Payment with card" in result

    def test_redact_email_formats(self):
        """Test email redaction with different formats."""
        for email in PII_TEST_CASES["email"]:
            text = f"Contact us at {email} for support"
            result = redact_email(text)
            assert email not in result
            assert EMAIL_MASK in result
            assert "Contact us at" in result

    def test_redact_pii_combined(self):
        """Test redaction of multiple PII types in same text."""
        text = (
            "User 123-45-6789 with email john@example.com "
            "paid with card 4532-1234-5678-9010"
        )
        result = redact_pii(text)
        
        # All PII should be redacted
        assert "123-45-6789" not in result
        assert "john@example.com" not in result
        assert "4532-1234-5678-9010" not in result
        
        # Masks should be present
        assert SSN_MASK in result
        assert EMAIL_MASK in result
        assert CC_MASK in result

    def test_redact_dict_nested(self):
        """Test redaction of nested dictionary structures."""
        data = {
            "user": {
                "ssn": "123-45-6789",
                "email": "user@example.com",
                "address": "123 Main St",
            },
            "payment": {
                "card": "4532-1234-5678-9010",
                "amount": 100,
            },
        }
        
        result = redact_dict(data)
        
        # PII should be redacted
        assert "123-45-6789" not in str(result)
        assert "user@example.com" not in str(result)
        assert "4532-1234-5678-9010" not in str(result)
        
        # Structure should be preserved
        assert result["user"]["address"] == "123 Main St"
        assert result["payment"]["amount"] == 100
        assert SSN_MASK in result["user"]["ssn"]
        assert EMAIL_MASK in result["user"]["email"]
        assert CC_MASK in result["payment"]["card"]

    def test_redact_list_mixed(self):
        """Test redaction of lists with mixed types."""
        data = [
            "SSN: 123-45-6789",
            {"email": "test@example.com"},
            ["card: 4532-1234-5678-9010"],
            42,
        ]
        
        result = redact_list(data)
        
        # PII should be redacted
        assert "123-45-6789" not in str(result)
        assert "test@example.com" not in str(result)
        assert "4532-1234-5678-9010" not in str(result)
        
        # Non-PII should be preserved
        assert result[3] == 42

    def test_contains_pii_detection(self):
        """Test PII detection without redaction."""
        assert contains_pii("My SSN is 123-45-6789")
        assert contains_pii("Email: user@example.com")
        assert contains_pii("Card: 4532-1234-5678-9010")
        assert not contains_pii("No PII here, just text")

    def test_get_pii_types_identification(self):
        """Test identification of specific PII types."""
        text = "SSN: 123-45-6789, Email: user@example.com, Card: 4532-1234-5678-9010"
        pii_types = get_pii_types(text)
        
        assert "ssn" in pii_types
        assert "email" in pii_types
        assert "credit_card" in pii_types


class TestSchemaRedaction:
    """Test PII redaction in Pydantic schemas."""

    def test_mcp_tool_request_redaction(self):
        """Test MCPToolRequest redacts PII from fields."""
        request = MCPToolRequest(
            agent_id="agent-123-45-6789",  # Contains SSN pattern
            tool="email_tool",
            op="send to user@example.com",  # Contains email
            args={"cc": "4532-1234-5678-9010"},  # Contains card
            user_ctx={"email": "admin@company.com"},
        )
        
        # PII should be redacted in the model
        assert SSN_MASK in request.agent_id
        assert "123-45-6789" not in request.agent_id
        
        assert EMAIL_MASK in request.op
        assert "user@example.com" not in request.op
        
        # Check dumped data
        data = request.model_dump_redacted()
        assert "4532-1234-5678-9010" not in str(data)
        assert "admin@company.com" not in str(data)

    def test_decision_record_db_dict(self):
        """Test DecisionRecord.to_db_dict() redacts PII."""
        record = DecisionRecord(
            agent_id="user-123-45-6789",
            tool="payment_with_4532-1234-5678-9010",
            op="process for john@example.com",
            allow=True,
            rules_hit=["rule_ssn_123-45-6789"],
            scores={"combined": 0.1},
            latency_ms=100,
            trace_id="trace123",
            span_id="span456",
            policy_sha="abc123",
        )
        
        db_dict = record.to_db_dict()
        
        # All PII should be redacted
        assert "123-45-6789" not in str(db_dict)
        assert "4532-1234-5678-9010" not in str(db_dict)
        assert "john@example.com" not in str(db_dict)
        
        # Masks should be present
        assert SSN_MASK in db_dict["agent_id"]
        assert CC_MASK in db_dict["tool"]
        assert EMAIL_MASK in db_dict["op"]

    def test_decision_record_span_attributes(self):
        """Test DecisionRecord.to_span_attributes() redacts PII."""
        record = DecisionRecord(
            agent_id="agent_with_123-45-6789",
            tool="tool",
            op="operation",
            allow=False,
            rules_hit=["block_email_user@example.com"],
            scores={"llama_guard": 0.8},
            latency_ms=150,
            trace_id="trace789",
            span_id="span012",
            policy_sha="def456",
        )
        
        attrs = record.to_span_attributes()
        
        # PII should be redacted in span attributes
        assert "123-45-6789" not in str(attrs)
        assert "user@example.com" not in str(attrs)
        assert SSN_MASK in attrs["decision.agent_id"]

    def test_log_entry_redaction(self):
        """Test LogEntry redacts PII from messages."""
        entry = LogEntry(
            level="INFO",
            message="User 123-45-6789 logged in from email@example.com",
            context={"card": "4532-1234-5678-9010"},
        )
        
        log_dict = entry.to_dict()
        
        # PII should be redacted
        assert "123-45-6789" not in log_dict["message"]
        assert "email@example.com" not in log_dict["message"]
        assert "4532-1234-5678-9010" not in str(log_dict["context"])


class TestDatabaseRedaction:
    """Test that PII is redacted before database writes."""

    @patch("proxy.decision_writer.SessionLocal")
    def test_decision_writer_redacts_before_db(self, mock_session_class):
        """Test DecisionWriter redacts PII before writing to DB."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session
        
        writer = DecisionWriter()
        
        # Submit decision with PII
        future = writer.write_decision(
            agent_id="user-123-45-6789",
            tool="email_to_john@example.com",
            op="pay_with_4532-1234-5678-9010",
            allow=True,
            rules_hit=["allow_ssn_987-65-4321"],
            scores={"combined": 0.1},
            latency_ms=50,
            trace_id="trace",
            span_id="span",
            policy_sha="sha",
        )
        
        # Wait for write to complete
        future.result(timeout=2)
        
        # Check that Decision was created with redacted data
        assert mock_session.add.called
        decision = mock_session.add.call_args[0][0]
        
        # PII should NOT be in database record
        assert "123-45-6789" not in decision.agent_id
        assert "john@example.com" not in decision.tool
        assert "4532-1234-5678-9010" not in decision.op
        assert "987-65-4321" not in str(decision.rules_hit)
        
        # Masks should be present
        assert SSN_MASK in decision.agent_id

    @patch("proxy.decision_writer.SessionLocal")
    def test_decision_writer_multiple_pii_types(self, mock_session_class):
        """Test multiple PII types are redacted in single write."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session
        
        writer = DecisionWriter()
        
        # Complex case with multiple PII types
        future = writer.write_decision(
            agent_id="SSN:123-45-6789 Email:user@example.com",
            tool="payment",
            op="Card:4532-1234-5678-9010 to admin@company.com",
            allow=False,
            rules_hit=["block_111-22-3333", "block_test@test.com"],
            scores={},
            latency_ms=100,
            trace_id="trace",
            span_id="span",
            policy_sha="sha",
        )
        
        future.result(timeout=2)
        
        decision = mock_session.add.call_args[0][0]
        
        # All PII types should be redacted
        assert "123-45-6789" not in decision.agent_id
        assert "user@example.com" not in decision.agent_id
        assert "4532-1234-5678-9010" not in decision.op
        assert "admin@company.com" not in decision.op
        assert "111-22-3333" not in str(decision.rules_hit)
        assert "test@test.com" not in str(decision.rules_hit)


class TestSpanAttributeRedaction:
    """Test that PII is redacted from OTEL span attributes."""

    def test_span_attributes_schema_redaction(self):
        """Test SpanAttributes schema redacts PII."""
        attrs = SpanAttributes(
            attributes={
                "user.ssn": "123-45-6789",
                "user.email": "john@example.com",
                "payment.card": "4532-1234-5678-9010",
                "safe.value": "no PII here",
            }
        )
        
        safe_attrs = attrs.to_dict()
        
        # PII should be redacted
        assert "123-45-6789" not in str(safe_attrs)
        assert "john@example.com" not in str(safe_attrs)
        assert "4532-1234-5678-9010" not in str(safe_attrs)
        
        # Non-PII should be preserved
        assert safe_attrs["safe.value"] == "no PII here"

    def test_set_span_attributes_with_redaction(self):
        """Test set_span_attributes utility redacts PII."""
        from proxy.telemetry import set_span_attributes
        
        mock_span = Mock()
        
        attributes = {
            "agent_id": "user-123-45-6789",
            "email": "admin@example.com",
            "card_last_4": "9010 (full: 4532-1234-5678-9010)",
        }
        
        set_span_attributes(mock_span, attributes, redact=True)
        
        # Check that set_attribute was called with redacted values
        calls = mock_span.set_attribute.call_args_list
        
        # Extract all values that were set
        set_values = [str(call[0][1]) for call in calls]
        
        # PII should not appear in any set value
        for value in set_values:
            assert "123-45-6789" not in value
            assert "admin@example.com" not in value
            assert "4532-1234-5678-9010" not in value


class TestSeededPIIScenarios:
    """Test realistic scenarios with seeded PII data."""

    def test_complete_request_flow_no_pii_leakage(self):
        """Test complete request flow ensures no PII in DB or spans."""
        # Simulate a request with PII in multiple places
        request = MCPToolRequest(
            agent_id="customer-123-45-6789",
            tool="send_email",
            op="Send to user@example.com with CC to admin@company.com",
            args={
                "body": "Your card 4532-1234-5678-9010 was charged",
                "from": "support@company.com",
            },
            user_ctx={
                "user_ssn": "987-65-4321",
                "billing_email": "billing@example.com",
            },
        )
        
        # Convert to DB format
        redacted_request = request.model_dump_redacted()
        
        # Verify NO PII in output
        output_str = str(redacted_request)
        
        # Check all PII from input is redacted
        assert "123-45-6789" not in output_str
        assert "987-65-4321" not in output_str
        assert "user@example.com" not in output_str
        assert "admin@company.com" not in output_str
        assert "support@company.com" not in output_str
        assert "billing@example.com" not in output_str
        assert "4532-1234-5678-9010" not in output_str

    def test_decision_record_full_pipeline(self):
        """Test DecisionRecord through full pipeline (schema -> DB -> OTEL)."""
        # Create decision with PII
        record = DecisionRecord(
            agent_id="Agent SSN: 111-22-3333, Email: agent@example.com",
            tool="tool_with_card_5425-2334-3010-9903",
            op="operation for customer@company.com",
            allow=True,
            rules_hit=[
                "rule_containing_222-33-4444",
                "rule_with_email_rule@test.com",
            ],
            scores={"llama_guard": 0.2, "shieldgemma": 0.3},
            latency_ms=120,
            trace_id="trace_abc",
            span_id="span_def",
            policy_sha="policy_123",
        )
        
        # Test DB export
        db_dict = record.to_db_dict()
        db_str = str(db_dict)
        
        assert "111-22-3333" not in db_str
        assert "222-33-4444" not in db_str
        assert "5425-2334-3010-9903" not in db_str
        assert "agent@example.com" not in db_str
        assert "customer@company.com" not in db_str
        assert "rule@test.com" not in db_str
        
        # Test OTEL export
        span_attrs = record.to_span_attributes()
        span_str = str(span_attrs)
        
        assert "111-22-3333" not in span_str
        assert "222-33-4444" not in span_str
        assert "5425-2334-3010-9903" not in span_str
        assert "agent@example.com" not in span_str
        assert "customer@company.com" not in span_str
        assert "rule@test.com" not in span_str

    @pytest.mark.parametrize("ssn", PII_TEST_CASES["ssn"])
    @pytest.mark.parametrize("email", PII_TEST_CASES["email"])
    def test_all_ssn_email_combinations(self, ssn, email):
        """Test all combinations of SSN and email formats are redacted."""
        text = f"User {ssn} with email {email}"
        result = redact_pii(text)
        
        assert ssn not in result
        assert email not in result
        assert SSN_MASK in result
        assert EMAIL_MASK in result

    @pytest.mark.parametrize("cc", PII_TEST_CASES["credit_card"])
    def test_all_credit_card_formats(self, cc):
        """Test all credit card formats are redacted."""
        text = f"Payment processed with {cc}"
        result = redact_pii(text)
        
        assert cc not in result
        assert CC_MASK in result


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
