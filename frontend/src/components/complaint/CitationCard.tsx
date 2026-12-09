"use client";

import { ExternalLink, BookMarked } from "lucide-react";
import { LegalSourceReference } from "@/types";
import { DemoBadge } from "@/components/common/StatusBadge";

interface CitationCardProps {
  source: LegalSourceReference;
}

export function CitationCard({ source }: CitationCardProps) {
  return (
    <div className="flex items-start justify-between gap-3 rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] p-3.5">
      <div className="flex min-w-0 items-start gap-2.5">
        <BookMarked className="mt-0.5 h-4 w-4 shrink-0 text-[#203C56]" />
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-xs font-semibold text-[#142B42]">
              {source.title}
            </p>
            {source.isDemoPlaceholder && <DemoBadge label="Placeholder" />}
            {source.isSynthetic && (
              <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-[#D97706] border border-amber-200">
                Synthetic Corpus Record
              </span>
            )}
          </div>
          <p className="mt-0.5 text-xs text-[#64748B]">{source.authority}</p>
          {source.sectionOrArticle && (
            <p className="mt-1 font-mono text-[11px] text-[#203C56]">
              Ref: {source.sectionOrArticle}
            </p>
          )}
          {source.excerpt && (
            <p className="mt-1.5 line-clamp-3 rounded border border-[#E2E8F0] bg-white px-2.5 py-1.5 font-serif text-[11px] leading-relaxed text-[#172B3A]">
              {source.excerpt}
            </p>
          )}
        </div>
      </div>

      {source.url ? (
        <a
          href={source.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1 text-xs font-medium text-[#2563EB] hover:bg-blue-50"
        >
          <span>Source</span>
          <ExternalLink className="h-3 w-3" />
        </a>
      ) : (
        <span className="shrink-0 rounded-lg border border-[#E2E8F0] bg-white px-2 py-1 text-[11px] text-[#64748B]">
          {source.pageLabel || "Corpus Citation"}
        </span>
      )}
    </div>
  );
}

