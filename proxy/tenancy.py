"""Multi-tenant support for Safety-Proxy.

Provides per-tenant:
- Policy bundles and signing keys
- API key authentication
- Rate limits and quotas
- Data partitioning
- Metrics isolation

Tenant isolation ensures cross-tenant access is blocked and all data
is properly partitioned by tenant_id.
"""

import hashlib
import logging
import os
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set

import yaml

logger = logging.getLogger(__name__)

# Context variable for current tenant (request-scoped)
_current_tenant: ContextVar[Optional["TenantConfig"]] = ContextVar(
    "_current_tenant", default=None
)


@dataclass
class TenantConfig:
    """Configuration for a single tenant.
    
    Each tenant has isolated:
    - Policy bundles
    - API keys for authentication
    - Rate limits
    - Data partitioning (tenant_id in DB)
    - Metrics labels
    """
    
    tenant_id: str
    name: str
    enabled: bool = True
    
    # Authentication
    api_keys: Set[str] = field(default_factory=set)
    
    # Policy configuration
    policy_bundle_path: Optional[str] = None
    policy_signing_key_path: Optional[str] = None
    
    # Rate limits (per-tenant overrides)
    rate_limit_rpm: Optional[int] = None  # Requests per minute
    rate_limit_burst: Optional[int] = None  # Burst allowance
    
    # Tool allowlist (per-tenant overrides)
    allowed_tools: Optional[Set[str]] = None
    
    # Quotas and limits
    max_requests_per_day: Optional[int] = None
    max_storage_mb: Optional[int] = None
    
    # Metadata
    created_at: datetime = field(default_factory=datetime.utcnow)
    contact_email: Optional[str] = None
    
    def __post_init__(self):
        """Validate tenant configuration."""
        if not self.tenant_id:
            raise ValueError("tenant_id is required")
        
        # Validate tenant_id format (alphanumeric, hyphen, underscore only)
        if not all(c.isalnum() or c in "-_" for c in self.tenant_id):
            raise ValueError(
                f"tenant_id must be alphanumeric with hyphens/underscores: {self.tenant_id}"
            )
        
        # Ensure api_keys is a set
        if isinstance(self.api_keys, list):
            self.api_keys = set(self.api_keys)
        
        # Ensure allowed_tools is a set if provided
        if self.allowed_tools and isinstance(self.allowed_tools, list):
            self.allowed_tools = set(self.allowed_tools)
    
    def has_api_key(self, api_key: str) -> bool:
        """Check if API key belongs to this tenant.
        
        Args:
            api_key: API key to check
            
        Returns:
            True if API key is valid for this tenant
        """
        return api_key in self.api_keys
    
    def is_tool_allowed(self, tool: str) -> bool:
        """Check if tool is allowed for this tenant.
        
        Args:
            tool: Tool name
            
        Returns:
            True if tool is allowed (or no allowlist configured)
        """
        if self.allowed_tools is None:
            # No allowlist - allow all tools
            return True
        
        return tool in self.allowed_tools
    
    def get_rate_limit_rpm(self, default: int) -> int:
        """Get rate limit RPM for this tenant.
        
        Args:
            default: Default RPM if no tenant override
            
        Returns:
            Rate limit in requests per minute
        """
        return self.rate_limit_rpm if self.rate_limit_rpm is not None else default
    
    def get_rate_limit_burst(self, default: int) -> int:
        """Get rate limit burst for this tenant.
        
        Args:
            default: Default burst if no tenant override
            
        Returns:
            Burst allowance
        """
        return self.rate_limit_burst if self.rate_limit_burst is not None else default
    
    def to_dict(self) -> Dict:
        """Export tenant config as dictionary (excluding sensitive data).
        
        Returns:
            Dictionary representation
        """
        return {
            "tenant_id": self.tenant_id,
            "name": self.name,
            "enabled": self.enabled,
            "has_api_keys": len(self.api_keys) > 0,
            "policy_bundle_configured": bool(self.policy_bundle_path),
            "rate_limit_rpm": self.rate_limit_rpm,
            "rate_limit_burst": self.rate_limit_burst,
            "allowed_tools_count": len(self.allowed_tools) if self.allowed_tools else None,
            "created_at": self.created_at.isoformat(),
            "contact_email": self.contact_email,
        }


