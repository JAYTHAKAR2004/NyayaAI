import test from "node:test";
import assert from "node:assert/strict";
import {
  API_BASE_URL,
  apiClient,
  onUnauthorized,
  request,
  setInMemoryAccessToken,
} from "@/services/api";

interface CapturedCall {
  url: string;
  init?: RequestInit;
}

function withMockFetch(
  handler: (url: string, init?: RequestInit) => Promise<Response> | Response
): { calls: CapturedCall[]; restore: () => void } {
  const originalFetch = globalThis.fetch;
  const calls: CapturedCall[] = [];
  globalThis.fetch = (async (
    input: string | URL | Request,
    init?: RequestInit
  ): Promise<Response> => {
    const url = typeof input === "string" ? input : input.toString();
    calls.push({ url, init });
    return handler(url, init);
  }) as typeof fetch;

  return {
    calls,
    restore: () => {
      globalThis.fetch = originalFetch;
    },
  };
}

test("API_BASE_URL defaults cleanly to localhost:8000/api/v1 without trailing slash", () => {
  assert.equal(API_BASE_URL.endsWith("/"), false);
  assert.ok(API_BASE_URL.includes("/api/v1"));
});

test("request attaches in-memory Bearer token in server/node mode and returns parsed data", async () => {
  setInMemoryAccessToken("test-jwt-token");
  const { calls, restore } = withMockFetch(
    async () =>
      new Response(JSON.stringify({ status: "healthy", version: "1.0.0" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
  );

  try {
    const res = await apiClient.healthCheck();
    assert.equal(res.ok, true);
    assert.deepEqual(res.data, { status: "healthy", version: "1.0.0" });
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, `${API_BASE_URL}/health`);
    const headers = calls[0].init?.headers as Record<string, string>;
    assert.equal(headers.Authorization, "Bearer test-jwt-token");
  } finally {
    setInMemoryAccessToken(null);
    restore();
  }
});

test("request triggers onUnauthorized on 401 unless skipUnauthorizedEvent is set", async () => {
  let triggeredEndpoint: string | null = null;
  const unsubscribe = onUnauthorized((endpoint) => {
    triggeredEndpoint = endpoint;
  });

  const { restore } = withMockFetch(
    async () =>
      new Response(JSON.stringify({ detail: "Token expired" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      })
  );

  try {
    const skipped = await request("/api/auth/session", {
      method: "GET",
      skipUnauthorizedEvent: true,
    });
    assert.equal(skipped.ok, false);
    assert.equal(skipped.error?.status, 401);
    assert.equal(skipped.error?.message, "Token expired");
    assert.equal(triggeredEndpoint, null);

    const triggered = await request("/users/me", { method: "GET" });
    assert.equal(triggered.ok, false);
    assert.equal(triggered.error?.status, 401);
    assert.equal(triggeredEndpoint, "/users/me");
  } finally {
    unsubscribe();
    restore();
  }
});

test("request formats validation array errors and network errors cleanly", async () => {
  const { restore } = withMockFetch(
    async () =>
      new Response(
        JSON.stringify({ detail: [{ msg: "question cannot be blank" }] }),
        {
          status: 422,
          headers: { "Content-Type": "application/json" },
        }
      )
  );

  try {
    const res = await apiClient.post("/constitution/ask", { question: " " });
    assert.equal(res.ok, false);
    assert.equal(res.error?.status, 422);
    assert.equal(res.error?.message, "question cannot be blank");
    assert.equal(res.error?.isNetworkError, false);
  } finally {
    restore();
  }
});

test("request omits Content-Type header for FormData and handles fetch rejection", async () => {
  const { calls, restore } = withMockFetch(async () => {
    throw new Error("ECONNREFUSED");
  });

  try {
    const form = new FormData();
    form.append("file", new Blob(["abc"]), "evidence.txt");
    const res = await request("/documents/upload", {
      method: "POST",
      body: form,
    });
    assert.equal(res.ok, false);
    assert.equal(res.error?.isNetworkError, true);
    assert.equal(res.error?.status, 0);
    const headers = calls[0].init?.headers as Record<string, string>;
    assert.equal(headers["Content-Type"], undefined);
  } finally {
    restore();
  }
});
