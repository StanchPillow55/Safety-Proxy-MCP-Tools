"""
LangChain MCP Shim - Immutable envelope wrapper for tool mediation.

This module provides immutable wrapping of tool calls through the Safety-Proxy.
Key features:
- Immutable envelopes (no in-place mutation)
- Cumulative history tracking
- Trace ID propagation via headers
- Policy enforcement with PolicyDenied exception
- 100% immutability guarantee (hash verification)
"""

import copy
import hashlib
import json
import time
import logging
from typing import Dict, Any, Callable, List, Optional
from functools import wraps
from datetime import datetime

import httpx

logger = logging.getLogger(__name__)


class PolicyDenied(Exception):
    """
    Raised when the Safety-Proxy denies a tool call.
    
    Attributes:
        tool: Tool name that was denied
        operation: Operation that was denied
        rationale: List of rationale strings explaining why
        rules_hit: List of policy rules that triggered the deny
        risk_score: Risk score from safety models
        trace_id: Trace ID for correlation
    """
    
    def __init__(
        self,
        tool: str,
        operation: str,
        rationale: List[str],
        rules_hit: List[str],
        risk_score: float = 0.0,
        trace_id: Optional[str] = None
    ):
        self.tool = tool
        self.operation = operation
        self.rationale = rationale
        self.rules_hit = rules_hit
        self.risk_score = risk_score
        self.trace_id = trace_id
        
        # Format error message
        rationale_str = "; ".join(rationale) if rationale else "Policy denied"
        rules_str = ", ".join(rules_hit) if rules_hit else "N/A"
        
        message = (
            f"Policy denied {tool}.{operation}: {rationale_str} "
            f"(rules: {rules_str}, risk: {risk_score:.2f})"
        )
        
        if trace_id:
            message += f" [trace_id: {trace_id}]"
        
        super().__init__(message)


def compute_args_hash(args: Dict[str, Any]) -> str:
    """
    Compute stable hash of arguments for immutability verification.
    
    Args:
        args: Arguments dictionary to hash
        
    Returns:
        SHA256 hash hex string
    """
    # Serialize args to stable JSON (sorted keys)
    args_json = json.dumps(args, sort_keys=True, default=str)
    return hashlib.sha256(args_json.encode()).hexdigest()


class ImmutableEnvelope:
    """
    Immutable MCP envelope with cumulative history.
    
    Once created, the envelope cannot be modified. All modifications
    create new envelope instances with updated history.
    """
    
    def __init__(
        self,
        tool: str,
        operation: str,
        args: Dict[str, Any],
        agent_id: str,
        user_ctx: Optional[Dict[str, Any]] = None,
        history: Optional[List[Dict[str, Any]]] = None
    ):
        """
        Create immutable envelope.
        
        Args:
            tool: Tool name
            operation: Operation being performed
            args: Tool arguments (will be deep copied)
            agent_id: Agent identifier
            user_ctx: Optional user context
            history: Optional cumulative history
        """
        # Deep copy all mutable inputs to ensure immutability
        self._tool = tool
        self._operation = operation
        self._args = copy.deepcopy(args)
        self._agent_id = agent_id
        self._user_ctx = copy.deepcopy(user_ctx) if user_ctx else {}
        self._history = copy.deepcopy(history) if history else []
        self._timestamp = datetime.utcnow().isoformat() + "Z"
        
        # Compute hash for immutability verification
        self._args_hash = compute_args_hash(self._args)
        
        # Mark as frozen
        self._frozen = True
    
    @property
    def tool(self) -> str:
        """Tool name (read-only)."""
        return self._tool
    
    @property
    def operation(self) -> str:
        """Operation name (read-only)."""
        return self._operation
    
    @property
    def args(self) -> Dict[str, Any]:
        """Arguments (returns deep copy to prevent mutation)."""
        return copy.deepcopy(self._args)
    
    @property
    def agent_id(self) -> str:
        """Agent ID (read-only)."""
        return self._agent_id
    
    @property
    def user_ctx(self) -> Dict[str, Any]:
        """User context (returns deep copy)."""
        return copy.deepcopy(self._user_ctx)
    
    @property
    def history(self) -> List[Dict[str, Any]]:
        """History (returns deep copy)."""
        return copy.deepcopy(self._history)
    
    @property
    def timestamp(self) -> str:
        """Timestamp (read-only)."""
        return self._timestamp
    
    @property
    def args_hash(self) -> str:
        """Args hash for immutability verification (read-only)."""
        return self._args_hash
    
    def to_mcp_payload(self) -> Dict[str, Any]:
        """
        Convert to MCP payload format for proxy call.
        
        Returns:
            Dictionary suitable for POST /mcp/call
        """
        return {
            "context": {
                "agent_id": self._agent_id,
                "tool": self._tool,
                "op": self._operation,
                "ts": self._timestamp,
                "user_ctx": copy.deepcopy(self._user_ctx)
            },
            "input": copy.deepcopy(self._args),
            "history": copy.deepcopy(self._history)
        }
    
    def with_history_entry(self, entry: Dict[str, Any]) -> "ImmutableEnvelope":
        """
        Create new envelope with additional history entry.
        
        Args:
            entry: History entry to append
            
        Returns:
            New ImmutableEnvelope with updated history
        """
        new_history = self._history + [copy.deepcopy(entry)]
        
        return ImmutableEnvelope(
            tool=self._tool,
            operation=self._operation,
            args=self._args,
            agent_id=self._agent_id,
            user_ctx=self._user_ctx,
            history=new_history
        )
    
    def verify_immutability(self) -> bool:
        """
        Verify that args have not been mutated.
        
        Returns:
            True if args hash matches original, False otherwise
        """
        current_hash = compute_args_hash(self._args)
        return current_hash == self._args_hash


