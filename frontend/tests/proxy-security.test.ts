import test from "node:test";
import assert from "node:assert/strict";
import { NextRequest } from "next/server";
import {
  AUTH_COOKIE_NAME,
  BACKEND_UNAVAILABLE_MESSAGE,
  verifySameOriginMutation,
} from "@/lib/serverBackend";
import { POST as loginPost } from "@/app/api/auth/login/route";
import { POST as registerPost } from "@/app/api/auth/register/route";
import { GET as sessionGet } from "@/app/api/auth/session/route";
import {
  GET as proxyGet,
  POST as proxyPost,
} from "@/app/api/v1/[...path]/route";

function installFetchMock(
  handler: (url: string, init?: RequestInit) => Promise<Response> | Response
): () => void {
  const original = globalThis.fetch;
  globalThis.fetch = ((input: string | URL | Request, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    return handler(url, init);
  }) as typeof fetch;
  return () => {
    globalThis.fetch = original;
  };
}

function makeProxyContext(pathSegments: string[]) {
  return { params: Promise.resolve({ path: pathSegments }) };
}

test("verifySameOriginMutation blocks cross-site, mismatched Origin, spoofed X-Forwarded-Host, and missing origin/fetch-site", () => {
  const origAppOrigin = process.env.APP_ORIGIN;
  const origAllowedHosts = process.env.ALLOWED_APP_HOSTS;
  delete process.env.APP_ORIGIN;
  delete process.env.ALLOWED_APP_HOSTS;

  try {
    // 1. Cross-site mutation rejected
    const crossSiteReq = new NextRequest("http://localhost:3000/api/v1/complaints", {
      method: "POST",
      headers: {
        "sec-fetch-site": "cross-site",
        origin: "http://localhost:3000",
      },
    });
    assert.equal(verifySameOriginMutation(crossSiteReq)?.status, 403);

    // 2. Mismatched Origin rejected
    const mismatchedOriginReq = new NextRequest("http://localhost:3000/api/auth/login", {
      method: "POST",
      headers: {
        origin: "https://attacker.example",
        "sec-fetch-site": "same-origin",
      },
    });
    assert.equal(verifySameOriginMutation(mismatchedOriginReq)?.status, 403);

    // 3. Spoofed X-Forwarded-Host / X-Forwarded-Proto cannot bypass validation
    const spoofedForwardReq = new NextRequest("http://localhost:3000/api/auth/login", {
      method: "POST",
      headers: {
        origin: "https://evil.example",
        "x-forwarded-host": "evil.example",
        "x-forwarded-proto": "https",
      },
    });
    assert.equal(verifySameOriginMutation(spoofedForwardReq)?.status, 403);

    // 4. Missing Origin, Referer, and Sec-Fetch-Site rejected for mutations
    const barePostReq = new NextRequest("http://localhost:3000/api/auth/login", {
      method: "POST",
    });
    assert.equal(verifySameOriginMutation(barePostReq)?.status, 403);

    // Safe GET still permitted without Origin/Sec-Fetch-Site
    const getReq = new NextRequest("http://localhost:3000/api/v1/complaints", {
      method: "GET",
    });
    assert.equal(verifySameOriginMutation(getReq), null);
  } finally {
    if (origAppOrigin === undefined) delete process.env.APP_ORIGIN;
    else process.env.APP_ORIGIN = origAppOrigin;
    if (origAllowedHosts === undefined) delete process.env.ALLOWED_APP_HOSTS;
    else process.env.ALLOWED_APP_HOSTS = origAllowedHosts;
  }
});

