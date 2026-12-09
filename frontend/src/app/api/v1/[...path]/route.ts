import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import {
  AUTH_COOKIE_NAME,
  clearAuthCookie,
  getBackendApiBaseUrl,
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

  const cookieStore = await cookies();
  const token = cookieStore.get(AUTH_COOKIE_NAME)?.value;

  const headers = new Headers();
  const incomingContentType = req.headers.get("content-type");
  if (incomingContentType) {
    headers.set("content-type", incomingContentType);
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
      const noContentRes = new NextResponse(null, { status: 204 });
      if (backendRes.status === 204 && !token) {
        return noContentRes;
      }
      return noContentRes;
    }

    const resBody = await backendRes.arrayBuffer();
    const resHeaders = new Headers();
    const backendContentType = backendRes.headers.get("content-type");
    if (backendContentType) {
      resHeaders.set("content-type", backendContentType);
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
        detail: `Unable to reach NyayaAI backend at ${getBackendApiBaseUrl()}.`,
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
