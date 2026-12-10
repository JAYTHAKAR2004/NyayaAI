"use client";

import {
  Calendar,
  MapPin,
  Users,
  FileCheck,
  AlertCircle,
  Paperclip,
  PanelRightClose,
  Tag,
} from "lucide-react";
import { CaseInformation, ConversationStage } from "@/types";
import { CaseStatusBadge, DemoBadge } from "@/components/common/StatusBadge";

interface CaseInformationPanelProps {
  caseInfo: CaseInformation;
  onClose?: () => void;
}

const STAGES: { key: ConversationStage; label: string }[] = [
  { key: "initial_complaint", label: "1. Initial Complaint" },
  { key: "clarification", label: "2. Clarification" },
  { key: "information_collection", label: "3. Info Collection" },
  { key: "preliminary_assessment", label: "4. Preliminary Assessment" },
  { key: "legal_guidance", label: "5. Legal Guidance" },
  { key: "complaint_draft", label: "6. Complaint Draft" },
];

export function CaseInformationPanel({
  caseInfo,
  onClose,
}: CaseInformationPanelProps) {
  const currentStageIndex = STAGES.findIndex((s) => s.key === caseInfo.stage);

  return (
    <aside className="flex h-full w-full flex-col border-l border-[#E2E8F0] bg-white lg:w-80 xl:w-96">
      <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3.5">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold text-[#142B42]">
              Case Analysis Panel
            </h2>
            {caseInfo.isDemoData && <DemoBadge label="Demo" />}
          </div>
          <p className="text-[11px] text-[#64748B]">
            Structured intake summary
          </p>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="Collapse case panel"
            className="rounded-lg p-1.5 text-[#64748B] hover:bg-[#F7F9FC] hover:text-[#172B3A]"
          >
            <PanelRightClose className="h-4 w-4" />
          </button>
        )}
      </div>

      <div className="flex-1 space-y-5 overflow-y-auto p-4 text-xs">
        {/* Analysis Status */}
        <div className="flex items-center justify-between rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] px-3.5 py-2.5">
          <span className="font-medium text-[#64748B]">Analysis Status</span>
          <CaseStatusBadge status={caseInfo.analysisStatus} />
        </div>

        {/* Workflow Stage Indicator */}
        <div>
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Conversation Stage
          </p>
          <div className="grid grid-cols-2 gap-1.5">
            {STAGES.map((stage, idx) => {
              const isCurrent = idx === currentStageIndex;
              const isDone = idx < currentStageIndex;
              return (
                <div
                  key={stage.key}
                  className={`rounded-lg border px-2 py-1.5 text-[11px] font-medium ${
                    isCurrent
                      ? "border-[#B79A60] bg-[#FAF8F2] text-[#142B42]"
                      : isDone
                        ? "border-emerald-200 bg-emerald-50/60 text-[#16A34A]"
                        : "border-[#E2E8F0] bg-white text-[#64748B]"
                  }`}
                >
                  {stage.label}
                </div>
              );
            })}
          </div>
        </div>

        {/* Core Metadata */}
        <div className="space-y-2.5 rounded-xl border border-[#E2E8F0] p-3.5">
          <div className="flex items-start gap-2.5">
            <Tag className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#64748B]" />
            <div>
              <p className="text-[11px] text-[#64748B]">Case Category</p>
              <p className="font-medium text-[#172B3A]">
                {caseInfo.caseCategory}
              </p>
            </div>
          </div>
          <div className="flex items-start gap-2.5">
            <Calendar className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#64748B]" />
            <div>
              <p className="text-[11px] text-[#64748B]">Incident Date</p>
              <p className="font-medium text-[#172B3A]">
                {caseInfo.incidentDate}
              </p>
            </div>
          </div>
          <div className="flex items-start gap-2.5">
            <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#64748B]" />
            <div>
              <p className="text-[11px] text-[#64748B]">Location</p>
              <p className="font-medium text-[#172B3A]">{caseInfo.location}</p>
            </div>
          </div>
          <div className="flex items-start gap-2.5">
            <Users className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#64748B]" />
            <div>
              <p className="text-[11px] text-[#64748B]">Parties Involved</p>
              {caseInfo.partiesInvolved.length === 0 ? (
                <p className="font-medium text-[#64748B]">Not specified yet</p>
              ) : (
                <ul className="mt-0.5 space-y-0.5 font-medium text-[#172B3A]">
                  {caseInfo.partiesInvolved.map((party, i) => (
                    <li key={i}>{party}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>

        {/* Temporal IPC / BNS Note */}
        {caseInfo.temporalStatuteGuidance && (
          <div className="rounded-xl border border-[#DFD8C8] bg-[#FAF8F2] p-3 text-[#172B3A]">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#8C7042]">
              IPC / BNS Temporal Note
            </p>
            <p className="mt-1 leading-relaxed">
              {caseInfo.temporalStatuteGuidance}
            </p>
          </div>
        )}

        {/* Extracted Facts */}
        <div>
          <p className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            <FileCheck className="h-3.5 w-3.5 text-[#16A34A]" />
            Extracted Facts
          </p>
          {caseInfo.extractedFacts.length === 0 ? (
            <p className="rounded-xl border border-dashed border-[#E2E8F0] p-3 text-[#64748B]">
              Facts will appear here after sending your complaint details.
            </p>
          ) : (
            <ul className="space-y-1.5 rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] p-3 text-[#172B3A]">
              {caseInfo.extractedFacts.map((fact, idx) => (
                <li key={idx} className="flex items-start gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#16A34A]" />
                  <span className="leading-relaxed">{fact}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        {/* Missing Information */}
        <div>
          <p className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#D97706]">
            <AlertCircle className="h-3.5 w-3.5" />
            Missing Information
          </p>
          {caseInfo.missingInformation.length === 0 ? (
            <p className="rounded-xl border border-dashed border-[#E2E8F0] p-3 text-[#64748B]">
              No pending information gaps flagged.
            </p>
          ) : (
            <ul className="space-y-1.5 rounded-xl border border-amber-200/80 bg-amber-50/40 p-3 text-[#172B3A]">
              {caseInfo.missingInformation.map((item, idx) => (
                <li key={idx} className="flex items-start gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#D97706]" />
                  <span className="leading-relaxed">{item}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        {/* Evidence Uploaded */}
        <div>
          <p className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            <Paperclip className="h-3.5 w-3.5 text-[#8C7042]" />
            Evidence Uploaded
          </p>
          {caseInfo.evidenceUploaded.length === 0 ? (
            <p className="rounded-xl border border-dashed border-[#E2E8F0] p-3 text-[#64748B]">
              No files attached yet.
            </p>
          ) : (
            <ul className="space-y-1.5">
              {caseInfo.evidenceUploaded.map((file, idx) => (
                <li
                  key={idx}
                  className="truncate rounded-lg border border-[#E2E8F0] bg-white px-3 py-2 font-medium text-[#172B3A]"
                >
                  {file}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </aside>
  );
}

