"""Tests for policy bundle signing and verification.

Tests cover:
- Valid signature verification
- Invalid signature detection
- Missing signature file
- Tampered bundles
- Missing/invalid keys
- Policy bundle hash presence in decisions
- Slack alert emission on failures
"""

import base64
import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

from proxy.policy_manager import PolicyManager


@pytest.fixture
def temp_policy_dirs():
    """Create temporary policy directories with sample files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)

        # Create Rego directory with sample policy
        rego_dir = tmpdir / "rego"
        rego_dir.mkdir()
        (rego_dir / "test.rego").write_text(
            """
package test

deny[msg] {
    input.tool == "dangerous"
    msg := "Dangerous tool blocked"
}
"""
        )

        # Create DSL directory with sample policy
        dsl_dir = tmpdir / "dsl"
        dsl_dir.mkdir()
        (dsl_dir / "test.py").write_text(
            """
def check_request(request):
    if request.get('dangerous'):
        return {'deny': True, 'reason': 'Dangerous request'}
    return {'allow': True}
"""
        )

        # Create artifacts directory
        artifacts_dir = tmpdir / "artifacts" / "policy"
        artifacts_dir.mkdir(parents=True)

        yield {
            "rego_dir": rego_dir,
            "dsl_dir": dsl_dir,
            "artifacts_dir": artifacts_dir,
            "tmpdir": tmpdir,
        }


@pytest.fixture
def ed25519_keypair():
    """Generate Ed25519 keypair for testing."""
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()

    return {
        "private_key": private_key,
        "public_key": public_key,
        "private_key_b64": base64.b64encode(private_key.private_bytes_raw()).decode(),
        "public_key_b64": base64.b64encode(public_key.public_bytes_raw()).decode(),
    }


class TestPolicySigning:
    """Test policy bundle signing functionality."""

    def test_sign_policy_bundle_success(self, temp_policy_dirs, ed25519_keypair):
        """Test successful policy bundle signing."""
        # Import here to avoid import errors if script isn't in PYTHONPATH
        import sys

        sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
        from sign_policy import (
            compute_bundle_hash,
            load_policy_files,
            sign_bundle,
            save_signature_metadata,
        )

        # Load policy files
        rego_files, dsl_files = load_policy_files(
            temp_policy_dirs["rego_dir"], temp_policy_dirs["dsl_dir"]
        )

        assert len(rego_files) == 1
        assert len(dsl_files) == 1

        # Compute bundle hash
        bundle_hash = compute_bundle_hash(rego_files, dsl_files)
        assert len(bundle_hash) == 64  # SHA256 is 64 hex chars

        # Sign bundle
        signature = sign_bundle(bundle_hash, ed25519_keypair["private_key"])
        assert signature  # Should be non-empty base64 string

        # Save signature metadata
        save_signature_metadata(
            temp_policy_dirs["artifacts_dir"], bundle_hash, signature, "test_signer"
        )

        # Verify signature file exists
        sig_file = temp_policy_dirs["artifacts_dir"] / "signature.json"
        assert sig_file.exists()

        # Verify signature file contents
        with open(sig_file) as f:
            metadata = json.load(f)

        assert metadata["bundle_hash"] == f"sha256:{bundle_hash}"
        assert metadata["signature"] == signature
        assert metadata["algorithm"] == "Ed25519"
        assert metadata["signer"] == "test_signer"
        assert "timestamp" in metadata

    def test_compute_bundle_hash_deterministic(self, temp_policy_dirs):
        """Test that bundle hash computation is deterministic."""
        import sys

        sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
        from sign_policy import compute_bundle_hash, load_policy_files

        rego_files, dsl_files = load_policy_files(
            temp_policy_dirs["rego_dir"], temp_policy_dirs["dsl_dir"]
        )

        # Compute hash twice
        hash1 = compute_bundle_hash(rego_files, dsl_files)
        hash2 = compute_bundle_hash(rego_files, dsl_files)

        assert hash1 == hash2

    def test_sign_bundle_without_private_key(self, temp_policy_dirs):
        """Test signing fails without private key in environment."""
        import os
        import sys

        sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

        # Ensure SIGN_PRIVATE_KEY is not set
        old_key = os.environ.pop("SIGN_PRIVATE_KEY", None)
        try:
            from sign_policy import load_private_key

            with pytest.raises(ValueError, match="SIGN_PRIVATE_KEY"):
                load_private_key()
        finally:
            if old_key:
                os.environ["SIGN_PRIVATE_KEY"] = old_key


class TestPolicyVerification:
    """Test policy bundle signature verification."""

    def test_verify_valid_signature(self, temp_policy_dirs, ed25519_keypair, monkeypatch):
        """Test successful signature verification."""
        import sys

        sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
        from sign_policy import (
            compute_bundle_hash,
            load_policy_files,
            sign_bundle,
            save_signature_metadata,
        )

        # Set public key in environment
        monkeypatch.setenv("SIGN_PUBLIC_KEY", ed25519_keypair["public_key_b64"])

        # Load and sign policy bundle
        rego_files, dsl_files = load_policy_files(
            temp_policy_dirs["rego_dir"], temp_policy_dirs["dsl_dir"]
        )
        bundle_hash = compute_bundle_hash(rego_files, dsl_files)
        signature = sign_bundle(bundle_hash, ed25519_keypair["private_key"])
        save_signature_metadata(
            temp_policy_dirs["artifacts_dir"], bundle_hash, signature, "test"
        )

        # Create PolicyManager and verify
        policy_manager = PolicyManager(
            rego_dir=str(temp_policy_dirs["rego_dir"]),
            dsl_dir=str(temp_policy_dirs["dsl_dir"]),
            enable_watcher=False,
            signature_path=str(temp_policy_dirs["artifacts_dir"] / "signature.json"),
            enable_signature_verification=True,
        )

        # Should load successfully with valid signature
        result = policy_manager.reload_policies(who="test")
        assert result["success"] is True
        assert result["signature_verified"] is True
        assert result["bundle_hash"] == bundle_hash

    def test_reject_invalid_signature(self, temp_policy_dirs, ed25519_keypair, monkeypatch):
        """Test rejection of invalid signature."""
        import sys

        sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
        from sign_policy import (
            compute_bundle_hash,
            load_policy_files,
        )

        # Set public key in environment
        monkeypatch.setenv("SIGN_PUBLIC_KEY", ed25519_keypair["public_key_b64"])

        # Load policy files
        rego_files, dsl_files = load_policy_files(
            temp_policy_dirs["rego_dir"], temp_policy_dirs["dsl_dir"]
        )
        bundle_hash = compute_bundle_hash(rego_files, dsl_files)

        # Create signature file with invalid signature
        sig_file = temp_policy_dirs["artifacts_dir"] / "signature.json"
        with open(sig_file, "w") as f:
            json.dump(
                {
                    "bundle_hash": f"sha256:{bundle_hash}",
                    "signature": base64.b64encode(b"invalid_signature_bytes_here").decode(),
                    "algorithm": "Ed25519",
                    "timestamp": "2025-01-15T12:00:00Z",
                    "signer": "attacker",
                },
                f,
            )

        # Create PolicyManager - should fail verification
        policy_manager = PolicyManager(
            rego_dir=str(temp_policy_dirs["rego_dir"]),
            dsl_dir=str(temp_policy_dirs["dsl_dir"]),
            enable_watcher=False,
            signature_path=str(sig_file),
            enable_signature_verification=True,
        )

        # Reload should fail
        result = policy_manager.reload_policies(who="test")
        assert result["success"] is False
        assert result["error"] == "signature_verification_failed"

    def test_reject_tampered_bundle(self, temp_policy_dirs, ed25519_keypair, monkeypatch):
        """Test rejection of tampered policy bundle (hash mismatch)."""
        import sys

        sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
        from sign_policy import (
            compute_bundle_hash,
            load_policy_files,
            sign_bundle,
        )

        # Set public key in environment
        monkeypatch.setenv("SIGN_PUBLIC_KEY", ed25519_keypair["public_key_b64"])

        # Load original policy files and sign
        rego_files, dsl_files = load_policy_files(
            temp_policy_dirs["rego_dir"], temp_policy_dirs["dsl_dir"]
        )
        original_hash = compute_bundle_hash(rego_files, dsl_files)
        signature = sign_bundle(original_hash, ed25519_keypair["private_key"])

        # Save signature for original bundle
        sig_file = temp_policy_dirs["artifacts_dir"] / "signature.json"
        with open(sig_file, "w") as f:
            json.dump(
                {
                    "bundle_hash": f"sha256:{original_hash}",
                    "signature": signature,
                    "algorithm": "Ed25519",
                    "timestamp": "2025-01-15T12:00:00Z",
                    "signer": "admin",
                },
                f,
            )

        # Tamper with policy file (change content)
        (temp_policy_dirs["rego_dir"] / "test.rego").write_text(
            """
