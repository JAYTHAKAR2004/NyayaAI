"use client";

import { Info } from "lucide-react";
import { LegalWarning } from "./LegalWarning";
import type { GroundedAnswerResult } from "@/types/legalAnswer";

interface AbstentionMessageProps {
  result: GroundedAnswerResult;
}

const REASON_LABELS: Record<string, string> = {
  ipc_source_unavailable: "IPC (1860) Source Unavailable",
  no_relevant_evidence: "Insufficient Verified Sources",
  unverified_sources_only: "Unverified Source Attribution",
  insufficient_evidence: "Insufficient Evidence",
  corpus_unavailable: "Legal Corpus Unavailable",
  retrieval_error: "Retrieval Temporarily Unavailable",
  ambiguous_followup: "Clarification Needed — Multiple Provisions Discussed",
};

export function AbstentionMessage({ result }: AbstentionMessageProps) {
  const reasonLabel =
    (result.abstentionReason && REASON_LABELS[result.abstentionReason]) ||
    result.abstentionReason ||
    "Insufficient Verified Information";

  return (
    <div
      className="space-y-3 rounded-2xl border border-[#FDE68A] bg-[#FFFDF5] p-4 shadow-xs"
      role="status"
      aria-label="Assistant abstained"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-[#F59E0B]/40 bg-[#FEF3C7] px-2.5 py-0.5 text-xs font-semibold text-[#92400E]">
          <Info className="h-3.5 w-3.5" />
          Abstained — No Unsupported Answer Generated
        </span>
        <span className="text-[11px] font-medium text-[#78350F]">
          Reason: {reasonLabel}
        </span>
      </div>

      <p className="text-sm leading-relaxed text-[#1E293B]">
        {result.explanation}
      </p>

      <LegalWarning
        legalStatusWarnings={result.legalStatusWarnings}
        temporalWarnings={result.temporalWarnings}
        missingSourceWarnings={result.missingSourceWarnings}
        promptInjectionWarnings={result.promptInjectionWarnings}
      />

      <p className="border-t border-[#FDE68A]/70 pt-2 text-[11px] text-[#64748B]">
        {result.disclaimer}
      </p>
      <p className="font-mono text-[10px] text-[#94A3B8]">
        Request ID: {result.queryId} · Mode: {result.retrievalMode}
      </p>
    </div>
  );
}
