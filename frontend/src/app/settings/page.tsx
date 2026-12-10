"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import {
  User,
  Lock,
  LogOut,
  CheckCircle2,
  AlertCircle,
  Info,
  Shield,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { useAuth } from "@/context/AuthContext";
import { userService } from "@/services/userService";
import type { AuthUser } from "@/types";

function ProfileForm({
  user,
  onProfileUpdated,
}: {
  user: AuthUser | null;
  onProfileUpdated: (updated: AuthUser) => void;
}) {
  const [fullName, setFullName] = useState(user?.fullName ?? "");
  const [email, setEmail] = useState(user?.email ?? "");
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileNotice, setProfileNotice] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    setProfileNotice(null);

    const res = await userService.updateProfile({
      fullName: fullName.trim(),
      email: email.trim(),
    });
    setSavingProfile(false);

    if (res.ok && res.data) {
      onProfileUpdated(res.data);
      setProfileNotice({
        type: "success",
        text: "Profile updated in PostgreSQL via PUT /api/v1/users/me.",
      });
      return;
    }

    setProfileNotice({
      type: "error",
      text: res.error?.message ?? "Failed to update profile.",
    });
  };

  return (
    <form
      onSubmit={(e) => void handleSaveProfile(e)}
      className="mt-5 grid gap-4 sm:grid-cols-2"
    >
      <div>
        <label
          htmlFor="profile-name"
          className="block text-xs font-medium text-[#172B3A]"
        >
          Full Name
        </label>
        <input
          id="profile-name"
          type="text"
          required
          minLength={2}
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          className="mt-1.5 w-full rounded-lg border border-[#E2E8F0] px-3 py-2 text-sm text-[#172B3A] focus:border-[#142B42] focus:outline-none"
        />
      </div>

      <div>
        <label
          htmlFor="profile-email"
          className="block text-xs font-medium text-[#172B3A]"
        >
          Email Address
        </label>
        <input
          id="profile-email"
          type="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="mt-1.5 w-full rounded-lg border border-[#E2E8F0] px-3 py-2 text-sm text-[#172B3A] focus:border-[#142B42] focus:outline-none"
        />
      </div>

      {user && (
        <div className="sm:col-span-2 flex flex-wrap gap-4 text-xs text-[#64748B]">
          <span>
            Role: <strong className="text-[#142B42]">{user.role}</strong>
          </span>
          <span>
            Account ID: <span className="font-mono">{user.id}</span>
          </span>
        </div>
      )}

      {profileNotice && (
        <div
          className={`sm:col-span-2 flex items-center gap-2 rounded-xl border px-3.5 py-2.5 text-xs ${
            profileNotice.type === "success"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-red-200 bg-red-50 text-red-800"
          }`}
        >
          {profileNotice.type === "success" ? (
            <CheckCircle2 className="h-4 w-4 shrink-0" />
          ) : (
            <AlertCircle className="h-4 w-4 shrink-0" />
          )}
          <span>{profileNotice.text}</span>
        </div>
      )}

      <div className="sm:col-span-2 flex justify-end">
        <button
          type="submit"
          disabled={savingProfile}
          className="rounded-xl bg-[#142B42] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#203C56] disabled:opacity-60"
        >
          {savingProfile ? "Saving..." : "Save Profile Changes"}
        </button>
      </div>
    </form>
  );
}

