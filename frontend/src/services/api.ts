import type { ApiErrorResponse, ApiResult } from "@/types";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1"
).replace(/\/+$/, "");

type UnauthorizedListener = (endpoint: string) => void;

const unauthorizedListeners = new Set<UnauthorizedListener>();
let inMemoryAccessToken: string | null = null;

export function setInMemoryAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function getInMemoryAccessToken(): string | null {
  return inMemoryAccessToken;
}

export function onUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}

function notifyUnauthorized(endpoint: string): void {
  for (const listener of unauthorizedListeners) {
    listener(endpoint);
  }
}

export interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  timeoutMs?: number;
  useAuthProxy?: boolean;
  skipUnauthorizedEvent?: boolean;
}

function resolveRequestUrl(endpoint: string, useAuthProxy: boolean): string {
  const normalized = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;
  if (useAuthProxy && typeof window !== "undefined") {
    if (normalized.startsWith("/api/")) {
      return normalized;
    }
    return `/api/v1${normalized}`;
  }
  if (normalized.startsWith("/api/")) {
    return normalized;
  }
  return `${API_BASE_URL}${normalized}`;
}

export async function request<T>(
  endpoint: string,
  options: RequestOptions = {}
): Promise<ApiResult<T>> {
  const {
    body,
    timeoutMs = 45000,
    headers,
    useAuthProxy = true,
    skipUnauthorizedEvent = false,
    ...rest
  } = options;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  const url = resolveRequestUrl(endpoint, useAuthProxy);

  try {
    const isFormData = typeof FormData !== "undefined" && body instanceof FormData;
    const mergedHeaders: Record<string, string> = {
      ...(isFormData ? {} : { "Content-Type": "application/json" }),
      ...(inMemoryAccessToken && (!useAuthProxy || typeof window === "undefined")
        ? { Authorization: `Bearer ${inMemoryAccessToken}` }
        : {}),
      ...(headers instanceof Headers
        ? Object.fromEntries(headers.entries())
        : (headers as Record<string, string> | undefined)),
    };

    const response = await fetch(url, {
      ...rest,
      credentials: "include",
      signal: controller.signal,
      headers: mergedHeaders,
      body: isFormData
        ? (body as FormData)
        : body !== undefined
          ? JSON.stringify(body)
          : undefined,
    });

    clearTimeout(timeoutId);

    if (!response.ok) {
      let detail = `Backend returned HTTP ${response.status}`;
      try {
        const errJson = (await response.json()) as {
          detail?: unknown;
          message?: string;
        };
        if (typeof errJson?.detail === "string" && errJson.detail.trim()) {
          detail = errJson.detail;
        } else if (Array.isArray(errJson?.detail)) {
          const msgs = errJson.detail
            .map((item) =>
              typeof item === "string"
                ? item
                : item && typeof item === "object" && "msg" in item
                  ? String((item as { msg: unknown }).msg)
                  : JSON.stringify(item)
            )
            .filter(Boolean);
          if (msgs.length > 0) {
            detail = msgs.join("; ");
          }
        } else if (errJson?.detail !== undefined) {
          detail = JSON.stringify(errJson.detail);
        } else if (typeof errJson?.message === "string" && errJson.message.trim()) {
          detail = errJson.message;
        }
      } catch {
        // Non-JSON error body
      }

      if (response.status === 401 && !skipUnauthorizedEvent) {
        notifyUnauthorized(endpoint);
      }

      const retryAfter = response.headers.get("retry-after") ?? undefined;
      const correlationId = response.headers.get("x-correlation-id") ?? undefined;

      const error: ApiErrorResponse = {
        status: response.status,
        message: detail,
        isNetworkError: response.status === 503 && detail.includes("Unable to reach"),
        endpoint,
        ...(retryAfter ? { retryAfter } : {}),
        ...(correlationId ? { correlationId } : {}),
      };
      return { ok: false, error };
    }

    if (response.status === 204) {
      return { ok: true, data: undefined as T };
    }

    const data = (await response.json()) as T;
    return { ok: true, data };
  } catch (err) {
    clearTimeout(timeoutId);
    const isAbort = err instanceof Error && err.name === "AbortError";
    const error: ApiErrorResponse = {
      status: 0,
      message: isAbort
        ? `Request to the NyayaAI backend service timed out after ${Math.round(timeoutMs / 1000)}s.`
        : "Unable to connect to the NyayaAI backend service. Please ensure the FastAPI server is running.",
      isNetworkError: true,
      endpoint,
    };
    return { ok: false, error };
  }
}

export const apiClient = {
  get: <T>(endpoint: string, options?: RequestOptions) =>
    request<T>(endpoint, { ...options, method: "GET" }),
  post: <T>(endpoint: string, body?: unknown, options?: RequestOptions) =>
    request<T>(endpoint, { ...options, method: "POST", body }),
  put: <T>(endpoint: string, body?: unknown, options?: RequestOptions) =>
    request<T>(endpoint, { ...options, method: "PUT", body }),
  patch: <T>(endpoint: string, body?: unknown, options?: RequestOptions) =>
    request<T>(endpoint, { ...options, method: "PATCH", body }),
  delete: <T>(endpoint: string, options?: RequestOptions) =>
    request<T>(endpoint, { ...options, method: "DELETE" }),
  healthCheck: () =>
    request<{ status: string; application?: string; version?: string }>(
      "/health",
      { timeoutMs: 4000, skipUnauthorizedEvent: true }
    ),
};
