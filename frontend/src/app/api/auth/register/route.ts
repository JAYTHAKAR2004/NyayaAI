import { NextRequest, NextResponse } from "next/server";
import {
  attachAuthCookie,
  BACKEND_UNAVAILABLE_MESSAGE,
  clearAuthCookie,
  getBackendApiBaseUrl,
  parseErrorDetail,
  verifySameOriginMutation,
} from "@/lib/serverBackend";

export async function POST(req: NextRequest): Promise<NextResponse> {
  const csrfError = verifySameOriginMutation(req);
  if (csrfError) return csrfError;
  let payload: { full_name?: string; email?: string; password?: string };
  try {
    payload = (await req.json()) as {
      full_name?: string;
      email?: string;
      password?: string;
    };
  } catch {
    return NextResponse.json(
      { detail: "Invalid registration JSON payload." },
      { status: 400 }
    );
  }

  const backendUrl = getBackendApiBaseUrl();
  try {
    const registerRes = await fetch(`${backendUrl}/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        full_name: payload.full_name ?? "",
        email: payload.email ?? "",
        password: payload.password ?? "",
      }),
      signal: AbortSignal.timeout(15000),
      cache: "no-store",
    });

    if (!registerRes.ok) {
      const detail = await parseErrorDetail(
        registerRes,
        `Registration failed with status ${registerRes.status}`
      );
      return NextResponse.json({ detail }, { status: registerRes.status });
    }

    const createdUser = await registerRes.json();

    // Immediately issue HttpOnly session cookie via backend login
    const loginRes = await fetch(`${backendUrl}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: payload.email ?? "",
        password: payload.password ?? "",
      }),
      signal: AbortSignal.timeout(15000),
      cache: "no-store",
    });

    if (!loginRes.ok) {
      const errRes = NextResponse.json(
        {
          user: createdUser,
          detail: "Account created; please sign in to start a session.",
        },
        { status: 201 }
      );
      clearAuthCookie(errRes);
      return errRes;
    }

    const tokenData = (await loginRes.json()) as { access_token: string };
    const res = NextResponse.json({ user: createdUser }, { status: 201 });
    attachAuthCookie(res, tokenData.access_token);
    return res;
  } catch {
    return NextResponse.json(
      { detail: BACKEND_UNAVAILABLE_MESSAGE },
      { status: 503 }
    );
  }
}
