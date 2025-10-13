/**
 * Request/response validation against schema.
 */

import { MCPRequest, MCPResponse } from './types';

/**
 * Validate MCP request structure.
 * 
 * @param request - MCPRequest to validate
 * @throws {Error} If validation fails
 */
export function validateRequest(request: MCPRequest): void {
  // Validate required fields
  if (!request.agent_id) {
    throw new Error('agent_id is required');
  }
  if (!request.tool) {
    throw new Error('tool is required');
  }
  if (!request.op) {
    throw new Error('op is required');
  }
  if (typeof request.args !== 'object' || request.args === null) {
    throw new Error('args must be an object');
  }

  // Validate timestamp format (ISO8601)
  if (!/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}/.test(request.ts)) {
    throw new Error('ts must be ISO8601 format');
  }

  // Validate trace_id format (32 hex chars)
  if (request.trace_id !== undefined) {
    if (!/^[0-9a-f]{32}$/.test(request.trace_id)) {
      throw new Error('trace_id must be 32 hex characters');
    }
  }

  // Validate span_id format (16 hex chars)
  if (request.span_id !== undefined) {
    if (!/^[0-9a-f]{16}$/.test(request.span_id)) {
      throw new Error('span_id must be 16 hex characters');
    }
  }
}

/**
 * Validate MCP response structure.
 * 
 * @param response - Response object to validate
 * @throws {Error} If validation fails
 */
export function validateResponse(response: MCPResponse): void {
  // Validate required fields
  if (!response.decision) {
    throw new Error('decision is required in response');
  }

  if (response.decision !== 'allow' && response.decision !== 'deny') {
    throw new Error("decision must be 'allow' or 'deny'");
  }

  // If denied, reason should be present
  if (response.decision === 'deny' && !response.reason) {
    throw new Error('reason is required for denied requests');
  }
}
