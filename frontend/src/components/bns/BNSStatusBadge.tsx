"use client";

import { AlertTriangle, CheckCircle2, HelpCircle } from "lucide-react";
import { getBNSCommencementLabel } from "@/services/mappers";
import type { BNSCommencementStatus } from "@/types";

interface BNSStatusBadgeProps {
  status: BNSCommencementStatus;
  compact?: boolean;
}

export function BNSStatusBadge({ status, compact = false }: BNSStatusBadgeProps) {
  const label = getBNSCommencementLabel(status, compact);

  if (status === "in_force") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-800">
        <CheckCircle2 className="h-3 w-3 shrink-0 text-emerald-600" />
        <span>{label}</span>
      </span>
    );
  }

  if (status === "not_in_force") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-red-300 bg-red-50 px-2.5 py-0.5 text-[11px] font-semibold text-red-800">
        <AlertTriangle className="h-3 w-3 shrink-0 text-red-600" />
        <span>{label}</span>
      </span>
    );
  }

  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-900">
      <HelpCircle className="h-3 w-3 shrink-0 text-amber-700" />
      <span>{label}</span>
    </span>
  );
}
