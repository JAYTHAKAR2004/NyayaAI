import { apiClient } from "./api";
import { mapAuthUser } from "./mappers";
import type { ApiResult, AuthUser, AuthUserApiDto } from "@/types";

export interface UpdateProfilePayload {
  fullName?: string;
  email?: string;
}

export interface ChangePasswordPayload {
  currentPassword: string;
  newPassword: string;
}

export const userService = {
  async getProfile(): Promise<ApiResult<AuthUser>> {
    const res = await apiClient.get<AuthUserApiDto>("/users/me");
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapAuthUser(res.data) };
  },

  async updateProfile(payload: UpdateProfilePayload): Promise<ApiResult<AuthUser>> {
    const body: { full_name?: string; email?: string } = {};
    if (payload.fullName !== undefined) body.full_name = payload.fullName.trim();
    if (payload.email !== undefined) body.email = payload.email.trim();

    const res = await apiClient.put<AuthUserApiDto>("/users/me", body);
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapAuthUser(res.data) };
  },

  async changePassword(
    payload: ChangePasswordPayload
  ): Promise<ApiResult<{ message: string }>> {
    return apiClient.put<{ message: string }>("/users/me/change-password", {
      current_password: payload.currentPassword,
      new_password: payload.newPassword,
    });
  },
};
