import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import {
  AUTH_COOKIE_NAME,
  clearAuthCookie,
  getBackendApiBaseUrl,
  verifySameOriginMutation,
} from "@/lib/serverBackend";

export async function POST(req: NextRequest): Promise<NextResponse> {
  const csrfError = verifySameOriginMutation(req);
  if (csrfError) return csrfError;

  const cookieStore = await cookies();
  const token = cookieStore.get(AUTH_COOKIE_NAME)?.value;

  if (!token) {
    const res = NextResponse.json(
      {
        message: "Local session cleared; no active authentication token was present.",
        serverRevoked: false,
        serverSessionInvalid: true,
      },
      { status: 200 }
    );
    clearAuthCookie(res);
    return res;
  }

  try {
    const backendRes = await fetch(`${getBackendApiBaseUrl()}/auth/logout`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
      },
      signal: AbortSignal.timeout(10000),
      cache: "no-store",
    });

    if (backendRes.ok) {
      const res = NextResponse.json(
        {
          message: "Logged out successfully.",
          serverRevoked: true,
          serverSessionInvalid: false,
        },
        { status: 200 }
      );
      clearAuthCookie(res);
      return res;
    }

    if (backendRes.status === 401) {
      const res = NextResponse.json(
        {
          message: "Local session cleared; server session was already invalid or expired.",
          serverRevoked: false,
          serverSessionInvalid: true,
        },
        { status: 200 }
      );
      clearAuthCookie(res);
      return res;
    }

    const errorStatus = backendRes.status === 503 ? 503 : 502;
    const errRes = NextResponse.json(
      {
        detail: `Local session cleared, but server-side token revocation failed (HTTP ${backendRes.status}).`,
        message: "Local session cleared, but server-side token revocation could not be completed.",
        serverRevoked: false,
        serverSessionInvalid: false,
      },
      { status: errorStatus }
    );
    clearAuthCookie(errRes);
    return errRes;
  } catch {
    const errRes = NextResponse.json(
      {
        detail: "Unable to reach backend to revoke token; local session cookie was cleared.",
        message: "Local session cleared, but server-side token revocation could not be verified.",
        serverRevoked: false,
        serverSessionInvalid: false,
      },
      { status: 503 }
    );
    clearAuthCookie(errRes);
    return errRes;
  }
}
