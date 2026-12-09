"use client";

import { FormEvent, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  AlertCircle,
  Bookmark,
  BookmarkCheck,
  BookOpen,
  Globe,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ChatInput } from "@/components/chat/ChatInput";
import { LoadingIndicator } from "@/components/common/LoadingIndicator";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { ConstitutionAnswerCard } from "@/components/constitution/ConstitutionAnswerCard";
import { CitationCard } from "@/components/complaint/CitationCard";
import { useAuth } from "@/context/AuthContext";
import { constitutionService } from "@/services/constitutionService";
import { citationToSourceReference } from "@/services/mappers";
import {
  ChatMessageItem,
  ConstitutionSearchHit,
  ConversationSummary,
  SupportedLanguage,
} from "@/types";

const QUICK_PARTS = [
  {
    label: "Part III — Equality (Art. 14)",
    articleTag: "Article 14",
    prompt: "Explain Article 14 of the Indian Constitution",
  },
  {
    label: "Part III — Freedoms (Art. 19)",
    articleTag: "Article 19",
    prompt: "Explain freedoms protected under Article 19 and reasonable restrictions",
  },
  {
    label: "Part III — Life & Liberty (Art. 21)",
    articleTag: "Article 21",
    prompt: "Explain Article 21 Protection of Life and Personal Liberty",
  },
  {
    label: "Part III — Remedies (Art. 32)",
    articleTag: "Article 32",
    prompt: "Explain Article 32 Right to Constitutional Remedies",
  },
  {
    label: "Part IV — Directive Principles",
    articleTag: "Part IV",
    prompt: "Explain Part IV Directive Principles of State Policy",
  },
  {
    label: "Part IVA — Fundamental Duties (51A)",
    articleTag: "Article 51A",
    prompt: "Explain Article 51A Fundamental Duties",
  },
  {
    label: "Writ Jurisdiction (Art. 32 & 226)",
    articleTag: "Art. 32 & 226",
    prompt: "Compare writ jurisdiction under Article 32 and Article 226",
  },
  {
    label: "Amendment Power (Art. 368)",
    articleTag: "Article 368",
    prompt: "Explain Article 368 power and procedure to amend the Constitution",
  },
];

const LANGUAGE_OPTIONS: { value: SupportedLanguage; label: string }[] = [
  { value: "en", label: "English" },
  { value: "hi", label: "हिन्दी (Hindi)" },
  { value: "gu", label: "ગુજરાતી (Gujarati)" },
];

interface SavedArticleEntry {
  articleNumber: string;
  articleTitle: string;
  prompt: string;
}

interface StudyTurn {
  id: string;
  question?: string;
  assistantMessage: ChatMessageItem;
}

function createLocalMessageMeta(prefix: string): {
  id: string;
  timestamp: string;
} {
  return {
    id: `${prefix}-${Date.now()}`,
    timestamp: new Date().toLocaleTimeString("en-IN", {
      hour: "2-digit",
      minute: "2-digit",
    }),
  };
}

function formatArticleRef(raw?: string | null): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  return /^article\b/i.test(trimmed) ? trimmed : `Article ${trimmed}`;
}

function groupMessagesIntoTurns(messages: ChatMessageItem[]): StudyTurn[] {
  const turns: StudyTurn[] = [];
  let pendingQuestion: string | undefined;

  for (const msg of messages) {
    if (msg.id === "const-welcome") continue;
    if (msg.role === "user") {
      pendingQuestion = msg.content;
      continue;
    }
    if (msg.role === "assistant") {
      turns.push({
        id: msg.id,
        question: pendingQuestion,
        assistantMessage: msg,
      });
      pendingQuestion = undefined;
    }
  }

  if (pendingQuestion) {
    turns.push({
      id: "pending-question",
      question: pendingQuestion,
      assistantMessage: {
        id: "pending-question-msg",
        role: "assistant",
        content: "",
        timestamp: "",
      },
    });
  }

  return turns;
}

const INITIAL_CONSTITUTION_MESSAGE: ChatMessageItem = {
  id: "const-welcome",
  role: "assistant",
  content:
    "Explore the Constitution of India in a focused editorial reading format. Ask any question below or select an Article from the index.",
  timestamp: "Ready",
};

