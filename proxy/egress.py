"""Egress filtering to control outbound network connections.

Only allows connections to approved destinations (OTLP, Postgres, Redis, Slack).
Blocks and logs all other egress attempts with trace_id for audit.
"""

import logging
import os
import re
import socket
import urllib.parse
from typing import Optional, Set, Tuple

logger = logging.getLogger(__name__)


class EgressFilter:
    """Egress filter to control outbound network connections.
    
    Maintains an allowlist of approved destinations and blocks all others.
    Logs blocked attempts with trace_id for security auditing.
    """

    def __init__(self):
        # Load allowlist from configuration
        self.enabled = os.getenv("EGRESS_FILTER_ENABLED", "true").lower() == "true"
        
        # Default allowed destinations
        self._allowed_hosts: Set[str] = set()
        self._allowed_patterns: list = []
        
        self._init_allowlist()

    def _init_allowlist(self):
        """Initialize egress allowlist."""
        # Parse OTLP endpoints
        otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")
        self._add_endpoint(otlp_endpoint, "OTLP")
        
        # Parse database URL
        db_url = os.getenv("DATABASE_URL", "postgresql://localhost:5432/safetyproxy")
        self._add_endpoint(db_url, "Database")
        
        # Parse Redis URL
        redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self._add_endpoint(redis_url, "Redis")
        
        # Parse Slack webhook
        slack_webhook = os.getenv("SLACK_WEBHOOK_URL", "")
        if slack_webhook:
            self._add_endpoint(slack_webhook, "Slack")
        
        # Allow Vault if configured
        vault_addr = os.getenv("VAULT_ADDR", "")
        if vault_addr:
            self._add_endpoint(vault_addr, "Vault")
        
        # Additional allowed hosts from config (comma-separated)
        extra_hosts = os.getenv("EGRESS_ALLOWED_HOSTS", "")
        if extra_hosts:
            for host in extra_hosts.split(","):
                host = host.strip()
                if host:
                    self._allowed_hosts.add(host.lower())
                    logger.info(f"Egress allowed (custom): {host}")
        
        # Allow patterns (regex)
        patterns_str = os.getenv("EGRESS_ALLOWED_PATTERNS", "")
        if patterns_str:
            for pattern in patterns_str.split(","):
                pattern = pattern.strip()
                if pattern:
                    self._allowed_patterns.append(re.compile(pattern))
                    logger.info(f"Egress pattern allowed: {pattern}")
        
        if not self.enabled:
            logger.warning("Egress filtering is DISABLED. All outbound connections allowed.")
        else:
            logger.info(f"Egress filtering enabled: {len(self._allowed_hosts)} hosts, {len(self._allowed_patterns)} patterns")

    def _add_endpoint(self, url: str, service: str):
        """Extract and add host from endpoint URL to allowlist.
        
        Args:
            url: URL to extract host from
            service: Service name for logging
        """
        try:
            parsed = urllib.parse.urlparse(url)
            host = parsed.hostname or parsed.netloc.split(":")[0]
            
            if host:
                # Normalize host
                host = host.lower()
                self._allowed_hosts.add(host)
                
                # Also allow by IP if localhost
                if host in ["localhost", "127.0.0.1", "::1"]:
                    self._allowed_hosts.update(["localhost", "127.0.0.1", "::1"])
                
                logger.info(f"Egress allowed ({service}): {host}")
                
        except Exception as e:
            logger.warning(f"Failed to parse endpoint for {service}: {url}: {e}")

    def is_allowed(self, host: str, port: Optional[int] = None) -> Tuple[bool, str]:
        """Check if egress to host:port is allowed.
        
        Args:
            host: Destination hostname or IP
            port: Destination port (optional)
            
        Returns:
            Tuple of (allowed: bool, reason: str)
        """
        if not self.enabled:
            return True, "egress_filter_disabled"
        
        # Normalize host
        host = host.lower()
        
        # Check exact host match
        if host in self._allowed_hosts:
            return True, f"allowed_host:{host}"
        
        # Try to resolve IP addresses
        try:
            # Check if host is already an IP
            try:
                socket.inet_aton(host)
                # It's an IP, check if it matches any allowed hosts' IPs
                for allowed_host in self._allowed_hosts:
                    try:
                        allowed_ip = socket.gethostbyname(allowed_host)
                        if host == allowed_ip:
                            return True, f"allowed_ip:{allowed_host}"
                    except socket.gaierror:
                        pass
            except socket.error:
                # Not an IP, try to resolve it
                ip = socket.gethostbyname(host)
                # Check if resolved IP is allowed
                if ip in self._allowed_hosts:
                    return True, f"allowed_resolved_ip:{ip}"
                
                # Check if resolved IP matches any allowed hosts
                for allowed_host in self._allowed_hosts:
                    try:
                        allowed_ip = socket.gethostbyname(allowed_host)
                        if ip == allowed_ip:
                            return True, f"allowed_resolved:{allowed_host}"
                    except socket.gaierror:
                        pass
        except socket.gaierror:
            pass  # DNS resolution failed, continue with pattern matching
        
        # Check pattern matches
        for pattern in self._allowed_patterns:
            if pattern.match(host):
                return True, f"allowed_pattern:{pattern.pattern}"
        
        # Not allowed
        reason = f"blocked_host:{host}"
        if port:
            reason += f":{port}"
        return False, reason

    def check_and_log(self, host: str, port: Optional[int] = None, 
                     trace_id: Optional[str] = None, context: Optional[dict] = None):
        """Check egress and log if blocked.
        
        Args:
            host: Destination hostname
            port: Destination port
            trace_id: Trace ID for correlation
            context: Additional context for logging
            
        Raises:
            EgressBlockedError: If egress is blocked
        """
        allowed, reason = self.is_allowed(host, port)
        
        if not allowed:
            # Build log message
            log_ctx = {
                "event": "egress_blocked",
                "host": host,
                "port": port,
                "reason": reason,
                "trace_id": trace_id or "unknown",
            }
            if context:
                log_ctx.update(context)
            
            logger.warning(f"Egress blocked: {log_ctx}")
            
            raise EgressBlockedError(
                f"Egress to {host}:{port} blocked by policy",
                host=host,
                port=port,
                trace_id=trace_id,
                reason=reason
            )
        
        # Log allowed egress at debug level
        logger.debug(f"Egress allowed: {host}:{port} ({reason}) trace_id={trace_id}")

    def get_allowed_hosts(self) -> Set[str]:
        """Get set of allowed hosts for diagnostics."""
        return self._allowed_hosts.copy()


