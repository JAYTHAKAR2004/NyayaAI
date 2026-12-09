"use client";

import Link from "next/link";
import { ShieldCheck, Info, FileText, MessageSquareText } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { EmptyState } from "@/components/common/EmptyState";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";

export default function DocumentsPage() {
  return (
    <AppShell
      title="Legal Documents & OCR"
      subtitle="Document upload and OCR pipeline status"
    >
      <div className="space-y-6">
        {/* Honest Backend Implementation Status Banner */}
        <div
          role="status"
          className="flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-[#172B3A]"
        >
          <Info className="mt-0.5 h-5 w-5 shrink-0 text-[#D97706]" />
          <div>
            <p className="font-semibold text-[#142B42]">
              Document Upload &amp; OCR API Not Yet Implemented
            </p>
            <p className="mt-1 leading-relaxed text-[#64748B]">
              The FastAPI backend currently exposes authentication, formal cases
              (<span className="font-mono">/complaints</span>), Complaint AI chat
              (<span className="font-mono">/complaints/chat</span>), and
              Constitution AI (<span className="font-mono">/constitution/*</span>),
              but does not yet expose{" "}
              <span className="font-mono">/api/v1/documents</span> upload or
              OCR extraction routes. Demonstration documents are not shown as
              uploaded user records.
            </p>
          </div>
        </div>

        {/* Security boundary note */}
        <div className="flex items-start gap-3 rounded-2xl border border-[#E2E8F0] bg-white p-4 text-xs text-[#172B3A] shadow-2xs">
          <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-[#16A34A]" />
          <div>
            <p className="font-semibold text-[#142B42]">
              Privacy Architecture Guarantee
            </p>
            <p className="mt-0.5 leading-relaxed text-[#64748B]">
              Confidential user uploads are strictly prohibited from being
              indexed into the public Constitution vector corpus in ChromaDB.
              When the encrypted PostgreSQL/storage document pipeline is added
              in a future phase, files will remain isolated per authenticated
              user.
            </p>
          </div>
        </div>

        <EmptyState
          icon={<FileText className="h-6 w-6" />}
          title="No document upload endpoint connected yet"
          description="To get structured legal intake and citation grounding today, enter the dates, facts, and key text from your documents directly inside the Legal Complaint Assistant."
          action={
            <Link
              href="/complaint"
              className="inline-flex items-center gap-2 rounded-xl bg-[#142B42] px-4 py-2 text-xs font-semibold text-white hover:bg-[#203C56]"
            >
              <MessageSquareText className="h-4 w-4" />
              <span>Describe Facts in Complaint Assistant</span>
            </Link>
          }
        />

        <DisclaimerBanner compact />
      </div>
    </AppShell>
  );
}