test("verifySameOriginMutation accepts valid same-origin, explicit APP_ORIGIN, and safe Referer fallback", () => {
  const origAppOrigin = process.env.APP_ORIGIN;
  const origAllowedHosts = process.env.ALLOWED_APP_HOSTS;

  try {
    // 5. Valid same-origin mutation accepted
    const validOriginReq = new NextRequest("http://localhost:3000/api/auth/login", {
      method: "POST",
      headers: {
        origin: "http://localhost:3000",
        "sec-fetch-site": "same-origin",
      },
    });
    assert.equal(verifySameOriginMutation(validOriginReq), null);

    // Explicit APP_ORIGIN accepted while unconfigured req.nextUrl.origin & spoofed headers rejected
    process.env.APP_ORIGIN = "https://nyayaai.example";
    const appOriginReq = new NextRequest("http://internal-next:3000/api/v1/complaints", {
      method: "POST",
      headers: {
        origin: "https://nyayaai.example",
      },
    });
    assert.equal(verifySameOriginMutation(appOriginReq), null);

    const unconfiguredReqOriginWithAppOrigin = new NextRequest(
      "http://internal-next:3000/api/v1/complaints",
      {
        method: "POST",
        headers: {
          origin: "http://internal-next:3000",
        },
      }
    );
    assert.equal(verifySameOriginMutation(unconfiguredReqOriginWithAppOrigin)?.status, 403);

    const wrongOriginWithConfig = new NextRequest("http://internal-next:3000/api/v1/complaints", {
      method: "POST",
      headers: {
        origin: "https://spoofed.example",
        host: "spoofed.example",
        "x-forwarded-host": "spoofed.example",
        "x-forwarded-proto": "https",
      },
    });
    assert.equal(verifySameOriginMutation(wrongOriginWithConfig)?.status, 403);

    delete process.env.APP_ORIGIN;
    process.env.ALLOWED_APP_HOSTS = "nyayaai.example,app.nyayaai.example:8443";
    const allowedHostTlsReq = new NextRequest("http://internal-next:3000/api/v1/complaints", {
      method: "POST",
      headers: {
        origin: "https://nyayaai.example",
      },
    });
    assert.equal(verifySameOriginMutation(allowedHostTlsReq), null);

    const allowedHostPortReq = new NextRequest("http://internal-next:3000/api/v1/complaints", {
      method: "POST",
      headers: {
        origin: "https://app.nyayaai.example:8443",
      },
    });
    assert.equal(verifySameOriginMutation(allowedHostPortReq), null);

    const unconfiguredReqOriginWithHosts = new NextRequest(
      "http://internal-next:3000/api/v1/complaints",
      {
        method: "POST",
        headers: {
          origin: "http://internal-next:3000",
        },
      }
    );
    assert.equal(verifySameOriginMutation(unconfiguredReqOriginWithHosts)?.status, 403);

    const spoofedWithHosts = new NextRequest("http://internal-next:3000/api/v1/complaints", {
      method: "POST",
      headers: {
        origin: "https://spoofed.example",
        host: "spoofed.example",
        "x-forwarded-host": "spoofed.example",
        "x-forwarded-proto": "https",
      },
    });
    assert.equal(verifySameOriginMutation(spoofedWithHosts)?.status, 403);

    delete process.env.ALLOWED_APP_HOSTS;

    // 6. Safe Referer fallback (accepted for same-origin Referer, rejected for cross-origin Referer)
    const validRefererReq = new NextRequest("http://localhost:3000/api/auth/login", {
      method: "POST",
      headers: {
        referer: "http://localhost:3000/login",
      },
    });
    assert.equal(verifySameOriginMutation(validRefererReq), null);

    const badRefererReq = new NextRequest("http://localhost:3000/api/auth/login", {
      method: "POST",
      headers: {
        referer: "https://evil.example/phish",
      },
    });
    assert.equal(verifySameOriginMutation(badRefererReq)?.status, 403);
  } finally {
    if (origAppOrigin === undefined) delete process.env.APP_ORIGIN;
    else process.env.APP_ORIGIN = origAppOrigin;
    if (origAllowedHosts === undefined) delete process.env.ALLOWED_APP_HOSTS;
    else process.env.ALLOWED_APP_HOSTS = origAllowedHosts;
  }
});

