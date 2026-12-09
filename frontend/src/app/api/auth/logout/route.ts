import { NextRequest, NextResponse } from "next/server";
import { clearAuthCookie, verifySameOriginMutation } from "@/lib/serverBackend";

export async function POST(req: NextRequest): Promise<NextResponse> {
  const csrfError = verifySameOriginMutation(req);
  if (csrfError) return csrfError;

  const res = NextResponse.json(
    { message: "Logged out successfully" },
    { status: 200 }
  );
  clearAuthCookie(res);
  return res;
}
