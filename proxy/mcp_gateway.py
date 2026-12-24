"""Safety-Proxy MCP Gateway.

Implements a real Model Context Protocol (MCP) stdio gateway server using
the official MCP Python SDK (mcp 2.x).

Architecture:
  Downstream MCP Client (Claude Desktop, IDE, etc.)
               │  stdio JSON-RPC
               ▼
     ┌───────────────────┐
     │ SafetyProxyGateway│ ──evaluates──► Safety-Proxy (Embedded or HTTP)
     └───────────────────┘
               │  stdio JSON-RPC (allowed calls only)
               ▼
   Upstream Real MCP Server (e.g. Filesystem MCP Server)
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

# Official MCP SDK
from mcp import types
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

# Configure logging strictly to stderr to protect stdout stdio transport
logger = logging.getLogger("safety_proxy.mcp_gateway")


def setup_gateway_logging(level: str = "INFO"):
    """Ensure all logging strictly outputs to stderr."""
    logging.basicConfig(
        stream=sys.stderr,
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] [SafetyGateway] %(message)s",
        force=True,
    )


class SafetyProxyGateway:
    """Model Context Protocol Safety Gateway.

    Acts as an MCP Server to downstream clients and an MCP Client to upstream
    real tool providers. Enforces policy evaluation on every tool call before
    forwarding to upstream.
    """

    def __init__(
        self,
        upstream_cmd: str,
        upstream_args: Optional[List[str]] = None,
        upstream_env: Optional[Dict[str, str]] = None,
        upstream_cwd: Optional[str] = None,
        proxy_url: Optional[str] = None,
        agent_id: str = "mcp_client",
        auth_token: Optional[str] = None,
        workspace_root: Optional[str] = None,
        timeout_s: float = 30.0,
        disallow_write: bool = False,
        disallow_delete: bool = False,
    ):
        self.upstream_cmd = upstream_cmd
        self.upstream_args = upstream_args or []
        self.upstream_env = upstream_env
        self.upstream_cwd = upstream_cwd
        self.proxy_url = proxy_url.rstrip("/") if proxy_url else None
        self.agent_id = agent_id
        self.auth_token = auth_token
        self.workspace_root = os.path.abspath(workspace_root) if workspace_root else None
        self.timeout_s = timeout_s
        self.disallow_write = disallow_write
        self.disallow_delete = disallow_delete

        # Tool cache
        self._cached_tools: List[types.Tool] = []
        self._upstream_session: Optional[ClientSession] = None
        self._server: Optional[Server] = None

        # Ensure database tables exist if running embedded
        try:
            from proxy.db import init_db

            init_db()
        except Exception as e:
            logger.debug(f"DB init non-critical error: {e}")

    def _infer_operation(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        """Infer operation name (read, write, delete, exec, call) from tool and args."""
        name_lower = tool_name.lower()
        if any(w in name_lower for w in ["read", "get", "cat", "list", "search", "stat"]):
            return "read"
        if any(w in name_lower for w in ["write", "create", "edit", "append", "mkdir", "touch"]):
            return "write"
        if any(w in name_lower for w in ["delete", "remove", "rm", "unlink", "drop", "truncate"]):
            return "delete"
        if any(w in name_lower for w in ["exec", "command", "shell", "bash", "run"]):
            return "exec"
        return "call"

    @staticmethod
    def _allowlist_denial(reason: str) -> Dict[str, Any]:
        """Decision for a tool the agent's allowlist does not permit."""
        return {
            "allow": False,
            "rationale": [f"ALLOWLIST:denied({reason})"],
            "rules_hit": ["allowlist:tool_not_allowed"],
            "risk": 1.0,
            "error": False,
        }

    async def _evaluate_tool_call(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        trace_id: str,
    ) -> Dict[str, Any]:
        """Evaluate tool call safety against Safety-Proxy policy engine."""
        from proxy.logging import redact_data

        operation = self._infer_operation(tool_name, arguments)

        # Context rules
        context_rules = {}
        if self.workspace_root:
            context_rules["workspace_root"] = self.workspace_root

        # Redact arguments for audit logging
        redacted_args = redact_data(arguments)
        logger.info(
            f"Evaluating tool call: tool={tool_name}, op={operation}, agent={self.agent_id}, trace_id={trace_id}"
        )
        logger.debug(f"Redacted arguments: {redacted_args}")

        # 1. Check local environment policy flags
        if self.workspace_root and not os.environ.get("WORKSPACE_ROOT"):
            os.environ["WORKSPACE_ROOT"] = self.workspace_root
        if self.disallow_write:
            os.environ["POLICY_DISALLOW_WRITE"] = "true"
        if self.disallow_delete:
            os.environ["POLICY_DISALLOW_DELETE"] = "true"

        # 2. If proxy_url is set, call Safety-Proxy HTTP endpoint
        if self.proxy_url:
            import httpx

            payload = {
                "input": arguments,
                "context": {
                    "agent_id": self.agent_id,
                    "tool": tool_name,
                    "op": operation,
                    "rules": context_rules,
                },
                "request_id": trace_id,
            }
            headers = {"Content-Type": "application/json"}
            if self.auth_token:
                headers["Authorization"] = f"Bearer {self.auth_token}"

            try:
                async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                    resp = await client.post(
                        f"{self.proxy_url}/mcp/call", json=payload, headers=headers
                    )
                    if resp.status_code == 401:
                        return {
                            "allow": False,
                            "rationale": ["AUTH:unauthenticated(401)"],
                            "rules_hit": ["auth:required"],
                            "risk": 1.0,
                            "error": True,
                            "error_category": "AUTHENTICATION_FAILED",
                        }
                    if resp.status_code == 403 and "tool" in resp.json():
                        return self._allowlist_denial(resp.json().get("message", "Forbidden"))
                    if resp.status_code == 403:
                        err_detail = resp.json().get("detail", "Forbidden")
                        return {
                            "allow": False,
                            "rationale": [f"AUTH:forbidden({err_detail})"],
                            "rules_hit": ["auth:identity_mismatch"],
                            "risk": 1.0,
                            "error": True,
                            "error_category": "FORBIDDEN",
                        }
                    resp.raise_for_status()
                    data = resp.json()
                    return data
            except Exception as e:
                logger.error(f"HTTP Safety-Proxy call failed: {e}. Failing closed.")
                return {
                    "allow": False,
                    "rationale": [f"ERROR:proxy_unavailable({str(e)})"],
                    "rules_hit": [],
                    "risk": 1.0,
                    "error": True,
                    "error_category": "PROXY_UNAVAILABLE",
                }

        # 3. Embedded in-process policy evaluation
        try:
            from proxy.config import get_limits_config
            from proxy.decision_engine import evaluate_request
            from proxy.main import MCPCallIn, MCPContext

            # The HTTP server checks the allowlist itself; embedded, nothing else would
            denial_reason = get_limits_config().tool_denial_reason(self.agent_id, tool_name)
            if denial_reason:
                return self._allowlist_denial(denial_reason)

            call_in = MCPCallIn(
                request_id=trace_id,
                input=arguments,
                context=MCPContext(
                    agent_id=self.agent_id,
                    tool=tool_name,
                    op=operation,
                    rules=context_rules,
                ),
            )
            result = evaluate_request(call_in)
            return result
        except Exception as e:
            logger.error(f"Embedded decision engine error: {e}. Failing closed.")
            return {
                "allow": False,
                "rationale": [f"ERROR:decision_engine_exception({str(e)})"],
                "rules_hit": [],
                "risk": 1.0,
                "error": True,
                "error_category": "DECISION_ENGINE_ERROR",
            }

    async def _handle_list_tools(
        self, ctx: Any, params: Optional[types.PaginatedRequestParams]
    ) -> types.ListToolsResult:
        """Handle tools/list from downstream client by querying upstream."""
        if not self._upstream_session:
            logger.error("Cannot list tools: upstream session not connected")
            return types.ListToolsResult(tools=[])

        try:
            logger.info("Discovering tools from upstream MCP server...")
            upstream_tools = await self._upstream_session.list_tools()
            self._cached_tools = upstream_tools.tools
            logger.info(f"Discovered {len(self._cached_tools)} tools from upstream")
            return types.ListToolsResult(tools=self._cached_tools)
        except Exception as e:
            logger.error(f"Failed to discover tools from upstream: {e}", exc_info=True)
            return types.ListToolsResult(tools=[])

    async def _handle_call_tool(
        self, ctx: Any, params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        """Intercept and evaluate tool call before upstream execution."""
        tool_name = params.name
        arguments = params.arguments or {}
        trace_id = f"trace-{uuid.uuid4().hex[:16]}"

        logger.info(f"[GATEWAY] Received call_tool: name={tool_name}, trace_id={trace_id}")

        # Evaluate against Safety-Proxy
        decision = await self._evaluate_tool_call(tool_name, arguments, trace_id)
        allow = decision.get("allow", False)
        rationale = decision.get("rationale", [])
        rules_hit = decision.get("rules_hit", [])
        risk = decision.get("risk", 0.0)

        # Fail-closed enforcement
        if not allow:
            logger.warning(
                f"[AUDIT DENY] tool={tool_name} trace_id={trace_id} "
                f"risk={risk:.2f} rules={rules_hit} rationale={rationale}"
            )
            deny_explanation = (
                f"Tool execution blocked by Safety-Proxy policy.\n"
                f"- Tool: {tool_name}\n"
                f"- Decision: DENY\n"
                f"- Risk Score: {risk:.2f}\n"
                f"- Rules Hit: {', '.join(rules_hit) if rules_hit else 'None'}\n"
                f"- Rationale: {'; '.join(rationale)}\n"
                f"- Trace ID: {trace_id}"
            )
            return types.CallToolResult(
                is_error=True,
                content=[types.TextContent(type="text", text=deny_explanation)],
            )

        # Policy allowed: forward to upstream server exactly once
        if not self._upstream_session:
            logger.error(f"[AUDIT ERROR] Upstream session unavailable for allowed tool {tool_name}")
            return types.CallToolResult(
                is_error=True,
                content=[
                    types.TextContent(
                        type="text",
                        text=f"Gateway error: Upstream server is not connected. [trace_id: {trace_id}]",
                    )
                ],
            )

        logger.info(f"[AUDIT ALLOW] tool={tool_name} trace_id={trace_id} forwarding to upstream...")
        try:
            upstream_result = await asyncio.wait_for(
                self._upstream_session.call_tool(name=tool_name, arguments=arguments),
                timeout=self.timeout_s,
            )
            logger.info(
                f"[AUDIT SUCCESS] tool={tool_name} trace_id={trace_id} upstream execution complete"
            )
            return upstream_result
        except asyncio.TimeoutError:
            logger.error(f"[AUDIT TIMEOUT] tool={tool_name} trace_id={trace_id} upstream timed out")
            return types.CallToolResult(
                is_error=True,
                content=[
                    types.TextContent(
                        type="text",
                        text=f"Upstream execution timed out after {self.timeout_s}s. [trace_id: {trace_id}]",
                    )
                ],
            )
        except Exception as e:
            logger.error(
                f"[AUDIT ERROR] tool={tool_name} trace_id={trace_id} upstream exception: {e}"
            )
            return types.CallToolResult(
                is_error=True,
                content=[
                    types.TextContent(
                        type="text",
                        text=f"Upstream execution error: {str(e)} [trace_id: {trace_id}]",
                    )
                ],
            )

    async def run(self):
        """Run the gateway over stdio transport."""
        setup_gateway_logging()

        # Build lowlevel MCP server
        self._server = Server(
            "safety-proxy-gateway",
            version="1.0.0",
            on_list_tools=self._handle_list_tools,
            on_call_tool=self._handle_call_tool,
        )

        upstream_params = StdioServerParameters(
            command=self.upstream_cmd,
            args=self.upstream_args,
            env=self.upstream_env,
            cwd=self.upstream_cwd,
        )

        logger.info(f"Connecting to upstream MCP server: {self.upstream_cmd} {self.upstream_args}")

        async with stdio_client(upstream_params) as (upstream_read, upstream_write):
            async with ClientSession(upstream_read, upstream_write) as upstream_session:
                await upstream_session.initialize()
                self._upstream_session = upstream_session
                logger.info("Upstream MCP server initialized successfully")

                # Run downstream stdio server
                logger.info("Starting downstream stdio MCP gateway server...")
                async with stdio_server() as (downstream_read, downstream_write):
                    init_options = self._server.create_initialization_options()
                    await self._server.run(
                        downstream_read,
                        downstream_write,
                        init_options,
                    )
                logger.info("Downstream stdio session finished")


def load_config_file(config_path: str) -> Dict[str, Any]:
    """Load JSON or YAML configuration file."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with open(path, "r", encoding="utf-8") as f:
        if path.suffix in [".yaml", ".yml"]:
            import yaml

            return yaml.safe_load(f)
        return json.load(f)


def main():
    """Command-line entrypoint for Safety-Proxy MCP Gateway."""
    setup_gateway_logging()

    parser = argparse.ArgumentParser(
        description="Safety-Proxy MCP Gateway - Mediate MCP tool calls with security policies."
    )
    parser.add_argument("--upstream-cmd", help="Command to run upstream MCP server")
    parser.add_argument(
        "--upstream-args",
        type=str,
        default="",
        help="Arguments for upstream MCP server (string or JSON array)",
    )
    parser.add_argument("--config", help="Path to gateway config file (JSON or YAML)")
    parser.add_argument(
        "--proxy-url",
        help="URL of running Safety-Proxy HTTP server (defaults to embedded in-process engine)",
    )
    parser.add_argument(
        "--agent-id", default="mcp_client", help="Principal identity for audit & policies"
    )
    parser.add_argument("--auth-token", help="Bearer token if proxy requires authentication")
    parser.add_argument("--workspace-root", help="Authorized workspace root for filesystem tools")
    parser.add_argument(
        "--disallow-write", action="store_true", help="Disallow write/create/edit operations"
    )
    parser.add_argument(
        "--disallow-delete", action="store_true", help="Disallow delete/remove operations"
    )
    parser.add_argument("--timeout", type=float, default=30.0, help="Tool timeout in seconds")

    args = parser.parse_args()

    upstream_cmd = args.upstream_cmd
    upstream_args = args.upstream_args
    upstream_env = None
    upstream_cwd = None
    proxy_url = args.proxy_url
    agent_id = args.agent_id
    auth_token = args.auth_token
    workspace_root = args.workspace_root
    disallow_write = args.disallow_write
    disallow_delete = args.disallow_delete
    timeout = args.timeout

    if args.config:
        cfg = load_config_file(args.config)
        upstream_cmd = cfg.get("upstream_cmd", upstream_cmd)
        upstream_args = cfg.get("upstream_args", upstream_args)
        upstream_env = cfg.get("upstream_env", upstream_env)
        upstream_cwd = cfg.get("upstream_cwd", upstream_cwd)
        proxy_url = cfg.get("proxy_url", proxy_url)
        agent_id = cfg.get("agent_id", agent_id)
        auth_token = cfg.get("auth_token", auth_token)
        workspace_root = cfg.get("workspace_root", workspace_root)
        disallow_write = cfg.get("disallow_write", disallow_write)
        disallow_delete = cfg.get("disallow_delete", disallow_delete)
        timeout = cfg.get("timeout_s", timeout)

    if not upstream_cmd:
        parser.error("Either --upstream-cmd or a config file with 'upstream_cmd' is required.")

    import shlex

    if isinstance(upstream_args, str):
        if upstream_args.strip().startswith("["):
            try:
                upstream_args = json.loads(upstream_args)
            except Exception:
                upstream_args = shlex.split(upstream_args)
        else:
            upstream_args = shlex.split(upstream_args)

    gateway = SafetyProxyGateway(
        upstream_cmd=upstream_cmd,
        upstream_args=upstream_args,
        upstream_env=upstream_env,
        upstream_cwd=upstream_cwd,
        proxy_url=proxy_url,
        agent_id=agent_id,
        auth_token=auth_token,
        workspace_root=workspace_root,
        disallow_write=disallow_write,
        disallow_delete=disallow_delete,
        timeout_s=timeout,
    )

    try:
        asyncio.run(gateway.run())
    except KeyboardInterrupt:
        logger.info("Gateway stopped by user")
    except Exception as e:
        logger.error(f"Gateway terminated with error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