class TenantManager:
    """Manages multi-tenant configuration and tenant lookup.
    
    Loads tenant configurations from YAML and provides:
    - Tenant lookup by API key
    - Tenant validation
    - Tenant registry
    """
    
    def __init__(self, config_path: Optional[str] = None):
        """Initialize tenant manager.
        
        Args:
            config_path: Path to tenants.yaml configuration file
        """
        self.config_path = config_path or os.getenv(
            "TENANTS_CONFIG_PATH", "config/tenants.yaml"
        )
        self.tenants: Dict[str, TenantConfig] = {}
        self.api_key_to_tenant: Dict[str, str] = {}  # API key -> tenant_id
        self.enabled = os.getenv("MULTI_TENANT_ENABLED", "false").lower() == "true"
        
        if self.enabled:
            self.load_tenants()
            logger.info(f"Multi-tenant mode enabled: {len(self.tenants)} tenants loaded")
        else:
            # Single-tenant mode - create default tenant
            self._create_default_tenant()
            logger.info("Single-tenant mode (multi-tenancy disabled)")
    
    def _create_default_tenant(self):
        """Create default tenant for single-tenant mode."""
        default_tenant = TenantConfig(
            tenant_id="default",
            name="Default Tenant",
            enabled=True,
            api_keys=set(),  # No API key required in single-tenant mode
        )
        self.tenants["default"] = default_tenant
        logger.info("Created default tenant for single-tenant mode")
    
    def load_tenants(self):
        """Load tenant configurations from YAML file."""
        config_file = Path(self.config_path)
        
        if not config_file.exists():
            logger.warning(
                f"Tenants config file not found: {config_file}. "
                "Creating default tenant only."
            )
            self._create_default_tenant()
            return
        
        try:
            with open(config_file) as f:
                data = yaml.safe_load(f)
            
            if not data or "tenants" not in data:
                logger.warning(f"Invalid tenants config format in {config_file}")
                self._create_default_tenant()
                return
            
            # Parse tenant configurations
            self.tenants.clear()
            self.api_key_to_tenant.clear()
            
            for tenant_config in data["tenants"]:
                try:
                    tenant = TenantConfig(
                        tenant_id=tenant_config["tenant_id"],
                        name=tenant_config.get("name", tenant_config["tenant_id"]),
                        enabled=tenant_config.get("enabled", True),
                        api_keys=set(tenant_config.get("api_keys", [])),
                        policy_bundle_path=tenant_config.get("policy_bundle_path"),
                        policy_signing_key_path=tenant_config.get("policy_signing_key_path"),
                        rate_limit_rpm=tenant_config.get("rate_limit_rpm"),
                        rate_limit_burst=tenant_config.get("rate_limit_burst"),
                        allowed_tools=set(tenant_config.get("allowed_tools", [])) if tenant_config.get("allowed_tools") else None,
                        max_requests_per_day=tenant_config.get("max_requests_per_day"),
                        max_storage_mb=tenant_config.get("max_storage_mb"),
                        contact_email=tenant_config.get("contact_email"),
                    )
                    
                    # Register tenant
                    self.tenants[tenant.tenant_id] = tenant
                    
                    # Build API key index
                    for api_key in tenant.api_keys:
                        # Hash API key for security (store hash, not plaintext)
                        key_hash = self._hash_api_key(api_key)
                        self.api_key_to_tenant[key_hash] = tenant.tenant_id
                    
                    logger.info(
                        f"Loaded tenant: {tenant.tenant_id} ({tenant.name}) "
                        f"with {len(tenant.api_keys)} API keys"
                    )
                    
                except Exception as e:
                    logger.error(f"Failed to load tenant config: {e}", exc_info=True)
                    continue
            
            if not self.tenants:
                logger.warning("No tenants loaded, creating default tenant")
                self._create_default_tenant()
            
            logger.info(f"Loaded {len(self.tenants)} tenants from {config_file}")
            
        except Exception as e:
            logger.error(f"Failed to load tenants from {config_file}: {e}", exc_info=True)
            self._create_default_tenant()
    
    def reload_tenants(self):
        """Reload tenant configurations from file.
        
        This can be called to refresh tenant configs without restarting.
        """
        logger.info("Reloading tenant configurations...")
        self.load_tenants()
    
    def get_tenant_by_id(self, tenant_id: str) -> Optional[TenantConfig]:
        """Get tenant by ID.
        
        Args:
            tenant_id: Tenant identifier
            
        Returns:
            TenantConfig if found and enabled, None otherwise
        """
        tenant = self.tenants.get(tenant_id)
        if tenant and not tenant.enabled:
            logger.warning(f"Tenant {tenant_id} is disabled")
            return None
        return tenant
    
    def get_tenant_by_api_key(self, api_key: str) -> Optional[TenantConfig]:
        """Get tenant by API key.
        
        Args:
            api_key: API key from request
            
        Returns:
            TenantConfig if API key is valid and tenant is enabled, None otherwise
        """
        if not self.enabled:
            # Single-tenant mode - return default tenant
            return self.tenants.get("default")
        
        # Hash API key and lookup tenant
        key_hash = self._hash_api_key(api_key)
        tenant_id = self.api_key_to_tenant.get(key_hash)
        
        if not tenant_id:
            logger.warning(f"Invalid API key (hash: {key_hash[:8]}...)")
            return None
        
        return self.get_tenant_by_id(tenant_id)
    
    def list_tenants(self, include_disabled: bool = False) -> List[TenantConfig]:
        """List all tenants.
        
        Args:
            include_disabled: Whether to include disabled tenants
            
        Returns:
            List of tenant configurations
        """
        tenants = list(self.tenants.values())
        if not include_disabled:
            tenants = [t for t in tenants if t.enabled]
        return tenants
    
    def validate_tenant_access(
        self, tenant: TenantConfig, tool: str, agent_id: str
    ) -> tuple[bool, Optional[str]]:
        """Validate tenant access to tool and agent.
        
        Args:
            tenant: Tenant configuration
            tool: Tool name
            agent_id: Agent identifier
            
        Returns:
            Tuple of (allowed, reason)
        """
        # Check if tenant is enabled
        if not tenant.enabled:
            return False, f"Tenant {tenant.tenant_id} is disabled"
        
        # Check tool allowlist
        if not tenant.is_tool_allowed(tool):
            return False, f"Tool '{tool}' not allowed for tenant {tenant.tenant_id}"
        
        return True, None
    
    @staticmethod
    def _hash_api_key(api_key: str) -> str:
        """Hash API key for secure storage/lookup.
        
        Args:
            api_key: Plaintext API key
            
        Returns:
            SHA256 hash of API key
        """
        return hashlib.sha256(api_key.encode()).hexdigest()


