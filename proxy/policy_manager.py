"""Policy Manager - Hot-reload policies with audit logging.

Features:
- File watcher for policies/rego and policies/dsl
- Hot-reload on file changes (<2s)
- Audit logging (who, when, paths, hash)
- Rollback capability
- Thread-safe policy access
- Ed25519 signature verification for policy bundles
"""

import base64
import hashlib
import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PublicKey,
)
from watchdog.events import (
    FileSystemEventHandler,
)
from watchdog.observers import Observer

logger = logging.getLogger(__name__)


class PolicyAuditLog:
    """Audit log for policy changes."""

    def __init__(self, log_file: str = "policy_audit.log"):
        self.log_file = log_file
        self._lock = threading.Lock()

    def log_reload(
        self,
        who: str,
        paths: List[str],
        bundle_hash: str,
        success: bool,
        error: Optional[str] = None,
    ):
        """Log a policy reload event."""
        with self._lock:
            timestamp = datetime.utcnow().isoformat() + "Z"

            log_entry = {
                "timestamp": timestamp,
                "who": who,
                "event": "policy_reload",
                "paths": paths,
                "bundle_hash": bundle_hash,
                "success": success,
                "error": error,
            }

            try:
                with open(self.log_file, "a") as f:
                    import json

                    f.write(json.dumps(log_entry) + "\n")

                logger.info(f"Policy reload logged: hash={bundle_hash[:16]}, paths={len(paths)}")
            except Exception as e:
                logger.error(f"Failed to write audit log: {e}")


class PolicyFileHandler(FileSystemEventHandler):
    """Handler for policy file changes."""

    def __init__(self, policy_manager: "PolicyManager"):
        self.policy_manager = policy_manager
        self._last_reload = 0
        self._reload_cooldown = 0.5  # 500ms cooldown to debounce

    def on_modified(self, event):
        """Handle file modification."""
        if event.is_directory:
            return

        if event.src_path.endswith((".rego", ".py")):
            self._trigger_reload(event.src_path)

    def on_created(self, event):
        """Handle file creation."""
        if event.is_directory:
            return

        if event.src_path.endswith((".rego", ".py")):
            self._trigger_reload(event.src_path)

    def on_deleted(self, event):
        """Handle file deletion."""
        if event.is_directory:
            return

        if event.src_path.endswith((".rego", ".py")):
            self._trigger_reload(event.src_path)

    def _trigger_reload(self, path: str):
        """Trigger policy reload with debouncing."""
        now = time.time()
        if now - self._last_reload < self._reload_cooldown:
            return

        self._last_reload = now
        logger.info(f"Policy file changed: {path}")

        # Trigger reload in background thread
        threading.Thread(
            target=self.policy_manager.reload_policies, args=("file_watcher",), daemon=True
        ).start()


