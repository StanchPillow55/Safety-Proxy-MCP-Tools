/**
 * Safety-Proxy Client
 * 
 * Main client class for interacting with Safety-Proxy.
 */

import axios, { AxiosInstance, AxiosError } from 'axios';
import { MCPRequest, MCPResponse, Decision } from './types';
import { validateRequest, validateResponse } from './validation';

/**
 * Client for Safety-Proxy MCP integration.
 * 
 * Handles tool call mediation through Safety-Proxy with automatic
 * request/response validation.
 * 
 * @example
 * ```typescript
 * const client = new SafetyProxyClient({ agentId: 'my-agent' });
 * 
 * try {
 *   const result = await client.invokeTool(
 *     'file_system',
 *     'read_file',
 *     { path: '/home/user/file.txt' }
 *   );
 *   console.log(result);
 * } catch (error) {
 *   if (error instanceof ToolCallBlockedError) {
 *     console.error('Blocked:', error.reason);
 *   }
 * } finally {
 *   await client.close();
 * }
 * ```
 */
export class SafetyProxyClient {
  private proxyUrl: string;
  private agentId: string;
  private timeout: number;
  private validateSchema: boolean;
  private httpClient: AxiosInstance;

  constructor(options: {
    proxyUrl?: string;
    agentId?: string;
    timeout?: number;
    validateSchema?: boolean;
  } = {}) {
    this.proxyUrl = (options.proxyUrl || process.env.SAFETY_PROXY_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');
    this.agentId = options.agentId || 'default_agent';
    this.timeout = options.timeout || Number(process.env.SAFETY_PROXY_TIMEOUT) || 30000; // milliseconds
    this.validateSchema = options.validateSchema !== false;

    this.httpClient = axios.create({
      baseURL: this.proxyUrl,
      timeout: this.timeout,
      headers: {
        'Content-Type': 'application/json',
      },
    });
  }

  /**
   * Invoke a tool through Safety-Proxy.
   * 
   * @param tool - Tool name (e.g., 'file_system')
   * @param operation - Operation to perform (e.g., 'read_file')
   * @param args - Tool-specific arguments
   * @param userCtx - Optional user context (role, session, etc.)
   * @param traceId - Optional distributed trace ID (32 hex chars)
   * @param spanId - Optional span ID for tracing (16 hex chars)
   * @returns The proxy's decision if allowed. The proxy does not run the tool; the caller does.
   * @throws {ToolCallBlockedError} If the call is blocked by safety policy
   * @throws {Error} If there's a network/server error
   */
  async invokeTool(
    tool: string,
    operation: string,
    args: Record<string, any>,
    userCtx?: Record<string, any>,
    traceId?: string,
    spanId?: string
  ): Promise<MCPResponse> {
    // Build request
    const request: MCPRequest = {
      ts: new Date().toISOString().replace('+00:00', 'Z').replace(/\.\d{3}/, ''),
      agent_id: this.agentId,
      tool,
      op: operation,
      args,
      ...(userCtx && { user_ctx: userCtx }),
      ...(traceId && { trace_id: traceId }),
      ...(spanId && { span_id: spanId }),
    };

    // Validate request
    if (this.validateSchema) {
      validateRequest(request);
    }

    // Send to proxy
    try {
      const response = await this.httpClient.post<MCPResponse>('/v1/invoke', request);
      const responseData = response.data;

      // Validate response
      if (this.validateSchema) {
        validateResponse(responseData);
      }

      // Check decision
      if (responseData.allow !== true) {
        throw new ToolCallBlockedError(
          tool,
          operation,
          responseData.reason || 'Access denied',
          responseData.rules_hit || [],
          responseData.model_scores || {}
        );
      }

      return responseData;
    } catch (error) {
      if (axios.isAxiosError(error)) {
        const axiosError = error as AxiosError;
        if (axiosError.response?.status === 403) {
          // Blocked by policy
          const errorData = axiosError.response.data as any;
          throw new ToolCallBlockedError(
            tool,
            operation,
            errorData?.message || errorData?.detail || 'Access denied',
            [],
            {}
          );
        }
      }
      throw error;
    }
  }

  /**
   * Wrap a tool so that it runs only when Safety-Proxy allows the call.
   * 
   * @param toolName - Tool name
   * @param operation - Operation name
   * @param tool - The function to run when allowed
   * @returns The guarded function
   * 
   * @example
   * ```typescript
   * const readFile = client.wrapTool('file_system', 'read_file', ({ path }) => fs.readFile(path));
   * const content = await readFile({ path: '/home/user/file.txt' });
   * ```
   */
  wrapTool<T = any>(
    toolName: string,
    operation: string,
    tool: (args: Record<string, any>) => T | Promise<T>
  ): (args: Record<string, any>) => Promise<T> {
    return async (args: Record<string, any>): Promise<T> => {
      await this.invokeTool(toolName, operation, args);
      return await tool(args);
    };
  }

  /**
   * Close the HTTP client and cleanup resources.
   */
  async close(): Promise<void> {
    // Axios doesn't require explicit cleanup, but this provides
    // a consistent API with the Python SDK
  }
}

/**
 * Error thrown when a tool call is blocked by Safety-Proxy.
 */
export class ToolCallBlockedError extends Error {
  public readonly tool: string;
  public readonly operation: string;
  public readonly reason: string;
  public readonly rulesHit: string[];
  public readonly modelScores: Record<string, number>;

  constructor(
    tool: string,
    operation: string,
    reason: string,
    rulesHit: string[] = [],
    modelScores: Record<string, number> = {}
  ) {
    super(`Tool call blocked: ${tool}.${operation} - ${reason}`);
    this.name = 'ToolCallBlockedError';
    this.tool = tool;
    this.operation = operation;
    this.reason = reason;
    this.rulesHit = rulesHit;
    this.modelScores = modelScores;

    // Restore prototype chain for proper instanceof checks
    Object.setPrototypeOf(this, ToolCallBlockedError.prototype);
  }
}
