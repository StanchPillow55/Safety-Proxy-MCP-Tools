"""
Smoke tests for Safety-Proxy Dashboard.

Validates core dashboard functionality without requiring full integration:
- Dashboard pages can be imported
- Utility functions work correctly
- Secret redaction is functioning
- Export functions work
- Offline stubs behave correctly
"""

import json
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
import pytest

# Add dashboard to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dashboard import utils


class TestSecretRedaction:
    """Test secret redaction functionality."""

    def test_redact_api_keys(self):
        """Test that API keys are redacted."""
        text = "Using key sk_live_123456789 for auth"
        redacted = utils.redact_secrets(text)
        assert "sk_live_123456789" not in redacted
        assert "sk_live_REDACTED" in redacted

    def test_redact_github_tokens(self):
        """Test that GitHub tokens are redacted."""
        text = "Token: ghp_abcdefghijklmnop"
        redacted = utils.redact_secrets(text)
        assert "ghp_abcdefghijklmnop" not in redacted
        assert "ghp_REDACTED" in redacted

    def test_redact_credit_cards(self):
        """Test that credit card numbers are redacted."""
        text = "Card: 4532-1234-5678-9010"
        redacted = utils.redact_secrets(text)
        assert "4532-1234-5678-9010" not in redacted
        assert "XXXX-XXXX-XXXX-XXXX" in redacted

    def test_redact_ssn(self):
        """Test that SSNs are redacted."""
        text = "SSN: 123-45-6789"
        redacted = utils.redact_secrets(text)
        assert "123-45-6789" not in redacted
        assert "XXX-XX-XXXX" in redacted

    def test_redact_dict_passwords(self):
        """Test that password fields in dicts are redacted."""
        data = {"username": "admin", "password": "secret123", "api_key": "sk_live_test"}
        redacted = utils.redact_dict(data)
        assert redacted["password"] == "REDACTED"
        assert redacted["api_key"] == "REDACTED"
        assert redacted["username"] == "admin"

    def test_redact_nested_dict(self):
        """Test that nested dictionaries are recursively redacted."""
        data = {
            "user": {"name": "admin", "credentials": {"password": "secret", "token": "ghp_xyz"}}
        }
        redacted = utils.redact_dict(data)
        assert redacted["user"]["credentials"]["password"] == "REDACTED"
        assert redacted["user"]["credentials"]["token"] == "REDACTED"
        assert redacted["user"]["name"] == "admin"

    def test_redact_dict_list(self):
        """Test that lists within dicts are redacted."""
        data = {
            "users": [
                {"name": "user1", "password": "pass1"},
                {"name": "user2", "password": "pass2"},
            ]
        }
        redacted = utils.redact_dict(data)
        # Check that password values are redacted, not keys
        assert redacted["users"][0]["password"] == "REDACTED"
        assert redacted["users"][1]["password"] == "REDACTED"
        assert "pass1" not in str(redacted["users"][0])
        assert "pass2" not in str(redacted["users"][1])


