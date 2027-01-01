"use client";

import { useState } from "react";
import { AlertTriangle, BookOpen, CheckCircle2, Gavel, Link2, Loader2, ShieldAlert } from "lucide-react";
import { legalAnswerService } from "@/services/legalAnswerService";
import type { VerifiedSourceBlock } from "@/types/legalAnswer";

interface RelatedProvisionItem {
  chunk_id: string;
  corpus: string;
  provision_type: string;
  provision_number: string;
  title: string;
  part?: string | null;
  chapter?: string | null;
  commencement_status?: string | null;
  relationship_basis: string;
}

interface CitationCardProps {
  source: VerifiedSourceBlock;
  index?: number;
}

function getCorpusBadge(corpus: string) {
  const normalized = corpus.toLowerCase();
  if (normalized === "constitution") {
    return {
      label: "Constitution of India",
      className: "border-[#C7D2FE] bg-[#EEF2FF] text-[#1E3A8A]",
      Icon: BookOpen,
    };
  }
  if (normalized === "bns") {
    return {
      label: "BNS 2023",
      className: "border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]",
      Icon: Gavel,
    };
  }
  return {
    label: corpus.toUpperCase() || "LEGAL SOURCE",
    className: "border-[#CBD5E1] bg-[#F8FAFC] text-[#334155]",
    Icon: BookOpen,
  };
}

