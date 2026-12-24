"""Configuration module for Safety Proxy.

Handles environment variables, YAML configs, and application settings.
"""

import logging
import os
from pathlib import Path
from typing import Dict, List, Optional, Set

import yaml

logger = logging.getLogger(__name__)


class LimitsConfig:
    """Configuration for request limits and rate limiting."""

    def __init__(self):
        # Body size limit (default 1MB)
        self.max_body_bytes = int(os.getenv("MAX_BODY_BYTES", "1048576"))  # 1MB default

        # Redis configuration
        self.redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")

        # Rate limiting configuration
        self.rate_limit_enabled = os.getenv("RATE_LIMIT_ENABLED", "true").lower() == "true"
        self.rate_limit_rpm = int(os.getenv("RATE_LIMIT_RPM", "100"))  # Requests per minute
        self.rate_limit_burst = int(os.getenv("RATE_LIMIT_BURST", "20"))  # Burst allowance

        # Tool allowlist configuration
        self.allowlist_path = os.getenv(
            "AGENT_ALLOWLIST_PATH", "config/agent_allowlists.yaml"
        )
        self.allowlist_enabled = os.getenv("ALLOWLIST_ENABLED", "true").lower() == "true"

        # Cache for loaded allowlists
        self._allowlists: Optional[Dict[str, Set[str]]] = None
        # False until a usable allowlist file has been loaded; while False, deny all tools
        self._allowlists_usable = False

        logger.info(
            f"LimitsConfig initialized: max_body={self.max_body_bytes} bytes, "
            f"rate_limit={self.rate_limit_rpm} rpm, redis={self.redis_url}"
        )

    def get_agent_allowlist(self, agent_id: str) -> Optional[Set[str]]:
        """Get the tool allowlist for a specific agent.

        Args:
            agent_id: Agent identifier

        Returns:
            Set of allowed tool names. Empty (deny all) if the allowlist file is
            missing, unreadable or defines no allowlists. None if allowlists are
            disabled, or the file is valid but covers neither this agent nor "default".
        """
        if not self.allowlist_enabled:
            logger.debug("Tool allowlists disabled")
            return None

        # Load allowlists on first access
        if self._allowlists is None:
            self._load_allowlists()

        # Fail closed: without a usable allowlist file, no tool is allowed
        if not self._allowlists_usable:
            return set()

        # Return allowlist for agent, or default allowlist if available
        allowlist = self._allowlists.get(agent_id)
        if allowlist is None:
            # Check for default allowlist
            allowlist = self._allowlists.get("default")

        return allowlist

    def _load_allowlists(self):
        """Load tool allowlists from YAML configuration file.

        If no usable allowlist can be loaded, all tools are denied.
        """
        allowlist_path = Path(self.allowlist_path)
        self._allowlists_usable = False

        if not allowlist_path.exists():
            logger.error(
                f"Allowlist file not found: {allowlist_path}. "
                "All tools will be denied until it is restored and reloaded."
            )
            self._allowlists = {}
            return

        try:
            with open(allowlist_path) as f:
                data = yaml.safe_load(f)

            if not data or "agents" not in data:
                logger.error(
                    f"Invalid allowlist format in {allowlist_path}. All tools will be denied."
                )
                self._allowlists = {}
                return

            # Parse allowlists
            self._allowlists = {}
            for agent_config in data["agents"]:
                agent_id = agent_config.get("agent_id")
                tools = agent_config.get("allowed_tools", [])

                if agent_id and tools:
                    self._allowlists[agent_id] = set(tools)
                    logger.info(
                        f"Loaded allowlist for {agent_id}: {len(tools)} tools allowed"
                    )

            if not self._allowlists:
                logger.error(
                    f"No allowlists defined in {allowlist_path}. All tools will be denied."
                )
                return

            self._allowlists_usable = True
            logger.info(f"Loaded allowlists for {len(self._allowlists)} agents")

        except Exception as e:
            logger.error(
                f"Failed to load allowlists from {allowlist_path}: {e}. "
                "All tools will be denied."
            )
            self._allowlists = {}

    def reload_allowlists(self):
        """Reload tool allowlists from configuration file.

        This can be called to refresh allowlists without restarting the service.
        """
        logger.info("Reloading agent allowlists...")
        self._allowlists = None
        self._load_allowlists()

    def is_tool_allowed(self, agent_id: str, tool: str) -> bool:
        """Check if a tool is allowed for a specific agent.

        Args:
            agent_id: Agent identifier
            tool: Tool name

        Returns:
            True if tool is allowed, False otherwise
        """
        if not self.allowlist_enabled:
            # Allowlists disabled - allow all tools
            return True

        allowlist = self.get_agent_allowlist(agent_id)

        if allowlist is None:
            # No allowlist configured for agent - allow all tools
            logger.debug(f"No allowlist for agent {agent_id}, allowing all tools")
            return True

        # Check if tool is in allowlist
        allowed = tool in allowlist
        if not allowed:
            logger.warning(
                f"Tool '{tool}' not in allowlist for agent '{agent_id}'. "
                f"Allowed tools: {sorted(allowlist)}"
            )
        return allowed


# Global configuration instance
_limits_config: Optional[LimitsConfig] = None


def get_limits_config() -> LimitsConfig:
    """Get or create global LimitsConfig instance."""
    global _limits_config
    if _limits_config is None:
        _limits_config = LimitsConfig()
    return _limits_config
