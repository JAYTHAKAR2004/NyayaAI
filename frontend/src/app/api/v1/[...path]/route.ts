import { NextRequest, NextResponse } from "next/server";
import {
  BACKEND_UNAVAILABLE_MESSAGE,
  clearAuthCookie,
  getBackendApiBaseUrl,
  readAuthCookie,
  verifySameOriginMutation,
} from "@/lib/serverBackend";

const TRAILING_SLASH_COLLECTIONS = new Set(["complaints", "legal-provisions"]);

async function proxyRequest(
  req: NextRequest,
  context: { params: Promise<{ path: string[] }> }
): Promise<NextResponse> {
  const csrfError = verifySameOriginMutation(req);
  if (csrfError) return csrfError;

  const { path } = await context.params;
  const joined = path.join("/");
  const backendPath =
    path.length === 1 && TRAILING_SLASH_COLLECTIONS.has(joined)
      ? `${joined}/`
      : joined;
  const search = req.nextUrl.search || "";
  const targetUrl = `${getBackendApiBaseUrl()}/${backendPath}${search}`;

  const token = await readAuthCookie(req);

  const headers = new Headers();
  const incomingContentType = req.headers.get("content-type");
  if (incomingContentType) {
    headers.set("content-type", incomingContentType);
  }
  const incomingCorrId = req.headers.get("x-correlation-id")?.trim();
  if (incomingCorrId && /^[A-Za-z0-9._-]{1,64}$/.test(incomingCorrId)) {
    headers.set("x-correlation-id", incomingCorrId);
  }
  const incomingIdempotencyKey = req.headers.get("idempotency-key")?.trim();
  if (
    incomingIdempotencyKey &&
    /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/.test(
      incomingIdempotencyKey
    )
  ) {
    headers.set("idempotency-key", incomingIdempotencyKey);
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let body: BodyInit | undefined;
  if (req.method !== "GET" && req.method !== "HEAD") {
    const raw = await req.arrayBuffer();
    if (raw.byteLength > 0) {
      body = raw;
    }
  }

  try {
    const backendRes = await fetch(targetUrl, {
      method: req.method,
      headers,
      body,
      signal: AbortSignal.timeout(45000),
      cache: "no-store",
    });

    if (backendRes.status === 204) {
      const noContentHeaders = new Headers();
      const correlationId204 = backendRes.headers.get("x-correlation-id");
      if (correlationId204) {
        noContentHeaders.set("x-correlation-id", correlationId204);
      }
      return new NextResponse(null, { status: 204, headers: noContentHeaders });
    }

    const resBody = await backendRes.arrayBuffer();
    const resHeaders = new Headers();
    const backendContentType = backendRes.headers.get("content-type");
    if (backendContentType) {
      resHeaders.set("content-type", backendContentType);
    }
    const retryAfter = backendRes.headers.get("retry-after");
    if (retryAfter) {
      resHeaders.set("retry-after", retryAfter);
    }
    const correlationId = backendRes.headers.get("x-correlation-id");
    if (correlationId) {
      resHeaders.set("x-correlation-id", correlationId);
    }

    const nextRes = new NextResponse(resBody, {
      status: backendRes.status,
      headers: resHeaders,
    });

    if (backendRes.status === 401) {
      clearAuthCookie(nextRes);
    }
    return nextRes;
  } catch {
    return NextResponse.json(
      {
        detail: BACKEND_UNAVAILABLE_MESSAGE,
      },
      { status: 503 }
    );
  }
}

export const GET = proxyRequest;
export const POST = proxyRequest;
export const PUT = proxyRequest;
export const PATCH = proxyRequest;
export const DELETE = proxyRequest;
