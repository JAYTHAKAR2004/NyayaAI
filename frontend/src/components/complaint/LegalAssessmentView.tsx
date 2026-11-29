"use client";

import {
  FileText,
  Scale,
  AlertCircle,
  CheckCircle2,
  ClipboardList,
  BookOpen,
  FileEdit,
  Compass,
} from "lucide-react";
import { LegalAssessment } from "@/types";
import { LegalProvisionCard } from "./LegalProvisionCard";
import { EvidenceChecklist } from "./EvidenceChecklist";
import { CitationCard } from "./CitationCard";
import { DemoBadge } from "@/components/common/StatusBadge";

interface LegalAssessmentViewProps {
  assessment: LegalAssessment;
}

export function LegalAssessmentView({ assessment }: LegalAssessmentViewProps) {
  return (
    <div className="space-y-4 rounded-2xl border border-[#E2E8F0] bg-[#F7F9FC] p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
        <div className="flex items-center gap-2">
          <Scale className="h-4 w-4 text-[#142B42]" />
          <h3 className="text-sm font-bold text-[#142B42]">
            Structured Legal Assessment
          </h3>
        </div>
        {assessment.isDemoPreview && (
          <DemoBadge label="UI Layout Preview — Backend Required" />
        )}
      </div>

      {/* 1. Complaint Summary */}
      <section className="rounded-xl border border-[#E2E8F0] bg-white p-4">
        <h4 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#203C56]">
          <FileText className="h-3.5 w-3.5 text-[#2563EB]" />
          1. Complaint Summary
        </h4>
        <p className="mt-2 text-xs leading-relaxed text-[#172B3A]">
          {assessment.complaintSummary}
        </p>
      </section>

      {/* 2. Potentially Relevant Legal Provisions */}
      <section className="space-y-2.5">
        <h4 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#203C56]">
          <Scale className="h-3.5 w-3.5 text-[#2563EB]" />
          2. Potentially Relevant Legal Provisions
        </h4>
        <div className="space-y-3">
          {assessment.provisions.map((prov) => (
            <LegalProvisionCard key={prov.id} provision={prov} />
          ))}
        </div>
      </section>

      {/* 3. Explanation of Applicability */}
      <section className="rounded-xl border border-[#E2E8F0] bg-white p-4">
        <h4 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#203C56]">
          <Compass className="h-3.5 w-3.5 text-[#2563EB]" />
          3. Explanation of Applicability
        </h4>
        <p className="mt-2 text-xs leading-relaxed text-[#172B3A]">
          {assessment.applicabilityExplanation}
        </p>
      </section>

      {/* 4. Missing Information */}
      <section className="rounded-xl border border-amber-200/80 bg-amber-50/40 p-4">
        <h4 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#D97706]">
          <AlertCircle className="h-3.5 w-3.5" />
          4. Missing Information
        </h4>
        <ul className="mt-2 space-y-1.5 text-xs text-[#172B3A]">
          {assessment.missingInformation.map((item, idx) => (
            <li key={idx} className="flex items-start gap-2">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#D97706]" />
              <span>{item}</span>
            </li>
          ))}
        </ul>
      </section>

      {/* 5. Evidence Checklist */}
      <section className="rounded-xl border border-[#E2E8F0] bg-white p-4">
        <h4 className="mb-3 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#203C56]">
          <ClipboardList className="h-3.5 w-3.5 text-[#2563EB]" />
          5. Evidence Checklist
        </h4>
        <EvidenceChecklist items={assessment.evidenceChecklist} />
      </section>

      {/* 6. Recommended Next Steps */}
      <section className="rounded-xl border border-[#E2E8F0] bg-white p-4">
        <h4 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#203C56]">
          <CheckCircle2 className="h-3.5 w-3.5 text-[#16A34A]" />
          6. Recommended Next Steps
        </h4>
        <ol className="mt-2 space-y-1.5 text-xs text-[#172B3A]">
          {assessment.recommendedNextSteps.map((step, idx) => (
            <li key={idx} className="flex items-start gap-2">
              <span className="font-mono text-[11px] font-bold text-[#2563EB]">
                {idx + 1}.
              </span>
              <span>{step}</span>
            </li>
          ))}
        </ol>
      </section>

      {/* 7. Legal Sources */}
      <section className="space-y-2">
        <h4 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#203C56]">
          <BookOpen className="h-3.5 w-3.5 text-[#2563EB]" />
          7. Legal Sources
        </h4>
        <div className="space-y-2">
          {assessment.legalSources.map((src) => (
            <CitationCard key={src.id} source={src} />
          ))}
        </div>
      </section>

      {/* 8. Complaint Draft */}
      {assessment.complaintDraft && (
        <section className="rounded-xl border border-[#E2E8F0] bg-white p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#203C56]">
              <FileEdit className="h-3.5 w-3.5 text-[#2563EB]" />
              8. Complaint Draft
            </h4>
            {assessment.complaintDraft.requiresAdvocateReview && (
              <span className="rounded-md bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-[#D97706]">
                Review with Qualified Advocate Before Filing
              </span>
            )}
          </div>
          <p className="mt-2 text-xs font-semibold text-[#142B42]">
            {assessment.complaintDraft.title}
          </p>
          <p className="mt-0.5 text-[11px] text-[#64748B]">
            To: {assessment.complaintDraft.recipientPlaceholder}
          </p>
          <pre className="mt-3 whitespace-pre-wrap rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] p-3 font-sans text-xs leading-relaxed text-[#172B3A]">
            {assessment.complaintDraft.body}
          </pre>
        </section>
      )}
    </div>
  );
}