class TestHealthChecks:
    """Test health check functions with mocking."""

    @patch("httpx.get")
    def test_proxy_health_success(self, mock_get):
        """Test proxy health check success."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"status": "ok"}
        mock_get.return_value = mock_response

        result = utils.check_proxy_health()
        assert result["status"] == "healthy"

    @patch("httpx.get")
    def test_proxy_health_failure(self, mock_get):
        """Test proxy health check failure."""
        mock_get.side_effect = Exception("Connection refused")

        result = utils.check_proxy_health()
        assert result["status"] == "error"
        assert "error" in result

    @patch("dashboard.utils.create_engine")
    def test_db_health_success(self, mock_engine):
        """Test database health check success."""
        mock_conn = Mock()
        mock_engine.return_value.connect.return_value.__enter__ = Mock(return_value=mock_conn)
        mock_engine.return_value.connect.return_value.__exit__ = Mock(return_value=None)

        result = utils.check_db_health()
        assert result["status"] == "healthy"

    @patch("dashboard.utils.create_engine")
    def test_db_health_failure(self, mock_engine):
        """Test database health check failure."""
        mock_engine.side_effect = Exception("Connection failed")

        result = utils.check_db_health()
        assert result["status"] == "error"


class TestExportFunctions:
    """Test CSV and JSON export functionality."""

    def test_export_to_csv(self, tmp_path):
        """Test CSV export."""
        df = pd.DataFrame(
            {
                "id": [1, 2, 3],
                "tool": ["http.request", "fs.read", "db.query"],
                "allow": [True, True, False],
            }
        )

        output_file = tmp_path / "test_export.csv"
        utils.export_to_csv(df, str(output_file))

        assert output_file.exists()

        # Verify content
        loaded_df = pd.read_csv(output_file)
        assert len(loaded_df) == 3
        assert "tool" in loaded_df.columns

    def test_export_to_json(self, tmp_path):
        """Test JSON export."""
        df = pd.DataFrame(
            {
                "id": [1, 2, 3],
                "tool": ["http.request", "fs.read", "db.query"],
                "allow": [True, True, False],
            }
        )

        output_file = tmp_path / "test_export.json"
        utils.export_to_json(df, str(output_file))

        assert output_file.exists()

        # Verify content
        with open(output_file) as f:
            data = json.load(f)
        assert len(data) == 3
        assert data[0]["tool"] == "http.request"

    def test_export_empty_dataframe(self, tmp_path):
        """Test exporting empty DataFrame."""
        df = pd.DataFrame()

        output_file = tmp_path / "empty_export.csv"
        utils.export_to_csv(df, str(output_file))

        assert output_file.exists()


class TestOfflineStubs:
    """Test offline stub behavior when services are unavailable."""

    @patch("dashboard.utils.get_db_session")
    def test_get_decisions_offline(self, mock_session):
        """Test get_decisions returns empty DataFrame when DB is offline."""
        mock_session.side_effect = Exception("Database unavailable")

        df = utils.get_decisions(limit=10)
        assert isinstance(df, pd.DataFrame)
        assert df.empty

    @patch("dashboard.utils.get_db_session")
    def test_get_quick_stats_offline(self, mock_session):
        """Test get_quick_stats returns None when DB is offline."""
        mock_session.side_effect = Exception("Database unavailable")

        stats = utils.get_quick_stats()
        assert stats is None

    @patch("httpx.post")
    def test_make_proxy_request_offline(self, mock_post):
        """Test proxy request returns error when proxy is offline."""
        mock_post.side_effect = Exception("Connection refused")

        result = utils.make_proxy_request("test_tool", "test_op", {})
        assert result["status"] == "error"
        assert "error" in result


class TestDataFormatting:
    """Test data formatting utilities."""

    def test_format_timestamp_seconds(self):
        """Test timestamp formatting for recent times."""
        from datetime import datetime, timedelta

        dt = datetime.now() - timedelta(seconds=30)
        formatted = utils.format_timestamp(dt)
        assert "s ago" in formatted

    def test_format_timestamp_minutes(self):
        """Test timestamp formatting for minutes."""
        from datetime import datetime, timedelta

        dt = datetime.now() - timedelta(minutes=5)
        formatted = utils.format_timestamp(dt)
        assert "m ago" in formatted

    def test_format_timestamp_hours(self):
        """Test timestamp formatting for hours."""
        from datetime import datetime, timedelta

        dt = datetime.now() - timedelta(hours=3)
        formatted = utils.format_timestamp(dt)
        assert "h ago" in formatted

    def test_format_timestamp_days(self):
        """Test timestamp formatting for days."""
        from datetime import datetime, timedelta

        dt = datetime.now() - timedelta(days=2)
        formatted = utils.format_timestamp(dt)
        # Should show full date for >1 day
        assert "-" in formatted


class TestDashboardImports:
    """Smoke test that dashboard modules can be imported."""

    def test_import_app(self):
        """Test that main app can be imported."""
        try:
            from dashboard import app

            assert hasattr(app, "main")
        except ImportError as e:
            pytest.fail(f"Failed to import dashboard.app: {e}")

    def test_import_utils(self):
        """Test that utils can be imported."""
        try:
            from dashboard import utils

            assert hasattr(utils, "redact_secrets")
            assert hasattr(utils, "check_proxy_health")
            assert hasattr(utils, "export_to_csv")
        except ImportError as e:
            pytest.fail(f"Failed to import dashboard.utils: {e}")

    def test_import_dashboard_page(self):
        """Test that dashboard page can be imported."""
        try:
            from dashboard.pages import dashboard_page

            assert hasattr(dashboard_page, "render")
        except ImportError as e:
            pytest.fail(f"Failed to import dashboard_page: {e}")

    def test_import_demo_console_page(self):
        """Test that demo console page can be imported."""
        try:
            from dashboard.pages import demo_console_page

            assert hasattr(demo_console_page, "render")
        except ImportError as e:
            pytest.fail(f"Failed to import demo_console_page: {e}")

    def test_import_policy_editor_page(self):
        """Test that policy editor page can be imported."""
        try:
            from dashboard.pages import policy_editor_page

            assert hasattr(policy_editor_page, "render")
        except ImportError as e:
            pytest.fail(f"Failed to import policy_editor_page: {e}")


class TestProxyRequestBuilder:
    """Test proxy request construction."""

    @patch("httpx.post")
    def test_make_proxy_request_structure(self, mock_post):
        """Test that proxy requests are structured correctly."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "allow": True,
            "trace_id": "test_trace",
            "rationale": ["Allowed"],
        }
        mock_post.return_value = mock_response

        result = utils.make_proxy_request(
            tool="test_tool", op="test_op", args={"key": "value"}, agent_id="test_agent"
        )

        assert result["status"] == "allow"
        assert result["trace_id"] == "test_trace"

        # Verify request structure
        call_args = mock_post.call_args
        request_json = call_args[1]["json"]

        assert request_json["context"]["tool"] == "test_tool"
        assert request_json["context"]["op"] == "test_op"
        assert request_json["context"]["agent_id"] == "test_agent"
        assert request_json["input"] == {"key": "value"}


