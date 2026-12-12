"use client";

import { AlertTriangle, BookOpen, FileText, Info, Sparkles } from "lucide-react";
import type { BNSSectionDetail } from "@/types";
import { BNSStatusBadge } from "./BNSStatusBadge";
import { formatBNSPageRange } from "@/services/mappers";

interface BNSSectionDetailCardProps {
  detail: BNSSectionDetail;
  onAskAboutSection: (sectionNumber: string, title?: string | null) => void;
}

export function BNSSectionDetailCard({
  detail,
  onAskAboutSection,
}: BNSSectionDetailCardProps) {
  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-[#DFD8C8] bg-white p-6 shadow-xs">
        {/* Statutory Header */}
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#EFEAE0] pb-4">
          <div className="space-y-1">
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8C7042]">
              {detail.actName} ({detail.actNumber}) · Chapter {detail.chapterNumber}
            </p>
            <p className="text-xs font-medium text-[#64748B]">{detail.chapterTitle}</p>
            <h2 className="constitution-serif pt-1 text-2xl font-bold text-[#142B42]">
              Section {detail.sectionNumber}
              {detail.sectionTitle ? `. ${detail.sectionTitle}` : ""}
            </h2>
          </div>
          <div className="flex flex-col items-end gap-2">
            <BNSStatusBadge status={detail.commencementStatus} />
            <button
              type="button"
              onClick={() => onAskAboutSection(detail.sectionNumber, detail.sectionTitle)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#142B42] bg-[#142B42] px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#203C56]"
            >
              <Sparkles className="h-3.5 w-3.5 text-[#D4BE90]" />
              <span>Explain Section {detail.sectionNumber}</span>
            </button>
          </div>
        </div>

        {/* Subsection Commencement Breakdown (Crucial for Section 106(1) vs 106(2)) */}
        {detail.subsectionCommencement.length > 0 && (
          <div className="mt-4 rounded-xl border border-[#E2E8F0] bg-[#FAF8F2] p-4">
            <div className="mb-2.5 flex items-center gap-2 text-xs font-bold text-[#142B42]">
              <AlertTriangle className="h-4 w-4 text-amber-600" />
              <span>Subsection Commencement Breakdown (Verified Phase 9.1 Audit)</span>
            </div>
            <div className="space-y-2">
              {detail.subsectionCommencement.map((sub) => (
                <div
                  key={sub.subsection}
                  className="flex flex-wrap items-start justify-between gap-2 rounded-lg border border-[#E2E8F0] bg-white p-3 text-xs"
                >
                  <div className="space-y-0.5">
                    <p className="font-bold text-[#142B42]">
                      Section {sub.subsection}
                      {sub.notification ? ` · ${sub.notification}` : ""}
                      {sub.effectiveDate ? ` · Effective ${sub.effectiveDate}` : ""}
                    </p>
                    <p className="text-[#394956]">{sub.note}</p>
                  </div>
                  <BNSStatusBadge status={sub.commencementStatus} compact />
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Warnings */}
        {detail.warnings.length > 0 && (
          <div className="mt-4 space-y-2">
            {detail.warnings.map((w, idx) => (
              <div
                key={idx}
                className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-950"
              >
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
                <span>{w}</span>
              </div>
            ))}
          </div>
        )}

        {/* Exact Gazette Statutory Text */}
        <div className="mt-5 rounded-xl border border-[#DFD8C8] bg-[#FAF8F2] p-5">
          <div className="mb-2 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-[#8C7042]">
            <BookOpen className="h-3.5 w-3.5" />
            <span>Exact Enacted Gazette Text</span>
          </div>
          <div className="whitespace-pre-line font-serif text-sm leading-relaxed text-[#172B3A]">
            {detail.content}
          </div>
        </div>

        {/* Source Provenance */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#EFEAE0] pt-3 text-[11px] text-[#64748B]">
          <span className="flex items-center gap-1.5">
            <FileText className="h-3.5 w-3.5" />
            <span>
              {detail.sourceFile} · Gazette {detail.gazetteIdentifier} ·{" "}
              {formatBNSPageRange(detail.sourcePageStart, detail.sourcePageEnd)} ·{" "}
              {detail.chunks.length} chunk{detail.chunks.length === 1 ? "" : "s"}
            </span>
          </span>
          <span title={detail.sourceSha256}>
            SHA-256: <code className="font-mono">{detail.sourceSha256.slice(0, 16)}...</code>
          </span>
        </div>
      </div>
    </div>
  );
}
