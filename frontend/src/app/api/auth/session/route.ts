import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import {
  AUTH_COOKIE_NAME,
  clearAuthCookie,
  getBackendApiBaseUrl,
  parseErrorDetail,
} from "@/lib/serverBackend";

export async function GET(): Promise<NextResponse> {
  const cookieStore = await cookies();
  const token = cookieStore.get(AUTH_COOKIE_NAME)?.value;

  if (!token) {
    return NextResponse.json(
      { authenticated: false, detail: "Authentication required" },
      { status: 401 }
    );
  }

  const backendUrl = getBackendApiBaseUrl();
  try {
    const meRes = await fetch(`${backendUrl}/users/me`, {
      method: "GET",
      headers: {
        Authorization: `Bearer ${token}`,
      },
      signal: AbortSignal.timeout(10000),
      cache: "no-store",
    });

    if (!meRes.ok) {
      const detail = await parseErrorDetail(meRes, "Session expired or invalid");
      const res = NextResponse.json(
        { authenticated: false, detail },
        { status: meRes.status }
      );
      if (meRes.status === 401 || meRes.status === 403) {
        clearAuthCookie(res);
      }
      return res;
    }

    const userDto = await meRes.json();
    return NextResponse.json({ authenticated: true, user: userDto }, { status: 200 });
  } catch {
    return NextResponse.json(
      {
        authenticated: false,
        detail: `Unable to reach NyayaAI backend at ${backendUrl}.`,
      },
      { status: 503 }
    );
  }
}
