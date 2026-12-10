"use client";

import { FormEvent, Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Scale,
  ArrowLeft,
  Lock,
  Mail,
  User,
  Loader2,
  AlertCircle,
  ShieldCheck,
} from "lucide-react";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { useAuth } from "@/context/AuthContext";
import { API_BASE_URL } from "@/services/api";

type AuthMode = "login" | "register";

function getSafeNextPath(rawNext: string | null): string {
  if (!rawNext || !rawNext.startsWith("/") || rawNext.startsWith("//")) {
    return "/dashboard";
  }
  return rawNext === "/login" ? "/dashboard" : rawNext;
}

function LoginFormContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const {
    isAuthenticated,
    isLoading: authLoading,
    login,
    register,
    sessionMessage,
    clearSessionMessage,
  } = useAuth();

  const [mode, setMode] = useState<AuthMode>("login");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const nextPath = getSafeNextPath(searchParams.get("next"));
  const expiredReason = searchParams.get("reason") === "expired";

  useEffect(() => {
    if (!authLoading && isAuthenticated) {
      router.replace(nextPath);
    }
  }, [authLoading, isAuthenticated, nextPath, router]);

  const handleModeChange = (nextMode: AuthMode) => {
    setMode(nextMode);
    setErrorMessage(null);
    clearSessionMessage();
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    clearSessionMessage();

    if (mode === "register") {
      if (fullName.trim().length < 2) {
        setErrorMessage("Please enter your full name (at least 2 characters).");
        return;
      }
      if (password.length < 8) {
        setErrorMessage("Password must be at least 8 characters.");
        return;
      }
    }

    setSubmitting(true);
    const result =
      mode === "login"
        ? await login(email.trim(), password)
        : await register(fullName.trim(), email.trim(), password);
    setSubmitting(false);

    if (result.ok) {
      router.replace(nextPath);
      return;
    }
    setErrorMessage(result.error ?? "Authentication failed. Please try again.");
  };

  const activeBanner =
    errorMessage ||
    sessionMessage ||
    (expiredReason
      ? "Your session expired or is invalid. Please sign in again."
      : null);

  return (
    <div className="mt-6 rounded-xl border border-[#E2E8F0] bg-white p-6 sm:p-8">
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-[#B79A60]/40 bg-[#142B42] text-[#F7F5EF]">
          <Scale className="h-5 w-5" />
        </div>
        <div>
          <h1 className="constitution-serif text-lg font-bold text-[#142B42]">
            {mode === "login" ? "Sign in to NyayaAI" : "Create a NyayaAI Account"}
          </h1>
          <p className="text-xs text-[#64748B]">
            Secure JWT session stored in an HttpOnly cookie
          </p>
        </div>
      </div>

      {/* Mode Switcher */}
      <div className="mt-5 grid grid-cols-2 rounded-lg border border-[#E2E8F0] bg-[#FAF8F2] p-1 text-xs font-semibold">
        <button
          type="button"
          onClick={() => handleModeChange("login")}
          className={`rounded-md py-2 transition-colors ${mode === "login"
            ? "bg-white text-[#142B42] shadow-2xs"
            : "text-[#64748B] hover:text-[#142B42]"
            }`}
        >
          Sign In
        </button>
        <button
          type="button"
          onClick={() => handleModeChange("register")}
          className={`rounded-md py-2 transition-colors ${mode === "register"
            ? "bg-white text-[#142B42] shadow-2xs"
            : "text-[#64748B] hover:text-[#142B42]"
            }`}
        >
          Create Account
        </button>
      </div>

      <form onSubmit={(e) => void handleSubmit(e)} className="mt-5 space-y-4">
        {mode === "register" && (
          <div>
            <label
              htmlFor="fullName"
              className="block text-xs font-medium text-[#172B3A]"
            >
              Full name
            </label>
            <div className="relative mt-1.5">
              <User className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
              <input
                id="fullName"
                type="text"
                required
                minLength={2}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Aarav Sharma"
                className="w-full rounded-lg border border-[#E2E8F0] bg-white py-2.5 pl-9 pr-3 text-sm text-[#172B3A] placeholder:text-[#64748B] focus:border-[#142B42] focus:outline-none focus:ring-2 focus:ring-[#142B42]/15"
              />
            </div>
          </div>
        )}

        <div>
          <label
            htmlFor="email"
            className="block text-xs font-medium text-[#172B3A]"
          >
            Email address
          </label>
          <div className="relative mt-1.5">
            <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
            <input
              id="email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="w-full rounded-lg border border-[#E2E8F0] bg-white py-2.5 pl-9 pr-3 text-sm text-[#172B3A] placeholder:text-[#64748B] focus:border-[#142B42] focus:outline-none focus:ring-2 focus:ring-[#142B42]/15"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="password"
            className="block text-xs font-medium text-[#172B3A]"
          >
            Password
          </label>
          <div className="relative mt-1.5">
            <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
            <input
              id="password"
              type="password"
              required
              minLength={mode === "register" ? 8 : 1}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={mode === "register" ? "At least 8 characters" : "••••••••"}
              className="w-full rounded-lg border border-[#E2E8F0] bg-white py-2.5 pl-9 pr-3 text-sm text-[#172B3A] placeholder:text-[#64748B] focus:border-[#142B42] focus:outline-none focus:ring-2 focus:ring-[#142B42]/15"
            />
          </div>
        </div>

        {activeBanner && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
            <span>{activeBanner}</span>
          </div>
        )}

        <button
          type="submit"
          disabled={submitting}
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[#142B42] py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#203C56] disabled:opacity-60"
        >
          {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
          {submitting
            ? mode === "login"
              ? "Signing In..."
              : "Creating Account..."
            : mode === "login"
              ? "Sign In"
              : "Create Account & Sign In"}
        </button>
      </form>

      <div className="mt-5 flex items-start gap-2 rounded-lg border border-[#E7E2D6] bg-[#FAF8F2] p-3 text-[11px] text-[#64748B]">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[#16A34A]" />
        <p className="leading-relaxed">
          Authenticates against FastAPI (<span className="font-mono">{API_BASE_URL}</span>). Tokens are kept out of browser <span className="font-mono">localStorage</span> using a server-managed <span className="font-mono">HttpOnly</span> cookie proxy.
        </p>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <div className="flex min-h-screen flex-col justify-between bg-[#F7F9FC] px-4 py-8 sm:px-6">
      <div className="mx-auto w-full max-w-md">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#64748B] hover:text-[#142B42]"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to NyayaAI Home
        </Link>

        <Suspense
          fallback={
            <div className="mt-6 rounded-2xl border border-[#E2E8F0] bg-white p-8 text-center text-xs text-[#64748B]">
              Loading authentication form...
            </div>
          }
        >
          <LoginFormContent />
        </Suspense>

        <div className="mt-5">
          <DisclaimerBanner compact />
        </div>
      </div>
    </div>
  );
}
