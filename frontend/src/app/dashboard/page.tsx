"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  MessageSquareText,
  BookOpen,
  Briefcase,
  FileText,
  Clock,
  ArrowRight,
  Plus,
  Info,
  AlertCircle,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { DashboardCard } from "@/components/dashboard/DashboardCard";
import { CaseStatusBadge } from "@/components/common/StatusBadge";
import { BackendStatusBanner } from "@/components/common/BackendStatusBanner";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { LoadingIndicator } from "@/components/common/LoadingIndicator";
import { useAuth } from "@/context/AuthContext";
import { apiClient } from "@/services/api";
import { caseService } from "@/services/caseService";
import { complaintService } from "@/services/complaintService";
import { constitutionService } from "@/services/constitutionService";
import { ConversationSummary, LegalCase } from "@/types";

export default function DashboardPage() {
  const { user, isAuthenticated, isLoading: authLoading } = useAuth();
  const [backendStatus, setBackendStatus] = useState<
    "checking" | "connected" | "error"
  >("checking");
  const [backendMessage, setBackendMessage] = useState<string | undefined>();
  const [cases, setCases] = useState<LegalCase[]>([]);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loadingData, setLoadingData] = useState(true);
  const [dataError, setDataError] = useState<string | null>(null);

  const checkHealth = useCallback(async () => {
    setBackendStatus("checking");
    const res = await apiClient.healthCheck();
    if (res.ok) {
      setBackendStatus("connected");
      setBackendMessage(
        "FastAPI backend reachable. Authenticated persistence and Constitution v2 BM25 RAG active."
      );
    } else {
      setBackendStatus("error");
      setBackendMessage(
        res.error?.message ||
          "Cannot reach the FastAPI health endpoint. Verify the backend server is running and reachable."
      );
    }
  }, []);

  useEffect(() => {
    let active = true;
    const runHealthCheck = async () => {
      const res = await apiClient.healthCheck();
      if (!active) return;
      if (res.ok) {
        setBackendStatus("connected");
        setBackendMessage(
          "FastAPI backend reachable. Authenticated persistence and Constitution v2 BM25 RAG active."
        );
      } else {
        setBackendStatus("error");
        setBackendMessage(
          res.error?.message ||
            "Cannot reach the FastAPI health endpoint. Verify the backend server on port 8000."
        );
      }
    };
    void runHealthCheck();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (authLoading || !isAuthenticated) return;
    let active = true;
    const fetchInitialData = async () => {
      const [caseRes, complaintConvRes, constitutionConvRes] = await Promise.all([
        caseService.listCases(),
        complaintService.listConversations(),
        constitutionService.listConversations(),
      ]);
      if (!active) return;

      const errors: string[] = [];
      if (caseRes.ok && caseRes.data) {
        setCases(caseRes.data);
      } else if (caseRes.error) {
        errors.push(caseRes.error.message);
      }

      const mergedConvs: ConversationSummary[] = [];
      if (complaintConvRes.ok && complaintConvRes.data) {
        mergedConvs.push(...complaintConvRes.data);
      } else if (complaintConvRes.error) {
        errors.push(complaintConvRes.error.message);
      }

      if (constitutionConvRes.ok && constitutionConvRes.data) {
        mergedConvs.push(...constitutionConvRes.data);
      } else if (constitutionConvRes.error) {
        errors.push(constitutionConvRes.error.message);
      }

      setConversations(mergedConvs);
      setDataError(errors.length > 0 ? errors[0] : null);
      setLoadingData(false);
    };
    void fetchInitialData();
    return () => {
      active = false;
    };
  }, [authLoading, isAuthenticated]);

  const complaintCount = conversations.filter(
    (c) => c.module === "complaint"
  ).length;
  const constitutionCount = conversations.filter(
    (c) => c.module === "constitution"
  ).length;

  return (
    <AppShell
      title="Legal Workspace Dashboard"
      subtitle={
        user
          ? `Signed in as ${user.fullName} — Quick access to Complaint Assistant, Constitution Tutor, and saved records`
          : "Quick access to Complaint Assistant, Constitution Tutor, and saved records"
      }
      headerActions={
        <Link
          href="/complaint"
          className="inline-flex items-center gap-1.5 rounded-lg bg-[#142B42] px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#203C56]"
        >
          <Plus className="h-3.5 w-3.5" />
          <span>New Legal Query</span>
        </Link>
      }
    >
      <div className="space-y-6">
        <BackendStatusBanner
          status={backendStatus}
          message={backendMessage}
          retrying={backendStatus === "checking"}
          onRetry={() => void checkHealth()}
        />

        {dataError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3.5 text-xs text-red-800"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
            <span>{dataError}</span>
          </div>
        )}

        {/* Summary Metrics Row */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <DashboardCard
            title="Saved Cases"
            value={loadingData ? "—" : String(cases.length)}
            subtitle="Persisted in PostgreSQL"
            icon={<Briefcase className="h-4 w-4" />}
          />
          <DashboardCard
            title="Complaint Chats"
            value={loadingData ? "—" : String(complaintCount)}
            subtitle="AI intake sessions"
            icon={<MessageSquareText className="h-4 w-4" />}
          />
          <DashboardCard
            title="Constitution Studies"
            value={loadingData ? "—" : String(constitutionCount)}
            subtitle="801-chunk BM25 RAG"
            icon={<BookOpen className="h-4 w-4" />}
          />
          <DashboardCard
            title="Documents & OCR"
            value="API Ready"
            subtitle="Backend M2-04 built; UI upload pending"
            icon={<FileText className="h-4 w-4" />}
          />
        </div>

        {/* Two Core Module Launchers */}
        <div className="grid gap-5 lg:grid-cols-2">
          <div className="flex flex-col justify-between rounded-xl border border-[#E2E8F0] bg-white p-6">
            <div>
              <div className="flex items-center justify-between gap-2">
                <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-[#B79A60]/35 bg-[#142B42] text-[#F7F5EF]">
                  <MessageSquareText className="h-5 w-5" />
                </div>
                <span className="rounded border border-[#E7E2D6] bg-[#FAF8F2] px-2.5 py-0.5 text-[11px] font-semibold text-[#203C56]">
                  Module A
                </span>
              </div>
              <h2 className="constitution-serif mt-4 text-lg font-bold text-[#142B42]">
                AI Legal Complaint Assistant
              </h2>
              <p className="mt-1.5 text-sm leading-relaxed text-[#64748B]">
                Describe an incident or dispute in plain language. Receive
                structured fact extraction, emergency 112 safeguards, and
                honest scope limitations grounded in indexed sources.
              </p>
            </div>
            <div className="mt-5 flex flex-wrap gap-3">
              <Link
                href="/complaint"
                className="inline-flex items-center gap-2 rounded-lg bg-[#142B42] px-4 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-[#203C56]"
              >
                <span>Open Complaint Assistant</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
              <Link
                href="/cases"
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#DFD8C8] bg-[#FAF8F2] px-4 py-2.5 text-xs font-semibold text-[#142B42] hover:border-[#B79A60]"
              >
                Manage Cases ({cases.length})
              </Link>
            </div>
          </div>

          <div className="flex flex-col justify-between rounded-xl border border-[#E2E8F0] bg-white p-6">
            <div>
              <div className="flex items-center justify-between gap-2">
                <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-[#B79A60]/35 bg-[#203C56] text-[#F7F5EF]">
                  <BookOpen className="h-5 w-5" />
                </div>
                <span className="rounded border border-[#E7E2D6] bg-[#FAF8F2] px-2.5 py-0.5 text-[11px] font-semibold text-[#8C7042]">
                  Module B
                </span>
              </div>
              <h2 className="constitution-serif mt-4 text-lg font-bold text-[#142B42]">
                Indian Constitution AI Tutor
              </h2>
              <p className="mt-1.5 text-sm leading-relaxed text-[#64748B]">
                Search and explore Articles of the Constitution of India with
                verbatim constitutional text separated clearly from plain-language
                explanations and source citations.
              </p>
            </div>
            <div className="mt-5 flex flex-wrap gap-3">
              <Link
                href="/constitution"
                className="inline-flex items-center gap-2 rounded-lg bg-[#142B42] px-4 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-[#203C56]"
              >
                <span>Explore Constitution</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
              <Link
                href="/history"
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#DFD8C8] bg-[#FAF8F2] px-4 py-2.5 text-xs font-semibold text-[#142B42] hover:border-[#B79A60]"
              >
                View Study History
              </Link>
            </div>
          </div>
        </div>

        {/* Bottom Grid: Recent Cases + Recent Conversations */}
        {loadingData ? (
          <div className="flex justify-center rounded-xl border border-[#E2E8F0] bg-white p-8">
            <LoadingIndicator label="Loading your workspace records..." />
          </div>
        ) : (
          <div className="grid gap-6 lg:grid-cols-5">
            {/* Recent Cases */}
            <section className="rounded-xl border border-[#E2E8F0] bg-white p-5 lg:col-span-3">
              <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3.5">
                <h3 className="text-sm font-semibold text-[#142B42]">
                  Recent Cases
                </h3>
                <Link
                  href="/cases"
                  className="text-xs font-semibold text-[#203C56] hover:text-[#8C7042] hover:underline"
                >
                  View all →
                </Link>
              </div>
              {cases.length === 0 ? (
                <p className="mt-4 rounded-lg border border-dashed border-[#E2E8F0] p-4 text-xs text-[#64748B]">
                  No formal cases created yet. Create a case record under{" "}
                  <Link href="/cases" className="font-semibold text-[#142B42] underline">
                    My Cases
                  </Link>{" "}
                  or start an AI Legal Complaint conversation.
                </p>
              ) : (
                <div className="mt-3 divide-y divide-[#E2E8F0]">
                  {cases.slice(0, 5).map((item) => (
                    <Link
                      key={item.id}
                      href={`/cases/${item.id}`}
                      className="flex flex-col gap-2 py-3.5 transition-colors hover:bg-[#FAF8F2] sm:flex-row sm:items-center sm:justify-between sm:rounded-lg sm:px-2"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-[#172B3A]">
                          {item.title}
                        </p>
                        <p className="mt-0.5 text-xs text-[#64748B]">
                          {item.category} · Updated {item.updatedAt}
                        </p>
                      </div>
                      <CaseStatusBadge status={item.status} />
                    </Link>
                  ))}
                </div>
              )}
            </section>

            {/* Recent Conversations */}
            <section className="rounded-xl border border-[#E2E8F0] bg-white p-5 lg:col-span-2">
              <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3.5">
                <h3 className="text-sm font-semibold text-[#142B42]">
                  Recent Conversations
                </h3>
                <Link
                  href="/history"
                  className="text-xs font-semibold text-[#203C56] hover:text-[#8C7042] hover:underline"
                >
                  Full history →
                </Link>
              </div>
              {conversations.length === 0 ? (
                <p className="mt-4 rounded-lg border border-dashed border-[#E2E8F0] p-4 text-xs text-[#64748B]">
                  No conversations recorded yet. Ask a Constitution question or
                  start a complaint intake session.
                </p>
              ) : (
                <div className="mt-3 space-y-2.5">
                  {conversations.slice(0, 5).map((conv) => (
                    <Link
                      key={conv.id}
                      href={
                        conv.module === "constitution"
                          ? `/constitution?conversationId=${conv.id}`
                          : `/complaint?conversationId=${conv.id}`
                      }
                      className="block rounded-lg border border-[#E2E8F0] bg-[#FAF8F2] p-3 transition-colors hover:border-[#B79A60]"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-xs font-semibold text-[#142B42]">
                          {conv.title}
                        </span>
                        <span className="shrink-0 rounded border border-[#E7E2D6] bg-white px-1.5 py-0.5 text-[10px] font-medium text-[#203C56]">
                          {conv.module === "constitution"
                            ? "Constitution"
                            : "Complaint"}
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-2 text-xs text-[#64748B]">
                        {conv.preview || "Open conversation thread"}
                      </p>
                      <span className="mt-1.5 inline-flex items-center gap-1 text-[10px] text-[#64748B]">
                        <Clock className="h-3 w-3" />
                        {conv.updatedAt}
                      </span>
                    </Link>
                  ))}
                </div>
              )}
            </section>
          </div>
        )}

        {/* Document Endpoint Availability Disclosure */}
        <section className="flex items-start gap-3 rounded-xl border border-[#DFD8C8] bg-[#FAF8F2] p-4 text-xs text-[#64748B]">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#8C7042]" />
          <div>
            <p className="font-semibold text-[#142B42]">
              Document Upload UI Not Yet Connected
            </p>
            <p className="mt-0.5 leading-relaxed">
              The FastAPI <span className="font-mono">/api/v1/documents</span>{" "}
              backend API (M2-04) is implemented with AES-256-GCM encryption and
              sandboxed OCR support, but the frontend upload workflow is not yet
              wired to this page. Include critical dates, facts, and text
              directly in your complaint messages for now.
            </p>
          </div>
        </section>

        <DisclaimerBanner />
      </div>
    </AppShell>
  );
}
