import { CaseStatus, DocumentProcessingStatus } from "@/types";

const CASE_STATUS_STYLES: Record<CaseStatus, string> = {
  Active: "bg-blue-50 text-[#2563EB] border-blue-200",
  "Information Required": "bg-amber-50 text-[#D97706] border-amber-200",
  "Analysis Pending": "bg-slate-100 text-[#203C56] border-slate-200",
  "Draft Generated": "bg-emerald-50 text-[#16A34A] border-emerald-200",
  "Emergency Flagged": "bg-red-50 text-red-700 border-red-200",
  Archived: "bg-slate-100 text-[#64748B] border-slate-200",
  draft: "bg-slate-100 text-[#203C56] border-slate-200",
  submitted: "bg-blue-50 text-[#2563EB] border-blue-200",
  under_review: "bg-amber-50 text-[#D97706] border-amber-200",
  resolved: "bg-emerald-50 text-[#16A34A] border-emerald-200",
};

const CASE_STATUS_LABELS: Partial<Record<CaseStatus, string>> = {
  draft: "Draft",
  submitted: "Submitted",
  under_review: "Under Review",
  resolved: "Resolved",
};

const DOC_STATUS_STYLES: Record<DocumentProcessingStatus, string> = {
  "Uploaded (Awaiting Backend OCR)": "bg-amber-50 text-[#D97706] border-amber-200",
  "Queued for Processing": "bg-blue-50 text-[#2563EB] border-blue-200",
  "Processing Failed (Backend Offline)": "bg-red-50 text-red-700 border-red-200",
  Processed: "bg-emerald-50 text-[#16A34A] border-emerald-200",
};

export function CaseStatusBadge({ status }: { status: CaseStatus }) {
  const styleClass =
    CASE_STATUS_STYLES[status] ?? "bg-slate-100 text-[#203C56] border-slate-200";
  const label = CASE_STATUS_LABELS[status] ?? status;

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${styleClass}`}
    >
      {label}
    </span>
  );
}

export function DocumentStatusBadge({
  status,
}: {
  status: DocumentProcessingStatus;
}) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${DOC_STATUS_STYLES[status]}`}
    >
      {status}
    </span>
  );
}

export function DemoBadge({ label = "Demo Data" }: { label?: string }) {
  return (
    <span className="inline-flex items-center rounded-md border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-[#64748B]">
      {label}
    </span>
  );
}

