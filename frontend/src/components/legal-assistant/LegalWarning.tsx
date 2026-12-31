"use client";

import { AlertTriangle, Clock, FileWarning, ShieldAlert } from "lucide-react";

interface LegalWarningProps {
  legalStatusWarnings?: string[];
  temporalWarnings?: string[];
  missingSourceWarnings?: string[];
  promptInjectionWarnings?: string[];
}

export function LegalWarning({
  legalStatusWarnings = [],
  temporalWarnings = [],
  missingSourceWarnings = [],
  promptInjectionWarnings = [],
}: LegalWarningProps) {
  const hasAny =
    legalStatusWarnings.length > 0 ||
    temporalWarnings.length > 0 ||
    missingSourceWarnings.length > 0 ||
    promptInjectionWarnings.length > 0;

  if (!hasAny) {
    return null;
  }

  return (
    <div className="space-y-2" aria-label="Legal and source warnings">
      {legalStatusWarnings.map((warning, idx) => (
        <div
          key={`status-${idx}`}
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-xs text-[#991B1B]"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <p className="leading-relaxed">{warning}</p>
        </div>
      ))}

      {missingSourceWarnings.map((warning, idx) => (
        <div
          key={`missing-${idx}`}
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-[#FDE68A] bg-[#FFFBEB] px-3.5 py-2.5 text-xs text-[#92400E]"
        >
          <FileWarning className="mt-0.5 h-4 w-4 shrink-0" />
          <p className="leading-relaxed">{warning}</p>
        </div>
      ))}

      {temporalWarnings.map((warning, idx) => (
        <div
          key={`temporal-${idx}`}
          role="note"
          className="flex items-start gap-2.5 rounded-xl border border-[#CBD5E1] bg-[#F8FAFC] px-3.5 py-2.5 text-xs text-[#334155]"
        >
          <Clock className="mt-0.5 h-4 w-4 shrink-0 text-[#475569]" />
          <p className="leading-relaxed">{warning}</p>
        </div>
      ))}

      {promptInjectionWarnings.map((warning, idx) => (
        <div
          key={`inj-${idx}`}
          role="note"
          className="flex items-start gap-2.5 rounded-xl border border-[#FED7AA] bg-[#FFF7ED] px-3.5 py-2.5 text-xs text-[#9A3412]"
        >
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <p className="leading-relaxed">{warning}</p>
        </div>
      ))}
    </div>
  );
}