package test

deny[msg] {
    input.tool == "TAMPERED"
    msg := "Tampered policy"
}
"""
        )

        # Create PolicyManager - should detect hash mismatch
        policy_manager = PolicyManager(
            rego_dir=str(temp_policy_dirs["rego_dir"]),
            dsl_dir=str(temp_policy_dirs["dsl_dir"]),
            enable_watcher=False,
            signature_path=str(sig_file),
            enable_signature_verification=True,
        )

        # Reload should fail due to hash mismatch
        result = policy_manager.reload_policies(who="test")
        assert result["success"] is False
        assert result["error"] == "signature_verification_failed"

    def test_reject_missing_signature_file(self, temp_policy_dirs, ed25519_keypair, monkeypatch):
        """Test rejection when signature file is missing."""
        # Set public key in environment
        monkeypatch.setenv("SIGN_PUBLIC_KEY", ed25519_keypair["public_key_b64"])

        # Create PolicyManager without signature file
        policy_manager = PolicyManager(
            rego_dir=str(temp_policy_dirs["rego_dir"]),
            dsl_dir=str(temp_policy_dirs["dsl_dir"]),
            enable_watcher=False,
            signature_path=str(temp_policy_dirs["artifacts_dir"] / "nonexistent.json"),
            enable_signature_verification=True,
        )

        # Reload should fail
        result = policy_manager.reload_policies(who="test")
        assert result["success"] is False
        assert result["error"] == "signature_verification_failed"

    def test_verification_disabled_in_dev(self, temp_policy_dirs, monkeypatch):
        """Test that verification can be disabled for development."""
        # No public key set
        monkeypatch.delenv("SIGN_PUBLIC_KEY", raising=False)

        # Create PolicyManager with verification disabled
        policy_manager = PolicyManager(
            rego_dir=str(temp_policy_dirs["rego_dir"]),
            dsl_dir=str(temp_policy_dirs["dsl_dir"]),
            enable_watcher=False,
            signature_path=str(temp_policy_dirs["artifacts_dir"] / "signature.json"),
            enable_signature_verification=False,
        )

        # Should load successfully without signature
        result = policy_manager.reload_policies(who="test")
        assert result["success"] is True
        assert result.get("signature_verified") is False

    def test_verification_skipped_without_public_key(self, temp_policy_dirs, monkeypatch):
        """Test that verification is skipped if public key is not set."""
        # No public key set
        monkeypatch.delenv("SIGN_PUBLIC_KEY", raising=False)

        # Create PolicyManager with verification enabled but no key
        policy_manager = PolicyManager(
            rego_dir=str(temp_policy_dirs["rego_dir"]),
            dsl_dir=str(temp_policy_dirs["dsl_dir"]),
            enable_watcher=False,
            signature_path=str(temp_policy_dirs["artifacts_dir"] / "signature.json"),
            enable_signature_verification=True,
        )

        # Should load successfully (verification skipped with warning)
        result = policy_manager.reload_policies(who="test")
        assert result["success"] is True


class TestSlackAlerting:
    """Test Slack alerting for signature verification failures."""

    def test_alert_on_invalid_signature(self, temp_policy_dirs, ed25519_keypair, monkeypatch):
        """Test that Slack alert is sent on invalid signature."""
        monkeypatch.setenv("SIGN_PUBLIC_KEY", ed25519_keypair["public_key_b64"])
        monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/test")

        # Create invalid signature
        sig_file = temp_policy_dirs["artifacts_dir"] / "signature.json"
        with open(sig_file, "w") as f:
            json.dump(
                {
                    "bundle_hash": "sha256:invalid",
                    "signature": base64.b64encode(b"invalid").decode(),
                    "algorithm": "Ed25519",
                    "timestamp": "2025-01-15T12:00:00Z",
                    "signer": "test",
                },
                f,
            )

        # Mock httpx.post to capture alert
        with patch("httpx.post") as mock_post:
            mock_response = Mock()
            mock_response.raise_for_status = Mock()
            mock_post.return_value = mock_response

            # Create PolicyManager
            policy_manager = PolicyManager(
                rego_dir=str(temp_policy_dirs["rego_dir"]),
                dsl_dir=str(temp_policy_dirs["dsl_dir"]),
                enable_watcher=False,
                signature_path=str(sig_file),
                enable_signature_verification=True,
            )

            # Reload should fail and send alert
            result = policy_manager.reload_policies(who="test")
            assert result["success"] is False

            # Give background thread time to send alert
            import time

            time.sleep(0.5)

            # Verify alert was sent
            assert mock_post.called

    def test_no_alert_when_slack_disabled(self, temp_policy_dirs, ed25519_keypair, monkeypatch):
        """Test no alert is sent when Slack is disabled."""
        monkeypatch.setenv("SIGN_PUBLIC_KEY", ed25519_keypair["public_key_b64"])
        monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)

        # Create invalid signature
        sig_file = temp_policy_dirs["artifacts_dir"] / "signature.json"
        with open(sig_file, "w") as f:
            json.dump(
                {
                    "bundle_hash": "sha256:invalid",
                    "signature": base64.b64encode(b"invalid").decode(),
                    "algorithm": "Ed25519",
                    "timestamp": "2025-01-15T12:00:00Z",
                    "signer": "test",
                },
                f,
            )

        # Mock httpx.post - should not be called
        with patch("httpx.post") as mock_post:
            policy_manager = PolicyManager(
                rego_dir=str(temp_policy_dirs["rego_dir"]),
                dsl_dir=str(temp_policy_dirs["dsl_dir"]),
                enable_watcher=False,
                signature_path=str(sig_file),
                enable_signature_verification=True,
            )

            result = policy_manager.reload_policies(who="test")
            assert result["success"] is False

            # Give background thread time (if it tried)
            import time

            time.sleep(0.3)

            # Should not send alert when disabled
            assert not mock_post.called


class TestBundleHashInDecisions:
    """Test that policy_bundle_sha256 is present in all decisions."""

    def test_bundle_hash_in_decision_attributes(self, temp_policy_dirs, monkeypatch):
        """Test that bundle hash is available for inclusion in decision traces."""
        # Disable verification for simplicity
        monkeypatch.delenv("SIGN_PUBLIC_KEY", raising=False)

        # Create PolicyManager
        policy_manager = PolicyManager(
            rego_dir=str(temp_policy_dirs["rego_dir"]),
            dsl_dir=str(temp_policy_dirs["dsl_dir"]),
            enable_watcher=False,
            enable_signature_verification=False,
        )

        # Reload policies
        result = policy_manager.reload_policies(who="test")
        assert result["success"] is True

        # Get bundle hash
        bundle_hash = policy_manager.get_bundle_hash()
        assert bundle_hash != "unknown"
        assert len(bundle_hash) == 64  # SHA256

    def test_bundle_hash_returned_in_reload_result(self, temp_policy_dirs, monkeypatch):
        """Test that bundle hash is returned in reload result."""
        monkeypatch.delenv("SIGN_PUBLIC_KEY", raising=False)

        policy_manager = PolicyManager(
            rego_dir=str(temp_policy_dirs["rego_dir"]),
            dsl_dir=str(temp_policy_dirs["dsl_dir"]),
            enable_watcher=False,
            enable_signature_verification=False,
        )

        result = policy_manager.reload_policies(who="test")
        assert result["success"] is True
        assert "bundle_hash" in result
        assert len(result["bundle_hash"]) == 64


class TestEdgeCases:
    """Test edge cases and error conditions."""

    def test_unsupported_algorithm(self, temp_policy_dirs, ed25519_keypair, monkeypatch):
        """Test rejection of unsupported signature algorithm."""
        monkeypatch.setenv("SIGN_PUBLIC_KEY", ed25519_keypair["public_key_b64"])

        # Create signature with unsupported algorithm
        sig_file = temp_policy_dirs["artifacts_dir"] / "signature.json"
        with open(sig_file, "w") as f:
            json.dump(
                {
                    "bundle_hash": "sha256:abc123",
                    "signature": "fake_sig",
                    "algorithm": "RSA",  # Unsupported
                    "timestamp": "2025-01-15T12:00:00Z",
                    "signer": "test",
                },
                f,
            )

        policy_manager = PolicyManager(
            rego_dir=str(temp_policy_dirs["rego_dir"]),
            dsl_dir=str(temp_policy_dirs["dsl_dir"]),
            enable_watcher=False,
            signature_path=str(sig_file),
            enable_signature_verification=True,
        )

        result = policy_manager.reload_policies(who="test")
        assert result["success"] is False
        assert result["error"] == "signature_verification_failed"

    def test_malformed_signature_file(self, temp_policy_dirs, ed25519_keypair, monkeypatch):
        """Test handling of malformed signature file."""
        monkeypatch.setenv("SIGN_PUBLIC_KEY", ed25519_keypair["public_key_b64"])

        # Create malformed signature file
        sig_file = temp_policy_dirs["artifacts_dir"] / "signature.json"
        with open(sig_file, "w") as f:
            f.write("not valid json {{{")

        policy_manager = PolicyManager(
            rego_dir=str(temp_policy_dirs["rego_dir"]),
            dsl_dir=str(temp_policy_dirs["dsl_dir"]),
            enable_watcher=False,
            signature_path=str(sig_file),
            enable_signature_verification=True,
        )

        result = policy_manager.reload_policies(who="test")
        assert result["success"] is False
        assert result["error"] == "signature_verification_failed"

    def test_invalid_public_key_format(self, temp_policy_dirs, monkeypatch):
        """Test handling of invalid public key format."""
        # Set invalid public key
        monkeypatch.setenv("SIGN_PUBLIC_KEY", "not_base64_!@#$")

        policy_manager = PolicyManager(
            rego_dir=str(temp_policy_dirs["rego_dir"]),
            dsl_dir=str(temp_policy_dirs["dsl_dir"]),
            enable_watcher=False,
            signature_path=str(temp_policy_dirs["artifacts_dir"] / "signature.json"),
            enable_signature_verification=True,
        )

        # Should load with warning (verification skipped)
        result = policy_manager.reload_policies(who="test")
        # Verification is skipped if public key fails to load
        assert result["success"] is True
