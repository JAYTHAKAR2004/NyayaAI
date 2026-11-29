"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Search,
  MessageSquareText,
  BookOpen,
  Clock,
  Trash2,
  History,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { DemoBadge } from "@/components/common/StatusBadge";
import { EmptyState } from "@/components/common/EmptyState";
import { ConfirmationModal } from "@/components/common/ConfirmationModal";
import { DEMO_CONVERSATIONS } from "@/data/demoData";
import { ConversationSummary } from "@/types";

export default function ChatHistoryPage() {
  const [conversations, setConversations] =
    useState<ConversationSummary[]>(DEMO_CONVERSATIONS);
  const [search, setSearch] = useState("");
  const [moduleFilter, setModuleFilter] = useState<
    "all" | "complaint" | "constitution"
  >("all");
  const [deleteId, setDeleteId] = useState<string | null>(null);

  const filtered = conversations.filter((conv) => {
    const matchesModule =
      moduleFilter === "all" || conv.module === moduleFilter;
    const matchesQuery =
      !search.trim() ||
      conv.title.toLowerCase().includes(search.toLowerCase()) ||
      conv.preview.toLowerCase().includes(search.toLowerCase());
    return matchesModule && matchesQuery;
  });

  return (
    <AppShell
      title="Chat History"
      subtitle="Review previous Complaint Assistant and Constitution AI conversations"
    >
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-bold text-[#142B42]">Chat History</h1>
              <DemoBadge label="Demonstration History" />
            </div>
            <p className="mt-1 text-sm text-[#64748B]">
              Conversations from Module 1 (Complaint Assistant) and Module 2
              (Constitution AI) are clearly separated.
            </p>
          </div>
        </div>

        {/* Search & Module Filter */}
        <div className="flex flex-col gap-3 rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-2xs sm:flex-row sm:items-center sm:justify-between">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search conversations..."
              className="w-full rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] py-2 pl-9 pr-3 text-sm text-[#172B3A] placeholder:text-[#64748B] focus:border-[#2563EB] focus:bg-white focus:outline-none"
            />
          </div>

          <div className="flex gap-1.5">
            {(["all", "complaint", "constitution"] as const).map((mod) => (
              <button
                key={mod}
                type="button"
                onClick={() => setModuleFilter(mod)}
                className={`rounded-xl px-3 py-2 text-xs font-semibold capitalize transition-colors ${
                  moduleFilter === mod
                    ? "bg-[#142B42] text-white"
                    : "bg-[#F7F9FC] text-[#64748B] hover:text-[#172B3A]"
                }`}
              >
                {mod === "all"
                  ? "All Modules"
                  : mod === "complaint"
                    ? "Complaint Assistant"
                    : "Constitution AI"}
              </button>
            ))}
          </div>
        </div>

        {/* List */}
        {filtered.length === 0 ? (
          <EmptyState
            icon={<History className="h-6 w-6" />}
            title="No conversations found"
            description="Try a different search term or start a new conversation in either AI module."
          />
        ) : (
          <div className="space-y-3">
            {filtered.map((conv) => (
              <div
                key={conv.id}
                className="flex flex-col gap-3 rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-2xs transition-colors hover:border-slate-300 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex min-w-0 items-start gap-3">
                  <div
                    className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${
                      conv.module === "complaint"
                        ? "bg-blue-50 text-[#2563EB]"
                        : "bg-emerald-50 text-[#16A34A]"
                    }`}
                  >
                    {conv.module === "complaint" ? (
                      <MessageSquareText className="h-4 w-4" />
                    ) : (
                      <BookOpen className="h-4 w-4" />
                    )}
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                          conv.module === "complaint"
                            ? "bg-blue-50 text-[#2563EB]"
                            : "bg-emerald-50 text-[#16A34A]"
                        }`}
                      >
                        {conv.module === "complaint"
                          ? "Module 1 · Complaint"
                          : "Module 2 · Constitution"}
                      </span>
                      <span className="inline-flex items-center gap-1 text-xs text-[#64748B]">
                        <Clock className="h-3 w-3" />
                        {conv.updatedAt} · {conv.messageCount} messages
                      </span>
                    </div>
                    <p className="mt-1.5 truncate text-sm font-semibold text-[#142B42]">
                      {conv.title}
                    </p>
                    <p className="mt-0.5 truncate text-xs text-[#64748B]">
                      {conv.preview}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2 sm:shrink-0">
                  <Link
                    href={
                      conv.module === "complaint"
                        ? "/complaint"
                        : "/constitution"
                    }
                    className="rounded-xl border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-semibold text-[#142B42] hover:bg-[#F7F9FC]"
                  >
                    Open
                  </Link>
                  <button
                    type="button"
                    onClick={() => setDeleteId(conv.id)}
                    aria-label="Delete conversation"
                    className="rounded-xl border border-red-200 bg-white p-1.5 text-red-600 hover:bg-red-50"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        <ConfirmationModal
          isOpen={deleteId !== null}
          title="Delete conversation?"
          description="This will remove the conversation from your chat history."
          confirmLabel="Delete"
          onConfirm={() => {
            setConversations((prev) => prev.filter((c) => c.id !== deleteId));
            setDeleteId(null);
          }}
          onCancel={() => setDeleteId(null)}
        />
      </div>
    </AppShell>
  );
}