class PolicyManager:
    """
    Manages policy hot-reload and versioning.

    Features:
    - File watching with automatic reload
    - Bundle hash computation
    - Audit logging
    - Thread-safe access
    - Rollback capability
    - Ed25519 signature verification
    """

    def __init__(
        self,
        rego_dir: str = "policies/rego",
        dsl_dir: str = "policies/dsl",
        enable_watcher: bool = True,
        signature_path: str = "artifacts/policy/signature.json",
        enable_signature_verification: bool = True,
    ):
        self.rego_dir = Path(rego_dir)
        self.dsl_dir = Path(dsl_dir)
        self.signature_path = Path(signature_path)
        self.enable_signature_verification = enable_signature_verification

        # Thread-safe state
        self._lock = threading.RLock()
        self._current_bundle_hash = None
        self._current_rego_files = {}
        self._current_dsl_files = {}
        self._policy_history = []  # For rollback

        # Signature verification
        self._public_key = self._load_public_key() if enable_signature_verification else None
        self._signature_verified = False
        # A key that cannot be read must not silently switch verification off
        self._key_unusable = (
            enable_signature_verification
            and bool(os.getenv("SIGN_PUBLIC_KEY"))
            and self._public_key is None
        )
        self._signature_failed = False

        # Audit logging
        self.audit_log = PolicyAuditLog()

        # File watcher
        self.observer = None
        if enable_watcher:
            self._start_watcher()

        # Load policies initially
        self.reload_policies(who="initialization")

    def _load_public_key(self) -> Optional[Ed25519PublicKey]:
        """Load Ed25519 public key from environment.

        Returns:
            Ed25519PublicKey instance or None if disabled
        """
        public_key_b64 = os.getenv("SIGN_PUBLIC_KEY")
        if not public_key_b64:
            logger.warning(
                "SIGN_PUBLIC_KEY not set. Policy signature verification disabled. "
                "This is acceptable for development but should be enabled in production."
            )
            return None

        try:
            public_key_bytes = base64.b64decode(public_key_b64)
            if len(public_key_bytes) != 32:
                raise ValueError(
                    f"Invalid public key length: {len(public_key_bytes)} (expected 32)"
                )

            public_key = Ed25519PublicKey.from_public_bytes(public_key_bytes)
            logger.info("Loaded Ed25519 public key for signature verification")
            return public_key
        except Exception as e:
            logger.error(f"Failed to load public key: {e}")
            return None

    def _verify_signature(self, bundle_hash: str) -> bool:
        """Verify policy bundle signature.

        Args:
            bundle_hash: Hex-encoded SHA256 hash of policy bundle

        Returns:
            True if signature is valid or verification disabled, False otherwise
        """
        # Skip verification if disabled or no public key
        if not self.enable_signature_verification or not self._public_key:
            logger.debug("Signature verification disabled")
            return True

        try:
            # Load signature metadata
            if not self.signature_path.exists():
                logger.error(f"Signature file not found: {self.signature_path}")
                self._emit_signature_alert(
                    bundle_hash, "missing_signature", "Signature file not found"
                )
                return False

            with open(self.signature_path, "r") as f:
                sig_metadata = json.load(f)

            # Extract signature components
            stored_hash = sig_metadata.get("bundle_hash", "").replace("sha256:", "")
            signature_b64 = sig_metadata.get("signature")
            algorithm = sig_metadata.get("algorithm")

            # Validate metadata
            if algorithm != "Ed25519":
                logger.error(f"Unsupported signature algorithm: {algorithm}")
                self._emit_signature_alert(
                    bundle_hash, "unsupported_algorithm", f"Algorithm {algorithm} not supported"
                )
                return False

            # Check hash match
            if stored_hash != bundle_hash:
                logger.error(
                    f"Bundle hash mismatch: expected {stored_hash[:16]}..., "
                    f"got {bundle_hash[:16]}..."
                )
                self._emit_signature_alert(
                    bundle_hash,
                    "hash_mismatch",
                    f"Expected {stored_hash[:16]}, got {bundle_hash[:16]}",
                )
                return False

            # Verify signature
            signature_bytes = base64.b64decode(signature_b64)
            hash_bytes = bytes.fromhex(bundle_hash)

            try:
                self._public_key.verify(signature_bytes, hash_bytes)
                logger.info(f"✓ Policy bundle signature verified: {bundle_hash[:16]}...")
                return True
            except InvalidSignature:
                logger.error(f"Invalid signature for bundle {bundle_hash[:16]}...")
                self._emit_signature_alert(
                    bundle_hash, "invalid_signature", "Ed25519 signature verification failed"
                )
                return False

        except Exception as e:
            logger.error(f"Signature verification error: {e}", exc_info=True)
            self._emit_signature_alert(bundle_hash, "verification_error", str(e))
            return False

    def _emit_signature_alert(self, bundle_hash: str, error_type: str, details: str):
        """Emit Slack alert for signature verification failure.

        Args:
            bundle_hash: Bundle hash that failed verification
            error_type: Type of error (missing_signature, invalid_signature, etc.)
            details: Additional error details
        """
        try:
            # Import here to avoid circular dependency
            from proxy.slack_alerter import SlackAlerter

            alerter = SlackAlerter()
            if alerter.enabled:
                # Create a custom alert message for signature failures
                import httpx

                message = {
                    "text": "🔒 *Policy Signature Verification Failed*",
                    "blocks": [
                        {
                            "type": "header",
                            "text": {
                                "type": "plain_text",
                                "text": "🔒 Policy Signature Verification Failed",
                            },
                        },
                        {
                            "type": "section",
                            "fields": [
                                {"type": "mrkdwn", "text": f"*Error Type:*\n`{error_type}`"},
                                {
                                    "type": "mrkdwn",
                                    "text": f"*Bundle Hash:*\n`{bundle_hash[:32]}...`",
                                },
                            ],
                        },
                        {
                            "type": "section",
                            "text": {
                                "type": "mrkdwn",
                                "text": f"*Details:*\n```{details}```",
                            },
                        },
                    ],
                }

                # Send via webhook in background
                def send():
                    try:
                        response = httpx.post(alerter.webhook_url, json=message, timeout=5.0)
                        response.raise_for_status()
                        logger.info("Signature verification alert sent to Slack")
                    except Exception as e:
                        logger.warning(f"Failed to send signature alert to Slack: {e}")

                threading.Thread(target=send, daemon=True).start()
            else:
                logger.debug("Slack alerting disabled, skipping signature alert")

        except Exception as e:
            logger.warning(f"Failed to emit signature alert: {e}")

    def _start_watcher(self):
        """Start file watcher for policy directories."""
        try:
            self.observer = Observer()
            handler = PolicyFileHandler(self)

            # Watch rego directory
            if self.rego_dir.exists():
                self.observer.schedule(handler, str(self.rego_dir), recursive=True)
                logger.info(f"Watching Rego policies: {self.rego_dir}")

            # Watch DSL directory
            if self.dsl_dir.exists():
                self.observer.schedule(handler, str(self.dsl_dir), recursive=True)
                logger.info(f"Watching DSL policies: {self.dsl_dir}")

            self.observer.start()
            logger.info("Policy file watcher started")
        except Exception as e:
            logger.error(f"Failed to start policy watcher: {e}")

    def reload_policies(self, who: str = "manual") -> Dict[str, Any]:
        """
        Reload all policies from disk.

        Args:
            who: Who triggered the reload (for audit log)

        Returns:
            Dict with reload status
        """
        start_time = time.time()

        with self._lock:
            try:
                # Load Rego files
                rego_files = {}
                changed_paths = []

                if self.rego_dir.exists():
                    for file_path in self.rego_dir.rglob("*.rego"):
                        with open(file_path, "r") as f:
                            content = f.read()
                            rego_files[str(file_path)] = content
                            changed_paths.append(str(file_path))

                # Load DSL files
                dsl_files = {}
                if self.dsl_dir.exists():
                    for file_path in self.dsl_dir.rglob("*.py"):
                        with open(file_path, "r") as f:
                            content = f.read()
                            dsl_files[str(file_path)] = content
                            changed_paths.append(str(file_path))

                # Compute bundle hash
                bundle_hash = self._compute_bundle_hash(rego_files, dsl_files)

                # Verify signature
                self._signature_failed = not self._verify_signature(bundle_hash)
                if self._signature_failed:
                    error_msg = f"Policy bundle signature verification failed for hash {bundle_hash[:16]}..."
                    logger.error(error_msg)

                    # Audit log failure
                    self.audit_log.log_reload(
                        who=who,
                        paths=changed_paths,
                        bundle_hash=bundle_hash,
                        success=False,
                        error="signature_verification_failed",
                    )

                    return {
                        "success": False,
                        "changed": False,
                        "error": "signature_verification_failed",
                        "bundle_hash": bundle_hash,
                        "latency_ms": int((time.time() - start_time) * 1000),
                    }

                # Check if anything changed
                if bundle_hash == self._current_bundle_hash:
                    logger.debug("No policy changes detected")
                    return {
                        "success": True,
                        "changed": False,
                        "bundle_hash": bundle_hash,
                        "signature_verified": self.enable_signature_verification,
                        "latency_ms": int((time.time() - start_time) * 1000),
                    }

                # Save current state to history (for rollback)
                if self._current_bundle_hash:
                    self._policy_history.append(
                        {
                            "bundle_hash": self._current_bundle_hash,
                            "rego_files": self._current_rego_files.copy(),
                            "dsl_files": self._current_dsl_files.copy(),
                            "timestamp": datetime.utcnow(),
                        }
                    )

                    # Keep last 10 versions
                    if len(self._policy_history) > 10:
                        self._policy_history.pop(0)

                # Update current state
                self._current_rego_files = rego_files
                self._current_dsl_files = dsl_files
                self._current_bundle_hash = bundle_hash
                self._signature_verified = True

                latency_ms = int((time.time() - start_time) * 1000)

                # Audit log
                self.audit_log.log_reload(
                    who=who, paths=changed_paths, bundle_hash=bundle_hash, success=True
                )

                logger.info(
                    f"Policies reloaded: hash={bundle_hash[:16]}, "
                    f"rego={len(rego_files)}, dsl={len(dsl_files)}, "
                    f"signature_verified={self.enable_signature_verification}, "
                    f"latency={latency_ms}ms"
                )

                return {
                    "success": True,
                    "changed": True,
                    "bundle_hash": bundle_hash,
                    "rego_count": len(rego_files),
                    "dsl_count": len(dsl_files),
                    "signature_verified": self.enable_signature_verification,
                    "latency_ms": latency_ms,
                }

            except Exception as e:
                logger.error(f"Failed to reload policies: {e}", exc_info=True)

                # Audit log failure
                self.audit_log.log_reload(
                    who=who,
                    paths=changed_paths if "changed_paths" in locals() else [],
                    bundle_hash="error",
                    success=False,
                    error=str(e),
                )

                return {
                    "success": False,
                    "changed": False,
                    "error": str(e),
                    "latency_ms": int((time.time() - start_time) * 1000),
                }

    def _compute_bundle_hash(self, rego_files: Dict[str, str], dsl_files: Dict[str, str]) -> str:
        """Compute SHA256 hash of policy bundle."""
        hasher = hashlib.sha256()

        # Hash rego files (sorted by path)
        for path in sorted(rego_files.keys()):
            hasher.update(path.encode("utf-8"))
            hasher.update(rego_files[path].encode("utf-8"))

        # Hash DSL files (sorted by path)
        for path in sorted(dsl_files.keys()):
            hasher.update(path.encode("utf-8"))
            hasher.update(dsl_files[path].encode("utf-8"))

        return hasher.hexdigest()

    def signature_rejected(self) -> bool:
        """True if signing is configured and the policies on disk did not verify."""
        with self._lock:
            return self._key_unusable or self._signature_failed

    def get_bundle_hash(self) -> str:
        """Get current bundle hash."""
        with self._lock:
            return self._current_bundle_hash or "unknown"

    def get_rego_files(self) -> Dict[str, str]:
        """Get current rego files."""
        with self._lock:
            return self._current_rego_files.copy()

    def get_dsl_files(self) -> Dict[str, str]:
        """Get current DSL files."""
        with self._lock:
            return self._current_dsl_files.copy()

    def rollback(self, version: int = -1) -> Dict[str, Any]:
        """
        Rollback to a previous policy version.

        Args:
            version: Version index (-1 for most recent, -2 for second most recent, etc.)

        Returns:
            Dict with rollback status
        """
        with self._lock:
            if not self._policy_history:
                return {"success": False, "error": "No history available"}

            try:
                # Get version from history
                version_data = self._policy_history[version]

                # Restore previous state
                self._current_rego_files = version_data["rego_files"].copy()
                self._current_dsl_files = version_data["dsl_files"].copy()
                self._current_bundle_hash = version_data["bundle_hash"]

                logger.info(f"Rolled back to version: {version_data['bundle_hash'][:16]}")

                # Audit log
                self.audit_log.log_reload(
                    who="rollback",
                    paths=["rollback"],
                    bundle_hash=version_data["bundle_hash"],
                    success=True,
                )

                return {
                    "success": True,
                    "bundle_hash": version_data["bundle_hash"],
                    "timestamp": version_data["timestamp"].isoformat(),
                }

            except IndexError:
                return {"success": False, "error": f"Version {version} not found"}
            except Exception as e:
                logger.error(f"Rollback failed: {e}")
                return {"success": False, "error": str(e)}

    def get_history(self) -> List[Dict[str, Any]]:
        """Get policy version history."""
        with self._lock:
            return [
                {
                    "bundle_hash": h["bundle_hash"],
                    "timestamp": h["timestamp"].isoformat(),
                    "rego_count": len(h["rego_files"]),
                    "dsl_count": len(h["dsl_files"]),
                }
                for h in self._policy_history
            ]

    def stop(self):
        """Stop the policy manager and file watcher."""
        if self.observer:
            self.observer.stop()
            self.observer.join()
            logger.info("Policy file watcher stopped")


# Global policy manager instance
_policy_manager = None


def get_policy_manager() -> PolicyManager:
    """Get or create global policy manager."""
    global _policy_manager
    if _policy_manager is None:
        _policy_manager = PolicyManager(
            signature_path=os.getenv("SIGNATURE_PATH", "artifacts/policy/signature.json"),
            enable_signature_verification=os.getenv("ENABLE_SIGNATURE_VERIFICATION", "true").lower()
            == "true",
        )
    return _policy_manager
