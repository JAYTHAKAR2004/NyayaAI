import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

export const AUTH_COOKIE_NAME = "nyayaai_access_token";
export const AUTH_COOKIE_MAX_AGE_SECONDS = 30 * 60;
export const BACKEND_UNAVAILABLE_MESSAGE =
  "Unable to reach NyayaAI backend service. Please try again later.";

const SAFE_HOST_HEADER_RE =
  /^(?:[a-zA-Z0-9.-]+|\[[0-9a-fA-F:]+\])(?::\d{1,5})?$/;

export function getBackendApiBaseUrl(): string {
  return (
    process.env.BACKEND_INTERNAL_API_URL ||
    process.env.NEXT_PUBLIC_API_URL ||
    "http://localhost:8000/api/v1"
  ).replace(/\/+$/, "");
}

export async function readAuthCookie(req?: NextRequest): Promise<string | undefined> {
  const fromReq = req?.cookies.get(AUTH_COOKIE_NAME)?.value;
  if (fromReq !== undefined) {
    return fromReq;
  }
  if (req) {
    // Request was provided cleanly, so an absent cookie on req means unauthenticated.
    return undefined;
  }
  const cookieStore = await cookies();
  return cookieStore.get(AUTH_COOKIE_NAME)?.value;
}

function getAllowedAppOrigins(req: NextRequest): Set<string> {
  const reqProto = req.nextUrl.protocol === "https:" ? "https" : "http";

  const parsedAppOrigins: string[] = [];
  const configuredAppOrigins = (process.env.APP_ORIGIN || "")
    .split(",")
    .map((entry) => entry.trim())
    .filter(Boolean);
  for (const rawOrigin of configuredAppOrigins) {
    try {
      const parsed = new URL(rawOrigin);
      if (
        (parsed.protocol === "http:" || parsed.protocol === "https:") &&
        parsed.origin &&
        parsed.origin !== "null"
      ) {
        parsedAppOrigins.push(parsed.origin);
      }
    } catch {
      // Ignore malformed env entries safely
    }
  }
  if (parsedAppOrigins.length > 0) {
    return new Set(parsedAppOrigins);
  }

  const configuredHosts = (process.env.ALLOWED_APP_HOSTS || "")
    .split(",")
    .map((entry) => entry.trim().toLowerCase())
    .filter((entry) => SAFE_HOST_HEADER_RE.test(entry));
  if (configuredHosts.length > 0) {
    const hostOrigins = new Set<string>();
    for (const allowedHost of configuredHosts) {
      hostOrigins.add(`https://${allowedHost}`);
      if (process.env.NODE_ENV !== "production") {
        hostOrigins.add(`${reqProto}://${allowedHost}`);
      }
    }
    return hostOrigins;
  }

  // Fallback to validated request URL origin / Host header only when neither
  // explicit APP_ORIGIN nor ALLOWED_APP_HOSTS is configured. Never trust X-Forwarded-*.
  const fallbackOrigins = new Set<string>();
  if (req.nextUrl.origin && req.nextUrl.origin !== "null") {
    fallbackOrigins.add(req.nextUrl.origin);
  }
  const rawHost = req.headers.get("host")?.trim().toLowerCase();
  if (rawHost && SAFE_HOST_HEADER_RE.test(rawHost)) {
    fallbackOrigins.add(`${reqProto}://${rawHost}`);
  }
  return fallbackOrigins;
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

  const allowedOrigins = getAllowedAppOrigins(req);

  const originHeader = req.headers.get("origin")?.trim();
  if (originHeader) {
    if (originHeader.toLowerCase() === "null") {
      return NextResponse.json(
        { detail: "Origin verification failed for cookie-authenticated request." },
        { status: 403 }
      );
    }
    try {
      const requestOrigin = new URL(originHeader).origin;
      if (!allowedOrigins.has(requestOrigin)) {
        return NextResponse.json(
          { detail: "Origin verification failed for cookie-authenticated request." },
          { status: 403 }
        );
      }
      return null;
    } catch {
      return NextResponse.json(
        { detail: "Malformed Origin header." },
        { status: 403 }
      );
    }
  }

  const refererHeader = req.headers.get("referer")?.trim();
  if (refererHeader) {
    try {
      const refererOrigin = new URL(refererHeader).origin;
      if (!allowedOrigins.has(refererOrigin)) {
        return NextResponse.json(
          { detail: "Referer verification failed for cookie-authenticated request." },
          { status: 403 }
        );
      }
      return null;
    } catch {
      return NextResponse.json(
        { detail: "Malformed Referer header." },
        { status: 403 }
      );
    }
  }

  if (fetchSite === "same-origin") {
    return null;
  }

  return NextResponse.json(
    { detail: "Missing same-origin verification headers for state-changing request." },
    { status: 403 }
  );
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
