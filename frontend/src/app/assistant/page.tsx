"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  Check,
  Gavel,
  Globe,
  History,
  MessageSquare,
  Pencil,
  Plus,
  RotateCcw,
  Scale,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ChatInput } from "@/components/chat/ChatInput";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { AssistantAnswerMessage } from "@/components/legal-assistant/AssistantAnswerMessage";
import { ChatLoading } from "@/components/legal-assistant/ChatLoading";
import { useAuth } from "@/context/AuthContext";
import {
  LEGAL_ANSWER_MAX_CHARS,
  formatLegalAnswerError,
  legalAnswerService,
  mapGroundedAnswerResponse,
} from "@/services/legalAnswerService";
import type {
  GroundedAnswerResponseDto,
  LegalAnswerDocumentType,
  LegalAnswerLanguage,
  LegalAssistantMessage,
  PersistedMessageDto,
  RetrievalHealthStatus,
  UnifiedConversationSummary,
} from "@/types/legalAnswer";

const SUGGESTED_QUESTIONS: Array<{
  label: string;
  question: string;
  corpus: LegalAnswerDocumentType | "all";
}> = [
  {
    label: "Article 21 — Life & Liberty",
    question: "What does Article 21 of the Constitution of India protect?",
    corpus: "constitution",
  },
  {
    label: "BNS Section 103 — Murder",
    question: "What is the punishment for murder under Section 103 BNS?",
    corpus: "bns",
  },
  {
    label: "BNS Section 106(2) — Status Check",
    question: "Explain Section 106(2) BNS and its commencement status.",
    corpus: "bns",
  },
  {
    label: "IPC Section 302 — Availability Check",
    question: "What is the punishment under Section 302 IPC?",
    corpus: "ipc",
  },
];

const CORPUS_OPTIONS: Array<{
  value: LegalAnswerDocumentType | "all";
  label: string;
}> = [
  { value: "all", label: "All Available Corpora" },
  { value: "constitution", label: "Constitution of India" },
  { value: "bns", label: "BNS 2023" },
  { value: "ipc", label: "IPC 1860 (Unavailable)" },
];

const LANGUAGE_OPTIONS: Array<{
  value: LegalAnswerLanguage;
  label: string;
}> = [
  { value: "auto", label: "Auto-detect" },
  { value: "en", label: "English" },
  { value: "hi", label: "हिन्दी (Hindi)" },
  { value: "gu", label: "ગુજરાતી (Gujarati)" },
];