test("proxy 503 responses never disclose internal backendUrl across login, register, session, and v1 proxy", async () => {
  const origApiUrl = process.env.NEXT_PUBLIC_API_URL;
  process.env.NEXT_PUBLIC_API_URL = "http://internal-secret-backend:8443/api/v1";

  const restore = installFetchMock(async () => {
    throw new Error("ECONNREFUSED http://internal-secret-backend:8443");
  });

  try {
    const sameOriginHeaders = {
      "content-type": "application/json",
      origin: "http://localhost:3000",
    };

    const loginRes = await loginPost(
      new NextRequest("http://localhost:3000/api/auth/login", {
        method: "POST",
        headers: sameOriginHeaders,
        body: JSON.stringify({ email: "a@example.com", password: "Password123!" }),
      })
    );
    assert.equal(loginRes.status, 503);
    const loginBody = (await loginRes.json()) as { detail: string };
    assert.equal(loginBody.detail, BACKEND_UNAVAILABLE_MESSAGE);
    assert.equal(loginBody.detail.includes("internal-secret-backend"), false);

    const registerRes = await registerPost(
      new NextRequest("http://localhost:3000/api/auth/register", {
        method: "POST",
        headers: sameOriginHeaders,
        body: JSON.stringify({
          full_name: "Test User",
          email: "a@example.com",
          password: "Password123!",
        }),
      })
    );
    assert.equal(registerRes.status, 503);
    const registerBody = (await registerRes.json()) as { detail: string };
    assert.equal(registerBody.detail, BACKEND_UNAVAILABLE_MESSAGE);
    assert.equal(registerBody.detail.includes("internal-secret-backend"), false);

    const sessionRes = await sessionGet(
      new NextRequest("http://localhost:3000/api/auth/session", {
        method: "GET",
        headers: {
          cookie: `${AUTH_COOKIE_NAME}=valid.jwt.token`,
        },
      })
    );
    assert.equal(sessionRes.status, 503);
    const sessionBody = (await sessionRes.json()) as { authenticated: boolean; detail: string };
    assert.equal(sessionBody.authenticated, false);
    assert.equal(sessionBody.detail, BACKEND_UNAVAILABLE_MESSAGE);
    assert.equal(sessionBody.detail.includes("internal-secret-backend"), false);

    const proxyRes = await proxyGet(
      new NextRequest("http://localhost:3000/api/v1/complaints", {
        method: "GET",
        headers: {
          cookie: `${AUTH_COOKIE_NAME}=valid.jwt.token`,
        },
      }),
      makeProxyContext(["complaints"])
    );
    assert.equal(proxyRes.status, 503);
    const proxyBody = (await proxyRes.json()) as { detail: string };
    assert.equal(proxyBody.detail, BACKEND_UNAVAILABLE_MESSAGE);
    assert.equal(proxyBody.detail.includes("internal-secret-backend"), false);
  } finally {
    restore();
    if (origApiUrl === undefined) delete process.env.NEXT_PUBLIC_API_URL;
    else process.env.NEXT_PUBLIC_API_URL = origApiUrl;
  }
});