class TestAgainstTheRealProxy:
    """The dashboard's requests and queries, against the app and its database."""

    @pytest.fixture
    def proxy(self, tmp_path, monkeypatch):
        """The app in this process, writing to a temporary database that the dashboard reads."""
        from fastapi.testclient import TestClient
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        import proxy.decision_engine as engine
        from proxy.main import app
        from proxy.models import Base

        url = f"sqlite:///{tmp_path}/decisions.db"
        db = create_engine(url)
        Base.metadata.create_all(db)
        monkeypatch.setenv("OPA_ENABLED", "false")
        monkeypatch.setattr(utils, "DATABASE_URL", url)
        monkeypatch.setattr(utils, "PROXY_URL", "http://testserver")
        # The real writer saves in the background; the engine's fallback saves at once
        monkeypatch.setattr(engine, "get_decision_writer", lambda: None)
        monkeypatch.setattr(engine, "get_session", sessionmaker(bind=db))
        client = TestClient(app)
        monkeypatch.setattr(utils.httpx, "post", lambda u, json, timeout: client.post(u, json=json))

    def test_a_denial_is_shown_as_a_denial(self, proxy):
        """Denials come back with HTTP 200; the demo console used to show them as allowed."""
        result = utils.make_proxy_request(
            "http.request", "GET", {"url": "http://169.254.169.254/"}, agent_id="demo_console"
        )
        assert result["status"] == "deny"
        assert "DSL:deny" in result["rationale"]

        not_listed = utils.make_proxy_request("no_such_tool", "x", {}, agent_id="demo_console")
        assert not_listed["status"] == "deny"
        assert "allowlist" in not_listed["rationale"]

    def test_queries_find_the_decision(self, proxy):
        result = utils.make_proxy_request(
            "http.request", "GET", {"url": "http://169.254.169.254/"}, agent_id="demo_console"
        )
        rows = utils.get_decisions(tool_filter="http.request", allow_filter=False)
        assert list(rows["trace_id"]) == [result["trace_id"]]
        rule = rows["rules_hit"][0][0]
        assert len(utils.get_decisions(rule_filter=rule)) == 1
        assert utils.get_decisions(rule_filter=rule[:-1]).empty
        assert utils.get_decisions(allow_filter=True).empty
        assert utils.get_quick_stats()["total"] == 1
        assert rule in set(utils.get_rule_hit_counts()["rule"])
        assert len(utils.get_latency_distribution()) == 1
        assert utils.search_by_trace_id(result["trace_id"])[0]["tool"] == "http.request"

    def test_policy_editor_runs_the_policy(self, proxy):
        policy = "def evaluate(context, data):\n    return {'deny': data['path'] == '/etc'}"
        cases = [
            {"name": "right", "input": {"path": "/etc"}, "deny": True},
            {"name": "wrong", "input": {"path": "/tmp"}, "deny": True},
        ]
        result = utils.test_policy(policy, cases)
        assert result["valid"] is True
        assert [r["passed"] for r in result["results"]] == [True, False]
        assert utils.test_policy("def evaluate(", [])["valid"] is False


