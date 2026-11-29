"use client";

import { Suspense, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  Calendar,
  MapPin,
  Users,
  FileCheck,
  AlertCircle,
  MessageSquareText,
  Trash2,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CaseStatusBadge, DemoBadge } from "@/components/common/StatusBadge";
import { EmptyState } from "@/components/common/EmptyState";
import { ConfirmationModal } from "@/components/common/ConfirmationModal";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { LoadingIndicator } from "@/components/common/LoadingIndicator";
import { DEMO_CASES } from "@/data/demoData";

function CaseDetailsContent() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [showDeleteModal, setShowDeleteModal] = useState(false);

  const legalCase = DEMO_CASES.find((c) => c.id === params?.id);

  if (!legalCase) {
    return (
      <AppShell title="Case Details">
        <EmptyState
          icon={<AlertCircle className="h-6 w-6" />}
          title="Case not found"
          description="This case ID was not found in the current workspace. Live case persistence will load from the FastAPI backend once connected."
          action={
            <Link
              href="/cases"
              className="rounded-xl bg-[#142B42] px-4 py-2 text-xs font-semibold text-white hover:bg-[#203C56]"
            >
              Back to My Cases
            </Link>
          }
        />
      </AppShell>
    );
  }

  return (
    <AppShell
      title={legalCase.title}
      subtitle={`${legalCase.category} · ${legalCase.location}`}
    >
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link
            href="/cases"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#64748B] hover:text-[#142B42]"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to My Cases
          </Link>

          <div className="flex items-center gap-2">
            <Link
              href="/complaint"
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#2563EB] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
            >
              <MessageSquareText className="h-3.5 w-3.5" />
              <span>Continue in Assistant</span>
            </Link>
            <button
              type="button"
              onClick={() => setShowDeleteModal(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-white px-3.5 py-2 text-xs font-semibold text-red-600 hover:bg-red-50"
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>Delete Case</span>
            </button>
          </div>
        </div>

        {/* Summary Card */}
        <div className="rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-2xs">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <CaseStatusBadge status={legalCase.status} />
                <DemoBadge label="Demonstration Record" />
              </div>
              <h1 className="mt-3 text-xl font-bold text-[#142B42]">
                {legalCase.title}
              </h1>
              <p className="mt-2 max-w-3xl text-sm leading-relaxed text-[#64748B]">
                {legalCase.summary}
              </p>
            </div>
          </div>

          <div className="mt-6 grid gap-4 border-t border-[#E2E8F0] pt-5 sm:grid-cols-3">
            <div className="flex items-start gap-2.5">
              <Calendar className="mt-0.5 h-4 w-4 text-[#64748B]" />
              <div>
                <p className="text-xs text-[#64748B]">Incident Date</p>
                <p className="text-sm font-semibold text-[#172B3A]">
                  {legalCase.incidentDate}
                </p>
              </div>
            </div>
            <div className="flex items-start gap-2.5">
              <MapPin className="mt-0.5 h-4 w-4 text-[#64748B]" />
              <div>
                <p className="text-xs text-[#64748B]">Location</p>
                <p className="text-sm font-semibold text-[#172B3A]">
                  {legalCase.location}
                </p>
              </div>
            </div>
            <div className="flex items-start gap-2.5">
              <Users className="mt-0.5 h-4 w-4 text-[#64748B]" />
              <div>
                <p className="text-xs text-[#64748B]">Parties Involved</p>
                <p className="text-sm font-semibold text-[#172B3A]">
                  {legalCase.partiesInvolved.join(", ")}
                </p>
              </div>
            </div>
          </div>
        </div>

        {/* Facts & Missing Information */}
        <div className="grid gap-6 md:grid-cols-2">
          <section className="rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-2xs">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-[#142B42]">
              <FileCheck className="h-4 w-4 text-[#16A34A]" />
              Extracted Facts
            </h2>
            <ul className="mt-4 space-y-2.5 text-sm text-[#172B3A]">
              {legalCase.extractedFacts.map((fact, idx) => (
                <li key={idx} className="flex items-start gap-2.5">
                  <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[#16A34A]" />
                  <span>{fact}</span>
                </li>
              ))}
            </ul>
          </section>

          <section className="rounded-2xl border border-amber-200/80 bg-amber-50/40 p-6">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-[#D97706]">
              <AlertCircle className="h-4 w-4" />
              Missing Information
            </h2>
            {legalCase.missingInformation.length === 0 ? (
              <p className="mt-4 text-sm text-[#64748B]">
                No missing information items flagged.
              </p>
            ) : (
              <ul className="mt-4 space-y-2.5 text-sm text-[#172B3A]">
                {legalCase.missingInformation.map((item, idx) => (
                  <li key={idx} className="flex items-start gap-2.5">
                    <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[#D97706]" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        <DisclaimerBanner />

        <ConfirmationModal
          isOpen={showDeleteModal}
          title="Delete this case?"
          description="This will remove the case record and linked intake notes. When connected to the FastAPI backend, deletion permanently purges associated data."
          confirmLabel="Delete Case"
          onConfirm={() => {
            setShowDeleteModal(false);
            router.push("/cases");
          }}
          onCancel={() => setShowDeleteModal(false)}
        />
      </div>
    </AppShell>
  );
}

export default function CaseDetailsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[#F7F9FC]">
          <LoadingIndicator label="Loading case details..." />
        </div>
      }
    >
      <CaseDetailsContent />
    </Suspense>
  );
}

