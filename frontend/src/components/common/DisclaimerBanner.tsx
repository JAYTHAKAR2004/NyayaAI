"use client";

import { AlertCircle, ShieldAlert } from "lucide-react";

interface DisclaimerBannerProps {
  compact?: boolean;
  className?: string;
}

export function DisclaimerBanner({
  compact = false,
  className = "",
}: DisclaimerBannerProps) {
  if (compact) {
    return (
      <div
        role="note"
        className={`flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50/80 px-3 py-2 text-xs text-amber-900 ${className}`}
      >
        <AlertCircle className="h-3.5 w-3.5 shrink-0 text-[#D97706]" />
        <span>
          <strong>Legal Information Only:</strong> NyayaAI provides preliminary
          legal information and does not replace a qualified advocate.
        </span>
      </div>
    );
  }

  return (
    <div
      role="note"
      className={`flex items-start gap-3 rounded-xl border border-amber-200/90 bg-amber-50/70 p-4 text-sm text-[#172B3A] ${className}`}
    >
      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-amber-100 text-[#D97706]">
        <ShieldAlert className="h-4 w-4" />
      </div>
      <div className="space-y-1">
        <p className="font-semibold text-[#142B42]">
          Preliminary Legal Information — Not Legal Advice
        </p>
        <p className="text-xs leading-relaxed text-[#64748B]">
          NyayaAI is an AI-assisted Indian legal information platform. It does
          not create an advocate-client relationship and is not a substitute for
          personalized legal advice from a qualified advocate enrolled with a
          State Bar Council. Always verify statutory applicability and drafts
          with a licensed legal professional before acting or filing.
        </p>
      </div>
    </div>
  );
}

