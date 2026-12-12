"use client";

import { useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Cpu,
  FileText,
  Info,
  Scale,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import type { BNSAnswerResult, BNSCitation } from "@/types";
import { BNSStatusBadge } from "./BNSStatusBadge";
import { BNSCitationCard } from "./BNSCitationCard";
import { SafeMarkdown } from "./SafeMarkdown";
import { deriveQuickAnswerFromText } from "@/lib/bnsMarkdown";
import { formatBNSPageRange, partitionBNSCitations } from "@/services/mappers";

interface BNSAnswerViewProps {
  result: BNSAnswerResult;
  onSelectSection: (sectionNumber: string) => void;
}

const STATUTORY_COLLAPSE_THRESHOLD = 1800;

export function BNSAnswerView({ result, onSelectSection }: BNSAnswerViewProps) {
  const [sourcesExpanded, setSourcesExpanded] = useState(true);
  const [showRetrievalMetrics, setShowRetrievalMetrics] = useState(false);
  const [metadataExpanded, setMetadataExpanded] = useState(false);
  const [fullTextExpanded, setFullTextExpanded] = useState(false);
  const [copiedStatute, setCopiedStatute] = useState(false);

  const { primary: primaryCitations, related: relatedCitations } =
    partitionBNSCitations(result.citations, result.primarySection);
  const primaryCitation: BNSCitation | undefined = primaryCitations[0];

  const has106_2Excluded =
    result.commencementStatus === "not_in_force" ||
    result.citations.some((c) => c.excludedSubsections.includes("106(2)"));

  const quickAnswerText = result.hasSufficientContext
    ? result.structuredExplanation?.quickAnswer ||
      deriveQuickAnswerFromText(
        result.structuredExplanation?.plainExplanation ?? result.answer
      )
    : null;

  // Prefer untruncated Gazette statutory text when present; preserve exact wording.
  const combinedPrimaryStatutoryText =
    primaryCitations.length > 0
      ? primaryCitations
          .map((c) => (c.statutoryText || c.excerpt || "").trim())
          .filter(Boolean)
          .join("\n\n")
      : result.structuredExplanation?.statutoryTextSummary?.trim() || "";

  const isLongStatute =
    combinedPrimaryStatutoryText.length > STATUTORY_COLLAPSE_THRESHOLD;
  const displayedStatutoryText =
    isLongStatute && !fullTextExpanded
      ? `${combinedPrimaryStatutoryText.slice(0, 1400).trimEnd()}\n…`
      : combinedPrimaryStatutoryText;

  const actHeaderLabel = primaryCitation
    ? `${primaryCitation.actName} (${primaryCitation.actNumber}) · Chapter ${primaryCitation.chapterNumber} — ${primaryCitation.chapterTitle}`
    : "Bharatiya Nyaya Sanhita, 2023 (Act No. 45 of 2023)";

  const mainSectionHeading = result.primarySection
    ? `Section ${result.primarySection}${
        primaryCitation?.sectionTitle ? ` — ${primaryCitation.sectionTitle}` : ""
      }`
    : result.question;

  const handleCopyStatute = async () => {
    if (!combinedPrimaryStatutoryText) return;
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(combinedPrimaryStatutoryText);
        setCopiedStatute(true);
        setTimeout(() => setCopiedStatute(false), 1800);
      }
    } catch {
      // Clipboard API may be unavailable
    }
  };

  return (
    <article className="space-y-6">
      <div className="rounded-xl border border-[#DFD8C8] bg-white p-5 shadow-xs sm:p-6">
        {/* A. LEGAL ANSWER HEADER */}
        <header className="border-b border-[#EFEAE0] pb-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 flex-1 space-y-1.5">
              <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8C7042]">
                {actHeaderLabel}
              </p>
              <h2 className="constitution-serif text-xl font-bold leading-snug text-[#142B42] sm:text-2xl">
                {mainSectionHeading}
              </h2>
              {result.primarySection && (
                <p className="text-xs text-[#475569]">
                  Research Query:{" "}
                  <span className="font-medium text-[#142B42]">{result.question}</span>
                </p>
              )}
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {result.hasSufficientContext ? (
                <BNSStatusBadge status={result.commencementStatus} />
              ) : (
                <span className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-900">
                  <ShieldAlert className="h-3 w-3 text-amber-700" />
                  Insufficient Context — Abstained
                </span>
              )}
            </div>
          </div>

          {/* Section Navigation Chips */}
          {result.hasSufficientContext &&
            (result.primarySection || result.relatedSections.length > 0) && (
              <div className="mt-3.5 flex flex-wrap items-center gap-2">
                {result.primarySection && (
                  <button
                    type="button"
                    onClick={() => onSelectSection(result.primarySection!)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#142B42] bg-[#142B42] px-3 py-1 text-xs font-semibold text-white transition-colors hover:bg-[#203C56]"
                  >
                    <BookOpen className="h-3.5 w-3.5 text-[#D4BE90]" />
                    <span>Primary: Section {result.primarySection}</span>
                  </button>
                )}
                {result.relatedSections.map((sec) => (
                  <button
                    key={sec}
                    type="button"
                    onClick={() => onSelectSection(sec)}
                    className="inline-flex items-center gap-1 rounded-lg border border-[#DCD4C0] bg-[#FAF8F2] px-2.5 py-1 text-xs font-medium text-[#142B42] transition-colors hover:border-[#B79A60] hover:bg-[#F3EEE3]"
                  >
                    <span>Related: Sec. {sec}</span>
                  </button>
                ))}
              </div>
            )}

          {/* Section 106(2) Excluded-Provision Alert */}
          {has106_2Excluded && (
            <div
              role="alert"
              className="mt-4 flex items-start gap-3 rounded-xl border border-red-300 bg-red-50/90 p-4 text-xs text-red-950"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
              <div className="space-y-1">
                <p className="font-bold text-red-900">
                  Statutory Commencement Notice — Section 106(2) Is NOT IN FORCE
                </p>
                <p className="leading-relaxed">
                  According to the verified Phase 9.1 BNS audit (MHA Notification S.O.
                  850(E) dated 23 February 2024), BNS commenced on 1 July 2024 with the
                  explicit exclusion of <strong>Section 106(2)</strong>. Enacted Section
                  106(2) text must <strong>not</strong> be treated as operative law,
                  whereas Section 106(1) is in force.
                </p>
              </div>
            </div>
          )}

          {/* Backend Warnings */}
          {result.warnings.length > 0 && (
            <div className="mt-4 space-y-2">
              {result.warnings.map((warning, idx) => (
                <div
                  key={`${idx}-${warning.slice(0, 24)}`}
                  className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50/75 px-3 py-2 text-xs text-amber-950"
                >
                  <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
                  <span>{warning}</span>
                </div>
              ))}
            </div>
          )}
        </header>

        {/* ABSTENTION PATH (When context is insufficient) */}
        {!result.hasSufficientContext ? (
          <section className="mt-5 rounded-xl border border-[#DFD8C8] bg-[#FAF8F2] p-5">
            <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-[#8C7042]">
              Honest Corpus Abstention
            </p>
            <div className="mt-2.5">
              <SafeMarkdown content={result.answer} />
            </div>
            {result.retrievalMetadata.abstentionReason && (
              <p className="mt-3 text-xs text-[#64748B]">
                Reason code:{" "}
                <code className="rounded border border-[#E2E8F0] bg-white px-1.5 py-0.5 font-mono text-[11px] text-[#142B42]">
                  {result.retrievalMetadata.abstentionReason}
                </code>
              </p>
            )}
          </section>
        ) : (
          <div className="mt-5 space-y-6">
            {/* B. QUICK LEGAL ANSWER */}
            {quickAnswerText && (
              <section
                aria-label="Quick Legal Answer"
                className="rounded-r-xl border border-[#DFD8C8] border-l-[4px] border-l-[#142B42] bg-[#FAF8F2] p-4 sm:p-5"
              >
                <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-[#8C7042]">
                  Quick Legal Answer
                </p>
                <p className="mt-1.5 text-[15px] font-medium leading-relaxed text-[#142B42]">
                  {quickAnswerText}
                </p>
              </section>
            )}

            {/* C. UNDERSTANDING THE PROVISION (AI-Assisted Explanation) */}
            <section
              aria-label="Understanding the Provision"
              className="rounded-xl border border-[#E2E8F0] bg-white p-4 sm:p-5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EFEAE0] pb-3">
                <div className="flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-[#8C7042]" />
                  <h3 className="constitution-serif text-base font-bold text-[#142B42]">
                    Understanding the Provision
                  </h3>
                </div>
                <span className="rounded-full border border-[#DCD4C0] bg-[#FAF8F2] px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#8C7042]">
                  AI-Assisted Explanation
                </span>
              </div>

              {result.structuredExplanation ? (
                <div className="mt-4 space-y-4">
                  {/* Subsection Breakdown (e.g. Section 103(1) vs Section 103(2)) */}
                  {result.structuredExplanation.subsectionBreakdown.length > 0 && (
                    <div className="space-y-2.5">
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                        Subsection Breakdown
                      </p>
                      <div className="grid gap-3 md:grid-cols-2">
                        {result.structuredExplanation.subsectionBreakdown.map((sub, idx) => (
                          <div
                            key={`${sub.label}-${idx}`}
                            className="rounded-lg border border-[#DFD8C8] bg-[#FAF8F2]/80 p-3.5"
                          >
                            <p className="text-xs font-bold uppercase tracking-wide text-[#142B42]">
                              {sub.label}
                            </p>
                            <div className="mt-1.5">
                              <SafeMarkdown content={sub.summary} />
                            </div>
                            {sub.ingredients.length > 0 && (
                              <ul className="mt-2.5 space-y-1 border-t border-[#E8E1D1] pt-2 text-xs text-[#394956]">
                                {sub.ingredients.map((item, ingIdx) => (
                                  <li key={ingIdx} className="flex items-start gap-2">
                                    <span
                                      aria-hidden="true"
                                      className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#B79A60]"
                                    />
                                    <span>{item}</span>
                                  </li>
                                ))}
                              </ul>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Narrative Explanation */}
                  {result.structuredExplanation.plainExplanation && (
                    <div>
                      <SafeMarkdown
                        content={result.structuredExplanation.plainExplanation}
                      />
                    </div>
                  )}

                  {/* Key Legal Takeaways */}
                  {result.structuredExplanation.keyPoints.length > 0 && (
                    <div className="rounded-lg border border-[#F1F5F9] bg-[#F8FAFC] p-3.5">
                      <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                        Key Statutory Takeaways
                      </p>
                      <ul className="space-y-1.5 text-xs text-[#394956]">
                        {result.structuredExplanation.keyPoints.map((pt, idx) => (
                          <li key={idx} className="flex items-start gap-2">
                            <span
                              aria-hidden="true"
                              className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#B79A60]"
                            />
                            <div className="min-w-0 flex-1">
                              <SafeMarkdown content={pt} />
                            </div>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {result.structuredExplanation.commencementNotice && (
                    <div className="rounded-lg border border-[#E2E8F0] bg-[#FAF8F2] px-3.5 py-2.5 text-xs text-[#142B42]">
                      <strong>Commencement &amp; Scope Note:</strong>{" "}
                      {result.structuredExplanation.commencementNotice}
                    </div>
                  )}

                  {result.structuredExplanation.limitations && (
                    <p className="text-xs leading-relaxed text-[#64748B]">
                      <strong className="text-[#475569]">Scope Note:</strong>{" "}
                      {result.structuredExplanation.limitations}
                    </p>
                  )}
                </div>
              ) : (
                <div className="mt-3">
                  <SafeMarkdown content={result.answer} />
                </div>
              )}
            </section>

            {/* D. ORIGINAL STATUTORY TEXT (Exact Verbatim Gazette Provision) */}
            {combinedPrimaryStatutoryText && (
              <section
                aria-label="Original Statutory Text"
                className="rounded-xl border border-[#DFD8C8] bg-[#FAF8F2] p-4 sm:p-5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E8E1D1] pb-3">
                  <div>
                    <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-[#8C7042]">
                      Original Statutory Text · Verbatim Gazette Extract
                    </p>
                    {primaryCitation && (
                      <p className="mt-0.5 text-xs text-[#475569]">
                        Section {primaryCitation.sectionNumber}
                        {primaryCitation.sectionTitle
                          ? ` — ${primaryCitation.sectionTitle}`
                          : ""}{" "}
                        ·{" "}
                        {formatBNSPageRange(
                          primaryCitation.sourcePageStart,
                          primaryCitation.sourcePageEnd
                        )}
                      </p>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={handleCopyStatute}
                    className="inline-flex items-center gap-1 rounded-md border border-[#DCD4C0] bg-white px-2.5 py-1 text-[11px] font-medium text-[#142B42] transition-colors hover:border-[#B79A60]"
                  >
                    {copiedStatute ? (
                      <>
                        <Check className="h-3 w-3 text-emerald-700" />
                        <span className="text-emerald-800">Copied Text</span>
                      </>
                    ) : (
                      <>
                        <Copy className="h-3 w-3 text-[#8C7042]" />
                        <span>Copy Statutory Text</span>
                      </>
                    )}
                  </button>
                </div>

                <div className="mt-3.5 rounded-lg border border-[#E6DFCE] bg-white p-4 font-serif text-[14.5px] leading-relaxed whitespace-pre-line text-[#142B42]">
                  {displayedStatutoryText}
                </div>

                {isLongStatute && (
                  <div className="mt-2.5 flex justify-end">
                    <button
                      type="button"
                      onClick={() => setFullTextExpanded((prev) => !prev)}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-[#142B42] hover:text-[#8C7042]"
                    >
                      {fullTextExpanded ? (
                        <>
                          <ChevronDown className="h-3.5 w-3.5" />
                          <span>Collapse Full Statutory Text</span>
                        </>
                      ) : (
                        <>
                          <ChevronRight className="h-3.5 w-3.5" />
                          <span>
                            Show Full Statutory Text ({combinedPrimaryStatutoryText.length}{" "}
                            chars)
                          </span>
                        </>
                      )}
                    </button>
                  </div>
                )}
              </section>
            )}
          </div>
        )}

        {/* F. LEGAL INFORMATION DISCLAIMER */}
        <footer className="mt-6 flex items-start gap-2.5 rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] px-3.5 py-2.5 text-xs leading-relaxed text-[#475569]">
          <Scale className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#8C7042]" />
          <span>{result.legalDisclaimer}</span>
        </footer>
      </div>

      {/* E. SOURCES AND VERIFICATION */}
      {result.citations.length > 0 && (
        <section
          aria-label="Sources and Verification"
          className="rounded-xl border border-[#E2E8F0] bg-white shadow-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-3.5">
            <button
              type="button"
              onClick={() => setSourcesExpanded((prev) => !prev)}
              className="flex items-center gap-2 text-left"
            >
              <FileText className="h-4 w-4 text-[#142B42]" />
              <span className="text-sm font-semibold text-[#142B42]">
                Sources &amp; Gazette Verification ({result.citations.length})
              </span>
              {sourcesExpanded ? (
                <ChevronDown className="h-4 w-4 text-[#64748B]" />
              ) : (
                <ChevronRight className="h-4 w-4 text-[#64748B]" />
              )}
            </button>

            {sourcesExpanded && (
              <button
                type="button"
                onClick={() => setShowRetrievalMetrics((prev) => !prev)}
                className="text-[11px] font-medium text-[#64748B] underline-offset-2 hover:text-[#142B42] hover:underline"
              >
                {showRetrievalMetrics
                  ? "Hide Rank & Relevance Scores"
                  : "Show Rank & Relevance Scores"}
              </button>
            )}
          </div>

          {sourcesExpanded && (
            <div className="space-y-4 border-t border-[#E2E8F0] p-4 sm:p-5">
              {primaryCitations.length > 0 && (
                <div className="space-y-2.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[#8C7042]">
                    Primary Citation
                  </p>
                  {primaryCitations.map((cit) => (
                    <BNSCitationCard
                      key={cit.chunkId}
                      citation={cit}
                      variant="primary"
                      showRetrievalMetrics={showRetrievalMetrics}
                      onSelectSection={onSelectSection}
                    />
                  ))}
                </div>
              )}

              {relatedCitations.length > 0 && (
                <div className="space-y-2.5 pt-1">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                    Related Provisions ({relatedCitations.length})
                  </p>
                  <div className="space-y-2.5">
                    {relatedCitations.map((cit) => (
                      <BNSCitationCard
                        key={cit.chunkId}
                        citation={cit}
                        variant="related"
                        showRetrievalMetrics={showRetrievalMetrics}
                        onSelectSection={onSelectSection}
                      />
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* Retrieval Telemetry Accordion (Collapsed by default) */}
      <div className="rounded-xl border border-[#E2E8F0] bg-white shadow-xs">
        <button
          type="button"
          onClick={() => setMetadataExpanded((prev) => !prev)}
          className="flex w-full items-center justify-between px-5 py-3 text-left text-xs font-medium text-[#64748B] hover:text-[#142B42]"
        >
          <span className="flex items-center gap-2">
            <Cpu className="h-3.5 w-3.5" />
            <span>
              Retrieval Telemetry · {result.retrievalMetadata.retrievalMethod} ·{" "}
              {result.retrievalMetadata.corpusChunkCount} indexed BNS chunks
            </span>
          </span>
          {metadataExpanded ? (
            <ChevronDown className="h-3.5 w-3.5" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5" />
          )}
        </button>
        {metadataExpanded && (
          <div className="grid gap-2 border-t border-[#E2E8F0] px-5 py-3 text-xs text-[#394956] sm:grid-cols-2">
            <div>
              <span className="font-semibold text-[#142B42]">Retrieval Method:</span>{" "}
              {result.retrievalMetadata.retrievalMethod}
            </div>
            <div>
              <span className="font-semibold text-[#142B42]">Relevance Score:</span>{" "}
              {result.retrievalMetadata.relevanceScore.toFixed(2)}
            </div>
            <div>
              <span className="font-semibold text-[#142B42]">Returned Chunks:</span>{" "}
              {result.retrievalMetadata.returnedChunkCount} /{" "}
              {result.retrievalMetadata.corpusChunkCount}
            </div>
            <div>
              <span className="font-semibold text-[#142B42]">LLM Provider:</span>{" "}
              {result.retrievalMetadata.llmProvider
                ? `${result.retrievalMetadata.llmProvider} (${result.retrievalMetadata.llmModel ?? "configured"})`
                : "Not called (Abstained / Retrieval Only)"}
            </div>
          </div>
        )}
      </div>
    </article>
  );
}
