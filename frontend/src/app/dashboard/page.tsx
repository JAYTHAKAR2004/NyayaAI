"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Briefcase,
  Activity,
  FileText,
  MessageSquare,
  MessageSquareText,
  BookOpen,
  ArrowRight,
  Clock,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { DashboardCard } from "@/components/dashboard/DashboardCard";
import { CaseStatusBadge, DemoBadge } from "@/components/common/StatusBadge";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { BackendStatusBanner } from "@/components/common/BackendStatusBanner";
import {
  DEMO_CASES,
  DEMO_CONVERSATIONS,
  DEMO_DOCUMENTS,
} from "@/data/demoData";
import { apiClient } from "@/services/api";

export default function DashboardPage() {
  const [conversationFilter, setConversationFilter] = useState<
    "all" | "complaint" | "constitution"
  >("all");
  const [checkingBackend, setCheckingBackend] = useState(false);
  const [backendStatusMsg, setBackendStatusMsg] = useState<string | undefined>(
    undefined
  );

  const activeCasesCount = DEMO_CASES.filter(
    (c) => c.status === "Active" || c.status === "Information Required"
  ).length;

  const filteredConversations = DEMO_CONVERSATIONS.filter((conv) =>
    conversationFilter === "all" ? true : conv.module === conversationFilter
  );

  const handleCheckBackend = async () => {
    setCheckingBackend(true);
    const res = await apiClient.healthCheck();
    setCheckingBackend(false);
    if (res.ok) {
      setBackendStatusMsg("Connected to NyayaAI FastAPI backend.");
    } else {
      setBackendStatusMsg(res.error?.message);
    }
  };

  return (
    <AppShell
      title="Overview"
      subtitle="Your legal assistance workspace and constitutional study hub"
    >
      <div className="space-y-6">
        {/* Welcome Header */}
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="text-2xl font-bold tracking-tight text-[#142B42]">
                Welcome to NyayaAI
              </h1>
              <DemoBadge label="Demonstration Workspace" />
            </div>
            <p className="mt-1 text-sm text-[#64748B]">
              Manage your legal matters, documents, and constitutional research
              from one place. Sample records below are clearly marked as
              demonstration data.
            </p>
          </div>
          <div className="flex flex-wrap gap-2.5">
            <Link
              href="/complaint"
              className="inline-flex items-center gap-2 rounded-xl bg-[#142B42] px-4 py-2.5 text-sm font-medium text-white shadow-sm transition-colors hover:bg-[#203C56]"
            >
              <MessageSquareText className="h-4 w-4" />
              <span>New Complaint</span>
            </Link>
            <Link
              href="/constitution"
              className="inline-flex items-center gap-2 rounded-xl border border-[#E2E8F0] bg-white px-4 py-2.5 text-sm font-medium text-[#142B42] transition-colors hover:bg-[#F7F9FC]"
            >
              <BookOpen className="h-4 w-4 text-[#2563EB]" />
              <span>Ask Constitution AI</span>
            </Link>
          </div>
        </div>

        <BackendStatusBanner
          message={backendStatusMsg}
          onRetry={handleCheckBackend}
          retrying={checkingBackend}
        />

        {/* Summary Cards */}
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <DashboardCard
            title="Total Cases"
            value={DEMO_CASES.length}
            subtitle="Sample demonstration records"
            icon={<Briefcase className="h-5 w-5" />}
            href="/cases"
          />
          <DashboardCard
            title="Active Cases"
            value={activeCasesCount}
            subtitle="Active or awaiting details"
            icon={<Activity className="h-5 w-5" />}
            href="/cases"
            accentClass="bg-blue-50 text-[#2563EB]"
          />
          <DashboardCard
            title="Saved Documents"
            value={DEMO_DOCUMENTS.length}
            subtitle="Awaiting backend OCR"
            icon={<FileText className="h-5 w-5" />}
            href="/documents"
            accentClass="bg-amber-50 text-[#D97706]"
          />
          <DashboardCard
            title="Conversations"
            value={DEMO_CONVERSATIONS.length}
            subtitle="Complaint & Constitution chats"
            icon={<MessageSquare className="h-5 w-5" />}
            href="/history"
            accentClass="bg-emerald-50 text-[#16A34A]"
          />
        </div>

        {/* Quick Access to Both Distinct AI Modules */}
        <div className="grid gap-5 md:grid-cols-2">
          <div className="flex flex-col justify-between rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-2xs">
            <div>
              <div className="flex items-center justify-between">
                <span className="rounded-md bg-blue-50 px-2.5 py-1 text-xs font-semibold text-[#2563EB]">
                  Module 1 · Complaint Assistant
                </span>
                <MessageSquareText className="h-5 w-5 text-[#2563EB]" />
              </div>
              <h2 className="mt-4 text-lg font-semibold text-[#142B42]">
                AI Legal Complaint Assistant
              </h2>
              <p className="mt-1.5 text-sm leading-relaxed text-[#64748B]">
                Describe a legal dispute, cybercrime, property issue, or
                harassment concern. Organize facts, review evidence checklists,
                and prepare drafts for advocate review.
              </p>
            </div>
            <div className="mt-5">
              <Link
                href="/complaint"
                className="inline-flex items-center gap-2 rounded-xl bg-[#2563EB] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#1D4ED8]"
              >
                <span>Open Complaint Assistant</span>
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </div>

          <div className="flex flex-col justify-between rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-2xs">
            <div>
              <div className="flex items-center justify-between">
                <span className="rounded-md bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-[#16A34A]">
                  Module 2 · Constitutional Study
                </span>
                <BookOpen className="h-5 w-5 text-[#16A34A]" />
              </div>
              <h2 className="mt-4 text-lg font-semibold text-[#142B42]">
                Indian Constitution AI Tutor
              </h2>
              <p className="mt-1.5 text-sm leading-relaxed text-[#64748B]">
                Study Articles of the Constitution of India with clear
                separation between verbatim constitutional text, plain-language
                explanations, and judicial interpretations.
              </p>
            </div>
            <div className="mt-5">
              <Link
                href="/constitution"
                className="inline-flex items-center gap-2 rounded-xl bg-[#142B42] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#203C56]"
              >
                <span>Open Constitution AI</span>
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </div>
        </div>

        {/* Recent Cases & Recent Conversations */}
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Recent Cases */}
          <section className="rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-2xs lg:col-span-7">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <h2 className="text-base font-semibold text-[#142B42]">
                  Recent Cases
                </h2>
                <DemoBadge />
              </div>
              <Link
                href="/cases"
                className="text-xs font-semibold text-[#2563EB] hover:underline"
              >
                View all cases
              </Link>
            </div>

            <div className="mt-4 divide-y divide-[#E2E8F0]">
              {DEMO_CASES.slice(0, 4).map((item) => (
                <Link
                  key={item.id}
                  href={`/cases/${item.id}`}
                  className="flex flex-col gap-2 py-3.5 transition-colors hover:bg-[#F7F9FC]/70 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-[#172B3A]">
                      {item.title}
                    </p>
                    <p className="mt-0.5 text-xs text-[#64748B]">
                      {item.category} · Updated {item.updatedAt}
                    </p>
                  </div>
                  <div className="shrink-0">
                    <CaseStatusBadge status={item.status} />
                  </div>
                </Link>
              ))}
            </div>
          </section>

          {/* Recent Conversations */}
          <section className="rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-2xs lg:col-span-5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <h2 className="text-base font-semibold text-[#142B42]">
                  Recent Conversations
                </h2>
                <DemoBadge />
              </div>
              <Link
                href="/history"
                className="text-xs font-semibold text-[#2563EB] hover:underline"
              >
                All history
              </Link>
            </div>

            {/* Filter tabs */}
            <div className="mt-3 flex gap-1.5">
              {(["all", "complaint", "constitution"] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  onClick={() => setConversationFilter(tab)}
                  className={`rounded-lg px-2.5 py-1 text-xs font-medium capitalize transition-colors ${
                    conversationFilter === tab
                      ? "bg-[#142B42] text-white"
                      : "bg-[#F7F9FC] text-[#64748B] hover:text-[#172B3A]"
                  }`}
                >
                  {tab === "all" ? "All" : tab === "complaint" ? "Complaint" : "Constitution"}
                </button>
              ))}
            </div>

            <div className="mt-4 space-y-3">
              {filteredConversations.map((conv) => (
                <Link
                  key={conv.id}
                  href={conv.module === "complaint" ? "/complaint" : "/constitution"}
                  className="block rounded-xl border border-[#E2E8F0] p-3.5 transition-colors hover:border-[#2563EB]/40 hover:bg-[#F7F9FC]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                        conv.module === "complaint"
                          ? "bg-blue-50 text-[#2563EB]"
                          : "bg-emerald-50 text-[#16A34A]"
                      }`}
                    >
                      {conv.module === "complaint" ? "Complaint AI" : "Constitution AI"}
                    </span>
                    <span className="inline-flex items-center gap-1 text-[11px] text-[#64748B]">
                      <Clock className="h-3 w-3" />
                      {conv.updatedAt}
                    </span>
                  </div>
                  <p className="mt-2 truncate text-sm font-medium text-[#172B3A]">
                    {conv.title}
                  </p>
                  <p className="mt-0.5 truncate text-xs text-[#64748B]">
                    {conv.preview}
                  </p>
                </Link>
              ))}
            </div>
          </section>
        </div>

        <DisclaimerBanner />
      </div>
    </AppShell>
  );
}

