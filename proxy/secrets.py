"""Secret management via HashiCorp Vault.

Loads secrets from Vault instead of environment variables for production security.
Supports mock mode for development without actual Vault instance.
"""

import logging
import os
from typing import Any, Dict, Optional

import hvac

logger = logging.getLogger(__name__)


class MockVaultClient:
    """Mock Vault client for development without real Vault instance.
    
    Returns development/test secrets from environment or defaults.
    """

    def __init__(self):
        self.secrets = {
            # Database secrets
            "database/password": os.getenv("DEV_DB_PASSWORD", "devpassword"),
            
            # API keys and tokens
            "slack/webhook_url": os.getenv("DEV_SLACK_WEBHOOK", ""),
            "admin/api_key": os.getenv("DEV_ADMIN_KEY", "dev-admin-key-12345"),
            
            # Signing keys (use dev keys from .env if set)
            "signing/private_key": os.getenv("SIGN_PRIVATE_KEY", ""),
            "signing/public_key": os.getenv("SIGN_PUBLIC_KEY", ""),
            
            # OIDC secrets
            "oidc/client_secret": os.getenv("DEV_OIDC_SECRET", ""),
        }
        logger.info("MockVaultClient initialized for development")

    def read_secret(self, path: str) -> Optional[str]:
        """Read secret from mock storage.
        
        Args:
            path: Secret path (e.g., 'database/password')
            
        Returns:
            Secret value or None if not found
        """
        value = self.secrets.get(path)
        if value:
            logger.debug(f"Mock secret retrieved: {path}")
        else:
            logger.warning(f"Mock secret not found: {path}")
        return value

    def list_secrets(self, prefix: str = "") -> Dict[str, str]:
        """List all secrets with given prefix.
        
        Args:
            prefix: Path prefix to filter secrets
            
        Returns:
            Dict of matching secrets
        """
        if prefix:
            return {k: v for k, v in self.secrets.items() if k.startswith(prefix)}
        return self.secrets.copy()


class VaultClient:
    """HashiCorp Vault client for production secret management.
    
    Connects to Vault server using VAULT_ADDR and VAULT_TOKEN.
    Falls back to MockVaultClient if VAULT_ADDR not set or USE_MOCK_VAULT=true.
    """

    def __init__(self, vault_addr: Optional[str] = None, vault_token: Optional[str] = None):
        """Initialize Vault client.
        
        Args:
            vault_addr: Vault server address (defaults to VAULT_ADDR env var)
            vault_token: Vault auth token (defaults to VAULT_TOKEN env var)
        """
        self.vault_addr = vault_addr or os.getenv("VAULT_ADDR")
        self.vault_token = vault_token or os.getenv("VAULT_TOKEN")
        self.use_mock = os.getenv("USE_MOCK_VAULT", "false").lower() == "true"
        self.mount_point = os.getenv("VAULT_MOUNT_POINT", "secret")
        
        self.client: Optional[hvac.Client] = None
        self._mock_client: Optional[MockVaultClient] = None
        
        self._init_client()

    def _init_client(self):
        """Initialize Vault or mock client."""
        if self.use_mock or not self.vault_addr:
            if not self.vault_addr:
                logger.warning(
                    "VAULT_ADDR not set. Using MockVaultClient for development. "
                    "DO NOT use in production!"
                )
            else:
                logger.info("USE_MOCK_VAULT=true, using MockVaultClient")
            
            self._mock_client = MockVaultClient()
            return

        try:
            self.client = hvac.Client(url=self.vault_addr, token=self.vault_token)
            
            # Test connection
            if not self.client.is_authenticated():
                raise ValueError("Vault authentication failed")
            
            logger.info(f"Vault client connected: {self.vault_addr}")
            
        except Exception as e:
            logger.error(f"Failed to connect to Vault: {e}. Falling back to mock client.")
            self._mock_client = MockVaultClient()

    def read_secret(self, path: str) -> Optional[str]:
        """Read secret from Vault.
        
        Args:
            path: Secret path relative to mount point (e.g., 'database/password')
            
        Returns:
            Secret value or None if not found
        """
        if self._mock_client:
            return self._mock_client.read_secret(path)

        try:
            # Read from KV v2 (default for modern Vault)
            response = self.client.secrets.kv.v2.read_secret_version(
                path=path, mount_point=self.mount_point
            )
            
            # Extract the actual secret data
            secret_data = response["data"]["data"]
            
            # Assume single-value secrets stored as {"value": "secret"}
            # Or return the entire data dict as JSON string
            if "value" in secret_data:
                value = secret_data["value"]
                logger.debug(f"Secret retrieved from Vault: {path}")
                return value
            else:
                # Return first value if no "value" key
                value = next(iter(secret_data.values())) if secret_data else None
                logger.debug(f"Secret retrieved from Vault: {path}")
                return value
                
        except Exception as e:
            logger.error(f"Failed to read secret from Vault: {path}: {e}")
            return None

    def read_secret_dict(self, path: str) -> Dict[str, Any]:
        """Read secret as dictionary from Vault.
        
        Useful for secrets with multiple key-value pairs.
        
        Args:
            path: Secret path relative to mount point
            
        Returns:
            Secret data as dictionary
        """
        if self._mock_client:
            # Mock client returns string, convert to dict
            value = self._mock_client.read_secret(path)
            return {"value": value} if value else {}

        try:
            response = self.client.secrets.kv.v2.read_secret_version(
                path=path, mount_point=self.mount_point
            )
            return response["data"]["data"]
            
        except Exception as e:
            logger.error(f"Failed to read secret dict from Vault: {path}: {e}")
            return {}

    def write_secret(self, path: str, value: str):
        """Write secret to Vault.
        
        Args:
            path: Secret path
            value: Secret value to store
        """
        if self._mock_client:
            logger.warning(f"Cannot write to mock Vault: {path}")
            return

        try:
            self.client.secrets.kv.v2.create_or_update_secret(
                path=path, secret={"value": value}, mount_point=self.mount_point
            )
            logger.info(f"Secret written to Vault: {path}")
            
        except Exception as e:
            logger.error(f"Failed to write secret to Vault: {path}: {e}")


# Global Vault client instance
_vault_client: Optional[VaultClient] = None


def get_vault_client() -> VaultClient:
    """Get or create global Vault client instance."""
    global _vault_client
    if _vault_client is None:
        _vault_client = VaultClient()
    return _vault_client


def get_secret(path: str, default: Optional[str] = None) -> Optional[str]:
    """Convenience function to get secret from Vault.
    
    Args:
        path: Secret path
        default: Default value if secret not found
        
    Returns:
        Secret value or default
    """
    client = get_vault_client()
    value = client.read_secret(path)
    return value if value is not None else default


# Secret paths for common secrets
class SecretPaths:
    """Common secret paths for easy reference."""
    
    # Database
    DB_PASSWORD = "database/password"
    DB_URL = "database/url"
    
    # API Keys
    SLACK_WEBHOOK_URL = "slack/webhook_url"
    ADMIN_API_KEY = "admin/api_key"
    
    # Signing Keys
    SIGN_PRIVATE_KEY = "signing/private_key"
    SIGN_PUBLIC_KEY = "signing/public_key"
    
    # OIDC
    OIDC_CLIENT_SECRET = "oidc/client_secret"
    OIDC_CLIENT_ID = "oidc/client_id"
    
    # Redis
    REDIS_PASSWORD = "redis/password"