# Global tenant manager instance
_tenant_manager: Optional[TenantManager] = None


def get_tenant_manager() -> TenantManager:
    """Get or create global TenantManager instance.
    
    Returns:
        Global tenant manager
    """
    global _tenant_manager
    if _tenant_manager is None:
        _tenant_manager = TenantManager()
    return _tenant_manager


def get_current_tenant() -> Optional[TenantConfig]:
    """Get current tenant from request context.
    
    Returns:
        Current tenant or None if not set
    """
    return _current_tenant.get()


def set_current_tenant(tenant: Optional[TenantConfig]):
    """Set current tenant in request context.
    
    Args:
        tenant: Tenant configuration to set as current
    """
    _current_tenant.set(tenant)


class TenantContext:
    """Context manager for tenant-scoped operations.
    
    Usage:
        with TenantContext(tenant):
            # Operations here run in tenant context
            current = get_current_tenant()
    """
    
    def __init__(self, tenant: Optional[TenantConfig]):
        """Initialize tenant context.
        
        Args:
            tenant: Tenant configuration
        """
        self.tenant = tenant
        self.token = None
    
    def __enter__(self):
        """Enter tenant context."""
        self.token = _current_tenant.set(self.tenant)
        return self.tenant
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Exit tenant context."""
        _current_tenant.reset(self.token)
        return False


def require_tenant() -> TenantConfig:
    """Get current tenant or raise error if not set.
    
    Returns:
        Current tenant configuration
        
    Raises:
        RuntimeError: If no tenant is set in context
    """
    tenant = get_current_tenant()
    if tenant is None:
        raise RuntimeError("No tenant set in current context")
    return tenant


def get_tenant_rate_limit_key(tenant_id: str, agent_id: str) -> str:
    """Generate Redis key for tenant+agent rate limiting.
    
    Args:
        tenant_id: Tenant identifier
        agent_id: Agent identifier
        
    Returns:
        Redis key for rate limiting
    """
    return f"rate_limit:tenant:{tenant_id}:agent:{agent_id}"


def get_tenant_quota_key(tenant_id: str, date: str) -> str:
    """Generate Redis key for tenant daily quota.
    
    Args:
        tenant_id: Tenant identifier
        date: Date string (YYYY-MM-DD)
        
    Returns:
        Redis key for daily quota
    """
    return f"quota:tenant:{tenant_id}:date:{date}"
