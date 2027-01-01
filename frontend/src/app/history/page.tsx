"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Search,
  MessageSquareText,
  BookOpen,
  Sparkles,
  Trash2,
  Clock,
  ArrowRight,
  RefreshCw,
  AlertCircle,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { EmptyState } from "@/components/common/EmptyState";
import { LoadingIndicator } from "@/components/common/LoadingIndicator";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { useAuth } from "@/context/AuthContext";
import { complaintService } from "@/services/complaintService";
import { constitutionService } from "@/services/constitutionService";
import { legalAnswerService } from "@/services/legalAnswerService";
import { ConversationSummary, SupportedLanguage } from "@/types";

export default function HistoryPage() {
  const { isAuthenticated, isLoading: authLoading } = useAuth();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [moduleFilter, setModuleFilter] = useState<
    "All" | "assistant" | "complaint" | "constitution"
  >("All");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError(null);
    const [assistantRes, complaintRes, constitutionRes] = await Promise.all([
      legalAnswerService.listConversations("assistant", 100, 0),
      complaintService.listConversations(),
      constitutionService.listConversations(),
    ]);

    const errors: string[] = [];
    const combined: ConversationSummary[] = [];

    if (assistantRes.ok && assistantRes.data) {
      combined.push(
        ...assistantRes.data.items.map((c) => ({
          id: c.id,
          title: c.title,
          module: "assistant" as const,
          language: c.language as SupportedLanguage,
          updatedAt: c.updatedAt,
          createdAt: c.createdAt,
          preview: `${c.messageCount} persisted message(s)`,
          messageCount: c.messageCount,
        }))
      );
    } else if (assistantRes.error) {
      errors.push(assistantRes.error.message);
    }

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

  const handleDeleteConversation = async (id: string) => {
    const res = await legalAnswerService.deleteConversation(id);
    if (res.ok) {
      setConversations((prev) => prev.filter((c) => c.id !== id));
      setConfirmDeleteId(null);
    } else {
      setError(res.error?.message || "Failed to delete conversation.");
      setConfirmDeleteId(null);
    }
  };

  useEffect(() => {
    if (authLoading || !isAuthenticated) return;
    let active = true;
    const fetchInitial = async () => {
      const [assistantRes, complaintRes, constitutionRes] = await Promise.all([
        legalAnswerService.listConversations("assistant", 100, 0),
        complaintService.listConversations(),
        constitutionService.listConversations(),
      ]);
      if (!active) return;

      const errors: string[] = [];
      const combined: ConversationSummary[] = [];

      if (assistantRes.ok && assistantRes.data) {
        combined.push(
          ...assistantRes.data.items.map((c) => ({
            id: c.id,
            title: c.title,
            module: "assistant" as const,
            language: c.language as SupportedLanguage,
            updatedAt: c.updatedAt,
            createdAt: c.createdAt,
            preview: `${c.messageCount} persisted message(s)`,
            messageCount: c.messageCount,
          }))
        );
      } else if (assistantRes.error) {
        errors.push(assistantRes.error.message);
      }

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
        <div className="flex flex-col gap-3 rounded-xl border border-[#E2E8F0] bg-white p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search conversations by title or topic..."
              className="w-full rounded-lg border border-[#E2E8F0] bg-[#FAF8F2] py-2 pl-9 pr-3 text-sm text-[#172B3A] placeholder:text-[#64748B] focus:border-[#142B42] focus:bg-white focus:outline-none"
            />
          </div>

          <div className="flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#FAF8F2] p-1 text-xs font-medium">
            {(
              [
                { value: "All", label: "All Sessions" },
                { value: "assistant", label: "Legal Assistant" },
                { value: "complaint", label: "Complaint AI" },
                { value: "constitution", label: "Constitution AI" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.value}
                type="button"
                onClick={() => setModuleFilter(tab.value)}
                className={`rounded-lg px-3 py-1.5 transition-colors ${moduleFilter === tab.value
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
                conv.module === "assistant"
                  ? `/assistant?conversation=${conv.id}`
                  : conv.module === "constitution"
                    ? `/constitution?conversationId=${conv.id}`
                    : `/complaint?conversationId=${conv.id}`;

              return (
                <div
                  key={conv.id}
                  className="flex flex-col justify-between gap-4 rounded-xl border border-[#E2E8F0] bg-white p-5 transition-colors hover:border-[#B79A60] sm:flex-row sm:items-center"
                >
                  <div className="flex min-w-0 items-start gap-3.5">
                    <div
                      className={`mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-[#E7E2D6] ${conv.module === "assistant"
                          ? "bg-[#142B42] text-[#D4BE90]"
                          : conv.module === "constitution"
                            ? "bg-[#FAF8F2] text-[#8C7042]"
                            : "bg-[#F7F9FC] text-[#142B42]"
                        }`}
                    >
                      {conv.module === "assistant" ? (
                        <Sparkles className="h-5 w-5" />
                      ) : conv.module === "constitution" ? (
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
                          {conv.module === "assistant"
                            ? "Legal Assistant"
                            : conv.module === "constitution"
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
                    {confirmDeleteId === conv.id ? (
                      <div className="flex items-center gap-1.5 text-xs">
                        <button
                          type="button"
                          onClick={() => void handleDeleteConversation(conv.id)}
                          className="rounded-lg bg-[#DC2626] px-2.5 py-1.5 font-semibold text-white hover:bg-[#B91C1C]"
                        >
                          Confirm Delete
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          className="rounded-lg border border-[#CBD5E1] bg-white px-2.5 py-1.5 font-medium text-[#334155]"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(conv.id)}
                        aria-label={`Delete ${conv.title}`}
                        className="inline-flex items-center gap-1 rounded-xl border border-[#E2E8F0] bg-white px-3 py-2 text-xs font-medium text-[#64748B] hover:border-[#FECACA] hover:bg-[#FEF2F2] hover:text-[#991B1B]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        <span>Delete</span>
                      </button>
                    )}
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

        <DisclaimerBanner compact />
      </div>
    </AppShell>
  );
}
