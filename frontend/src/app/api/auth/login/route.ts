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
  let payload: { email?: string; password?: string };
  try {
    payload = (await req.json()) as { email?: string; password?: string };
  } catch {
    return NextResponse.json({ detail: "Invalid login JSON payload." }, { status: 400 });
  }

  const backendUrl = getBackendApiBaseUrl();
  try {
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
      const detail = await parseErrorDetail(
        loginRes,
        `Login failed with status ${loginRes.status}`
      );
      const errRes = NextResponse.json({ detail }, { status: loginRes.status });
      clearAuthCookie(errRes);
      return errRes;
    }

    const tokenData = (await loginRes.json()) as {
      access_token: string;
      token_type: string;
    };

    const meRes = await fetch(`${backendUrl}/users/me`, {
      method: "GET",
      headers: {
        Authorization: `Bearer ${tokenData.access_token}`,
      },
      signal: AbortSignal.timeout(15000),
      cache: "no-store",
    });

    if (!meRes.ok) {
      const detail = await parseErrorDetail(
        meRes,
        "Authenticated token could not retrieve user profile."
      );
      const errRes = NextResponse.json({ detail }, { status: meRes.status });
      clearAuthCookie(errRes);
      return errRes;
    }

    const userDto = await meRes.json();
    const res = NextResponse.json({ user: userDto }, { status: 200 });
    attachAuthCookie(res, tokenData.access_token);
    return res;
  } catch {
    return NextResponse.json(
      { detail: BACKEND_UNAVAILABLE_MESSAGE },
      { status: 503 }
    );
  }
}
