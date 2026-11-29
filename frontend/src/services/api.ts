import { ApiErrorResponse, ApiResult } from "@/types";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  timeoutMs?: number;
}

async function request<T>(
  endpoint: string,
  options: RequestOptions = {}
): Promise<ApiResult<T>> {
  const { body, timeoutMs = 8000, headers, ...rest } = options;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  const url = `${API_BASE_URL}${endpoint.startsWith("/") ? endpoint : `/${endpoint}`}`;

  try {
    const isFormData = typeof FormData !== "undefined" && body instanceof FormData;
    const response = await fetch(url, {
      ...rest,
      signal: controller.signal,
      headers: {
        ...(isFormData ? {} : { "Content-Type": "application/json" }),
        ...headers,
      },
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
        const errJson = await response.json();
        if (errJson?.detail) {
          detail = typeof errJson.detail === "string"
            ? errJson.detail
            : JSON.stringify(errJson.detail);
        }
      } catch {
        // Non-JSON error body
      }

      const error: ApiErrorResponse = {
        status: response.status,
        message: detail,
        isNetworkError: false,
        endpoint,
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
        ? `Request to ${API_BASE_URL} timed out. The FastAPI backend may be offline.`
        : `Unable to connect to the NyayaAI backend at ${API_BASE_URL}. Please ensure the FastAPI server is running.`,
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
  healthCheck: () => request<{ status: string }>("/health", { timeoutMs: 3000 }),
};

