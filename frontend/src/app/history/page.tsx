"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Search,
  MessageSquareText,
  BookOpen,
  Clock,
  ArrowRight,
  RefreshCw,
  AlertCircle,
  Info,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { EmptyState } from "@/components/common/EmptyState";
import { LoadingIndicator } from "@/components/common/LoadingIndicator";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { useAuth } from "@/context/AuthContext";
import { complaintService } from "@/services/complaintService";
import { constitutionService } from "@/services/constitutionService";
import { ConversationSummary } from "@/types";

export default function HistoryPage() {
  const { isAuthenticated, isLoading: authLoading } = useAuth();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [moduleFilter, setModuleFilter] = useState<
    "All" | "complaint" | "constitution"
  >("All");

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError(null);
    const [complaintRes, constitutionRes] = await Promise.all([
      complaintService.listConversations(),
      constitutionService.listConversations(),
    ]);

    const errors: string[] = [];
    const combined: ConversationSummary[] = [];

    if (complaintRes.ok && complaintRes.data) {
      combined.push(...complaintRes.data);
    } else if (complaintRes.error) {
      errors.push(complaintRes.error.message);
    }

    if (constitutionRes.ok && constitutionRes.data) {
      combined.push(...constitutionRes.data);
    } else if (constitutionRes.error) {
      errors.push(constitutionRes.error.message);
    }

    setConversations(combined);
    if (errors.length > 0) {
      setError(errors[0]);
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    if (authLoading || !isAuthenticated) return;
    let active = true;
    const fetchInitial = async () => {
      const [complaintRes, constitutionRes] = await Promise.all([
        complaintService.listConversations(),
        constitutionService.listConversations(),
      ]);
      if (!active) return;

      const errors: string[] = [];
      const combined: ConversationSummary[] = [];

      if (complaintRes.ok && complaintRes.data) {
        combined.push(...complaintRes.data);
      } else if (complaintRes.error) {
        errors.push(complaintRes.error.message);
      }

      if (constitutionRes.ok && constitutionRes.data) {
        combined.push(...constitutionRes.data);
      } else if (constitutionRes.error) {
        errors.push(constitutionRes.error.message);
      }

      setConversations(combined);
      setError(errors.length > 0 ? errors[0] : null);
      setLoading(false);
    };
    void fetchInitial();
    return () => {
      active = false;
    };
  }, [authLoading, isAuthenticated]);

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return conversations.filter((item) => {
      const matchesModule =
        moduleFilter === "All" || item.module === moduleFilter;
      const matchesQuery =
        !q ||
        item.title.toLowerCase().includes(q) ||
        item.preview.toLowerCase().includes(q);
      return matchesModule && matchesQuery;
    });
  }, [conversations, searchQuery, moduleFilter]);

  return (
    <AppShell
      title="Conversation History"
      subtitle="Past legal complaint intakes and Indian Constitution study threads stored in PostgreSQL"
      headerActions={
        <button
          type="button"
          onClick={() => void loadHistory()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-xl border border-[#E2E8F0] bg-white px-3 py-2 text-xs font-semibold text-[#142B42] hover:bg-[#F7F9FC] disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          <span>Refresh</span>
        </button>
      }
    >
      <div className="space-y-6">
        {/* Search & Module Filter */}
        <div className="flex flex-col gap-3 rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-2xs sm:flex-row sm:items-center sm:justify-between">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search conversations by title or topic..."
              className="w-full rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] py-2 pl-9 pr-3 text-sm text-[#172B3A] placeholder:text-[#64748B] focus:border-[#2563EB] focus:bg-white focus:outline-none"
            />
          </div>

          <div className="flex items-center gap-1.5 rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] p-1 text-xs font-medium">
            {(
              [
                { value: "All", label: "All Sessions" },
                { value: "complaint", label: "Complaint AI" },
                { value: "constitution", label: "Constitution AI" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.value}
                type="button"
                onClick={() => setModuleFilter(tab.value)}
                className={`rounded-lg px-3 py-1.5 transition-colors ${
                  moduleFilter === tab.value
                    ? "bg-white font-semibold text-[#142B42] shadow-2xs"
                    : "text-[#64748B] hover:text-[#172B3A]"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3.5 text-xs text-red-800"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
            <span>{error}</span>
          </div>
        )}

        {/* History List */}
        {loading ? (
          <div className="flex justify-center rounded-2xl border border-[#E2E8F0] bg-white p-10">
            <LoadingIndicator label="Loading conversation history from FastAPI..." />
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState
            icon={<Clock className="h-6 w-6" />}
            title="No conversation history found"
            description="Start a new Legal Complaint intake or Constitution study session to see persistent history here."
            action={
              <Link
                href="/complaint"
                className="rounded-xl bg-[#142B42] px-4 py-2 text-xs font-semibold text-white hover:bg-[#203C56]"
              >
                Start a Legal Conversation
              </Link>
            }
          />
        ) : (
          <div className="space-y-3">
            {filtered.map((conv) => {
              const targetHref =
                conv.module === "constitution"
                  ? `/constitution?conversationId=${conv.id}`
                  : `/complaint?conversationId=${conv.id}`;

              return (
                <div
                  key={conv.id}
                  className="flex flex-col justify-between gap-4 rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-2xs transition-colors hover:border-[#2563EB]/40 sm:flex-row sm:items-center"
                >
                  <div className="flex min-w-0 items-start gap-3.5">
                    <div
                      className={`mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
                        conv.module === "constitution"
                          ? "bg-[#203C56]/10 text-[#203C56]"
                          : "bg-blue-50 text-[#2563EB]"
                      }`}
                    >
                      {conv.module === "constitution" ? (
                        <BookOpen className="h-5 w-5" />
                      ) : (
                        <MessageSquareText className="h-5 w-5" />
                      )}
                    </div>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="truncate text-sm font-bold text-[#142B42]">
                          {conv.title}
                        </h2>
                        <span className="rounded-md border border-[#E2E8F0] bg-[#F7F9FC] px-2 py-0.5 text-[10px] font-semibold uppercase text-[#203C56]">
                          {conv.module === "constitution"
                            ? "Constitution Tutor"
                            : "Complaint Assistant"}
                        </span>
                        {conv.language && (
                          <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium uppercase text-[#64748B]">
                            {conv.language}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-[#64748B]">
                        {conv.preview || "Open thread to view full messages and citations"}
                      </p>
                      <span className="mt-1.5 inline-flex items-center gap-1 text-[11px] text-[#64748B]">
                        <Clock className="h-3 w-3" />
                        {conv.updatedAt}
                      </span>
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <Link
                      href={targetHref}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-[#142B42] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#203C56]"
                    >
                      <span>Resume</span>
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        <div className="flex items-start gap-2.5 rounded-xl border border-[#E2E8F0] bg-white p-3.5 text-xs text-[#64748B]">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#2563EB]" />
          <p>
            Individual conversation deletion endpoints are not yet exposed on
            the FastAPI backend, so conversation deletion is omitted here rather
            than simulated locally.
          </p>
        </div>

        <DisclaimerBanner compact />
      </div>
    </AppShell>
  );
}
