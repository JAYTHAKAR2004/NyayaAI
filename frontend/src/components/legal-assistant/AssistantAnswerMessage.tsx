"use client";

import Link from "next/link";
import { AlertTriangle, CheckCircle2, Globe, Library, ShieldAlert } from "lucide-react";
import { AbstentionMessage } from "./AbstentionMessage";
import { CitationCard } from "./CitationCard";
import { LegalWarning } from "./LegalWarning";
import { isAnswerLegallyVerified } from "@/services/legalAnswerService";
import type { GroundedAnswerResult } from "@/types/legalAnswer";

interface AssistantAnswerMessageProps {
  result: GroundedAnswerResult;
}

export function AssistantAnswerMessage({ result }: AssistantAnswerMessageProps) {
  if (result.abstained || result.status === "abstained") {
    return <AbstentionMessage result={result} />;
  }

  const verified = isAnswerLegallyVerified(result);
  const sourcesToDisplay =
    result.verifiedCitations.length > 0
      ? result.verifiedCitations
      : result.verbatimSources;

  return (
    <div className="space-y-3 rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-xs">
      {/* Verification Status Header */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {verified ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#BBF7D0] bg-[#F0FDF4] px-2.5 py-0.5 text-xs font-semibold text-[#166534]">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Citations Verified
            </span>
          ) : result.status === "validation_failed" ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-0.5 text-xs font-semibold text-[#991B1B]">
              <ShieldAlert className="h-3.5 w-3.5" />
              Citation Validation Failed
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#FDE68A] bg-[#FFFBEB] px-2.5 py-0.5 text-xs font-semibold text-[#92400E]">
              <AlertTriangle className="h-3.5 w-3.5" />
              Answer Withheld — Review Sources
            </span>
          )}
          <span className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[11px] font-medium uppercase text-[#475569]">
            {result.lawFramework}
          </span>
          {result.evidenceQuality && (
            <span className="rounded border border-[#CBD5E1] bg-white px-2 py-0.5 text-[11px] font-medium text-[#334155]">
              {result.evidenceQuality}
            </span>
          )}
          {result.detectedLanguage && (
            <span className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[11px] text-[#475569]">
              <Globe className="h-3 w-3" />
              {result.detectedLanguage === "hi"
                ? "Hindi"
                : result.detectedLanguage === "gu"
                  ? "Gujarati"
                  : result.detectedLanguage === "mixed"
                    ? "Mixed"
                    : "English"}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Link
            href="/sources"
            className="inline-flex items-center gap-1 text-[10px] font-medium text-[#203C56] hover:underline"
          >
            <Library className="h-3 w-3" />
            Sources
          </Link>
          <span className="font-mono text-[10px] text-[#94A3B8]">
            {result.retrievalMode}
          </span>
        </div>
      </div>

      {result.resolvedQuery && (
        <p className="rounded-lg border border-[#E2E8F0] bg-[#FAF8F2] px-3 py-1.5 text-[11px] text-[#475569]">
          <span className="font-semibold text-[#142B42]">Follow-up context resolved:</span>{" "}
          {result.resolvedQuery}
        </p>
      )}

      {/* Plain-language AI explanation (explicitly labeled as AI explanation, not verbatim law) */}
      <div>
        <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-[#64748B]">
          Plain-Language Explanation
        </p>
        <p className="text-sm leading-relaxed text-[#172B3A]">
          {result.explanation}
        </p>
      </div>

      {/* Structured claims */}
      {result.claims.length > 0 && (
        <ul className="space-y-1.5 rounded-xl border border-[#F1F5F9] bg-[#F8FAFC] p-3 text-xs text-[#334155]">
          {result.claims.map((claim, idx) => (
            <li key={idx} className="leading-relaxed">
              <span>• {claim.statement}</span>
              {claim.notInForce && (
                <span className="ml-1.5 inline-flex items-center rounded bg-[#FEF2F2] px-1.5 py-0.5 text-[10px] font-semibold text-[#991B1B]">
                  [NOT IN FORCE]
                </span>
              )}
              {claim.citedProvisions.length > 0 && (
                <span className="ml-1.5 text-[11px] text-[#64748B]">
                  ({claim.citedProvisions.join("; ")})
                </span>
              )}
            </li>
          ))}
        </ul>
      )}

      {/* Legal / Temporal / Missing-Source / Prompt-Injection Warnings */}
      <LegalWarning
        legalStatusWarnings={result.legalStatusWarnings}
        temporalWarnings={result.temporalWarnings}
        missingSourceWarnings={result.missingSourceWarnings}
        promptInjectionWarnings={result.promptInjectionWarnings}
      />

      {/* Rejected citation audit notice */}
      {result.citationValidation.rejectedCitations.length > 0 && (
        <div
          role="alert"
          className="rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-xs text-[#991B1B]"
        >
          <p className="font-semibold">
            {result.citationValidation.rejectedCitations.length} unverified or
            cross-corpus citation(s) were rejected by backend validation.
          </p>
        </div>
      )}

      {/* Verified Sources & Verbatim Statutory Text */}
      {sourcesToDisplay.length > 0 && (
        <div className="space-y-2 pt-1">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-[#64748B]">
            {result.verifiedCitations.length > 0
              ? `Verified Citations (${result.verifiedCitations.length})`
              : `Retrieved Verbatim Sources (${result.verbatimSources.length})`}
          </p>
          <div className="space-y-2">
            {sourcesToDisplay.map((source, idx) => (
              <CitationCard
                key={`${source.chunkId}-${idx}`}
                source={source}
                index={idx}
              />
            ))}
          </div>
        </div>
      )}

      {/* Mandatory Disclaimer & Request Metadata */}
      <div className="space-y-1 border-t border-[#E2E8F0] pt-2.5 text-[11px] text-[#64748B]">
        <p>{result.disclaimer}</p>
        <p className="font-mono text-[10px] text-[#94A3B8]">
          Request ID: {result.queryId}
        </p>
      </div>
    </div>
  );
}
