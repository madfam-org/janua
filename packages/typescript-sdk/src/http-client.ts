/**
 * HTTP client for the Janua TypeScript SDK
 */

import type {
  ApiError,
  RequestConfig,
  HttpResponse,
  RateLimitInfo,
  JanuaConfig
} from './types';
import {
  JanuaError,
  NetworkError,
  RateLimitError,
  ConfigurationError,
  AuthenticationError
} from './errors';
import { TokenManager, RetryUtils, EventEmitter } from './utils';
import type { SdkEventMap } from './types';
import { SDK_NAME, SDK_VERSION } from './version';
import { refreshSession } from './refresh-coordinator';
import { hasBrowserWindow, unrefTimer } from './auto-refresh';
import type { SessionSnapshot } from './utils/token-utils';
import type { TokenResponse } from './types';

type SessionRequest = RequestConfig & { _authRetry?: boolean; _sessionSnapshot?: SessionSnapshot };

const asRecord = (value: unknown): Record<string, unknown> =>
  value !== null && typeof value === 'object' ? (value as Record<string, unknown>) : {};

/**
 * Read an error answer. The API sends { error: { code, message, details } },
 * where message can itself be an object with a message; other servers put
 * message or detail at the top level, or answer with plain text.
 */
function toApiError(data: unknown, status: number, fallback = 'An error occurred'): ApiError {
  const body = asRecord(data);
  const nested = asRecord(body.error);
  const firstText = (...values: unknown[]) =>
    values.find((value): value is string => typeof value === 'string' && value !== '');

  return {
    error: firstText(nested.code, body.error) ?? 'API_ERROR',
    message:
      firstText(
        nested.message,
        asRecord(nested.message).message,
        body.message,
        body.detail,
        asRecord(body.detail).message,
        data
      ) ?? fallback,
    details: asRecord(nested.details ?? body.details),
    status_code: status
  };
}

/**
 * HTTP client with automatic token refresh and retry logic
 */
export class HttpClient extends EventEmitter<SdkEventMap> {
  private config: Required<Pick<JanuaConfig, 'baseURL' | 'timeout' | 'retryAttempts' | 'retryDelay'>>;
  private tokenManager: TokenManager;
  private proactiveRefreshTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(config: JanuaConfig, tokenManager: TokenManager) {
    super();

    this.config = {
      baseURL: config.baseURL,
      timeout: config.timeout || 30000,
      retryAttempts: config.retryAttempts || 3,
      retryDelay: config.retryDelay || 1000
    };

    this.tokenManager = tokenManager;
  }

  /**
   * Start proactive token refresh, scheduling a refresh 60 seconds before expiry.
   * After each successful refresh the next cycle is automatically scheduled.
   *
   * Browser only: on a server the timer would outlive the request that
   * refreshed (holding it in memory until the token expires). Server code
   * refreshes on demand when a request comes back 401.
   */
  startProactiveRefresh(): void {
    this.stopProactiveRefresh();
    if (!hasBrowserWindow()) return;

    this.tokenManager.getTokenData().then((tokenData) => {
      if (!tokenData || !tokenData.expires_at) {
        return;
      }

      const delay = tokenData.expires_at - Date.now() - 60_000;

      if (delay <= 0) {
        // Token is already near expiry or expired — refresh immediately
        this.refreshTokens().catch(() => {
          // Errors are handled inside refreshTokens (events emitted, tokens cleared)
        });
        return;
      }

      this.proactiveRefreshTimer = setTimeout(() => {
        this.refreshTokens().catch(() => {
          // Errors are handled inside refreshTokens (events emitted, tokens cleared)
        });
      }, delay);
      unrefTimer(this.proactiveRefreshTimer);
    }).catch(() => {
      // Token storage read failed — no proactive refresh possible
    });
  }

  /**
   * Stop the proactive token refresh timer.
   */
  stopProactiveRefresh(): void {
    if (this.proactiveRefreshTimer !== null) {
      clearTimeout(this.proactiveRefreshTimer);
      this.proactiveRefreshTimer = null;
    }
  }