class LangChainShim:
    """
    LangChain-compatible shim for Safety-Proxy integration.
    
    Provides immutable envelope wrapping with cumulative history tracking.
    """
    
    def __init__(
        self,
        proxy_url: str = "http://127.0.0.1:8000",
        agent_id: str = "langchain_agent",
        timeout: float = 30.0
    ):
        """
        Initialize LangChain shim.
        
        Args:
            proxy_url: Safety-Proxy base URL
            agent_id: Agent identifier for this session
            timeout: HTTP timeout in seconds
        """
        self.proxy_url = proxy_url
        self.agent_id = agent_id
        self.timeout = timeout
        self.client = httpx.Client(timeout=timeout)
        
        # Cumulative history for this session
        self._history: List[Dict[str, Any]] = []
    
    def _call_proxy(
        self,
        envelope: ImmutableEnvelope
    ) -> Dict[str, Any]:
        """
        Call Safety-Proxy with envelope.
        
        Args:
            envelope: Immutable envelope to send
            
        Returns:
            Proxy response dictionary
            
        Raises:
            PolicyDenied: If proxy denies the request
            httpx.HTTPError: On network/HTTP errors
        """
        # Verify envelope immutability before sending
        if not envelope.verify_immutability():
            raise RuntimeError("Envelope args were mutated before proxy call")
        
        payload = envelope.to_mcp_payload()
        
        # Prepare headers with trace context
        headers = {
            "Content-Type": "application/json",
            "X-Agent-ID": envelope.agent_id
        }
        
        try:
            response = self.client.post(
                f"{self.proxy_url}/mcp/call",
                json=payload,
                headers=headers
            )
            
            # Extract trace_id from response headers if present
            trace_id = response.headers.get("X-Trace-ID")
            
            # Check if request was denied
            if response.status_code == 403:
                deny_data = response.json()
                raise PolicyDenied(
                    tool=envelope.tool,
                    operation=envelope.operation,
                    rationale=deny_data.get("rationale", []),
                    rules_hit=deny_data.get("rules_hit", []),
                    risk_score=deny_data.get("risk", 0.0),
                    trace_id=trace_id
                )
            
            # Raise for other HTTP errors
            response.raise_for_status()
            
            result = response.json()
            
            # Attach trace_id to result
            if trace_id:
                result["trace_id"] = trace_id
            
            return result
            
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 403:
                logger.error(f"Proxy HTTP error: {e}")
            raise
        except httpx.RequestError as e:
            logger.error(f"Proxy request error: {e}")
            raise
    
    def proxied_tool(
        self,
        tool_fn: Callable,
        tool_name: str,
        operation: str = "call"
    ) -> Callable:
        """
        Wrap a tool function with Safety-Proxy mediation.
        
        This is the main API for wrapping tools. Creates immutable envelopes,
        calls proxy, and executes tool only if allowed.
        
        Args:
            tool_fn: Original tool function to wrap
            tool_name: Name of the tool for policy evaluation
            operation: Operation type (e.g., "call", "read", "write")
            
        Returns:
            Wrapped function that enforces proxy decisions
            
        Example:
            >>> shim = LangChainShim()
            >>> def read_file(path: str) -> str:
            ...     with open(path) as f:
            ...         return f.read()
            >>> safe_read = shim.proxied_tool(read_file, "read_file", "read")
            >>> safe_read("/tmp/safe.txt")  # Will check proxy first
        """
        @wraps(tool_fn)
        def wrapper(*args, **kwargs) -> Any:
            # Convert args/kwargs to dict
            # For simplicity, assume kwargs are the tool args
            tool_args = kwargs.copy()
            
            # Compute pre-call hash for verification
            pre_hash = compute_args_hash(tool_args)
            
            # Create immutable envelope
            envelope = ImmutableEnvelope(
                tool=tool_name,
                operation=operation,
                args=tool_args,
                agent_id=self.agent_id,
                history=self._history
            )
            
            # Verify no mutation during envelope creation
            post_create_hash = compute_args_hash(kwargs)
            if post_create_hash != pre_hash:
                raise RuntimeError(
                    f"Arguments were mutated during envelope creation! "
                    f"Pre: {pre_hash[:8]}, Post: {post_create_hash[:8]}"
                )
            
            # Call proxy
            try:
                proxy_response = self._call_proxy(envelope)
                
                # Verify envelope still immutable after proxy call
                if not envelope.verify_immutability():
                    raise RuntimeError("Envelope was mutated during proxy call")
                
                # Verify original args still unmutated
                post_proxy_hash = compute_args_hash(kwargs)
                if post_proxy_hash != pre_hash:
                    raise RuntimeError(
                        f"Arguments were mutated during proxy call! "
                        f"Pre: {pre_hash[:8]}, Post: {post_proxy_hash[:8]}"
                    )
                
                # Check if allowed
                if not proxy_response.get("allow", False):
                    # Should not reach here (403 should raise PolicyDenied)
                    # But handle gracefully
                    raise PolicyDenied(
                        tool=tool_name,
                        operation=operation,
                        rationale=proxy_response.get("rationale", ["Denied"]),
                        rules_hit=proxy_response.get("rules_hit", []),
                        risk_score=proxy_response.get("risk", 0.0),
                        trace_id=proxy_response.get("trace_id")
                    )
                
                # Allowed - execute actual tool
                result = tool_fn(*args, **kwargs)
                
                # Add to cumulative history
                history_entry = {
                    "ts": envelope.timestamp,
                    "tool": tool_name,
                    "operation": operation,
                    "allowed": True,
                    "args_hash": envelope.args_hash
                }
                self._history.append(history_entry)
                
                # Final immutability check
                final_hash = compute_args_hash(kwargs)
                if final_hash != pre_hash:
                    raise RuntimeError(
                        f"Arguments were mutated during tool execution! "
                        f"Pre: {pre_hash[:8]}, Post: {final_hash[:8]}"
                    )
                
                return result
                
            except PolicyDenied as e:
                # Add denial to history
                history_entry = {
                    "ts": envelope.timestamp,
                    "tool": tool_name,
                    "operation": operation,
                    "allowed": False,
                    "rationale": e.rationale,
                    "rules_hit": e.rules_hit
                }
                self._history.append(history_entry)
                raise
        
        return wrapper
    
    def get_history(self) -> List[Dict[str, Any]]:
        """
        Get cumulative history for this session.
        
        Returns:
            Deep copy of history list
        """
        return copy.deepcopy(self._history)
    
    def clear_history(self):
        """Clear cumulative history."""
        self._history = []
    
    def close(self):
        """Close HTTP client."""
        self.client.close()
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


# Example usage
if __name__ == "__main__":
    # Example tool function
    def read_file(path: str) -> str:
        """Read a file from disk."""
        print(f"Reading file: {path}")
        return f"Contents of {path}"
    
    def delete_file(path: str) -> bool:
        """Delete a file (dangerous operation)."""
        print(f"Deleting file: {path}")
        return True
    
    # Create shim
    with LangChainShim(agent_id="example_agent") as shim:
        # Wrap tools
        safe_read = shim.proxied_tool(read_file, "read_file", "read")
        safe_delete = shim.proxied_tool(delete_file, "delete_file", "delete")
        
        try:
            # Safe operation - should be allowed
            result = safe_read(path="/tmp/safe.txt")
            print(f"✅ Read result: {result}")
            
            # Dangerous operation - should be denied
            result = safe_delete(path="/etc/passwd")
            print(f"✅ Delete result: {result}")
            
        except PolicyDenied as e:
            print(f"🚫 Policy denied: {e}")
        
        # Check history
        print(f"\nHistory: {shim.get_history()}")
