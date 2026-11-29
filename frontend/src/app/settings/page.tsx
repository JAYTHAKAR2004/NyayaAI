"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  User,
  Globe,
  Shield,
  Lock,
  Trash2,
  LogOut,
  CheckCircle2,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ConfirmationModal } from "@/components/common/ConfirmationModal";
import { SupportedLanguage } from "@/types";

const LANGUAGES: {
  code: SupportedLanguage;
  label: string;
  nativeLabel: string;
  note: string;
}[] = [
  {
    code: "en",
    label: "English",
    nativeLabel: "English",
    note: "Full interface language",
  },
  {
    code: "hi",
    label: "Hindi",
    nativeLabel: "हिन्दी",
    note: "Progressive localization ready",
  },
  {
    code: "gu",
    label: "Gujarati",
    nativeLabel: "ગુજરાતી",
    note: "Progressive localization ready",
  },
];

export default function SettingsPage() {
  const router = useRouter();
  const [fullName, setFullName] = useState("Demo User");
  const [email, setEmail] = useState("citizen@example.com");
  const [city, setCity] = useState("Ahmedabad, Gujarat");
  const [language, setLanguage] = useState<SupportedLanguage>("en");
  const [piiMasking, setPiiMasking] = useState(true);
  const [retainHistory, setRetainHistory] = useState(true);
  const [savedBanner, setSavedBanner] = useState(false);

  const [modalAction, setModalAction] = useState<
    "delete_cases" | "delete_account" | "logout" | null
  >(null);

  const handleSaveProfile = (e: React.FormEvent) => {
    e.preventDefault();
    setSavedBanner(true);
    setTimeout(() => setSavedBanner(false), 3000);
  };

  const handleConfirmModal = () => {
    const action = modalAction;
    setModalAction(null);
    if (action === "logout") {
      router.push("/login");
    }
  };

  return (
    <AppShell
      title="Settings"
      subtitle="Manage your profile, language preference, privacy, and account security"
    >
      <div className="mx-auto max-w-4xl space-y-6">
        {savedBanner && (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-[#16A34A]">
            <CheckCircle2 className="h-4 w-4" />
            <span>
              Preferences updated locally. Persistent profile sync will connect
              to the FastAPI backend once available.
            </span>
          </div>
        )}

        {/* Profile Information */}
        <section className="rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-2xs">
          <div className="flex items-center gap-2.5 border-b border-[#E2E8F0] pb-4">
            <User className="h-5 w-5 text-[#142B42]" />
            <div>
              <h2 className="text-base font-semibold text-[#142B42]">
                Profile Information
              </h2>
              <p className="text-xs text-[#64748B]">
                Basic details used to personalize your workspace
              </p>
            </div>
          </div>

          <form
            onSubmit={handleSaveProfile}
            className="mt-5 grid gap-4 sm:grid-cols-2"
          >
            <div>
              <label
                htmlFor="full-name"
                className="block text-xs font-medium text-[#172B3A]"
              >
                Full Name
              </label>
              <input
                id="full-name"
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#E2E8F0] px-3 py-2 text-sm text-[#172B3A] focus:border-[#2563EB] focus:outline-none"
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
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#E2E8F0] px-3 py-2 text-sm text-[#172B3A] focus:border-[#2563EB] focus:outline-none"
              />
            </div>

            <div className="sm:col-span-2">
              <label
                htmlFor="profile-city"
                className="block text-xs font-medium text-[#172B3A]"
              >
                City / State (India)
              </label>
              <input
                id="profile-city"
                type="text"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#E2E8F0] px-3 py-2 text-sm text-[#172B3A] focus:border-[#2563EB] focus:outline-none"
              />
            </div>

            <div className="sm:col-span-2 flex justify-end">
              <button
                type="submit"
                className="rounded-xl bg-[#142B42] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#203C56]"
              >
                Save Changes
              </button>
            </div>
          </form>
        </section>

        {/* Language Preference */}
        <section className="rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-2xs">
          <div className="flex items-center gap-2.5 border-b border-[#E2E8F0] pb-4">
            <Globe className="h-5 w-5 text-[#2563EB]" />
            <div>
              <h2 className="text-base font-semibold text-[#142B42]">
                Language Preference
              </h2>
              <p className="text-xs text-[#64748B]">
                Choose your preferred language for NyayaAI responses and
                progressive UI localization
              </p>
            </div>
          </div>

          <div className="mt-5 grid gap-3 sm:grid-cols-3">
            {LANGUAGES.map((lang) => {
              const selected = language === lang.code;
              return (
                <button
                  key={lang.code}
                  type="button"
                  onClick={() => {
                    setLanguage(lang.code);
                    setSavedBanner(true);
                    setTimeout(() => setSavedBanner(false), 2500);
                  }}
                  className={`rounded-xl border p-4 text-left transition-all ${
                    selected
                      ? "border-[#2563EB] bg-blue-50/50 ring-2 ring-[#2563EB]/15"
                      : "border-[#E2E8F0] bg-white hover:bg-[#F7F9FC]"
                  }`}
                >
                  <p className="text-sm font-bold text-[#142B42]">
                    {lang.nativeLabel}
                  </p>
                  <p className="text-xs font-medium text-[#203C56]">
                    {lang.label}
                  </p>
                  <p className="mt-1.5 text-[11px] text-[#64748B]">
                    {lang.note}
                  </p>
                </button>
              );
            })}
          </div>
        </section>

        {/* Privacy Settings */}
        <section
          id="privacy"
          className="rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-2xs"
        >
          <div className="flex items-center gap-2.5 border-b border-[#E2E8F0] pb-4">
            <Shield className="h-5 w-5 text-[#16A34A]" />
            <div>
              <h2 className="text-base font-semibold text-[#142B42]">
                Privacy Settings
              </h2>
              <p className="text-xs text-[#64748B]">
                Control how sensitive details and session logs are handled
              </p>
            </div>
          </div>

          <div className="mt-5 space-y-4">
            <label className="flex items-start justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-[#172B3A]">
                  Automatic PII Masking Before AI Processing
                </p>
                <p className="text-xs text-[#64748B]">
                  Request the FastAPI backend to mask phone numbers, email
                  addresses, and ID numbers during complaint intake.
                </p>
              </div>
              <input
                type="checkbox"
                checked={piiMasking}
                onChange={(e) => setPiiMasking(e.target.checked)}
                className="mt-1 h-4 w-4 rounded border-[#E2E8F0] accent-[#2563EB]"
              />
            </label>

            <label className="flex items-start justify-between gap-4 border-t border-[#E2E8F0] pt-4">
              <div>
                <p className="text-sm font-medium text-[#172B3A]">
                  Save Conversation History
                </p>
                <p className="text-xs text-[#64748B]">
                  Retain past legal complaint and constitutional study sessions
                  for ongoing reference.
                </p>
              </div>
              <input
                type="checkbox"
                checked={retainHistory}
                onChange={(e) => setRetainHistory(e.target.checked)}
                className="mt-1 h-4 w-4 rounded border-[#E2E8F0] accent-[#2563EB]"
              />
            </label>
          </div>
        </section>

        {/* Account Security */}
        <section className="rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-2xs">
          <div className="flex items-center gap-2.5 border-b border-[#E2E8F0] pb-4">
            <Lock className="h-5 w-5 text-[#203C56]" />
            <div>
              <h2 className="text-base font-semibold text-[#142B42]">
                Account Security
              </h2>
              <p className="text-xs text-[#64748B]">
                Password and JWT session management (requires FastAPI auth)
              </p>
            </div>
          </div>

          <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs text-[#64748B]">
              Multi-device session revocation and password reset will activate
              once JWT authentication is connected.
            </p>
            <button
              type="button"
              onClick={() => setModalAction("logout")}
              className="inline-flex shrink-0 items-center gap-2 rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] px-4 py-2 text-xs font-semibold text-[#142B42] hover:bg-slate-200/70"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span>Log Out</span>
            </button>
          </div>
        </section>

        {/* Data Deletion Options */}
        <section className="rounded-2xl border border-red-200 bg-white p-6 shadow-2xs">
          <div className="flex items-center gap-2.5 border-b border-red-100 pb-4">
            <Trash2 className="h-5 w-5 text-red-600" />
            <div>
              <h2 className="text-base font-semibold text-red-700">
                Data Deletion &amp; Right to Erasure
              </h2>
              <p className="text-xs text-[#64748B]">
                Permanently remove your cases, uploaded documents, or entire
                account
              </p>
            </div>
          </div>

          <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-sm font-medium text-[#172B3A]">
                Delete All Case Data &amp; Documents
              </p>
              <p className="text-xs text-[#64748B]">
                Removes all saved cases, drafts, and uploaded files.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setModalAction("delete_cases")}
              className="rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-xs font-semibold text-red-700 hover:bg-red-100"
            >
              Delete All Cases
            </button>
          </div>

          <div className="mt-4 flex flex-col gap-3 border-t border-red-100 pt-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-sm font-medium text-[#172B3A]">
                Delete Account Permanently
              </p>
              <p className="text-xs text-[#64748B]">
                Irreversibly erases your profile and all associated records.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setModalAction("delete_account")}
              className="rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-700"
            >
              Delete Account
            </button>
          </div>
        </section>

        <ConfirmationModal
          isOpen={modalAction !== null}
          title={
            modalAction === "logout"
              ? "Log out of NyayaAI?"
              : modalAction === "delete_cases"
                ? "Delete all cases and documents?"
                : "Permanently delete your account?"
          }
          description={
            modalAction === "logout"
              ? "You will be returned to the sign-in screen."
              : "This action cannot be undone once connected to the persistent FastAPI database."
          }
          confirmLabel={
            modalAction === "logout" ? "Log Out" : "Confirm Deletion"
          }
          variant={modalAction === "logout" ? "primary" : "danger"}
          onConfirm={handleConfirmModal}
          onCancel={() => setModalAction(null)}
        />
      </div>
    </AppShell>
  );
}