  /**
   * Make HTTP request with automatic token handling
   */
  async request<T = unknown>(input: RequestConfig): Promise<HttpResponse<T>> {
    const config: SessionRequest = { ...input, headers: { ...input.headers } };
    return this.executeWithRetry(async () => {
      // Add authorization header if not skipped and token exists
      if (!config.skipAuth) {
        const current = await this.tokenManager.captureSession();
        if (config._sessionSnapshot && !this.tokenManager.sameSession(config._sessionSnapshot, current)) {
          throw new AuthenticationError('Session changed during request');
        }
        config._sessionSnapshot = current;
        const accessToken = current.tokens?.access_token;
        if (accessToken) config.headers = { ...config.headers, Authorization: `Bearer ${accessToken}` };
      }

      // Build full URL
      const url = this.buildUrl(config.url, config.params);

      // Make request
      const response = await this.makeRequest(url, config);

      const status = response.status ?? 200;
      const headers = response.headers ?? {};

      // Handle rate limiting
      if (status === 429) {
        const rateLimitInfo = this.parseRateLimitHeaders(headers);
        throw new RateLimitError('Rate limit exceeded', rateLimitInfo);
      }

      // Handle authentication errors
      if (status === 401 && !config.skipAuth) {
        if (config._authRetry) throw new AuthenticationError('Request rejected after refresh');
        await this.refreshTokens(undefined, config._sessionSnapshot);
        return this.request({ ...config, _authRetry: true } as SessionRequest);
      }

      // Handle API errors
      if (status >= 400) {
        await this.handleApiError(response);
      }

      return response as HttpResponse<T>;
    }, config.method);
  }

  /**
   * Execute request with retry logic
   *
   * A refusal (4xx) gives the same answer again, except a 429, which asks for a
   * later try. A POST or PATCH that failed in another way may already have taken
   * effect: the server can save, or send an email, and then answer with an error
   * or not at all. Sending it again would repeat that.
   */
  private async executeWithRetry<T>(
    operation: () => Promise<T>,
    method: RequestConfig['method']
  ): Promise<T> {
    const safeToRepeat = method !== 'POST' && method !== 'PATCH';
    return RetryUtils.withRetry(operation, {
      maxAttempts: this.config.retryAttempts,
      initialDelay: this.config.retryDelay,
      backoffMultiplier: 2,
      maxDelay: 30000,
      shouldRetry: error => {
        if (error instanceof RateLimitError) return true;
        const status = error instanceof JanuaError ? error.statusCode ?? 0 : 0;
        return safeToRepeat && !(status >= 400 && status < 500);
      }
    });
  }

  /**
   * Build full URL with query parameters
   */
  private buildUrl(path: string, params?: Record<string, any>): string {
    const url = new URL(path, this.config.baseURL);

    if (params) {
      Object.entries(params).forEach(([key, value]) => {
        if (value !== undefined && value !== null) {
          if (Array.isArray(value)) {
            value.forEach(v => url.searchParams.append(key, String(v)));
          } else {
            url.searchParams.set(key, String(value));
          }
        }
      });
    }

    return url.toString();
  }

  /**
   * Make the actual HTTP request
   */
  private async makeRequest(url: string, config: RequestConfig): Promise<HttpResponse> {
    const timeout = this.createTimeoutSignal(config.timeout || this.config.timeout);
    const requestInit: RequestInit = {
      method: config.method,
      headers: {
        'Content-Type': 'application/json',
        'User-Agent': this.getUserAgent(),
        ...config.headers
      },
      signal: timeout.signal
    };

    if (config.data && config.method !== 'GET' && config.method !== 'DELETE') {
      requestInit.body = JSON.stringify(config.data);
    }

    try {
      const response = await fetch(url, requestInit);

      // Parse response
      let data: unknown;
      const contentType = response.headers.get('content-type');

      if (contentType && contentType.includes('application/json')) {
        const text = await response.text();
        data = text ? JSON.parse(text) : null;
      } else {
        data = await response.text();
      }

      return {
        data,
        status: response.status,
        statusText: response.statusText,
        headers: this.headersToObject(response.headers)
      };
    } catch (error) {
      if (error instanceof Error && error.name === 'AbortError') {
        throw new NetworkError('Request timeout');
      }
      throw new NetworkError('Network request failed', error instanceof Error ? error : undefined);
    } finally {
      // Release the timeout as soon as the request settles, so a finished
      // request is not kept alive for the rest of the timeout window.
      timeout.clear();
    }
  }

  /**
   * Handle authentication errors
   */
  async refreshTokens(explicitRefreshToken?: string, expected?: SessionSnapshot): Promise<TokenResponse> {
    return refreshSession(this.tokenManager, async refreshToken => {
      const response = await this.makeRequest(this.buildUrl('/api/v1/auth/refresh'), {
        method: 'POST', url: '/api/v1/auth/refresh', data: { refresh_token: refreshToken }, skipAuth: true,
      });
      if ((response.status ?? 200) >= 400) await this.handleApiError(response);
      return { ...(response.data as TokenResponse), token_type: 'bearer' as const };
    }, tokens => {
      this.emit('token:refreshed', { tokens });
      this.startProactiveRefresh();
    }, () => {
      this.emit('token:expired', {});
      this.emit('auth:signedOut', {});
      this.stopProactiveRefresh();
    }, expected, explicitRefreshToken);
  }

  /**
   * Handle API errors
   */
  private async handleApiError(response: HttpResponse): Promise<never> {
    throw JanuaError.fromApiError(toApiError(response.data, response.status ?? 500));
  }