class TestSecurityConstraints:
    """Test that security constraints are enforced."""

    def test_no_secrets_in_redacted_output(self):
        """Test that common secrets don't appear in redacted output."""
        sensitive_data = {
            "api_key": "sk_live_real_key_12345",
            "password": "super_secret_password",
            "token": "ghp_github_token_xyz",
            "aws_key": "AKIAIOSFODNN7EXAMPLE",
            "credit_card": "4532-1234-5678-9010",
            "ssn": "123-45-6789",
        }

        redacted = utils.redact_dict(sensitive_data)
        redacted_str = str(redacted)

        # None of these should appear in output
        assert "sk_live_real_key" not in redacted_str
        assert "super_secret_password" not in redacted_str
        assert "ghp_github_token" not in redacted_str
        assert "4532-1234-5678-9010" not in redacted_str
        assert "123-45-6789" not in redacted_str

        # These should appear
        assert "REDACTED" in redacted_str

    def test_export_redacts_secrets(self, tmp_path):
        """Test that exports include redacted data."""
        df = pd.DataFrame(
            {
                "agent_id": ["user_sk_live_12345", "user_ghp_xyz"],
                "tool": ["http.request", "fs.read"],
            }
        )

        # Apply redaction before export
        df["agent_id"] = df["agent_id"].apply(utils.redact_secrets)

        output_file = tmp_path / "redacted_export.csv"
        utils.export_to_csv(df, str(output_file))

        # Read back and verify
        content = output_file.read_text()
        assert "sk_live_12345" not in content
        assert "ghp_xyz" not in content
        assert "REDACTED" in content


@pytest.mark.smoke
class TestDashboardSmoke:
    """High-level smoke tests for dashboard functionality."""

    def test_dashboard_utils_available(self):
        """Smoke test: verify all required utils are available."""
        required_functions = [
            "redact_secrets",
            "redact_dict",
            "check_proxy_health",
            "check_db_health",
            "get_decisions",
            "get_quick_stats",
            "export_to_csv",
            "export_to_json",
            "make_proxy_request",
        ]

        for func_name in required_functions:
            assert hasattr(utils, func_name), f"Missing function: {func_name}"

    def test_dashboard_pages_available(self):
        """Smoke test: verify all required pages are available."""
        try:
            from dashboard.pages import (
                dashboard_page,
                demo_console_page,
                documentation_page,
                policy_editor_page,
            )

            assert callable(dashboard_page.render)
            assert callable(demo_console_page.render)
            assert callable(policy_editor_page.render)
            assert callable(documentation_page.render)
        except ImportError as e:
            pytest.fail(f"Failed to import dashboard pages: {e}")

    def test_offline_mode_handles_gracefully(self):
        """Smoke test: verify offline mode doesn't crash."""
        with patch("dashboard.utils.get_db_session") as mock_session:
            mock_session.side_effect = Exception("DB offline")

            # These should return gracefully, not crash
            df = utils.get_decisions()
            assert isinstance(df, pd.DataFrame)

            stats = utils.get_quick_stats()
            assert stats is None or isinstance(stats, dict)

    def test_export_functions_work(self, tmp_path):
        """Smoke test: verify export functions complete without errors."""
        test_df = pd.DataFrame({"id": [1, 2], "tool": ["test1", "test2"], "allow": [True, False]})

        # Both should complete without raising
        csv_file = tmp_path / "test.csv"
        json_file = tmp_path / "test.json"

        utils.export_to_csv(test_df, str(csv_file))
        utils.export_to_json(test_df, str(json_file))

        assert csv_file.exists()
        assert json_file.exists()


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
