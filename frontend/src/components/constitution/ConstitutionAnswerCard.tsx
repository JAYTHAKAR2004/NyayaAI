"use client";

import {
  BookOpen,
  FileText,
  Lightbulb,
  Link2,
  Gavel,
  BookMarked,
} from "lucide-react";
import { ConstitutionAnswer } from "@/types";
import { CitationCard } from "@/components/complaint/CitationCard";
import { DemoBadge } from "@/components/common/StatusBadge";

interface ConstitutionAnswerCardProps {
  answer: ConstitutionAnswer;
  onSelectRelatedArticle?: (articleNumber: string) => void;
}

export function ConstitutionAnswerCard({
  answer,
  onSelectRelatedArticle,
}: ConstitutionAnswerCardProps) {
  return (
    <div className="space-y-4 rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-2xs">
      {/* 1. Article Number & 2. Article Title */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#E2E8F0] pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-[#142B42] px-2.5 py-1 font-mono text-xs font-semibold text-white">
              <BookOpen className="h-3.5 w-3.5" />
              {answer.articleNumber}
            </span>
            {answer.isDemoPreview && (
              <DemoBadge label="Structure Preview — Awaiting Backend Retrieval" />
            )}
          </div>
          <h3 className="mt-2.5 text-lg font-bold text-[#142B42]">
            {answer.articleTitle}
          </h3>
        </div>
      </div>

      {/* 3. Original Constitutional Text — strictly separated */}
      <section className="rounded-xl border-l-4 border-[#142B42] bg-[#F7F9FC] p-4">
        <div className="flex items-center justify-between gap-2">
          <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#142B42]">
            <FileText className="h-3.5 w-3.5" />
            Original Constitutional Text
          </h4>
          <span className="rounded bg-white px-2 py-0.5 text-[10px] font-semibold text-[#203C56] border border-[#E2E8F0]">
            Primary Text
          </span>
        </div>
        <blockquote className="mt-2.5 font-serif text-sm leading-relaxed text-[#172B3A]">
          {answer.originalText}
        </blockquote>
      </section>

      {/* 4. Explanation in Simple Language */}
      <section className="rounded-xl border border-[#E2E8F0] bg-white p-4">
        <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#16A34A]">
          <Lightbulb className="h-3.5 w-3.5" />
          Explanation in Simple Language
        </h4>
        <p className="mt-2 text-sm leading-relaxed text-[#172B3A]">
          {answer.simpleExplanation}
        </p>
      </section>

      {/* 5. Related Articles */}
      {answer.relatedArticles.length > 0 && (
        <section>
          <h4 className="mb-2 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#203C56]">
            <Link2 className="h-3.5 w-3.5 text-[#2563EB]" />
            Related Articles
          </h4>
          <div className="flex flex-wrap gap-2">
            {answer.relatedArticles.map((rel) => (
              <button
                key={rel.articleNumber}
                type="button"
                onClick={() =>
                  onSelectRelatedArticle?.(`Explain ${rel.articleNumber}`)
                }
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] px-3 py-1.5 text-xs font-medium text-[#142B42] transition-colors hover:border-[#2563EB]/50 hover:bg-blue-50/50"
              >
                <span className="font-mono font-semibold text-[#2563EB]">
                  {rel.articleNumber}
                </span>
                <span className="text-[#64748B]">· {rel.title}</span>
              </button>
            ))}
          </div>
        </section>
      )}

      {/* 6. Relevant Judicial Interpretations — clearly distinct from Original Text */}
      <section className="rounded-xl border border-blue-200/80 bg-blue-50/35 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#203C56]">
            <Gavel className="h-3.5 w-3.5 text-[#2563EB]" />
            Relevant Judicial Interpretations
          </h4>
          <span className="rounded bg-white px-2 py-0.5 text-[10px] font-semibold text-[#2563EB] border border-blue-200">
            Court Jurisprudence (Distinct from Original Text)
          </span>
        </div>

        <div className="mt-3 space-y-2.5">
          {answer.judicialInterpretations.map((interp, idx) => (
            <div
              key={idx}
              className="rounded-lg border border-[#E2E8F0] bg-white p-3"
            >
              <p className="text-xs font-semibold text-[#142B42]">
                {interp.caseName}
              </p>
              <p className="mt-1 text-xs leading-relaxed text-[#172B3A]">
                {interp.summary}
              </p>
              {interp.note && (
                <p className="mt-1.5 text-[11px] italic text-[#64748B]">
                  {interp.note}
                </p>
              )}
            </div>
          ))}
        </div>
      </section>

      {/* 7. Sources and References */}
      <section className="space-y-2">
        <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#203C56]">
          <BookMarked className="h-3.5 w-3.5 text-[#203C56]" />
          Sources and References
        </h4>
        <div className="space-y-2">
          {answer.sources.map((src) => (
            <CitationCard key={src.id} source={src} />
          ))}
        </div>
      </section>
    </div>
  );
}

