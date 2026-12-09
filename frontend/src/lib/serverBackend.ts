import { NextRequest, NextResponse } from "next/server";

export const AUTH_COOKIE_NAME = "nyayaai_access_token";
export const AUTH_COOKIE_MAX_AGE_SECONDS = 30 * 60;

export function getBackendApiBaseUrl(): string {
  return (
    process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1"
  ).replace(/\/+$/, "");
}

export function verifySameOriginMutation(req: NextRequest): NextResponse | null {
  const method = req.method.toUpperCase();
  if (method === "GET" || method === "HEAD" || method === "OPTIONS") {
    return null;
  }

  const fetchSite = req.headers.get("sec-fetch-site")?.trim().toLowerCase();
  if (fetchSite === "cross-site") {
    return NextResponse.json(
      { detail: "Cross-site state-changing requests are forbidden." },
      { status: 403 }
    );
  }

  const originHeader = req.headers.get("origin")?.trim();
  if (originHeader) {
    try {
      const requestOrigin = new URL(originHeader).origin;
      const allowedOrigins = new Set<string>([req.nextUrl.origin]);
      const forwardedHost =
        req.headers.get("x-forwarded-host") || req.headers.get("host");
      const proto =
        req.headers.get("x-forwarded-proto") ||
        req.nextUrl.protocol.replace(":", "") ||
        "http";
      if (forwardedHost) {
        allowedOrigins.add(`${proto}://${forwardedHost}`);
      }
      if (!allowedOrigins.has(requestOrigin)) {
        return NextResponse.json(
          { detail: "Origin verification failed for cookie-authenticated request." },
          { status: 403 }
        );
      }
    } catch {
      return NextResponse.json(
        { detail: "Malformed Origin header." },
        { status: 403 }
      );
    }
  }

  return null;
}

export function attachAuthCookie(response: NextResponse, token: string): void {
  response.cookies.set(AUTH_COOKIE_NAME, token, {
    httpOnly: true,
    sameSite: "lax",
    path: "/",
    secure: process.env.NODE_ENV === "production",
    maxAge: AUTH_COOKIE_MAX_AGE_SECONDS,
  });
}

export function clearAuthCookie(response: NextResponse): void {
  response.cookies.set(AUTH_COOKIE_NAME, "", {
    httpOnly: true,
    sameSite: "lax",
    path: "/",
    secure: process.env.NODE_ENV === "production",
    maxAge: 0,
  });
}

export async function parseErrorDetail(
  backendRes: Response,
  fallbackMessage: string
): Promise<string> {
  try {
    const payload = (await backendRes.json()) as { detail?: unknown; message?: string };
    if (typeof payload.detail === "string" && payload.detail.trim()) {
      return payload.detail;
    }
    if (Array.isArray(payload.detail)) {
      const msgs = payload.detail
        .map((item) =>
          typeof item === "string"
            ? item
            : item && typeof item === "object" && "msg" in item
              ? String((item as { msg: unknown }).msg)
              : JSON.stringify(item)
        )
        .filter(Boolean);
      if (msgs.length > 0) {
        return msgs.join("; ");
      }
    }
    if (payload.detail !== undefined) {
      return JSON.stringify(payload.detail);
    }
    if (typeof payload.message === "string" && payload.message.trim()) {
      return payload.message;
    }
  } catch {
    // Non-JSON error body
  }
  return fallbackMessage;
}
