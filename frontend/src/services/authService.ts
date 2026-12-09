import { request } from "./api";
import { mapAuthUser } from "./mappers";
import type { ApiResult, AuthUser, AuthUserApiDto } from "@/types";

export interface LoginPayload {
  email: string;
  password: string;
}

export interface RegisterPayload {
  fullName: string;
  email: string;
  password: string;
}

interface AuthSessionResponseDto {
  authenticated?: boolean;
  user?: AuthUserApiDto;
}

export const authService = {
  async login(payload: LoginPayload): Promise<ApiResult<AuthUser>> {
    const res = await request<AuthSessionResponseDto>("/api/auth/login", {
      method: "POST",
      body: {
        email: payload.email.trim(),
        password: payload.password,
      },
      useAuthProxy: false,
      skipUnauthorizedEvent: true,
    });
    if (!res.ok || !res.data?.user) {
      return {
        ok: false,
        error: res.error || {
          status: 500,
          message: "Login response did not include user profile.",
          isNetworkError: false,
          endpoint: "/api/auth/login",
        },
      };
    }
    return { ok: true, data: mapAuthUser(res.data.user) };
  },

  async register(payload: RegisterPayload): Promise<ApiResult<AuthUser>> {
    const res = await request<AuthSessionResponseDto>("/api/auth/register", {
      method: "POST",
      body: {
        full_name: payload.fullName.trim(),
        email: payload.email.trim(),
        password: payload.password,
      },
      useAuthProxy: false,
      skipUnauthorizedEvent: true,
    });
    if (!res.ok || !res.data?.user) {
      return {
        ok: false,
        error: res.error || {
          status: 500,
          message: "Registration response did not include user profile.",
          isNetworkError: false,
          endpoint: "/api/auth/register",
        },
      };
    }
    return { ok: true, data: mapAuthUser(res.data.user) };
  },

  async getSession(): Promise<ApiResult<AuthUser>> {
    const res = await request<AuthSessionResponseDto>("/api/auth/session", {
      method: "GET",
      useAuthProxy: false,
      skipUnauthorizedEvent: true,
    });
    if (!res.ok || !res.data?.user) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapAuthUser(res.data.user) };
  },

  async logout(): Promise<ApiResult<void>> {
    return request<void>("/api/auth/logout", {
      method: "POST",
      useAuthProxy: false,
      skipUnauthorizedEvent: true,
    });
  },
};