function ConstitutionPageContent() {
  const searchParams = useSearchParams();
  const requestedConversationId = searchParams.get("conversationId");
  const { isAuthenticated, isLoading: authLoading } = useAuth();

  const [messages, setMessages] = useState<ChatMessageItem[]>([
    INITIAL_CONSTITUTION_MESSAGE,
  ]);
  const [input, setInput] = useState("");
  const [language, setLanguage] = useState<SupportedLanguage>("en");
  const [activeConversationId, setActiveConversationId] = useState<string | null>(
    null
  );
  const [selectedTurnIndex, setSelectedTurnIndex] = useState<number | null>(null);
  const [loadingAnswer, setLoadingAnswer] = useState(false);
  const [inputError, setInputError] = useState<string | null>(null);
  const [lastFailedQuestion, setLastFailedQuestion] = useState<string | null>(
    null
  );

  // Study index & history rail state
  const [indexOpen, setIndexOpen] = useState(true);
  const [mobilePanelOpen, setMobilePanelOpen] = useState(false);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loadingConversations, setLoadingConversations] = useState(false);
  const [loadingThread, setLoadingThread] = useState(false);
  const [sidebarError, setSidebarError] = useState<string | null>(null);
  const [savedArticles, setSavedArticles] = useState<SavedArticleEntry[]>([]);

  // Live Constitution Search state
  const [articleSearch, setArticleSearch] = useState("");
  const [searchResults, setSearchResults] = useState<ConstitutionSearchHit[]>([]);
  const [searchingArticles, setSearchingArticles] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [hasSearched, setHasSearched] = useState(false);

  const studyTurns = useMemo(() => groupMessagesIntoTurns(messages), [messages]);

  const effectiveTurnIndex =
    studyTurns.length === 0
      ? -1
      : selectedTurnIndex !== null && selectedTurnIndex < studyTurns.length
        ? selectedTurnIndex
        : studyTurns.length - 1;

  const activeTurn =
    effectiveTurnIndex >= 0 ? studyTurns[effectiveTurnIndex] : null;
  const activeAnswer = activeTurn?.assistantMessage.constitutionAnswer ?? null;

  const isCurrentArticleSaved = useMemo(() => {
    if (!activeAnswer?.articleNumber) return false;
    return savedArticles.some(
      (item) => item.articleNumber === activeAnswer.articleNumber
    );
  }, [activeAnswer, savedArticles]);

  const loadConversations = useCallback(async () => {
    setLoadingConversations(true);
    setSidebarError(null);
    const res = await constitutionService.listConversations();
    if (res.ok && res.data) {
      setConversations(res.data);
    } else if (res.error) {
      setSidebarError(res.error.message);
    }
    setLoadingConversations(false);
  }, []);

  const handleSelectConversation = useCallback(async (conversationId: string) => {
    setLoadingThread(true);
    setSidebarError(null);
    setLastFailedQuestion(null);
    const res = await constitutionService.getConversation(conversationId);
    setLoadingThread(false);

    if (!res.ok || !res.data) {
      setSidebarError(
        res.error?.message ?? "Unable to load selected Constitution conversation."
      );
      return;
    }

    setActiveConversationId(res.data.id);
    if (res.data.language) {
      setLanguage(res.data.language);
    }
    setMessages(
      res.data.messages.length > 0
        ? res.data.messages
        : [INITIAL_CONSTITUTION_MESSAGE]
    );
    setSelectedTurnIndex(null);
    setMobilePanelOpen(false);
  }, []);

  useEffect(() => {
    if (authLoading || !isAuthenticated) return;
    let active = true;
    const fetchInitial = async () => {
      const res = await constitutionService.listConversations();
      if (!active) return;
      if (res.ok && res.data) {
        setConversations(res.data);
      } else if (res.error) {
        setSidebarError(res.error.message);
      }
      setLoadingConversations(false);
    };
    void fetchInitial();
    return () => {
      active = false;
    };
  }, [authLoading, isAuthenticated]);

  useEffect(() => {
    if (authLoading || !isAuthenticated || !requestedConversationId) return;
    let active = true;
    const fetchThread = async () => {
      const res = await constitutionService.getConversation(
        requestedConversationId
      );
      if (!active) return;
      if (!res.ok || !res.data) {
        setSidebarError(
          res.error?.message ??
            "Unable to load selected Constitution conversation."
        );
        return;
      }
      setActiveConversationId(res.data.id);
      if (res.data.language) {
        setLanguage(res.data.language);
      }
      setMessages(
        res.data.messages.length > 0
          ? res.data.messages
          : [INITIAL_CONSTITUTION_MESSAGE]
      );
      setSelectedTurnIndex(null);
      setMobilePanelOpen(false);
    };
    void fetchThread();
    return () => {
      active = false;
    };
  }, [authLoading, isAuthenticated, requestedConversationId]);

  const handleArticleSearchSubmit = async (e?: FormEvent) => {
    if (e) e.preventDefault();
    const trimmed = articleSearch.trim();
    if (!trimmed) {
      setSearchResults([]);
      setHasSearched(false);
      setSearchError(null);
      return;
    }
    if (trimmed.length > 200) {
      setSearchResults([]);
      setHasSearched(true);
      setSearchError("Search query must not exceed 200 characters.");
      return;
    }

    setSearchingArticles(true);
    setSearchError(null);
    setHasSearched(true);
    const res = await constitutionService.searchArticles(trimmed, 8);
    setSearchingArticles(false);

    if (res.ok && res.data) {
      setSearchResults(res.data);
    } else {
      setSearchResults([]);
      setSearchError(res.error?.message ?? "Constitution article search failed.");
    }
  };

  const handleAsk = async (
    questionOverride?: string,
    languageOverride?: SupportedLanguage
  ) => {
    const query = (questionOverride ?? input).trim();
    const targetLanguage = languageOverride ?? language;
    if (!query || loadingAnswer) return;

    if (query.length < 2) {
      setInputError(
        "Please enter at least 2 characters for a Constitution question."
      );
      return;
    }
    if (query.length > 4000) {
      setInputError("Questions must not exceed 4,000 characters.");
      return;
    }

    setInputError(null);
    setLastFailedQuestion(null);
    if (languageOverride && languageOverride !== language) {
      setLanguage(languageOverride);
    }

    const meta = createLocalMessageMeta("user");
    const userMessage: ChatMessageItem = {
      id: meta.id,
      role: "user",
      content: query,
      timestamp: meta.timestamp,
    };

    setMessages((prev) => [...prev, userMessage]);
    setSelectedTurnIndex(null);
    if (!questionOverride) setInput("");
    setLoadingAnswer(true);
    setMobilePanelOpen(false);

    const res = await constitutionService.askQuestion({
      conversationId: activeConversationId ?? undefined,
      question: query,
      language: targetLanguage,
    });

    setLoadingAnswer(false);

    if (res.ok && res.data) {
      const nextConversationId = res.data.conversationId;
      setActiveConversationId(nextConversationId);

      const assistantMsg: ChatMessageItem = {
        ...res.data.message,
        constitutionAnswer: res.data.answer,
      };
      setMessages((prev) => [...prev, assistantMsg]);
      setSelectedTurnIndex(null);
      void loadConversations();
      return;
    }

    setLastFailedQuestion(query);
    const errMeta = createLocalMessageMeta("const-err");
    setMessages((prev) => [
      ...prev,
      {
        id: errMeta.id,
        role: "assistant",
        content:
          res.error?.message ||
          "Unable to reach the Constitution RAG API right now. Please verify the FastAPI backend is running and retry.",
        timestamp: errMeta.timestamp,
        isError: true,
      },
    ]);
    setSelectedTurnIndex(null);
  };

  const handleNewSession = () => {
    setActiveConversationId(null);
    setLastFailedQuestion(null);
    setSelectedTurnIndex(null);
    setMessages([INITIAL_CONSTITUTION_MESSAGE]);
    setMobilePanelOpen(false);
  };

  const handleToggleSaveCurrentArticle = () => {
    if (!activeAnswer?.articleNumber) return;
    setSavedArticles((prev) => {
      const exists = prev.some(
        (item) => item.articleNumber === activeAnswer.articleNumber
      );
      if (exists) {
        return prev.filter(
          (item) => item.articleNumber !== activeAnswer.articleNumber
        );
      }
      return [
        {
          articleNumber: activeAnswer.articleNumber,
          articleTitle: activeAnswer.articleTitle,
          prompt: `Explain ${activeAnswer.articleNumber}`,
        },
        ...prev,
      ];
    });
  };

  const renderStudyRail = () => (
    <div className="flex h-full flex-col bg-white text-[#142D46]">
      <div className="border-b border-[#E7E2D6] p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-[#7A6132]">
            Constitution Index
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={handleNewSession}
              className="inline-flex items-center gap-1 rounded-lg bg-[#142D46] px-2.5 py-1 text-xs font-medium text-white hover:bg-[#203C56]"
            >
              <Plus className="h-3.5 w-3.5" />
              New Study
            </button>
            <button
              type="button"
              onClick={() => setMobilePanelOpen(false)}
              aria-label="Close Constitution index drawer"
              className="rounded-lg p-1 text-[#64748B] hover:bg-[#F7F5EF] xl:hidden"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Live Article Search */}
        <form
          onSubmit={(e) => void handleArticleSearchSubmit(e)}
          className="mt-3 flex gap-1.5"
        >
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#64748B]" />
            <input
              type="text"
              value={articleSearch}
              onChange={(e) => setArticleSearch(e.target.value)}
              placeholder="Search Article 21, Preamble, Writ..."
              className="w-full rounded-lg border border-[#E2E8F0] bg-[#FAF8F2] py-1.5 pl-8 pr-2 text-xs text-[#142D46] placeholder:text-[#64748B] focus:border-[#B79A60] focus:bg-white focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={searchingArticles}
            className="rounded-lg border border-[#DCD4C0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#142D46] hover:bg-[#FAF8F2] disabled:opacity-50"
          >
            {searchingArticles ? "..." : "Go"}
          </button>
        </form>
      </div>

      <div className="flex-1 space-y-5 overflow-y-auto p-3.5">
        {/* Live Search Hits */}
        {(hasSearched || searchingArticles || searchError) && (
          <div>
            <div className="mb-2 flex items-center justify-between px-1">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                Corpus Search Results
              </p>
              {hasSearched && !searchingArticles && (
                <button
                  type="button"
                  onClick={() => {
                    setArticleSearch("");
                    setSearchResults([]);
                    setHasSearched(false);
                    setSearchError(null);
                  }}
                  className="text-[11px] text-[#2563EB] hover:underline"
                >
                  Clear
                </button>
              )}
            </div>

            {searchingArticles && (
              <LoadingIndicator size="sm" label="Searching corpus..." />
            )}

            {searchError && (
              <p className="rounded-lg border border-red-200 bg-red-50 px-2.5 py-2 text-xs text-red-700">
                {searchError}
              </p>
            )}

            {!searchingArticles && !searchError && searchResults.length === 0 && (
              <p className="rounded-lg border border-dashed border-[#E2E8F0] px-2.5 py-2 text-xs text-[#64748B]">
                No matching Constitutional articles or schedules found.
              </p>
            )}

            {!searchingArticles && searchResults.length > 0 && (
              <div className="space-y-1.5">
                {searchResults.map((hit) => {
                  const artLabel =
                    formatArticleRef(hit.articleNumber) ||
                    (hit.scheduleNumber
                      ? `Schedule ${hit.scheduleNumber}`
                      : hit.appendixNumber
                        ? `Appendix ${hit.appendixNumber}`
                        : hit.unitType || "Provision");
                  const prompt = hit.articleNumber
                    ? `Explain ${formatArticleRef(hit.articleNumber)}`
                    : `Explain ${hit.articleTitle || hit.excerpt.slice(0, 60)}`;
                  return (
                    <button
                      key={hit.sourceId}
                      type="button"
                      onClick={() => void handleAsk(prompt)}
                      className="w-full rounded-xl border border-[#E7E2D6] bg-[#FAF8F2]/75 px-3 py-2 text-left transition-colors hover:border-[#B79A60] hover:bg-white"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-xs font-semibold text-[#142D46]">
                          {artLabel}
                        </span>
                        {hit.pageMetadata.printedPageRange && (
                          <span className="text-[10px] text-[#64748B]">
                            Printed p. {hit.pageMetadata.printedPageRange}
                          </span>
                        )}
                      </div>
                      {hit.articleTitle && (
                        <p className="mt-0.5 truncate text-xs font-medium text-[#394956]">
                          {hit.articleTitle}
                        </p>
                      )}
                      <p className="mt-1 line-clamp-2 text-[11px] text-[#64748B]">
                        {hit.excerpt}
                      </p>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* Saved Articles */}
        {savedArticles.length > 0 && (
          <div>
            <p className="mb-2 px-1 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              Saved Articles
            </p>
            <div className="space-y-1.5">
              {savedArticles.map((item) => (
                <button
                  key={item.articleNumber}
                  type="button"
                  onClick={() => void handleAsk(item.prompt)}
                  className="flex w-full items-start gap-2 rounded-xl border border-[#DFD5BC] bg-[#FAF8F2] px-3 py-2 text-left transition-colors hover:border-[#B79A60]"
                >
                  <BookmarkCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#B79A60]" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-semibold text-[#142D46]">
                      {item.articleNumber}
                    </p>
                    <p className="truncate text-[11px] text-[#5B6874]">
                      {item.articleTitle}
                    </p>
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Quick Constitutional Parts */}
        <div>
          <p className="mb-2 px-1 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Constitutional Parts &amp; Key Articles
          </p>
          <div className="space-y-1.5">
            {QUICK_PARTS.map((part) => (
              <button
                key={part.label}
                type="button"
                onClick={() => void handleAsk(part.prompt)}
                disabled={loadingAnswer}
                className="flex w-full items-center justify-between gap-2 rounded-xl border border-[#E7E2D6] bg-white px-3 py-2 text-left text-xs font-medium text-[#142D46] transition-colors hover:border-[#B79A60] hover:bg-[#FAF8F2] disabled:opacity-50"
              >
                <span className="truncate">{part.label}</span>
                <BookOpen className="h-3.5 w-3.5 shrink-0 text-[#8A7042]" />
              </button>
            ))}
          </div>
        </div>

        {/* Constitution Study History */}
        <div>
          <div className="mb-2 flex items-center justify-between px-1">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              Study History
            </p>
            <button
              type="button"
              onClick={() => void loadConversations()}
              aria-label="Refresh study history"
              className="rounded p-1 text-[#64748B] hover:bg-[#FAF8F2] hover:text-[#142D46]"
            >
              <RefreshCw
                className={`h-3 w-3 ${loadingConversations ? "animate-spin" : ""}`}
              />
            </button>
          </div>

          {sidebarError && (
            <div className="mb-2 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2 text-[11px] text-amber-800">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{sidebarError}</span>
            </div>
          )}

          {loadingConversations ? (
            <div className="px-2 py-2">
              <LoadingIndicator size="sm" label="Loading study history..." />
            </div>
          ) : conversations.length === 0 ? (
            <p className="rounded-xl border border-dashed border-[#E2E8F0] px-3 py-2.5 text-xs text-[#64748B]">
              No past study sessions yet. Ask any question below to begin your Constitution notebook.
            </p>
          ) : (
            <div className="space-y-1.5">
              {conversations.slice(0, 12).map((conv) => {
                const isSelected = conv.id === activeConversationId;
                return (
                  <button
                    key={conv.id}
                    type="button"
                    onClick={() => void handleSelectConversation(conv.id)}
                    className={`w-full rounded-xl border px-3 py-2 text-left transition-colors ${
                      isSelected
                        ? "border-[#142D46] bg-[#EAF0F4]"
                        : "border-[#E7E2D6] bg-white hover:bg-[#FAF8F2]"
                    }`}
                  >
                    <p className="truncate text-xs font-semibold text-[#142D46]">
                      {conv.title}
                    </p>
                    <p className="mt-0.5 truncate text-[11px] text-[#5B6874]">
                      {conv.updatedAt}
                      {conv.language ? ` · ${conv.language.toUpperCase()}` : ""}
                    </p>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <AppShell
      title="Constitution AI"
      subtitle="Indian Constitution Reading & Study Edition"
      fullBleed
      surfaceClassName="bg-[#F7F5EF]"
      headerActions={
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setIndexOpen((v) => !v)}
            className="hidden items-center gap-1.5 rounded-lg border border-[#DCD4C0] bg-[#FAF8F2] px-2.5 py-1.5 text-xs font-medium text-[#142D46] transition-colors hover:bg-[#F1ECE0] xl:inline-flex"
          >
            {indexOpen ? (
              <PanelLeftClose className="h-3.5 w-3.5" />
            ) : (
              <PanelLeftOpen className="h-3.5 w-3.5" />
            )}
            <span>{indexOpen ? "Hide Index" : "Constitution Index"}</span>
          </button>

          <button
            type="button"
            onClick={() => setMobilePanelOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#DCD4C0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#142D46] hover:bg-[#FAF8F2] xl:hidden"
          >
            <Menu className="h-3.5 w-3.5" />
            Articles &amp; History
          </button>
        </div>
      }
    >
      <div className="flex h-[calc(100vh-4rem)] min-h-[540px] flex-1 overflow-hidden bg-[#F7F5EF]">
        {/* Desktop Collapsible Constitution Index & Study History Rail */}
        {indexOpen && (
          <aside className="hidden w-80 shrink-0 flex-col border-r border-[#DFD8C8] xl:flex">
            {renderStudyRail()}
          </aside>
        )}

        {/* Mobile Drawer Index Panel */}
        {mobilePanelOpen && (
          <div className="fixed inset-0 z-50 flex xl:hidden">
            <div
              className="fixed inset-0 bg-[#142D46]/45"
              onClick={() => setMobilePanelOpen(false)}
              aria-hidden="true"
            />
            <div className="relative z-10 h-full w-80 max-w-[85vw] shadow-2xl">
              {renderStudyRail()}
            </div>
          </div>
        )}

        {/* Main Document Reading Area */}
        <div className="flex min-w-0 flex-1 flex-col bg-[#F7F5EF]">
          <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8 sm:py-8">
            <div className="mx-auto max-w-4xl space-y-6">
              {/* DOCUMENT PAGE SHEET */}
              <div className="rounded-2xl border border-[#DFD8C8] bg-white px-5 py-7 shadow-[0_10px_30px_-18px_rgba(20,45,70,0.18)] sm:px-10 sm:py-9">
                {/* Constitution Document Masthead */}
                <header className="border-b border-[#B79A60]/45 pb-6">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <p className="text-[11px] font-bold uppercase tracking-[0.24em] text-[#8A7042]">
                        The Constitution of India
                      </p>
                      <p className="mt-1 text-xs font-medium tracking-wide text-[#5B6874]">
                        Explore · Understand · Learn your Constitutional Rights
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {activeAnswer && (
                        <button
                          type="button"
                          onClick={handleToggleSaveCurrentArticle}
                          className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                            isCurrentArticleSaved
                              ? "border-[#B79A60] bg-[#FAF8F2] text-[#7A6132]"
                              : "border-[#E2E8F0] bg-white text-[#394956] hover:bg-[#FAF8F2]"
                          }`}
                        >
                          {isCurrentArticleSaved ? (
                            <BookmarkCheck className="h-3.5 w-3.5 text-[#B79A60]" />
                          ) : (
                            <Bookmark className="h-3.5 w-3.5" />
                          )}
                          <span>{isCurrentArticleSaved ? "Saved" : "Save Article"}</span>
                        </button>
                      )}
                      {activeConversationId && (
                        <span className="rounded-md border border-[#E7E2D6] bg-[#FAF8F2] px-2.5 py-1 font-mono text-[11px] text-[#5B6874]">
                          Session {activeConversationId.slice(0, 8)}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Active Part / Article Headline */}
                  <div className="mt-6 border-t border-[#E7E2D6] pt-5">
                    {activeAnswer ? (
                      <>
                        {activeAnswer.partLabel && (
                          <p className="text-xs font-bold uppercase tracking-[0.18em] text-[#8A7042]">
                            {activeAnswer.partLabel}
                          </p>
                        )}
                        <h2 className="constitution-serif mt-1.5 text-2xl font-bold uppercase tracking-tight text-[#142D46] sm:text-3xl">
                          {activeAnswer.articleNumber}
                        </h2>
                        <p className="constitution-serif mt-1 text-lg text-[#394956] sm:text-xl">
                          {activeAnswer.articleTitle}
                        </p>
                      </>
                    ) : (
                      <>
                        <p className="text-xs font-bold uppercase tracking-[0.18em] text-[#8A7042]">
                          Digital Study Edition
                        </p>
                        <h2 className="constitution-serif mt-1.5 text-2xl font-bold tracking-tight text-[#142D46] sm:text-3xl">
                          Constitutional Reading Room
                        </h2>
                        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-[#394956]">
                          Select an Article or Part from the Constitution Index, or ask any question below. Verbatim constitutional text is preserved separately from plain-language educational explanations.
                        </p>
                      </>
                    )}
                  </div>

                  {/* Multi-turn navigation bar for follow-ups in the same conversation */}
                  {studyTurns.length > 1 && (
                    <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-[#F0ECE1] pt-4">
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                        Study Questions ({studyTurns.length}):
                      </span>
                      {studyTurns.map((turn, idx) => {
                        const active = idx === effectiveTurnIndex;
                        const label =
                          turn.assistantMessage.constitutionAnswer?.articleNumber ||
                          (turn.question
                            ? turn.question.slice(0, 28) +
                              (turn.question.length > 28 ? "…" : "")
                            : `Inquiry ${idx + 1}`);
                        return (
                          <button
                            key={turn.id}
                            type="button"
                            onClick={() => setSelectedTurnIndex(idx)}
                            className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                              active
                                ? "bg-[#142D46] text-white"
                                : "border border-[#DFD8C8] bg-[#FAF8F2] text-[#394956] hover:border-[#B79A60]"
                            }`}
                          >
                            {idx + 1}. {label}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </header>

                {/* Document Body */}
                <div className="pt-7">
                  {loadingThread ? (
                    <div className="flex justify-center py-12">
                      <LoadingIndicator label="Loading Constitution study session..." />
                    </div>
                  ) : activeTurn ? (
                    <div className="space-y-6">
                      {activeTurn.assistantMessage.constitutionAnswer ? (
                        <ConstitutionAnswerCard
                          answer={activeTurn.assistantMessage.constitutionAnswer}
                          question={activeTurn.question}
                          onSelectRelatedArticle={(prompt) => void handleAsk(prompt)}
                        />
                      ) : activeTurn.assistantMessage.isError ? (
                        <div className="space-y-4 rounded-xl border border-red-200 bg-red-50/70 p-5 text-sm text-red-900">
                          <div className="flex items-start gap-2.5">
                            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" />
                            <div>
                              <p className="font-semibold">Unable to Generate Study Response</p>
                              <p className="mt-1 leading-relaxed text-red-800">
                                {activeTurn.assistantMessage.content}
                              </p>
                            </div>
                          </div>
                          {lastFailedQuestion && !loadingAnswer && (
                            <button
                              type="button"
                              onClick={() => void handleAsk(lastFailedQuestion)}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-red-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50"
                            >
                              <RotateCcw className="h-3.5 w-3.5" />
                              Retry Last Question
                            </button>
                          )}
                        </div>
                      ) : activeTurn.assistantMessage.content ? (
                        <div className="space-y-4">
                          {activeTurn.question && (
                            <div className="border-b border-[#E7E2D6] pb-3">
                              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#8A7042]">
                                Study Inquiry
                              </p>
                              <p className="mt-1 text-base font-medium text-[#142D46]">
                                {activeTurn.question}
                              </p>
                            </div>
                          )}
                          <p className="whitespace-pre-wrap text-[15.5px] leading-[1.75] text-[#394956]">
                            {activeTurn.assistantMessage.content}
                          </p>
                          {activeTurn.assistantMessage.citations &&
                            activeTurn.assistantMessage.citations.length > 0 && (
                              <div className="space-y-2 pt-2">
                                {activeTurn.assistantMessage.citations.map((cit) => (
                                  <CitationCard
                                    key={cit.sourceId}
                                    source={citationToSourceReference(cit)}
                                  />
                                ))}
                              </div>
                            )}
                        </div>
                      ) : (
                        <div className="py-6">
                          {activeTurn.question && (
                            <p className="text-base font-medium text-[#142D46]">
                              {activeTurn.question}
                            </p>
                          )}
                        </div>
                      )}

                      {/* Quick Follow-Up Suggestions */}
                      {activeAnswer && !loadingAnswer && (
                        <section className="border-t border-[#E7E2D6] pt-5">
                          <p className="mb-2.5 text-[11px] font-bold uppercase tracking-wider text-[#64748B]">
                            Continue Studying This Topic
                          </p>
                          <div className="flex flex-wrap gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                void handleAsk(
                                  `Summarize key safeguards and exceptions under ${activeAnswer.articleNumber}`
                                )
                              }
                              className="rounded-lg border border-[#DCD4C0] bg-[#FAF8F2] px-3 py-1.5 text-xs font-medium text-[#142D46] hover:border-[#B79A60]"
                            >
                              Key Safeguards &amp; Exceptions
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                void handleAsk(
                                  `Explain ${activeAnswer.articleNumber} in Hindi`,
                                  "hi"
                                )
                              }
                              className="rounded-lg border border-[#DCD4C0] bg-[#FAF8F2] px-3 py-1.5 text-xs font-medium text-[#142D46] hover:border-[#B79A60]"
                            >
                              Explain in Hindi
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                void handleAsk(
                                  `Explain ${activeAnswer.articleNumber} in Gujarati`,
                                  "gu"
                                )
                              }
                              className="rounded-lg border border-[#DCD4C0] bg-[#FAF8F2] px-3 py-1.5 text-xs font-medium text-[#142D46] hover:border-[#B79A60]"
                            >
                              Explain in Gujarati
                            </button>
                          </div>
                        </section>
                      )}
                    </div>
                  ) : (
                    /* Initial Document Welcome & Curated Reading Shelf */
                    <div className="space-y-6">
                      <div className="rounded-xl border border-[#DFD8C8] bg-[#FAF8F2] p-5">
                        <p className="constitution-serif text-base italic leading-relaxed text-[#142D46]">
                          &ldquo;WE, THE PEOPLE OF INDIA, having solemnly resolved to constitute India into a SOVEREIGN SOCIALIST SECULAR DEMOCRATIC REPUBLIC and to secure to all its citizens Justice, Liberty, Equality, and Fraternity...&rdquo;
                        </p>
                        <p className="mt-2 text-xs font-medium text-[#7A6132]">
                          Preamble — Constitution of India
                        </p>
                      </div>

                      <div>
                        <p className="mb-3 text-xs font-bold uppercase tracking-[0.14em] text-[#64748B]">
                          Recommended Reading Chapters
                        </p>
                        <div className="grid gap-3 sm:grid-cols-2">
                          {QUICK_PARTS.slice(0, 4).map((part) => (
                            <button
                              key={part.label}
                              type="button"
                              onClick={() => void handleAsk(part.prompt)}
                              disabled={loadingAnswer}
                              className="group rounded-xl border border-[#E7E2D6] bg-white p-4 text-left transition-colors hover:border-[#B79A60] hover:bg-[#FAF8F2]"
                            >
                              <p className="font-mono text-xs font-semibold text-[#8A7042]">
                                {part.articleTag}
                              </p>
                              <p className="constitution-serif mt-1 text-base font-semibold text-[#142D46] group-hover:underline">
                                {part.label}
                              </p>
                              <p className="mt-1 text-xs text-[#5B6874]">
                                Open verbatim provision &amp; plain-language reading guide
                              </p>
                            </button>
                          ))}
                        </div>
                      </div>
                    </div>
                  )}

                  {loadingAnswer && (
                    <div className="mt-6 flex items-center gap-3 rounded-xl border border-[#D7E2EB] bg-[#EAF0F4] p-4">
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#142D46] text-white">
                        <Sparkles className="h-4 w-4" />
                      </div>
                      <LoadingIndicator
                        size="sm"
                        label="Retrieving verbatim provisions and preparing your Constitutional reading guide..."
                      />
                    </div>
                  )}
                </div>
              </div>

              <DisclaimerBanner compact />
            </div>
          </div>

          {/* Persistent Bottom Question Composer */}
          <div className="border-t border-[#DFD8C8] bg-white px-4 py-3 sm:px-6">
            <div className="mx-auto max-w-4xl">
              {inputError && (
                <p
                  role="alert"
                  className="mb-2 rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs text-red-700"
                >
                  {inputError}
                </p>
              )}
              <ChatInput
                value={input}
                onChange={(val) => {
                  setInput(val);
                  if (inputError) setInputError(null);
                }}
                onSend={() => void handleAsk()}
                disabled={loadingAnswer || loadingThread}
                isSending={loadingAnswer}
                showAttachments={false}
                showVoice={false}
                placeholder="Ask anything about the Indian Constitution..."
                footerLeftExtra={
                  <div className="inline-flex items-center gap-1.5 rounded-lg border border-[#DCD4C0] bg-[#FAF8F2] px-2.5 py-1 text-xs">
                    <Globe className="h-3.5 w-3.5 text-[#142D46]" />
                    <label htmlFor="const-lang" className="sr-only">
                      Response Language
                    </label>
                    <select
                      id="const-lang"
                      value={language}
                      onChange={(e) =>
                        setLanguage(e.target.value as SupportedLanguage)
                      }
                      className="bg-transparent font-medium text-[#142D46] focus:outline-none"
                    >
                      {LANGUAGE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>
                }
              />
            </div>
          </div>
        </div>
      </div>
    </AppShell>
  );
}

export default function ConstitutionPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[#F7F5EF] p-6">
          <LoadingIndicator label="Loading Indian Constitution Reading Edition..." />
        </div>
      }
    >
      <ConstitutionPageContent />
    </Suspense>
  );
}
