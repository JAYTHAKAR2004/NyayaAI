"use client";

import { useState } from "react";
import {
  AlertTriangle,
  BookMarked,
  BookOpen,
  ChevronDown,
  ChevronRight,
  Cpu,
  FileText,
  Gavel,
  Lightbulb,
  Link2,
  Scale,
  Sparkles,
} from "lucide-react";
import { ConstitutionAnswer, LegalSourceReference, VerbatimExcerpt } from "@/types";
import { DemoBadge } from "@/components/common/StatusBadge";
import { formatSourcePageDisplay } from "@/services/mappers";

interface ConstitutionAnswerCardProps {
  answer: ConstitutionAnswer;
  question?: string;
  onSelectRelatedArticle?: (prompt: string) => void;
}

function stripMarkdownSyntax(raw: string): string {
  if (!raw) return "";
  return raw
    .replace(/\r\n/g, "\n")
    .split("\n")
    .map((line) =>
      line
        .replace(/^\s{0,3}#{1,6}\s*/, "")
        .replace(/^\s*[-*+]\s+/, "")
        .replace(/\*\*/g, "")
        .replace(/__/g, "")
        .replace(/`/g, "")
        .trimEnd()
    )
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function normalizeArticleToken(raw?: string | null): string {
  if (!raw) return "";
  return raw
    .trim()
    .replace(/^article\s+/i, "")
    .toUpperCase();
}

function normalizeSourceName(source?: string | null): string {
  if (!source) return "Constitution of India";
  const trimmed = source.trim();
  if (!trimmed || /^constitution\.pdf$/i.test(trimmed)) {
    return "Constitution of India";
  }
  return trimmed;
}

function filterRelevantExcerpts(answer: ConstitutionAnswer): VerbatimExcerpt[] {
  const all = answer.verbatimExcerpts ?? [];
  if (all.length <= 1) return all;

  const allowedTokens = new Set(
    answer.relatedArticles
      .map((rel) => normalizeArticleToken(rel.articleNumber))
      .filter(Boolean)
  );
  const primaryToken = normalizeArticleToken(answer.articleNumber);
  if (primaryToken && !/CONSTITUTION REFERENCE|INSUFFICIENT CONTEXT/i.test(primaryToken)) {
    allowedTokens.add(primaryToken);
  }

  if (allowedTokens.size === 0) {
    return [all[0]];
  }

  const matched = all.filter((ex) => {
    const token = normalizeArticleToken(ex.articleNumber);
    return token ? allowedTokens.has(token) : false;
  });

  return matched.length > 0 ? matched : [all[0]];
}

function filterRelevantSources(answer: ConstitutionAnswer): LegalSourceReference[] {
  const all = answer.sources ?? [];
  if (all.length <= 1) return all;

  const allowedTokens = new Set(
    answer.relatedArticles
      .map((rel) => normalizeArticleToken(rel.articleNumber))
      .filter(Boolean)
  );
  const primaryToken = normalizeArticleToken(answer.articleNumber);
  if (primaryToken && !/CONSTITUTION REFERENCE|INSUFFICIENT CONTEXT/i.test(primaryToken)) {
    allowedTokens.add(primaryToken);
  }

  if (allowedTokens.size === 0) {
    return all.slice(0, 2);
  }

  const matched = all.filter((src) => {
    const label = src.sectionOrArticle || src.title || "";
    const match = label.match(/\bArticle\s+(\d{1,3}[A-Za-z]?)\b/i);
    if (!match) return false;
    return allowedTokens.has(match[1].toUpperCase());
  });

  return matched.length > 0 ? matched : all.slice(0, 2);
}

export function ConstitutionAnswerCard({
  answer,
  question,
  onSelectRelatedArticle,
}: ConstitutionAnswerCardProps) {
  const [citationsOpen, setCitationsOpen] = useState(false);
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false);

  const focusedExcerpts = filterRelevantExcerpts(answer);
  const focusedSources = filterRelevantSources(answer);
  const distinctRelated = answer.relatedArticles.filter(
    (rel) =>
      normalizeArticleToken(rel.articleNumber) !==
      normalizeArticleToken(answer.articleNumber)
  );

  const educational = answer.educational;
  const cleanedFallbackExplanation = stripMarkdownSyntax(answer.simpleExplanation);

  const retrievalMode = String(answer.sourceMetadata?.retrieval_mode ?? "bm25_only");
  const corpusChunks = answer.sourceMetadata?.bm25_corpus_chunks;
  const vectorCoverageRaw = answer.sourceMetadata?.vector_coverage as
    | Record<string, unknown>
    | undefined;
  const denseActive =
    typeof vectorCoverageRaw?.active === "boolean"
      ? vectorCoverageRaw.active
      : retrievalMode.includes("hybrid");

  return (
    <article
      aria-label={`Constitutional study entry: ${answer.articleNumber}`}
      className="space-y-7"
    >
      {/* Question prompt context ribbon when rendered inside document flow */}
      {question && (
        <div className="flex items-start justify-between gap-3 border-b border-[#E7E2D6] pb-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8A7042]">
              Study Inquiry
            </p>
            <p className="mt-1 text-base font-medium leading-snug text-[#142D46]">
              {question}
            </p>
          </div>
          {answer.isDemoPreview && (
            <DemoBadge label="Structure Preview — Awaiting Backend Retrieval" />
          )}
        </div>
      )}

      {/* Insufficient context high-visibility notice when no grounded provision matched */}
      {answer.hasSufficientContext === false && (
        <section className="rounded-xl border border-amber-200 bg-amber-50/80 p-4 text-sm text-[#394956]">
          <p className="flex items-center gap-2 font-semibold text-[#B45309]">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            Limited Grounded Context in Indexed Corpus
          </p>
          <p className="mt-1.5 leading-relaxed">
            No exact provision in the indexed Constitution of India corpus fully matched this query.
            Try specifying an Article number, Part, or Schedule, or expand Retrieval Coverage &amp; Limitations below.
          </p>
        </section>
      )}

      {/* SECTION 1: ORIGINAL CONSTITUTIONAL TEXT */}
      <section className="rounded-xl border border-[#DFD9C9] bg-[#FAF8F2] p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E5DEC9] pb-3">
          <div className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-[#142D46]" />
            <h3 className="text-xs font-bold uppercase tracking-[0.16em] text-[#142D46]">
              Original Constitutional Text
            </h3>
          </div>
          <span className="rounded-full border border-[#D4C39A] bg-white px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#7A6132]">
            Verbatim Provision
          </span>
        </div>

        {focusedExcerpts.length > 0 ? (
          <div className="mt-4 space-y-5">
            {focusedExcerpts.map((ex, idx) => {
              const pageLabel = formatSourcePageDisplay(ex);
              const partDisplay = ex.partNumber
                ? `Part ${ex.partNumber}${ex.partTitle ? ` — ${ex.partTitle}` : ""}`
                : ex.partTitle || null;
              return (
                <div
                  key={`${ex.sourceId}-${idx}`}
                  className="border-l-2 border-[#B79A60] pl-4 sm:pl-5"
                >
                  <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
                    <p className="text-xs font-semibold text-[#142D46]">
                      {ex.articleNumber
                        ? `${/^article\b/i.test(ex.articleNumber) ? ex.articleNumber : `Article ${ex.articleNumber}`}${
                            ex.articleTitle ? `. ${ex.articleTitle}` : ""
                          }`
                        : ex.articleTitle || ex.unitType || "Constitutional Provision"}
                    </p>
                    {partDisplay && (
                      <span className="text-[11px] font-medium uppercase tracking-wider text-[#6E5A35]">
                        {partDisplay}
                      </span>
                    )}
                  </div>

                  <blockquote className="constitution-serif whitespace-pre-wrap text-[16px] leading-[1.78] text-[#142D46]">
                    {ex.text}
                  </blockquote>

                  <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#5B6874]">
                    <span>Source: {normalizeSourceName(ex.source)}</span>
                    {pageLabel && <span>{pageLabel}</span>}
                    {ex.isSynthetic && (
                      <span className="rounded bg-amber-100/80 px-1.5 py-0.5 text-[10px] font-medium text-amber-900">
                        Synthetic Explanatory Record
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <blockquote className="constitution-serif mt-4 whitespace-pre-wrap border-l-2 border-[#B79A60] pl-4 text-[16px] leading-[1.78] text-[#142D46]">
            {answer.originalText}
          </blockquote>
        )}
      </section>

      {/* SECTION 2: STRUCTURED EDUCATIONAL EXPLANATION */}
      <section className="space-y-6">
        <div className="border-b border-[#E7E2D6] pb-3">
          <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.15em] text-[#8A7042]">
            <Lightbulb className="h-3.5 w-3.5 text-[#B79A60]" />
            <span>Plain-Language Legal Guide</span>
          </div>
          <h3 className="constitution-serif mt-1.5 text-2xl font-semibold tracking-tight text-[#142D46]">
            {educational?.heading ||
              (answer.articleNumber !== "Insufficient Context"
                ? `Understanding ${answer.articleNumber}`
                : "Constitutional Explanation")}
          </h3>
        </div>

        {educational ? (
          <div className="space-y-6">
            {/* Introduction */}
            <p className="text-[15.5px] leading-[1.75] text-[#394956]">
              {educational.introduction}
            </p>

            {/* Key Protections / Visual Cards */}
            {educational.protections.length > 0 && (
              <div className="space-y-3">
                <h4 className="text-sm font-semibold uppercase tracking-wider text-[#142D46]">
                  Key Constitutional Safeguards &amp; Scope
                </h4>
                <div className="grid gap-3.5 sm:grid-cols-2">
                  {educational.protections.map((point, idx) => (
                    <div
                      key={`${point.title}-${idx}`}
                      className="rounded-xl border border-[#D7E2EB] bg-[#EAF0F4] p-4"
                    >
                      <p className="flex items-center gap-2 text-sm font-semibold text-[#142D46]">
                        <Scale className="h-3.5 w-3.5 shrink-0 text-[#203C56]" />
                        <span>{point.title}</span>
                      </p>
                      <p className="mt-1.5 text-[14px] leading-relaxed text-[#394956]">
                        {point.description}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Key Phrase Clarification */}
            {educational.clarificationText && (
              <div className="rounded-xl border border-[#E2E8F0] bg-[#FAFBFD] p-4 sm:p-5">
                <h4 className="constitution-serif text-lg font-semibold text-[#142D46]">
                  {educational.clarificationHeading || "Key Constitutional Concept Explained"}
                </h4>
                <p className="mt-2 text-[15px] leading-[1.7] text-[#394956]">
                  {educational.clarificationText}
                </p>
              </div>
            )}

            {/* Key Takeaway Highlight */}
            {educational.keyTakeaway && (
              <div className="rounded-xl border border-[#DFD5BC] border-l-4 border-l-[#B79A60] bg-[#FAF8F2] p-4 sm:p-5">
                <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.14em] text-[#7A6132]">
                  <Sparkles className="h-3.5 w-3.5" />
                  Key Takeaway
                </p>
                <p className="mt-1.5 text-[15px] font-medium leading-relaxed text-[#142D46]">
                  {educational.keyTakeaway}
                </p>
              </div>
            )}

            {/* Important Legal Context */}
            <div className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-4 text-sm text-[#394956]">
              <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#203C56]">
                <Gavel className="h-3.5 w-3.5 text-[#142D46]" />
                Important Legal Context
              </p>
              <p className="mt-1.5 text-[13.5px] leading-relaxed">
                {educational.legalContextNote ||
                  "This explanation is grounded strictly in the retrieved text of the Constitution of India. Landmark Supreme Court judicial interpretations and downstream statutory laws are not separately indexed in the current Constitution corpus."}
              </p>
            </div>
          </div>
        ) : (
          <div className="space-y-5">
            <div className="space-y-3 text-[15.5px] leading-[1.75] text-[#394956]">
              {cleanedFallbackExplanation
                .split(/\n{2,}/)
                .filter(Boolean)
                .map((para, idx) => (
                  <p key={idx}>{para}</p>
                ))}
            </div>

            {answer.judicialInterpretations.length > 0 ? (
              <div className="rounded-xl border border-[#D7E2EB] bg-[#EAF0F4]/60 p-4">
                <h4 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#142D46]">
                  <Gavel className="h-3.5 w-3.5" />
                  Judicial Interpretations
                </h4>
                <div className="mt-3 space-y-2.5">
                  {answer.judicialInterpretations.map((interp, idx) => (
                    <div key={idx} className="rounded-lg bg-white p-3">
                      <p className="text-xs font-semibold text-[#142D46]">
                        {interp.caseName}
                      </p>
                      <p className="mt-1 text-xs leading-relaxed text-[#394956]">
                        {interp.summary}
                      </p>
                      {interp.note && (
                        <p className="mt-1 text-[11px] italic text-[#5B6874]">
                          {interp.note}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-4 text-sm text-[#394956]">
                <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#203C56]">
                  <Gavel className="h-3.5 w-3.5 text-[#142D46]" />
                  Important Legal Context
                </p>
                <p className="mt-1.5 text-[13.5px] leading-relaxed">
                  Judicial precedents and court judgments are outside the currently indexed Constitution of India text corpus unless explicitly retrieved. Verify authoritative case law separately with a qualified advocate.
                </p>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Related Constitutional Provisions */}
      {distinctRelated.length > 0 && (
        <section className="border-t border-[#E7E2D6] pt-5">
          <h4 className="mb-2.5 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#142D46]">
            <Link2 className="h-3.5 w-3.5 text-[#8A7042]" />
            Related Constitutional Provisions
          </h4>
          <div className="flex flex-wrap gap-2">
            {distinctRelated.map((rel) => (
              <button
                key={rel.articleNumber}
                type="button"
                onClick={() =>
                  onSelectRelatedArticle?.(`Explain ${rel.articleNumber}`)
                }
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#DCD4C0] bg-[#FAF8F2] px-3 py-1.5 text-xs font-medium text-[#142D46] transition-colors hover:border-[#B79A60] hover:bg-[#F3EEE0]"
              >
                <span className="font-mono font-semibold text-[#142D46]">
                  {rel.articleNumber}
                </span>
                <span className="text-[#5B6874]">· {rel.title}</span>
              </button>
            ))}
          </div>
        </section>
      )}

      {/* SECTION 3: COLLAPSIBLE CITATIONS & PRIMARY SOURCES */}
      {focusedSources.length > 0 && (
        <section className="rounded-xl border border-[#E2E8F0] bg-white">
          <button
            type="button"
            onClick={() => setCitationsOpen((v) => !v)}
            aria-expanded={citationsOpen}
            className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-[#F8FAFC]"
          >
            <span className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#142D46]">
              <BookMarked className="h-3.5 w-3.5 text-[#8A7042]" />
              Citations &amp; Primary Sources ({focusedSources.length})
            </span>
            {citationsOpen ? (
              <ChevronDown className="h-4 w-4 text-[#5B6874]" />
            ) : (
              <ChevronRight className="h-4 w-4 text-[#5B6874]" />
            )}
          </button>

          {citationsOpen && (
            <div className="space-y-3 border-t border-[#E2E8F0] p-4">
              {focusedSources.map((src) => (
                <div
                  key={src.id}
                  className="rounded-lg border border-[#E7E2D6] bg-[#FAF8F2]/60 p-3.5"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <FileText className="h-3.5 w-3.5 shrink-0 text-[#142D46]" />
                      <p className="text-xs font-semibold text-[#142D46]">
                        {src.title}
                      </p>
                    </div>
                    <span className="font-mono text-[10px] text-[#5B6874]">
                      {src.id}
                    </span>
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-[#5B6874]">
                    {src.sectionOrArticle && <span>{src.sectionOrArticle}</span>}
                    <span>Source: {normalizeSourceName(src.authority.split(" (")[0])}</span>
                    {src.pageLabel && <span>{src.pageLabel}</span>}
                  </div>
                  {src.excerpt && (
                    <p className="mt-2 border-l-2 border-[#D4C39A] pl-3 text-xs leading-relaxed text-[#394956]">
                      {src.excerpt}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* SECTION 4: COLLAPSIBLE RETRIEVAL COVERAGE & LIMITATIONS */}
      <section className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC]">
        <button
          type="button"
          onClick={() => setDiagnosticsOpen((v) => !v)}
          aria-expanded={diagnosticsOpen}
          className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-[#F1F5F9]"
        >
          <span className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#394956]">
            <Cpu className="h-3.5 w-3.5 text-[#5B6874]" />
            Retrieval Coverage &amp; Limitations
          </span>
          {diagnosticsOpen ? (
            <ChevronDown className="h-4 w-4 text-[#5B6874]" />
          ) : (
            <ChevronRight className="h-4 w-4 text-[#5B6874]" />
          )}
        </button>

        {diagnosticsOpen && (
          <div className="space-y-3 border-t border-[#E2E8F0] p-4 text-xs text-[#394956]">
            <div className="grid gap-2 sm:grid-cols-3">
              <div className="rounded-lg border border-[#E2E8F0] bg-white p-2.5">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
                  Lexical Retrieval
                </p>
                <p className="mt-0.5 font-medium text-[#142D46]">
                  BM25 Active
                  {typeof corpusChunks === "number" ? ` (${corpusChunks} chunks)` : ""}
                </p>
              </div>
              <div className="rounded-lg border border-[#E2E8F0] bg-white p-2.5">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
                  Dense Vector Status
                </p>
                <p className="mt-0.5 font-medium text-[#142D46]">
                  {denseActive ? "Hybrid Active" : "Disabled / Partial (BM25-only)"}
                </p>
              </div>
              <div className="rounded-lg border border-[#E2E8F0] bg-white p-2.5">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
                  Corpus Scope
                </p>
                <p className="mt-0.5 font-medium text-[#142D46]">
                  Constitution of India v2
                </p>
              </div>
            </div>

            {answer.limitations && answer.limitations.length > 0 && (
              <ul className="list-disc space-y-1 pl-5 leading-relaxed text-[#475569]">
                {answer.limitations.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </section>

      {answer.disclaimer && (
        <p className="border-t border-[#E7E2D6] pt-3 text-[11px] leading-relaxed text-[#64748B]">
          {answer.disclaimer}
        </p>
      )}
    </article>
  );
}
