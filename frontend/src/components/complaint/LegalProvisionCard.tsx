"use client";

import { Scale, Info } from "lucide-react";
import { LegalProvision } from "@/types";
import { CitationCard } from "./CitationCard";
import { DemoBadge } from "@/components/common/StatusBadge";

interface LegalProvisionCardProps {
  provision: LegalProvision;
}

export function LegalProvisionCard({ provision }: LegalProvisionCardProps) {
  return (
    <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-start gap-2.5">
          <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#E7E2D6] bg-[#FAF8F2] text-[#142B42]">
            <Scale className="h-4 w-4" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-[#8C7042]">
              {provision.actName}
            </p>
            <h4 className="mt-0.5 text-sm font-semibold text-[#142B42]">
              {provision.provisionLabel}
            </h4>
          </div>
        </div>
        {provision.isDemoPlaceholder && (
          <DemoBadge label="Template — Not Legal Advice" />
        )}
      </div>

      <p className="mt-3 text-xs leading-relaxed text-[#172B3A]">
        {provision.summary}
      </p>

      <div className="mt-3 rounded-lg border border-[#E7E2D6] bg-[#FAF8F2] p-3 text-xs text-[#64748B]">
        <p className="font-semibold text-[#203C56]">Applicability Note</p>
        <p className="mt-1 leading-relaxed">{provision.applicabilityNote}</p>
      </div>

      {provision.ipcBnsMappingNote && (
        <div className="mt-2.5 flex items-start gap-2 rounded-lg border border-[#DFD8C8] bg-[#F7F5EF] p-2.5 text-xs text-[#203C56]">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#8C7042]" />
          <span>{provision.ipcBnsMappingNote}</span>
        </div>
      )}

      {provision.source && (
        <div className="mt-3">
          <CitationCard source={provision.source} />
        </div>
      )}
    </div>
  );
}