  /**
   * Parse rate limit headers
   */
  private parseRateLimitHeaders(headers: Record<string, string>): RateLimitInfo {
    return {
      limit: parseInt(headers['x-ratelimit-limit'] || '0', 10),
      remaining: parseInt(headers['x-ratelimit-remaining'] || '0', 10),
      reset: parseInt(headers['x-ratelimit-reset'] || '0', 10),
      retry_after: parseInt(headers['retry-after'] || '0', 10) || undefined
    };
  }

  /**
   * Convert Headers object to plain object
   */
  private headersToObject(headers: Headers): Record<string, string> {
    const result: Record<string, string> = {};
    headers.forEach((value: string, key: string) => {
      result[key] = value;
    });
    return result;
  }

  /**
   * Create an abort signal that fires after `timeout` ms, plus a `clear()`
   * that cancels the timer once the request has settled.
   */
  private createTimeoutSignal(timeout: number): { signal: AbortSignal; clear: () => void } {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeout);
    unrefTimer(timer);
    return { signal: controller.signal, clear: () => clearTimeout(timer) };
  }

  /**
   * Get user agent string
   */
  private getUserAgent(): string {
    if (typeof window !== 'undefined') {
      return `${SDK_NAME}/${SDK_VERSION} (Browser)`;
    } else if (typeof process !== 'undefined') {
      return `${SDK_NAME}/${SDK_VERSION} (Node.js ${process.version})`;
    } else {
      return `${SDK_NAME}/${SDK_VERSION}`;
    }
  }

  /**
   * Convenience methods for different HTTP verbs
   */
  async get<T = any>(url: string, config?: Partial<RequestConfig>): Promise<HttpResponse<T>> {
    return this.request<T>({
      method: 'GET',
      url,
      ...config
    });
  }

  async post<T = unknown>(url: string, data?: unknown, config?: Partial<RequestConfig>): Promise<HttpResponse<T>> {
    return this.request<T>({
      method: 'POST',
      url,
      data,
      ...config
    });
  }

  async put<T = unknown>(url: string, data?: unknown, config?: Partial<RequestConfig>): Promise<HttpResponse<T>> {
    return this.request<T>({
      method: 'PUT',
      url,
      data,
      ...config
    });
  }

  async patch<T = unknown>(url: string, data?: unknown, config?: Partial<RequestConfig>): Promise<HttpResponse<T>> {
    return this.request<T>({
      method: 'PATCH',
      url,
      data,
      ...config
    });
  }

  async delete<T = unknown>(url: string, config?: Partial<RequestConfig>): Promise<HttpResponse<T>> {
    return this.request<T>({
      method: 'DELETE',
      url,
      ...config
    });
  }
}

/** Axios instance type (minimal interface for dynamic import) */
interface AxiosInstance {
  interceptors: {
    request: { use: (onFulfilled: (config: AxiosRequestConfig) => Promise<AxiosRequestConfig>) => void };
    response: { use: (onFulfilled: (response: AxiosResponse) => AxiosResponse, onRejected: (error: AxiosError) => Promise<never>) => void };
  };
  get: <T>(url: string, config?: Partial<AxiosRequestConfig>) => Promise<AxiosResponse<T>>;
  post: <T>(url: string, data?: unknown, config?: Partial<AxiosRequestConfig>) => Promise<AxiosResponse<T>>;
  put: <T>(url: string, data?: unknown, config?: Partial<AxiosRequestConfig>) => Promise<AxiosResponse<T>>;
  patch: <T>(url: string, data?: unknown, config?: Partial<AxiosRequestConfig>) => Promise<AxiosResponse<T>>;
  delete: <T>(url: string, config?: Partial<AxiosRequestConfig>) => Promise<AxiosResponse<T>>;
  (config: AxiosRequestConfig): Promise<AxiosResponse>;
}

interface AxiosRequestConfig {
  url?: string;
  method?: string;
  baseURL?: string;
  headers?: Record<string, string>;
  params?: Record<string, unknown>;
  data?: unknown;
  timeout?: number;
  skipAuth?: boolean;
  _retry?: boolean;
  _sessionSnapshot?: SessionSnapshot;
}

interface AxiosResponse<T = unknown> {
  data: T;
  status: number;
  statusText: string;
  headers: Record<string, string>;
  config: AxiosRequestConfig;
}

interface AxiosError {
  config: AxiosRequestConfig;
  response?: AxiosResponse;
  request?: unknown;
  message: string;
}

interface AxiosStatic {
  create: (config: { baseURL: string; timeout: number; headers: Record<string, string> }) => AxiosInstance;
}

/**
 * Axios adapter for environments that prefer axios
 */
export class AxiosHttpClient extends EventEmitter<SdkEventMap> {
  private axiosLib: AxiosStatic;
  private axios!: AxiosInstance;
  private tokenManager: TokenManager;