export function CitationCard({ source, index }: CitationCardProps) {
  const badge = getCorpusBadge(source.corpus);
  const Icon = badge.Icon;
  const shortHash = source.sourceSha256
    ? `${source.sourceSha256.slice(0, 12)}…`
    : null;
  const [related, setRelated] = useState<RelatedProvisionItem[] | null>(null);
  const [loadingRelated, setLoadingRelated] = useState(false);
  const [relatedError, setRelatedError] = useState<string | null>(null);
  const [showFullHash, setShowFullHash] = useState(false);

  const handleLoadRelated = async () => {
    if (loadingRelated || related !== null) return;
    setLoadingRelated(true);
    setRelatedError(null);
    const res = await legalAnswerService.getRelatedProvisions(source.chunkId, 5);
    if (res.ok && res.data) {
      setRelated(res.data.related);
    } else {
      setRelatedError("Related provisions could not be loaded.");
    }
    setLoadingRelated(false);
  };

  return (
    <article
      className="rounded-xl border border-[#E2E8F0] bg-white p-3.5 text-sm shadow-xs"
      aria-label={`Citation: ${source.citationLabel}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            {typeof index === "number" && (
              <span className="inline-flex h-5 min-w-5 items-center justify-center rounded bg-[#142B42] px-1.5 text-[11px] font-semibold text-white">
                {index + 1}
              </span>
            )}
            <span
              className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium ${badge.className}`}
            >
              <Icon className="h-3 w-3" />
              {badge.label}
            </span>
            {source.notInForce && (
              <span className="inline-flex items-center gap-1 rounded-md border border-[#FECACA] bg-[#FEF2F2] px-2 py-0.5 text-[11px] font-semibold text-[#991B1B]">
                <AlertTriangle className="h-3 w-3" />
                [NOT IN FORCE]
              </span>
            )}
            {source.verified && (
              <span className="inline-flex items-center gap-1 rounded-md border border-[#BBF7D0] bg-[#F0FDF4] px-2 py-0.5 text-[11px] font-medium text-[#166534]">
                <CheckCircle2 className="h-3 w-3" />
                Source Verified
              </span>
            )}
            {source.injectionWarning && (
              <span className="inline-flex items-center gap-1 rounded-md border border-[#FED7AA] bg-[#FFF7ED] px-2 py-0.5 text-[11px] font-medium text-[#9A3412]">
                <ShieldAlert className="h-3 w-3" />
                Untrusted Text Flagged
              </span>
            )}
          </div>
          <h4 className="mt-1.5 font-semibold text-[#142B42]">
            {source.citationLabel}
          </h4>
          <p className="text-xs text-[#64748B]">{source.actName}</p>
        </div>
      </div>

      <dl className="mt-2.5 grid grid-cols-1 gap-x-4 gap-y-1 border-t border-[#F1F5F9] pt-2 text-[11px] text-[#475569] sm:grid-cols-2">
        <div>
          <dt className="inline font-medium text-[#64748B]">Provision: </dt>
          <dd className="inline capitalize">
            {source.provisionType} {source.provisionNumber}
            {source.clauseOrSubsection ? `(${source.clauseOrSubsection})` : ""}
          </dd>
        </div>
        {(source.part || source.chapter) && (
          <div>
            <dt className="inline font-medium text-[#64748B]">
              {source.part ? "Part: " : "Chapter: "}
            </dt>
            <dd className="inline">{source.part ?? source.chapter}</dd>
          </div>
        )}
        {source.effectiveFrom && (
          <div>
            <dt className="inline font-medium text-[#64748B]">Effective from: </dt>
            <dd className="inline">{source.effectiveFrom}</dd>
          </div>
        )}
        {source.commencementStatus && (
          <div>
            <dt className="inline font-medium text-[#64748B]">Status: </dt>
            <dd className="inline">{source.commencementStatus}</dd>
          </div>
        )}
        {source.sourceReference && (
          <div className="truncate">
            <dt className="inline font-medium text-[#64748B]">Source: </dt>
            <dd className="inline" title={source.sourceReference}>
              {source.sourceReference}
            </dd>
          </div>
        )}
        <div className="truncate">
          <dt className="inline font-medium text-[#64748B]">Source ID: </dt>
          <dd className="inline font-mono text-[10px]" title={source.chunkId}>
            {source.chunkId}
          </dd>
        </div>
        {shortHash && (
          <div className="sm:col-span-2">
            <dt className="inline font-medium text-[#64748B]">SHA-256: </dt>
            <dd className="inline font-mono text-[10px] break-all">
              {showFullHash ? source.sourceSha256 : shortHash}{" "}
              <button
                type="button"
                onClick={() => setShowFullHash((prev) => !prev)}
                className="ml-1 font-sans text-[10px] font-medium text-[#2563EB] hover:underline"
              >
                {showFullHash ? "Hide" : "Full"}
              </button>
            </dd>
          </div>
        )}
        {source.sourceAuthority && (
          <div className="sm:col-span-2">
            <dt className="inline font-medium text-[#64748B]">Authority: </dt>
            <dd className="inline">{source.sourceAuthority}</dd>
          </div>
        )}
      </dl>

      {source.verbatimText && (
        <details className="mt-2.5 rounded-lg border border-[#E2E8F0] bg-[#FAF8F2]">
          <summary className="cursor-pointer select-none px-3 py-1.5 text-xs font-medium text-[#142B42] hover:text-[#203C56]">
            View verbatim statutory text
          </summary>
          <pre className="max-h-56 overflow-y-auto whitespace-pre-wrap border-t border-[#E2E8F0] px-3 py-2 font-serif text-xs leading-relaxed text-[#1E293B]">
            {source.verbatimText}
          </pre>
        </details>
      )}

      <div className="mt-2.5 border-t border-[#F1F5F9] pt-2">
        {related === null ? (
          <button
            type="button"
            onClick={() => void handleLoadRelated()}
            disabled={loadingRelated}
            className="inline-flex items-center gap-1.5 text-[11px] font-medium text-[#203C56] hover:text-[#142B42] hover:underline disabled:opacity-50"
          >
            {loadingRelated ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <Link2 className="h-3 w-3" />
            )}
            <span>Explore verified cross-referenced provisions</span>
          </button>
        ) : related.length === 0 ? (
          <p className="text-[11px] text-[#64748B]">
            No explicit same-corpus cross-references detected in this provision text.
          </p>
        ) : (
          <div className="space-y-1">
            <p className="text-[11px] font-medium text-[#475569]">
              Explicitly Cross-Referenced Provisions ({related.length}):
            </p>
            <ul className="flex flex-wrap gap-1.5">
              {related.map((item) => (
                <li
                  key={item.chunk_id}
                  title={`Basis: ${item.relationship_basis}`}
                  className="inline-flex items-center gap-1 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[11px] text-[#334155]"
                >
                  <span className="font-semibold capitalize">
                    {item.provision_type} {item.provision_number}
                  </span>
                  {item.commencement_status === "not_in_force" && (
                    <span className="rounded bg-[#FEF2F2] px-1 text-[9px] font-semibold text-[#991B1B]">
                      [NOT IN FORCE]
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        {relatedError && (
          <p className="mt-1 text-[11px] text-[#991B1B]">{relatedError}</p>
        )}
      </div>
    </article>
  );
}
