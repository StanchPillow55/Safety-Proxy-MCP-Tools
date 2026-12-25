/**
 * Type definitions for Safety-Proxy SDK.
 */

/**
 * Policy decision outcome.
 */
export enum Decision {
  ALLOW = 'allow',
  DENY = 'deny',
}

/**
 * Safety model evaluation score.
 */
export interface SafetyScore {
  /** Risk score from 0.0 (safe) to 1.0 (high risk) */
  risk_score: number;
  /** Optional category label */
  category?: string;
  /** Confidence score (default: 1.0) */
  confidence: number;
  /** Error message if evaluation failed */
  error?: string;
}

/**
 * MCP tool invocation request.
 */
export interface MCPRequest {
  /** ISO8601 timestamp */
  ts: string;
  /** Agent identifier */
  agent_id: string;
  /** Tool name */
  tool: string;
  /** Operation name */
  op: string;
  /** Tool-specific arguments */
  args: Record<string, any>;
  /** Optional user context */
  user_ctx?: Record<string, any>;
  /** Optional distributed trace ID (32 hex chars) */
  trace_id?: string;
  /** Optional span ID for tracing (16 hex chars) */
  span_id?: string;
}

/**
 * MCP tool invocation response.
 */
export interface MCPResponse {
  /** Policy decision */
  decision: Decision | string;
  /** True only when the call may go ahead */
  allow: boolean;
  /** Tool execution result (if allowed) */
  result?: Record<string, any>;
  /** Human-readable reason (if denied) */
  reason?: string;
  /** Policy rules that triggered */
  rules_hit?: string[];
  /** Safety model scores */
  model_scores?: Record<string, number>;
  /** Processing latency in milliseconds */
  latency_ms?: number;
  /** Trace ID for observability */
  trace_id?: string;
  /** Span ID for observability */
  span_id?: string;
}