  constructor(config: JanuaConfig, tokenManager: TokenManager) {
    super();

    this.tokenManager = tokenManager;

    try {
      // Try to import axios
      this.axiosLib = require('axios');
      this.setupAxiosInstance(config);
    } catch {
      throw new ConfigurationError('Axios is not available. Please install axios or use the default fetch client.');
    }
  }

  private setupAxiosInstance(config: JanuaConfig): void {
    this.axios = this.axiosLib.create({
      baseURL: config.baseURL,
      timeout: config.timeout || 30000,
      headers: {
        'Content-Type': 'application/json'
      }
    });

    // Request interceptor for auth
    this.axios.interceptors.request.use(async (axiosConfig: AxiosRequestConfig) => {
      if (!axiosConfig.skipAuth) {
        const current = await this.tokenManager.captureSession();
        if (axiosConfig._sessionSnapshot && !this.tokenManager.sameSession(axiosConfig._sessionSnapshot, current)) {
          throw new AuthenticationError('Session changed during request');
        }
        axiosConfig._sessionSnapshot = current;
        const accessToken = current.tokens?.access_token;
        if (accessToken) {
          axiosConfig.headers = axiosConfig.headers || {};
          axiosConfig.headers.Authorization = `Bearer ${accessToken}`;
        }
      }
      return axiosConfig;
    });

    // Response interceptor for error handling
    this.axios.interceptors.response.use(
      (response: AxiosResponse) => response,
      async (error: AxiosError): Promise<never> => {
        const originalRequest = error.config;

        if (error.response?.status === 401 && !originalRequest._retry && !originalRequest.skipAuth) {
          originalRequest._retry = true;

          try {
            await this.refreshTokens(undefined, originalRequest._sessionSnapshot);
            return this.axios(originalRequest) as never;
          } catch (refreshError) {
            return Promise.reject(refreshError);
          }
        }

        // Convert axios error to our error format
        if (error.response) {
          throw JanuaError.fromApiError(
            toApiError(error.response.data, error.response.status, error.message)
          );
        } else if (error.request) {
          throw new NetworkError('Network request failed');
        } else {
          throw new NetworkError('Request setup failed');
        }
      }
    );
  }

  async refreshTokens(explicitRefreshToken?: string, expected?: SessionSnapshot): Promise<TokenResponse> {
    return refreshSession(this.tokenManager, async refreshToken => {
      const response = await this.axios.post<TokenResponse>('/api/v1/auth/refresh', {
        refresh_token: refreshToken,
      }, { skipAuth: true });
      return { ...response.data, token_type: 'bearer' as const };
    }, tokens => this.emit('token:refreshed', { tokens }), () => {
      this.emit('token:expired', {});
      this.emit('auth:signedOut', {});
    }, expected, explicitRefreshToken);
  }

  async request<T = unknown>(config: RequestConfig): Promise<HttpResponse<T>> {
    const response = await this.axios({
      method: config.method,
      url: config.url,
      data: config.data,
      params: config.params as Record<string, unknown>,
      headers: config.headers,
      timeout: config.timeout,
      skipAuth: config.skipAuth
    });

    return {
      data: response.data as T,
      status: response.status,
      statusText: response.statusText,
      headers: response.headers
    };
  }

  // Convenience methods
  async get<T = unknown>(url: string, config?: Partial<RequestConfig>): Promise<HttpResponse<T>> {
    return this.request<T>({ method: 'GET', url, ...config });
  }

  async post<T = unknown>(url: string, data?: unknown, config?: Partial<RequestConfig>): Promise<HttpResponse<T>> {
    return this.request<T>({ method: 'POST', url, data, ...config });
  }

  async put<T = unknown>(url: string, data?: unknown, config?: Partial<RequestConfig>): Promise<HttpResponse<T>> {
    return this.request<T>({ method: 'PUT', url, data, ...config });
  }

  async patch<T = unknown>(url: string, data?: unknown, config?: Partial<RequestConfig>): Promise<HttpResponse<T>> {
    return this.request<T>({ method: 'PATCH', url, data, ...config });
  }

  async delete<T = unknown>(url: string, config?: Partial<RequestConfig>): Promise<HttpResponse<T>> {
    return this.request<T>({ method: 'DELETE', url, ...config });
  }
}

/**
 * Factory function to create appropriate HTTP client
 */
export function createHttpClient(config: JanuaConfig, tokenManager: TokenManager): HttpClient | AxiosHttpClient {
  // Check if axios is available and preferred
  if (config.environment && config.environment !== 'browser' as any) {
    try {
      require.resolve('axios');
      return new AxiosHttpClient(config, tokenManager);
    } catch {
      // Axios not available, use fetch client
    }
  }

  return new HttpClient(config, tokenManager);
}