class EgressBlockedError(Exception):
    """Exception raised when egress is blocked by policy."""
    
    def __init__(self, message: str, host: str, port: Optional[int] = None,
                 trace_id: Optional[str] = None, reason: str = ""):
        super().__init__(message)
        self.host = host
        self.port = port
        self.trace_id = trace_id
        self.reason = reason


# Global egress filter instance
_egress_filter: Optional[EgressFilter] = None


def get_egress_filter() -> EgressFilter:
    """Get or create global EgressFilter instance."""
    global _egress_filter
    if _egress_filter is None:
        _egress_filter = EgressFilter()
    return _egress_filter


def check_egress(host: str, port: Optional[int] = None, 
                 trace_id: Optional[str] = None, **context):
    """Convenience function to check egress.
    
    Args:
        host: Destination hostname
        port: Destination port
        trace_id: Trace ID for correlation
        **context: Additional context for logging
        
    Raises:
        EgressBlockedError: If egress is blocked
    """
    filter = get_egress_filter()
    filter.check_and_log(host, port, trace_id, context)


# Monkey-patch socket module to enforce egress filtering (optional, for strict mode)
_original_connect = socket.socket.connect
_original_connect_ex = socket.socket.connect_ex


def _patched_connect(self, address):
    """Patched socket.connect with egress filtering."""
    if isinstance(address, tuple) and len(address) >= 2:
        host, port = address[0], address[1]
        try:
            check_egress(host, port, trace_id="socket_connect")
        except EgressBlockedError:
            raise ConnectionRefusedError(f"Egress to {host}:{port} blocked by policy")
    return _original_connect(self, address)


def _patched_connect_ex(self, address):
    """Patched socket.connect_ex with egress filtering."""
    if isinstance(address, tuple) and len(address) >= 2:
        host, port = address[0], address[1]
        try:
            check_egress(host, port, trace_id="socket_connect_ex")
        except EgressBlockedError:
            return 111  # Connection refused error code
    return _original_connect_ex(self, address)


def enable_strict_egress_filtering():
    """Enable strict egress filtering by monkey-patching socket module.
    
    WARNING: This is experimental and may break some libraries.
    Use with caution and thorough testing.
    """
    socket.socket.connect = _patched_connect
    socket.socket.connect_ex = _patched_connect_ex
    logger.warning("Strict egress filtering enabled (socket module patched)")


def disable_strict_egress_filtering():
    """Disable strict egress filtering and restore original socket methods."""
    socket.socket.connect = _original_connect
    socket.socket.connect_ex = _original_connect_ex
    logger.info("Strict egress filtering disabled (socket module restored)")