test("v1 proxy clears auth cookie on 401 only, preserving cookie on 403", async () => {
  const restore = installFetchMock(async (url) => {
    if (url.endsWith("/complaints/forbidden")) {
      return new Response(JSON.stringify({ detail: "Permission denied" }), {
        status: 403,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify({ detail: "Invalid or expired token" }), {
      status: 401,
      headers: { "Content-Type": "application/json" },
    });
  });

  try {
    // 8. A 401 clears the authentication cookie
    const unauthRes = await proxyGet(
      new NextRequest("http://localhost:3000/api/v1/complaints/expired", {
        method: "GET",
        headers: { cookie: `${AUTH_COOKIE_NAME}=stale-jwt` },
      }),
      makeProxyContext(["complaints", "expired"])
    );
    assert.equal(unauthRes.status, 401);
    const clearedCookie = unauthRes.cookies.get(AUTH_COOKIE_NAME);
    assert.equal(clearedCookie?.value, "");

    // 9. A 403 does NOT clear the authentication cookie
    const forbiddenRes = await proxyPost(
      new NextRequest("http://localhost:3000/api/v1/complaints/forbidden", {
        method: "POST",
        headers: {
          origin: "http://localhost:3000",
          cookie: `${AUTH_COOKIE_NAME}=active-jwt`,
        },
        body: JSON.stringify({ note: "check" }),
      }),
      makeProxyContext(["complaints", "forbidden"])
    );
    assert.equal(forbiddenRes.status, 403);
    assert.equal(forbiddenRes.cookies.get(AUTH_COOKIE_NAME), undefined);
  } finally {
    restore();
  }
});

test("existing login, register, and session flows preserve HttpOnly SameSite=Lax cookie behavior", async () => {
  const restore = installFetchMock(async (url) => {
    if (url.endsWith("/auth/register")) {
      return new Response(
        JSON.stringify({
          id: "u-1",
          full_name: "Nyaya User",
          email: "nyaya@example.com",
          role: "user",
          is_active: true,
          created_at: "2026-12-13T10:00:00Z",
        }),
        { status: 201, headers: { "Content-Type": "application/json" } }
      );
    }
    if (url.endsWith("/auth/login")) {
      return new Response(
        JSON.stringify({ access_token: "signed.jwt.value", token_type: "bearer" }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    if (url.endsWith("/users/me")) {
      return new Response(
        JSON.stringify({
          id: "u-1",
          full_name: "Nyaya User",
          email: "nyaya@example.com",
          role: "user",
          is_active: true,
          created_at: "2026-12-13T10:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
  });

  try {
    const loginRes = await loginPost(
      new NextRequest("http://localhost:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          origin: "http://localhost:3000",
        },
        body: JSON.stringify({ email: "nyaya@example.com", password: "Password123!" }),
      })
    );
    assert.equal(loginRes.status, 200);
    const setCookieHeader = loginRes.headers.get("set-cookie") ?? "";
    assert.ok(setCookieHeader.includes(`${AUTH_COOKIE_NAME}=signed.jwt.value`));
    assert.ok(setCookieHeader.toLowerCase().includes("httponly"));
    assert.ok(setCookieHeader.toLowerCase().includes("samesite=lax"));

    const registerRes = await registerPost(
      new NextRequest("http://localhost:3000/api/auth/register", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          origin: "http://localhost:3000",
        },
        body: JSON.stringify({
          full_name: "Nyaya User",
          email: "nyaya@example.com",
          password: "Password123!",
        }),
      })
    );
    assert.equal(registerRes.status, 201);
    assert.equal(registerRes.cookies.get(AUTH_COOKIE_NAME)?.value, "signed.jwt.value");

    const sessionRes = await sessionGet(
      new NextRequest("http://localhost:3000/api/auth/session", {
        method: "GET",
        headers: { cookie: `${AUTH_COOKIE_NAME}=signed.jwt.value` },
      })
    );
    assert.equal(sessionRes.status, 200);
    const sessionBody = (await sessionRes.json()) as {
      authenticated: boolean;
      user: { email: string };
    };
    assert.equal(sessionBody.authenticated, true);
    assert.equal(sessionBody.user.email, "nyaya@example.com");
  } finally {
    restore();
  }
});

test("production auth cookie sets Secure, HttpOnly, and SameSite=Lax flags", async () => {
  const envMap = process.env as Record<string, string | undefined>;
  const origNodeEnv = envMap.NODE_ENV;
  const origAppOrigin = envMap.APP_ORIGIN;
  envMap.NODE_ENV = "production";
  envMap.APP_ORIGIN = "https://nyayaai.example";

  const restore = installFetchMock(async (url) => {
    if (url.endsWith("/auth/login")) {
      return new Response(
        JSON.stringify({ access_token: "prod.jwt.token", token_type: "bearer" }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    return new Response(
      JSON.stringify({
        id: "u-prod",
        full_name: "Prod User",
        email: "prod@example.com",
        role: "user",
        is_active: true,
        created_at: "2026-12-13T10:00:00Z",
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const loginRes = await loginPost(
      new NextRequest("http://internal-next:3000/api/auth/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          origin: "https://nyayaai.example",
        },
        body: JSON.stringify({ email: "prod@example.com", password: "Password123!" }),
      })
    );
    assert.equal(loginRes.status, 200);
    const setCookieHeader = (loginRes.headers.get("set-cookie") ?? "").toLowerCase();
    assert.ok(setCookieHeader.includes(`${AUTH_COOKIE_NAME}=prod.jwt.token`));
    assert.ok(setCookieHeader.includes("httponly"));
    assert.ok(setCookieHeader.includes("samesite=lax"));
    assert.ok(setCookieHeader.includes("secure"));
  } finally {
    restore();
    if (origNodeEnv === undefined) delete envMap.NODE_ENV;
    else envMap.NODE_ENV = origNodeEnv;
    if (origAppOrigin === undefined) delete envMap.APP_ORIGIN;
    else envMap.APP_ORIGIN = origAppOrigin;
  }
});