function createUuid(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `msg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function hydratePersistedMessage(dto: PersistedMessageDto): LegalAssistantMessage {
  const ts = new Date(dto.created_at).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
  if (dto.role === "assistant") {
    const rawSnapshot = dto.metadata_json?.grounded_answer as
      | GroundedAnswerResponseDto
      | undefined;
    if (rawSnapshot && typeof rawSnapshot === "object" && rawSnapshot.query_id) {
      return {
        id: dto.id,
        role: "assistant",
        content: dto.content,
        timestamp: ts,
        result: mapGroundedAnswerResponse(rawSnapshot),
      };
    }
  }
  return {
    id: dto.id,
    role: dto.role === "user" ? "user" : "assistant",
    content: dto.content,
    timestamp: ts,
  };
}

export default function LegalAssistantPage() {
  const { isAuthenticated, isLoading: authLoading } = useAuth();
  const [conversations, setConversations] = useState<UnifiedConversationSummary[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [showSidebar, setShowSidebar] = useState(true);
  const [mobileHistoryOpen, setMobileHistoryOpen] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const [messages, setMessages] = useState<LegalAssistantMessage[]>([]);
  const [inputValue, setInputValue] = useState("");
  const [corpusFilter, setCorpusFilter] = useState<LegalAnswerDocumentType | "all">("all");
  const [language, setLanguage] = useState<LegalAnswerLanguage>("auto");
  const [isSending, setIsSending] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [lastFailedQuestion, setLastFailedQuestion] = useState<{
    question: string;
    clientMessageId: string;
  } | null>(null);
  const [health, setHealth] = useState<RetrievalHealthStatus | null>(null);
  const [healthError, setHealthError] = useState(false);

  const inFlightRef = useRef(false);
  const endRef = useRef<HTMLDivElement>(null);

  const loadConversations = useCallback(async () => {
    setHistoryLoading(true);
    setHistoryError(null);
    const res = await legalAnswerService.listConversations("assistant", 50, 0);
    if (res.ok && res.data) {
      setConversations(res.data.items);
    } else {
      setHistoryError("Could not load conversation history.");
    }
    setHistoryLoading(false);
  }, []);

  const openConversation = useCallback(async (convId: string) => {
    setErrorMsg(null);
    setLastFailedQuestion(null);
    const res = await legalAnswerService.getConversation(convId);
    if (!res.ok || !res.data) {
      setErrorMsg(formatLegalAnswerError(res.error));
      return;
    }
    setActiveConversationId(res.data.id);
    setMessages(res.data.messages.map(hydratePersistedMessage));
    setMobileHistoryOpen(false);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.searchParams.set("conversation", res.data.id);
      window.history.replaceState({}, "", url.toString());
    }
  }, []);

  useEffect(() => {
    let active = true;
    void legalAnswerService.getHealth().then((res) => {
      if (!active) return;
      if (res.ok && res.data) {
        setHealth(res.data);
        setHealthError(false);
      } else {
        setHealth(null);
        setHealthError(true);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (authLoading || !isAuthenticated) return;
    let active = true;
    void legalAnswerService.listConversations("assistant", 50, 0).then((res) => {
      if (!active) return;
      if (res.ok && res.data) {
        setConversations(res.data.items);
        setHistoryError(null);
      } else {
        setHistoryError("Could not load conversation history.");
      }
      setHistoryLoading(false);
    });
    if (typeof window !== "undefined") {
      const initialId = new URLSearchParams(window.location.search).get("conversation");
      if (initialId) {
        void legalAnswerService.getConversation(initialId).then((res) => {
          if (!active) return;
          if (res.ok && res.data) {
            setActiveConversationId(res.data.id);
            setMessages(res.data.messages.map(hydratePersistedMessage));
          } else {
            setErrorMsg(formatLegalAnswerError(res.error));
          }
        });
      }
    }
    return () => {
      active = false;
    };
  }, [authLoading, isAuthenticated]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isSending]);

  const handleSubmit = useCallback(
    async (
      overrideQuestion?: string,
      overrideCorpus?: LegalAnswerDocumentType | "all",
      retryClientMessageId?: string
    ) => {
      if (inFlightRef.current || isSending) return;

      const question = (overrideQuestion ?? inputValue).trim();
      const targetCorpus = overrideCorpus ?? corpusFilter;
      setErrorMsg(null);

      if (!question) {
        setErrorMsg("Please enter a legal question before sending.");
        return;
      }
      if (question.length > LEGAL_ANSWER_MAX_CHARS) {
        setErrorMsg(`Questions must not exceed ${LEGAL_ANSWER_MAX_CHARS} characters.`);
        return;
      }
      if (authLoading || !isAuthenticated) {
        setErrorMsg("Please sign in to ask questions in the Legal Assistant.");
        return;
      }

      const clientMessageId = retryClientMessageId ?? createUuid();
      inFlightRef.current = true;
      setIsSending(true);
      setLastFailedQuestion(null);

      if (!overrideQuestion) {
        setInputValue("");
    setMobileHistoryOpen(false);
      }
      if (overrideCorpus) {
        setCorpusFilter(overrideCorpus);
      }

      if (!retryClientMessageId) {
        const userMessage: LegalAssistantMessage = {
          id: createUuid(),
          role: "user",
          content: question,
          timestamp: new Date().toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
          }),
        };
        setMessages((prev) => [...prev, userMessage]);
      }

      try {
        const res = await legalAnswerService.askQuestion({
          question,
          language,
          topK: 5,
          documentType: targetCorpus,
          conversationId: activeConversationId,
          createConversation: activeConversationId === null,
          clientMessageId,
        });

        if (!res.ok || !res.data) {
          setErrorMsg(formatLegalAnswerError(res.error));
          setLastFailedQuestion({ question, clientMessageId });
          return;
        }

        if (res.data.conversationId) {
          setActiveConversationId(res.data.conversationId);
          if (typeof window !== "undefined") {
            const url = new URL(window.location.href);
            url.searchParams.set("conversation", res.data.conversationId);
            window.history.replaceState({}, "", url.toString());
          }
          void loadConversations();
        }

        const assistantMessage: LegalAssistantMessage = {
          id: createUuid(),
          role: "assistant",
          content: res.data.explanation,
          timestamp: new Date().toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
          }),
          result: res.data,
        };
        setMessages((prev) => [...prev, assistantMessage]);
      } finally {
        inFlightRef.current = false;
        setIsSending(false);
      }
    },
    [
      activeConversationId,
      authLoading,
      corpusFilter,
      inputValue,
      isAuthenticated,
      isSending,
      language,
      loadConversations,
    ]
  );

  const handleNewConversation = () => {
    if (isSending) return;
    setActiveConversationId(null);
    setMessages([]);
    setErrorMsg(null);
    setLastFailedQuestion(null);
    setInputValue("");
    setMobileHistoryOpen(false);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.searchParams.delete("conversation");
      window.history.replaceState({}, "", url.toString());
    }
  };

  const handleRenameSubmit = async (convId: string) => {
    const trimmed = renameDraft.trim();
    if (!trimmed) return;
    const res = await legalAnswerService.renameConversation(convId, trimmed);
    if (res.ok && res.data) {
      setConversations((prev) =>
        prev.map((c) => (c.id === convId ? res.data! : c))
      );
      setRenamingId(null);
      setRenameDraft("");
    } else {
      setHistoryError(formatLegalAnswerError(res.error));
    }
  };

  const handleDeleteConfirm = async (convId: string) => {
    const res = await legalAnswerService.deleteConversation(convId);
    if (res.ok) {
      setConversations((prev) => prev.filter((c) => c.id !== convId));
      setDeletingId(null);
      if (activeConversationId === convId) {
        handleNewConversation();
      }
    } else {
      setHistoryError(formatLegalAnswerError(res.error));
      setDeletingId(null);
    }
  };

  const corpusStatusPill = (() => {
    if (healthError || !health) {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 text-[11px] font-medium text-[#64748B]">
          Corpus status unavailable
        </span>
      );
    }
    const parts: string[] = [];
    if (health.constitutionBm25Loaded) parts.push("Constitution");
    if (health.bnsBm25Loaded) parts.push("BNS 2023");
    const activeLabel = parts.length > 0 ? parts.join(" + ") : "No Corpus Loaded";
    return (
      <span
        className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${
          health.status === "healthy" && parts.length > 0
            ? "border-[#BBF7D0] bg-[#F0FDF4] text-[#166534]"
            : "border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]"
        }`}
        title="Reported live by GET /api/v1/retrieval/health"
      >
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            health.status === "healthy" && parts.length > 0
              ? "bg-[#16A34A]"
              : "bg-[#D97706]"
          }`}
        />
        {activeLabel}
      </span>
    );
  })();

  return (
    <AppShell
      title="Legal Assistant"
      subtitle="Grounded answers from Indian constitutional and criminal law."
      headerActions={
        <div className="flex items-center gap-2">
          <div className="hidden sm:block">{corpusStatusPill}</div>
          <button
            type="button"
            onClick={() => {
              if (typeof window !== "undefined" && window.innerWidth < 768) {
                setMobileHistoryOpen((prev) => !prev);
              } else {
                setShowSidebar((prev) => !prev);
              }
            }}
            aria-label="Toggle conversation history"
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#142B42] transition-colors hover:bg-[#F7F5EF]"
          >
            <History className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">History</span>
          </button>
          <button
            type="button"
            onClick={handleNewConversation}
            disabled={isSending}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#142B42] transition-colors hover:bg-[#F7F5EF] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">New conversation</span>
          </button>
        </div>
      }
      fullBleed
    >
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* Responsive mobile conversation history drawer */}
        {mobileHistoryOpen && (
          <div className="fixed inset-0 z-40 flex md:hidden" role="dialog" aria-modal="true" aria-label="Saved conversations">
            <div
              className="fixed inset-0 bg-slate-900/40"
              onClick={() => setMobileHistoryOpen(false)}
              aria-hidden="true"
            />
            <aside className="relative z-10 flex w-72 max-w-[85vw] flex-col bg-white shadow-xl">
              <div className="flex items-center justify-between border-b border-[#E2E8F0] px-3 py-2.5">
                <span className="text-xs font-semibold uppercase tracking-wide text-[#475569]">
                  Saved Conversations
                </span>
                <button
                  type="button"
                  onClick={() => setMobileHistoryOpen(false)}
                  aria-label="Close conversation history"
                  className="rounded p-1 text-[#64748B] hover:bg-[#F1F5F9]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="flex-1 space-y-1 overflow-y-auto p-2">
                {historyError && (
                  <p className="rounded-lg bg-[#FEF2F2] px-2.5 py-2 text-[11px] text-[#991B1B]">
                    {historyError}
                  </p>
                )}
                {conversations.length === 0 ? (
                  <p className="px-2 py-6 text-center text-xs text-[#64748B]">
                    No saved assistant conversations yet.
                  </p>
                ) : (
                  conversations.map((conv) => (
                    <button
                      key={conv.id}
                      type="button"
                      onClick={() => void openConversation(conv.id)}
                      className={`w-full rounded-lg border px-2.5 py-2 text-left text-xs ${
                        conv.id === activeConversationId
                          ? "border-[#142B42]/20 bg-[#F7F5EF] text-[#142B42]"
                          : "border-transparent text-[#334155] hover:bg-[#F8FAFC]"
                      }`}
                    >
                      <p className="truncate font-medium">{conv.title}</p>
                      <p className="mt-0.5 text-[10px] text-[#64748B]">
                        {conv.messageCount} messages
                      </p>
                    </button>
                  ))
                )}
              </div>
            </aside>
          </div>
        )}

        {/* Persistent conversation sidebar */}
        {showSidebar && (
          <aside
            aria-label="Conversation history"
            className="hidden w-64 shrink-0 flex-col border-r border-[#E2E8F0] bg-white md:flex"
          >
            <div className="flex items-center justify-between border-b border-[#E2E8F0] px-3 py-2.5">
              <span className="text-xs font-semibold uppercase tracking-wide text-[#475569]">
                Saved Conversations
              </span>
              <button
                type="button"
                onClick={handleNewConversation}
                aria-label="Start new conversation"
                className="rounded p-1 text-[#142B42] hover:bg-[#F1F5F9]"
              >
                <Plus className="h-3.5 w-3.5" />
              </button>
            </div>
            <div className="flex-1 space-y-1 overflow-y-auto p-2">
              {historyError && (
                <p className="rounded-lg bg-[#FEF2F2] px-2.5 py-2 text-[11px] text-[#991B1B]">
                  {historyError}
                </p>
              )}
              {historyLoading ? (
                <div className="space-y-2 p-1">
                  {[1, 2, 3].map((k) => (
                    <div
                      key={k}
                      className="h-10 animate-pulse rounded-lg bg-[#F1F5F9]"
                    />
                  ))}
                </div>
              ) : conversations.length === 0 ? (
                <div className="px-2 py-6 text-center text-xs text-[#64748B]">
                  <MessageSquare className="mx-auto mb-2 h-5 w-5 text-[#94A3B8]" />
                  No saved assistant conversations yet.
                </div>
              ) : (
                conversations.map((conv) => {
                  const isActive = conv.id === activeConversationId;
                  return (
                    <div
                      key={conv.id}
                      className={`group rounded-lg border px-2.5 py-2 text-xs transition-colors ${
                        isActive
                          ? "border-[#142B42]/20 bg-[#F7F5EF] text-[#142B42]"
                          : "border-transparent hover:bg-[#F8FAFC] text-[#334155]"
                      }`}
                    >
                      {renamingId === conv.id ? (
                        <div className="flex items-center gap-1">
                          <input
                            type="text"
                            value={renameDraft}
                            onChange={(e) => setRenameDraft(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") void handleRenameSubmit(conv.id);
                              if (e.key === "Escape") setRenamingId(null);
                            }}
                            aria-label="Conversation title"
                            className="min-w-0 flex-1 rounded border border-[#CBD5E1] bg-white px-1.5 py-0.5 text-xs focus:border-[#142B42] focus:outline-none"
                            maxLength={255}
                          />
                          <button
                            type="button"
                            onClick={() => void handleRenameSubmit(conv.id)}
                            aria-label="Save title"
                            className="rounded p-0.5 text-[#166534] hover:bg-[#DCFCE7]"
                          >
                            <Check className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setRenamingId(null)}
                            aria-label="Cancel rename"
                            className="rounded p-0.5 text-[#64748B] hover:bg-[#E2E8F0]"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      ) : deletingId === conv.id ? (
                        <div className="flex items-center justify-between gap-1 text-[11px] text-[#991B1B]">
                          <span>Delete chat?</span>
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => void handleDeleteConfirm(conv.id)}
                              className="rounded bg-[#DC2626] px-1.5 py-0.5 font-medium text-white"
                            >
                              Yes
                            </button>
                            <button
                              type="button"
                              onClick={() => setDeletingId(null)}
                              className="rounded border border-[#CBD5E1] bg-white px-1.5 py-0.5 text-[#334155]"
                            >
                              No
                            </button>
                          </div>
                        </div>
                      ) : (
                        <div className="flex items-start justify-between gap-1.5">
                          <button
                            type="button"
                            onClick={() => void openConversation(conv.id)}
                            className="min-w-0 flex-1 text-left"
                          >
                            <p className="truncate font-medium">{conv.title}</p>
                            <p className="mt-0.5 text-[10px] text-[#64748B]">
                              {conv.messageCount} messages
                            </p>
                          </button>
                          <div className="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover:opacity-100">
                            <button
                              type="button"
                              onClick={() => {
                                setRenamingId(conv.id);
                                setRenameDraft(conv.title);
                              }}
                              aria-label={`Rename ${conv.title}`}
                              className="rounded p-1 text-[#64748B] hover:bg-[#E2E8F0] hover:text-[#142B42]"
                            >
                              <Pencil className="h-3 w-3" />
                            </button>
                            <button
                              type="button"
                              onClick={() => setDeletingId(conv.id)}
                              aria-label={`Delete ${conv.title}`}
                              className="rounded p-1 text-[#64748B] hover:bg-[#FEE2E2] hover:text-[#991B1B]"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </aside>
        )}

        {/* Main assistant column */}
        <div className="mx-auto flex w-full max-w-4xl flex-1 flex-col px-4 py-4 sm:px-6">
          {/* Compact toolbar */}
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E2E8F0] bg-white px-3 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <label className="flex items-center gap-1.5 text-xs font-medium text-[#475569]">
                <Scale className="h-3.5 w-3.5 text-[#142B42]" />
                <span className="sr-only">Corpus filter</span>
                <select
                  value={corpusFilter}
                  onChange={(e) =>
                    setCorpusFilter(e.target.value as LegalAnswerDocumentType | "all")
                  }
                  disabled={isSending}
                  className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 text-xs text-[#172B3A] focus:border-[#142B42] focus:outline-none"
                >
                  {CORPUS_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex items-center gap-1.5 text-xs font-medium text-[#475569]">
                <Globe className="h-3.5 w-3.5 text-[#142B42]" />
                <span className="sr-only">Language</span>
                <select
                  value={language}
                  onChange={(e) => setLanguage(e.target.value as LegalAnswerLanguage)}
                  disabled={isSending}
                  className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 text-xs text-[#172B3A] focus:border-[#142B42] focus:outline-none"
                >
                  {LANGUAGE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="sm:hidden">{corpusStatusPill}</div>
          </div>

          {/* Conversation / Welcome region */}
          <div className="flex-1 space-y-4 overflow-y-auto pb-4">
            {messages.length === 0 && !isSending ? (
              <div className="rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-xs sm:p-8">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#142B42] text-[#D4BE90]">
                    <Sparkles className="h-5 w-5" />
                  </div>
                  <div>
                    <h2 className="constitution-serif text-xl font-semibold text-[#142B42]">
                      Grounded Legal Assistant
                    </h2>
                    <p className="text-xs text-[#64748B]">
                      Citation-validated answers from verified Constitution of India &amp; BNS 2023 texts
                    </p>
                  </div>
                </div>

                <div className="mt-4">
                  <DisclaimerBanner />
                </div>

                <p className="mt-4 text-xs text-[#64748B]">
                  Your conversations are saved privately to your account in PostgreSQL and
                  are isolated from other users. Failed or unverified responses are never
                  saved as answers.
                </p>

                <div className="mt-5 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  {SUGGESTED_QUESTIONS.map((item) => (
                    <button
                      key={item.label}
                      type="button"
                      onClick={() => void handleSubmit(item.question, item.corpus)}
                      disabled={isSending}
                      className="flex flex-col items-start rounded-xl border border-[#E2E8F0] bg-[#FAF8F2] p-3 text-left transition-colors hover:border-[#B79A60] hover:bg-[#F7F5EF] disabled:opacity-50"
                    >
                      <span className="flex items-center gap-1.5 text-xs font-semibold text-[#142B42]">
                        {item.corpus === "constitution" ? (
                          <BookOpen className="h-3.5 w-3.5 text-[#1E3A8A]" />
                        ) : (
                          <Gavel className="h-3.5 w-3.5 text-[#92400E]" />
                        )}
                        {item.label}
                      </span>
                      <span className="mt-1 text-xs text-[#475569]">
                        {item.question}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) =>
                msg.role === "user" ? (
                  <div key={msg.id} className="flex justify-end">
                    <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-[#142B42] px-4 py-2.5 text-sm text-white shadow-xs">
                      <p className="whitespace-pre-wrap leading-relaxed">{msg.content}</p>
                      <p className="mt-1 text-right text-[10px] text-slate-300">
                        {msg.timestamp}
                      </p>
                    </div>
                  </div>
                ) : (
                  <div key={msg.id} className="space-y-1">
                    {msg.result ? (
                      <AssistantAnswerMessage result={msg.result} />
                    ) : (
                      <div className="rounded-2xl border border-[#E2E8F0] bg-white p-4 text-sm text-[#172B3A]">
                        {msg.content}
                      </div>
                    )}
                    <p className="px-1 text-[10px] text-[#94A3B8]">{msg.timestamp}</p>
                  </div>
                )
              )
            )}

            {isSending && <ChatLoading />}

            {errorMsg && (
              <div
                role="alert"
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-xs text-[#991B1B]"
              >
                <span className="flex items-center gap-2">
                  <AlertCircle className="h-4 w-4 shrink-0" />
                  {errorMsg}
                </span>
                {lastFailedQuestion && (
                  <button
                    type="button"
                    onClick={() =>
                      void handleSubmit(
                        lastFailedQuestion.question,
                        undefined,
                        lastFailedQuestion.clientMessageId
                      )
                    }
                    disabled={isSending}
                    className="inline-flex items-center gap-1 rounded-lg border border-[#FCA5A5] bg-white px-2.5 py-1 font-medium text-[#991B1B] hover:bg-[#FEE2E2] disabled:opacity-50"
                  >
                    <RotateCcw className="h-3 w-3" />
                    Retry
                  </button>
                )}
              </div>
            )}

            <div ref={endRef} />
          </div>

          {/* Input area */}
          <div className="sticky bottom-0 bg-[#F7F9FC] pt-2">
            <ChatInput
              value={inputValue}
              onChange={(val) => setInputValue(val.slice(0, LEGAL_ANSWER_MAX_CHARS))}
              onSend={() => void handleSubmit()}
              placeholder="Ask about the Constitution of India or BNS 2023…"
              disabled={isSending}
              isSending={isSending}
              showAttachments={false}
              showVoice={false}
              footerLeftExtra={
                <span
                  className={`text-[11px] ${
                    inputValue.length >= LEGAL_ANSWER_MAX_CHARS - 50
                      ? "font-medium text-[#92400E]"
                      : "text-[#64748B]"
                  }`}
                >
                  {inputValue.length} / {LEGAL_ANSWER_MAX_CHARS}
                </span>
              }
            />
          </div>
        </div>
      </div>
    </AppShell>
  );
}
