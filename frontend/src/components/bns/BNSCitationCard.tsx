"use client";

import { useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  ExternalLink,
  ShieldCheck,
} from "lucide-react";
import type { BNSCitation } from "@/types";
import {
  formatBNSCitationCopyText,
  formatBNSCitationHeading,
  formatBNSPageRange,
} from "@/services/mappers";
import { BNSStatusBadge } from "./BNSStatusBadge";

interface BNSCitationCardProps {
  citation: BNSCitation;
  variant: "primary" | "related";
  showRetrievalMetrics: boolean;
  onSelectSection: (sectionNumber: string) => void;
}

async function copyTextSafely(text: string): Promise<boolean> {
  try {
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Clipboard API may be unavailable in non-secure contexts
  }
  return false;
}

export function BNSCitationCard({
  citation,
  variant,
  showRetrievalMetrics,
  onSelectSection,
}: BNSCitationCardProps) {
  const [provenanceOpen, setProvenanceOpen] = useState(false);
  const [excerptOpen, setExcerptOpen] = useState(false);
  const [copiedCitation, setCopiedCitation] = useState(false);
  const [copiedHash, setCopiedHash] = useState(false);

  const isPrimary = variant === "primary";
  const verbatimText = citation.statutoryText || citation.excerpt;

  const handleCopyCitation = async () => {
    const ok = await copyTextSafely(formatBNSCitationCopyText(citation));
    if (ok) {
      setCopiedCitation(true);
      setTimeout(() => setCopiedCitation(false), 1800);
    }
  };

  const handleCopyHash = async () => {
    const ok = await copyTextSafely(citation.sourceSha256);
    if (ok) {
      setCopiedHash(true);
      setTimeout(() => setCopiedHash(false), 1800);
    }
  };

  return (
    <div
      className={
        isPrimary
          ? "rounded-xl border border-[#B79A60]/70 bg-[#FAF8F2] p-4 shadow-xs"
          : "rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3.5"
      }
    >
      <div className="flex flex-wrap items-start justify-between gap-2.5">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={
                isPrimary
                  ? "rounded border border-[#B79A60]/60 bg-white px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#8C7042]"
                  : "rounded border border-[#CBD5E1] bg-white px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#475569]"
              }
            >
              {isPrimary ? "Primary Source" : "Related Provision"}
            </span>
            <BNSStatusBadge status={citation.commencementStatus} compact />
          </div>

          <p className="text-sm font-bold leading-snug text-[#142B42]">
            {formatBNSCitationHeading(citation)}
          </p>

          <p className="text-xs text-[#475569]">
            Chapter {citation.chapterNumber}: {citation.chapterTitle} ·{" "}
            <span className="font-medium text-[#142B42]">
              {formatBNSPageRange(citation.sourcePageStart, citation.sourcePageEnd)}
            </span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={handleCopyCitation}
            title="Copy structured legal citation"
            className="inline-flex items-center gap-1 rounded-md border border-[#DCD4C0] bg-white px-2.5 py-1 text-[11px] font-medium text-[#142B42] transition-colors hover:border-[#B79A60] hover:bg-[#FAF8F2]"
          >
            {copiedCitation ? (
              <>
                <Check className="h-3 w-3 text-emerald-700" />
                <span className="text-emerald-800">Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3 w-3 text-[#8C7042]" />
                <span>Copy Citation</span>
              </>
            )}
          </button>

          <button
            type="button"
            onClick={() => onSelectSection(citation.sectionNumber)}
            className="inline-flex items-center gap-1 rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1 text-[11px] font-medium text-[#142B42] transition-colors hover:border-[#142B42]"
          >
            <span>Open Sec. {citation.sectionNumber}</span>
            <ExternalLink className="h-3 w-3 text-[#64748B]" />
          </button>
        </div>
      </div>

      {citation.commencementNote && (
        <p className="mt-2.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[11px] text-[#394956]">
          <strong className="text-[#142B42]">Commencement Note:</strong>{" "}
          {citation.commencementNote}
        </p>
      )}

      {/* Action bar for related provision text preview & provenance metadata */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[#E6DFCE] pt-2.5 text-[11px] text-[#64748B]">
        <div className="flex flex-wrap items-center gap-3">
          {!isPrimary && (
            <button
              type="button"
              onClick={() => setExcerptOpen((prev) => !prev)}
              className="inline-flex items-center gap-1 font-medium text-[#142B42] hover:text-[#8C7042]"
            >
              {excerptOpen ? (
                <ChevronDown className="h-3.5 w-3.5" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" />
              )}
              <span>{excerptOpen ? "Hide Provision Text" : "Read Provision Text"}</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => setProvenanceOpen((prev) => !prev)}
            className="inline-flex items-center gap-1 font-medium text-[#475569] hover:text-[#142B42]"
          >
            <ShieldCheck className="h-3.5 w-3.5 text-[#8C7042]" />
            <span>{provenanceOpen ? "Hide Provenance" : "Source Provenance"}</span>
            {provenanceOpen ? (
              <ChevronDown className="h-3 w-3" />
            ) : (
              <ChevronRight className="h-3 w-3" />
            )}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] text-[#475569]">
          <span>Chunk: {citation.chunkId}</span>
          {showRetrievalMetrics && (
            <span className="rounded bg-white px-1.5 py-0.5 text-[#142B42]">
              Rank #{citation.rank} · Score {citation.score.toFixed(2)}
            </span>
          )}
        </div>
      </div>

      {/* Expandable verbatim text for related provisions */}
      {!isPrimary && excerptOpen && (
        <div className="mt-2.5 rounded-lg border border-[#DFD8C8] bg-white p-3 font-serif text-xs leading-relaxed whitespace-pre-line text-[#172B3A]">
          {verbatimText}
        </div>
      )}

      {/* Expandable Source Provenance Drawer */}
      {provenanceOpen && (
        <div className="mt-2.5 space-y-2 rounded-lg border border-[#E2E8F0] bg-white p-3 text-[11px] text-[#394956]">
          <div className="grid gap-1.5 sm:grid-cols-2">
            <div>
              <span className="font-semibold text-[#142B42]">Gazette Identifier:</span>{" "}
              <code className="font-mono text-[#142B42]">{citation.gazetteIdentifier}</code>
            </div>
            <div>
              <span className="font-semibold text-[#142B42]">Source Document:</span>{" "}
              <code className="font-mono text-[#142B42]">{citation.sourceFile}</code>
            </div>
            <div>
              <span className="font-semibold text-[#142B42]">Chunk Type:</span>{" "}
              {citation.chunkType} (Index {citation.chunkIndex})
            </div>
            <div>
              <span className="font-semibold text-[#142B42]">PDF Page Span:</span>{" "}
              {formatBNSPageRange(citation.sourcePageStart, citation.sourcePageEnd)}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#F1F5F9] pt-2">
            <div className="min-w-0 flex-1 break-all">
              <span className="font-semibold text-[#142B42]">Source SHA-256:</span>{" "}
              <code className="font-mono text-[10px] text-[#334155]">
                {citation.sourceSha256}
              </code>
            </div>
            <button
              type="button"
              onClick={handleCopyHash}
              className="inline-flex shrink-0 items-center gap-1 rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[10px] font-medium text-[#142B42] hover:border-[#B79A60]"
            >
              {copiedHash ? (
                <>
                  <Check className="h-3 w-3 text-emerald-700" />
                  <span>Copied</span>
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3 text-[#64748B]" />
                  <span>Copy SHA-256</span>
                </>
              )}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
