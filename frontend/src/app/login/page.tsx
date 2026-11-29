"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Scale, ArrowLeft, Lock, Mail } from "lucide-react";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { API_BASE_URL } from "@/services/api";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setNotice(
      `JWT authentication will connect to ${API_BASE_URL}/auth/login once the FastAPI backend is running. You can explore the demonstration workspace now.`
    );
  };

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

        <div className="mt-6 rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-sm sm:p-8">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#142B42] text-white">
              <Scale className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-[#142B42]">
                Sign in to NyayaAI
              </h1>
              <p className="text-xs text-[#64748B]">
                Access your cases, documents &amp; conversation history
              </p>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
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
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  className="w-full rounded-xl border border-[#E2E8F0] bg-white py-2.5 pl-9 pr-3 text-sm text-[#172B3A] placeholder:text-[#64748B] focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/15"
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
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-xl border border-[#E2E8F0] bg-white py-2.5 pl-9 pr-3 text-sm text-[#172B3A] placeholder:text-[#64748B] focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/15"
                />
              </div>
            </div>

            {notice && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                {notice}
              </div>
            )}

            <button
              type="submit"
              className="w-full rounded-xl bg-[#142B42] py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#203C56]"
            >
              Sign In
            </button>
          </form>

          <div className="mt-4 border-t border-[#E2E8F0] pt-4 text-center">
            <button
              type="button"
              onClick={() => router.push("/dashboard")}
              className="w-full rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] py-2.5 text-xs font-semibold text-[#142B42] transition-colors hover:bg-slate-200/60"
            >
              Continue to Demonstration Dashboard
            </button>
          </div>
        </div>

        <div className="mt-5">
          <DisclaimerBanner compact />
        </div>
      </div>
    </div>
  );
}