export default function SettingsPage() {
  const router = useRouter();
  const { user, setUser, logout } = useAuth();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [changingPassword, setChangingPassword] = useState(false);
  const [passwordNotice, setPasswordNotice] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const [loggingOut, setLoggingOut] = useState(false);

  const handleChangePassword = async (e: FormEvent) => {
    e.preventDefault();
    if (newPassword.length < 8) {
      setPasswordNotice({
        type: "error",
        text: "New password must be at least 8 characters.",
      });
      return;
    }

    setChangingPassword(true);
    setPasswordNotice(null);
    const res = await userService.changePassword({
      currentPassword,
      newPassword,
    });
    setChangingPassword(false);

    if (res.ok) {
      setCurrentPassword("");
      setNewPassword("");
      setPasswordNotice({
        type: "success",
        text:
          res.data?.message ||
          "Password updated via PUT /api/v1/users/me/change-password.",
      });
      return;
    }

    setPasswordNotice({
      type: "error",
      text: res.error?.message ?? "Unable to change password.",
    });
  };

  const handleLogout = async () => {
    setLoggingOut(true);
    await logout();
    router.replace("/login");
  };

  return (
    <AppShell
      title="Settings & Privacy"
      subtitle="Manage your NyayaAI profile, password, and active session"
    >
      <div className="mx-auto max-w-3xl space-y-6">
        {/* Profile Settings */}
        <section className="rounded-xl border border-[#E2E8F0] bg-white p-6">
          <div className="flex items-center gap-2.5 border-b border-[#E2E8F0] pb-4">
            <User className="h-5 w-5 text-[#8C7042]" />
            <div>
              <h2 className="constitution-serif text-base font-semibold text-[#142B42]">
                Profile Details
              </h2>
              <p className="text-xs text-[#64748B]">
                Synced directly with PostgreSQL via{" "}
                <span className="font-mono">/api/v1/users/me</span>
              </p>
            </div>
          </div>

          <ProfileForm
            key={user?.id ?? "guest"}
            user={user}
            onProfileUpdated={setUser}
          />
        </section>

        {/* Password Update */}
        <section className="rounded-xl border border-[#E2E8F0] bg-white p-6">
          <div className="flex items-center gap-2.5 border-b border-[#E2E8F0] pb-4">
            <Lock className="h-5 w-5 text-[#203C56]" />
            <div>
              <h2 className="constitution-serif text-base font-semibold text-[#142B42]">
                Change Password &amp; Session Control
              </h2>
              <p className="text-xs text-[#64748B]">
                Update your password or end the current HttpOnly cookie session
              </p>
            </div>
          </div>

          <form
            onSubmit={(e) => void handleChangePassword(e)}
            className="mt-5 grid gap-4 sm:grid-cols-2"
          >
            <div>
              <label
                htmlFor="current-password"
                className="block text-xs font-medium text-[#172B3A]"
              >
                Current Password
              </label>
              <input
                id="current-password"
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-[#E2E8F0] px-3 py-2 text-sm text-[#172B3A] focus:border-[#142B42] focus:outline-none"
              />
            </div>

            <div>
              <label
                htmlFor="new-password"
                className="block text-xs font-medium text-[#172B3A]"
              >
                New Password (min 8 chars)
              </label>
              <input
                id="new-password"
                type="password"
                required
                minLength={8}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-[#E2E8F0] px-3 py-2 text-sm text-[#172B3A] focus:border-[#142B42] focus:outline-none"
              />
            </div>

            {passwordNotice && (
              <div
                className={`sm:col-span-2 flex items-center gap-2 rounded-lg border px-3.5 py-2.5 text-xs ${
                  passwordNotice.type === "success"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-red-200 bg-red-50 text-red-800"
                }`}
              >
                {passwordNotice.type === "success" ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                ) : (
                  <AlertCircle className="h-4 w-4 shrink-0" />
                )}
                <span>{passwordNotice.text}</span>
              </div>
            )}

            <div className="sm:col-span-2 flex flex-wrap items-center justify-between gap-3 pt-1">
              <button
                type="button"
                disabled={loggingOut}
                onClick={() => void handleLogout()}
                className="inline-flex items-center gap-2 rounded-lg border border-[#E2E8F0] bg-[#FAF8F2] px-4 py-2 text-xs font-semibold text-[#142B42] hover:border-[#B79A60] disabled:opacity-60"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span>{loggingOut ? "Signing Out..." : "Sign Out"}</span>
              </button>

              <button
                type="submit"
                disabled={changingPassword}
                className="rounded-lg bg-[#142B42] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#203C56] disabled:opacity-60"
              >
                {changingPassword ? "Updating..." : "Update Password"}
              </button>
            </div>
          </form>
        </section>

        {/* Honest Unimplemented Preferences & Erasure Notice */}
        <section className="rounded-xl border border-[#E2E8F0] bg-white p-6">
          <div className="flex items-center gap-2.5 border-b border-[#E2E8F0] pb-4">
            <Shield className="h-5 w-5 text-[#16A34A]" />
            <div>
              <h2 className="constitution-serif text-base font-semibold text-[#142B42]">
                Additional Preferences &amp; Data Erasure
              </h2>
              <p className="text-xs text-[#64748B]">
                Current backend scope disclosures
              </p>
            </div>
          </div>

          <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-[#DFD8C8] bg-[#FAF8F2] p-3.5 text-xs text-[#64748B]">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#8C7042]" />
            <div className="space-y-1.5 leading-relaxed">
              <p>
                Server-persisted profile city/state, default language
                preferences, automated PII-masking toggles, bulk case erasure,
                and account self-deletion endpoints are not yet exposed by the
                FastAPI <span className="font-mono">/api/v1/users</span>{" "}
                router.
              </p>
              <p>
                You can choose English, Hindi, or Gujarati directly inside the{" "}
                <strong>Constitution AI</strong> and{" "}
                <strong>Complaint AI</strong> headers, and delete individual
                cases from <strong>My Cases</strong>.
              </p>
            </div>
          </div>
        </section>
      </div>
    </AppShell>
  );
}
