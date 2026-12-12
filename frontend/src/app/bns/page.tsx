"use client";

import { FormEvent, Suspense, useCallback, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  AlertCircle,
  BookOpen,
  Gavel,
  Globe,
  Hash,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  RotateCcw,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ChatInput } from "@/components/chat/ChatInput";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { EmptyState } from "@/components/common/EmptyState";
import { LoadingIndicator } from "@/components/common/LoadingIndicator";
import { BNSAnswerView } from "@/components/bns/BNSAnswerView";
import { BNSSectionDetailCard } from "@/components/bns/BNSSectionDetailCard";
import { BNSStatusBadge } from "@/components/bns/BNSStatusBadge";
import { useAuth } from "@/context/AuthContext";
import { bnsService } from "@/services/bnsService";
import { formatBNSPageRange } from "@/services/mappers";
import type {
  BNSAnswerResult,
  BNSSearchResult,
  BNSSectionDetail,
  SupportedLanguage,
} from "@/types";

const QUICK_SECTIONS: { section: string; label: string; badge?: string }[] = [
  { section: "103", label: "Sec. 103 — Punishment for murder" },
  { section: "100", label: "Sec. 100 — Culpable homicide" },
  { section: "61", label: "Sec. 61 — Criminal conspiracy" },
  { section: "303", label: "Sec. 303 — Theft" },
  { section: "309", label: "Sec. 309 — Robbery" },
  { section: "310", label: "Sec. 310 — Dacoity" },
  { section: "106", label: "Sec. 106 — Negligence & 106(2)", badge: "106(2) Excluded" },
];

const SUGGESTED_QUESTIONS: string[] = [
  "What is the punishment for murder under BNS?",
  "Explain criminal conspiracy under Section 61.",
  "What is the punishment for theft?",
  "Explain the difference between robbery and dacoity.",
  "Explain Section 106(2) and its commencement status.",
  "What is Section 24A?",
];

const LANGUAGE_OPTIONS: { value: SupportedLanguage; label: string }[] = [
  { value: "en", label: "English" },
  { value: "hi", label: "हिन्दी (Hindi)" },
  { value: "gu", label: "ગુજરાતી (Gujarati)" },
];

type ActiveViewMode = "answer" | "section";

function BNSPageContent() {
  const searchParams = useSearchParams();
  const initialSectionParam = searchParams.get("section");
  const { isAuthenticated, isLoading: authLoading } = useAuth();

  // Question & answer state
  const [questionInput, setQuestionInput] = useState("");
  const [language, setLanguage] = useState<SupportedLanguage>("en");
  const [topK, setTopK] = useState<number>(5);
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);
  const [lastFailedQuestion, setLastFailedQuestion] = useState<string | null>(null);
  const [answerHistory, setAnswerHistory] = useState<BNSAnswerResult[]>([]);
  const [selectedAnswerIndex, setSelectedAnswerIndex] = useState<number>(0);

  // Exact section lookup state
  const [sectionQuery, setSectionQuery] = useState(initialSectionParam ?? "");
  const [sectionDetail, setSectionDetail] = useState<BNSSectionDetail | null>(null);
  const [loadingSection, setLoadingSection] = useState(false);
  const [sectionError, setSectionError] = useState<string | null>(null);
  const [lastFailedSection, setLastFailedSection] = useState<string | null>(null);

  // Keyword / provision search state
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResult, setSearchResult] = useState<BNSSearchResult | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [lastFailedSearch, setLastFailedSearch] = useState<string | null>(null);

  // Layout & panel state
  const [activeMode, setActiveMode] = useState<ActiveViewMode>("answer");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [mobilePanelOpen, setMobilePanelOpen] = useState(false);

  const handleAsk = useCallback(
    async (overrideQuestion?: string) => {
      const target = (overrideQuestion ?? questionInput).trim();
      setAskError(null);

      if (target.length < 2) {
        setAskError("Enter a BNS question with at least 2 characters.");
        return;
      }
      if (target.length > 4000) {
        setAskError("Question must not exceed 4,000 characters.");
        return;
      }
      if (authLoading || !isAuthenticated) {
        setAskError("Please sign in to query the BNS 2023 Legal Assistant.");
        return;
      }

      if (!overrideQuestion) {
        setQuestionInput("");
      }
      setAsking(true);
      setActiveMode("answer");

      const res = await bnsService.askQuestion({
        question: target,
        topK,
        language,
      });

      setAsking(false);
      if (!res.ok || !res.data) {
        setAskError(
          res.error?.message ?? "Unable to process your BNS question. Please retry."
        );
        setLastFailedQuestion(target);
        return;
      }

      setLastFailedQuestion(null);
      setAnswerHistory((prev) => [res.data!, ...prev]);
      setSelectedAnswerIndex(0);
    },
    [authLoading, isAuthenticated, language, questionInput, topK]
  );

  const handleSectionLookup = useCallback(
    async (rawSection: string) => {
      const cleaned = rawSection.trim();
      setSectionError(null);
      if (!/^\d{1,3}$/.test(cleaned)) {
        setSectionError("Enter a numeric BNS section number (1 to 358).");
        return;
      }
      if (authLoading || !isAuthenticated) {
        setSectionError("Please sign in to inspect BNS sections.");
        return;
      }

      setSectionQuery(cleaned);
      setLoadingSection(true);
      setActiveMode("section");
      setMobilePanelOpen(false);

      const res = await bnsService.getSectionDetail(cleaned);
      setLoadingSection(false);

      if (!res.ok || !res.data) {
        setSectionError(
          res.error?.message ?? `Unable to load BNS Section ${cleaned}.`
        );
        setLastFailedSection(cleaned);
        return;
      }

      setLastFailedSection(null);
      setSectionDetail(res.data);
    },
    [authLoading, isAuthenticated]
  );

  const handleSearch = useCallback(
    async (overrideQuery?: string) => {
      const target = (overrideQuery ?? searchQuery).trim();
      setSearchError(null);
      if (!target) {
        setSearchError("Enter keywords, legal terms, or a section title to search.");
        return;
      }
      if (target.length > 300) {
        setSearchError("Search query must not exceed 300 characters.");
        return;
      }
      if (authLoading || !isAuthenticated) {
        setSearchError("Please sign in to search the BNS corpus.");
        return;
      }

      setSearching(true);
      const res = await bnsService.searchProvisions(target, 10);
      setSearching(false);

      if (!res.ok || !res.data) {
        setSearchError(res.error?.message ?? "BNS search failed. Please retry.");
        setLastFailedSearch(target);
        return;
      }

      setLastFailedSearch(null);
      setSearchResult(res.data);
    },
    [authLoading, isAuthenticated, searchQuery]
  );

  const onSectionFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    void handleSectionLookup(sectionQuery);
  };

  const onSearchFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    void handleSearch();
  };

  const activeAnswer = answerHistory[selectedAnswerIndex] ?? null;

  const renderResearchPanel = () => (
    <div className="flex h-full flex-col bg-[#F5F1E7] text-[#172B3A]">
      <div className="flex items-center justify-between border-b border-[#E3DCCB] px-4 py-3.5">
        <div>
          <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-[#8C7042]">
            BNS 2023 Reference
          </p>
          <p className="text-xs font-semibold text-[#142B42]">
            Search &amp; Section Lookup
          </p>
        </div>
        <button
          type="button"
          onClick={() => setMobilePanelOpen(false)}
          aria-label="Close reference panel"
          className="rounded-lg p-1 text-[#64748B] hover:bg-white lg:hidden"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 space-y-5 overflow-y-auto p-4">
        {/* Exact Section Lookup */}
        <section className="space-y-2">
          <label
            htmlFor="bns-exact-section-input"
            className="flex items-center gap-1.5 text-xs font-semibold text-[#142B42]"
          >
            <Hash className="h-3.5 w-3.5 text-[#8C7042]" />
            <span>Exact Section Lookup (1–358)</span>
          </label>
          <form onSubmit={onSectionFormSubmit} className="flex gap-2">
            <input
              id="bns-exact-section-input"
              type="text"
              inputMode="numeric"
              value={sectionQuery}
              onChange={(e) => {
                setSectionQuery(e.target.value);
                if (sectionError) setSectionError(null);
              }}
              placeholder="e.g. 103 or 106"
              className="min-w-0 flex-1 rounded-lg border border-[#D8D0BE] bg-white px-3 py-1.5 text-xs text-[#142B42] placeholder:text-slate-400 focus:border-[#142B42] focus:outline-none"
            />
            <button
              type="submit"
              disabled={loadingSection}
              className="rounded-lg bg-[#142B42] px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#203C56] disabled:opacity-60"
            >
              {loadingSection ? "..." : "View"}
            </button>
          </form>
        </section>

        {/* Quick Sections */}
        <section className="space-y-2">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Key BNS Sections
          </p>
          <div className="space-y-1">
            {QUICK_SECTIONS.map((item) => (
              <button
                key={item.section}
                type="button"
                onClick={() => void handleSectionLookup(item.section)}
                className={`flex w-full items-center justify-between gap-2 rounded-lg border px-2.5 py-2 text-left text-xs transition-colors ${
                  activeMode === "section" && sectionDetail?.sectionNumber === item.section
                    ? "border-[#142B42] bg-white font-semibold text-[#142B42]"
                    : "border-transparent bg-white/60 text-[#394956] hover:border-[#D8D0BE] hover:bg-white"
                }`}
              >
                <span className="truncate">{item.label}</span>
                {item.badge && (
                  <span className="shrink-0 rounded bg-red-100 px-1.5 py-0.5 text-[10px] font-semibold text-red-800">
                    {item.badge}
                  </span>
                )}
              </button>
            ))}
          </div>
        </section>

        {/* Keyword Search */}
        <section className="space-y-2 border-t border-[#E3DCCB] pt-4">
          <label
            htmlFor="bns-search-input"
            className="flex items-center gap-1.5 text-xs font-semibold text-[#142B42]"
          >
            <Search className="h-3.5 w-3.5 text-[#8C7042]" />
            <span>Search BNS Corpus (BM25)</span>
          </label>
          <form onSubmit={onSearchFormSubmit} className="flex gap-2">
            <input
              id="bns-search-input"
              type="text"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                if (searchError) setSearchError(null);
              }}
              placeholder="e.g. criminal conspiracy, theft"
              className="min-w-0 flex-1 rounded-lg border border-[#D8D0BE] bg-white px-3 py-1.5 text-xs text-[#142B42] placeholder:text-slate-400 focus:border-[#142B42] focus:outline-none"
            />
            <button
              type="submit"
              disabled={searching}
              className="rounded-lg border border-[#142B42] bg-white px-3 py-1.5 text-xs font-semibold text-[#142B42] transition-colors hover:bg-[#142B42] hover:text-white disabled:opacity-60"
            >
              {searching ? "..." : "Find"}
            </button>
          </form>

          {searchError && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-2.5 text-[11px] text-red-800"
            >
              <p>{searchError}</p>
              {lastFailedSearch && (
                <button
                  type="button"
                  onClick={() => void handleSearch(lastFailedSearch)}
                  className="mt-1.5 inline-flex items-center gap-1 font-semibold underline"
                >
                  <RotateCcw className="h-3 w-3" />
                  Retry search
                </button>
              )}
            </div>
          )}

          {searching && (
            <div className="py-3">
              <LoadingIndicator label="Searching BNS 2023 corpus..." />
            </div>
          )}

          {searchResult && !searching && (
            <div className="space-y-2 pt-1">
              <div className="flex items-center justify-between text-[11px] text-[#64748B]">
                <span>
                  {searchResult.hasSufficientContext
                    ? `${searchResult.totalResults} match${searchResult.totalResults === 1 ? "" : "es"}`
                    : "No sufficient BNS matches"}
                </span>
                <BNSStatusBadge status={searchResult.commencementStatus} compact />
              </div>

              {!searchResult.hasSufficientContext ? (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-[11px] text-amber-950">
                  {searchResult.warnings[0] ??
                    "No BNS statutory provision cleared the relevance threshold."}
                </div>
              ) : (
                <div className="space-y-2">
                  {searchResult.results.map((hit) => (
                    <div
                      key={hit.chunkId}
                      className="rounded-lg border border-[#DFD8C8] bg-white p-2.5 text-xs shadow-2xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <p className="font-semibold text-[#142B42]">
                          Sec. {hit.sectionNumber}
                          {hit.subsectionNumber ? `(${hit.subsectionNumber})` : ""}
                          {hit.sectionTitle ? ` — ${hit.sectionTitle}` : ""}
                        </p>
                        <BNSStatusBadge status={hit.commencementStatus} compact />
                      </div>
                      <p className="mt-1 text-[10px] text-[#64748B]">
                        Ch. {hit.chapterNumber} · {formatBNSPageRange(hit.sourcePageStart, hit.sourcePageEnd)}
                      </p>
                      <p className="mt-1.5 line-clamp-2 font-serif text-[11px] text-[#394956]">
                        {hit.excerpt}
                      </p>
                      <div className="mt-2 flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => void handleSectionLookup(hit.sectionNumber)}
                          className="rounded border border-[#D8D0BE] bg-[#FAF8F2] px-2 py-0.5 text-[11px] font-medium text-[#142B42] hover:border-[#142B42]"
                        >
                          Read Section
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setMobilePanelOpen(false);
                            void handleAsk(
                              `Explain Section ${hit.sectionNumber}${
                                hit.subsectionNumber ? `(${hit.subsectionNumber})` : ""
                              } of BNS, 2023${
                                hit.sectionTitle ? ` (${hit.sectionTitle})` : ""
                              }.`
                            );
                          }}
                          className="rounded bg-[#142B42] px-2 py-0.5 text-[11px] font-medium text-white hover:bg-[#203C56]"
                        >
                          Ask AI
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>

        {/* Session Questions List */}
        {answerHistory.length > 0 && (
          <section className="space-y-1.5 border-t border-[#E3DCCB] pt-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              Session Queries ({answerHistory.length})
            </p>
            {answerHistory.map((item, idx) => (
              <button
                key={`${idx}-${item.question.slice(0, 20)}`}
                type="button"
                onClick={() => {
                  setSelectedAnswerIndex(idx);
                  setActiveMode("answer");
                  setMobilePanelOpen(false);
                }}
                className={`block w-full truncate rounded-lg border px-2.5 py-1.5 text-left text-xs transition-colors ${
                  activeMode === "answer" && selectedAnswerIndex === idx
                    ? "border-[#142B42] bg-white font-semibold text-[#142B42]"
                    : "border-transparent bg-white/60 text-[#394956] hover:bg-white"
                }`}
              >
                {item.question}
              </button>
            ))}
          </section>
        )}
      </div>
    </div>
  );

  return (
    <AppShell
      title="BNS 2023 Legal Assistant"
      subtitle="Bharatiya Nyaya Sanhita (Act No. 45 of 2023) — Offline BM25 retrieval & commencement-verified Q&A"
      fullBleed
      surfaceClassName="bg-[#F7F5EF]"
      headerActions={
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setMobilePanelOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#DCD4C0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#142B42] lg:hidden"
          >
            <Menu className="h-3.5 w-3.5" />
            <span>Search / Sections</span>
          </button>
          <button
            type="button"
            onClick={() => setSidebarOpen((prev) => !prev)}
            className="hidden items-center gap-1.5 rounded-lg border border-[#DCD4C0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#142B42] hover:bg-[#FAF8F2] lg:inline-flex"
          >
            {sidebarOpen ? (
              <>
                <PanelLeftClose className="h-3.5 w-3.5" />
                <span>Hide Index</span>
              </>
            ) : (
              <>
                <PanelLeftOpen className="h-3.5 w-3.5" />
                <span>Show Index</span>
              </>
            )}
          </button>
        </div>
      }
    >
      <div className="flex h-[calc(100vh-4rem)] overflow-hidden">
        {/* Desktop BNS Reference Rail */}
        {sidebarOpen && (
          <aside className="hidden w-80 shrink-0 border-r border-[#E3DCCB] lg:block">
            {renderResearchPanel()}
          </aside>
        )}

        {/* Mobile Reference Drawer */}
        {mobilePanelOpen && (
          <div className="fixed inset-0 z-50 flex lg:hidden">
            <div
              className="fixed inset-0 bg-[#142B42]/45"
              onClick={() => setMobilePanelOpen(false)}
              aria-hidden="true"
            />
            <div className="relative z-10 w-80 max-w-[85vw] shadow-2xl">
              {renderResearchPanel()}
            </div>
          </div>
        )}

        {/* Main Workspace */}
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8">
            <div className="mx-auto max-w-4xl space-y-6">
              <DisclaimerBanner compact />

              {/* Editorial Statute Masthead */}
              <div className="rounded-xl border border-[#DFD8C8] bg-white px-6 py-5 shadow-2xs">
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <div>
                    <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-[#8C7042]">
                      THE BHARATIYA NYAYA SANHITA, 2023 · ACT NO. 45 OF 2023
                    </p>
                    <h2 className="constitution-serif mt-1 text-2xl font-bold text-[#142B42]">
                      Statutory Criminal Law Research
                    </h2>
                    <p className="mt-1 text-xs text-[#64748B]">
                      Official Gazette CG-DL-E-25122023-250883 · General commencement 1 July 2024
                      (S.O. 850(E); Section 106(2) NOT IN FORCE)
                    </p>
                  </div>
                  {(activeAnswer || sectionDetail) && (
                    <div className="inline-flex rounded-lg border border-[#DCD4C0] bg-[#FAF8F2] p-0.5 text-xs">
                      <button
                        type="button"
                        onClick={() => setActiveMode("answer")}
                        className={`rounded-md px-3 py-1.5 font-medium transition-colors ${
                          activeMode === "answer"
                            ? "bg-[#142B42] text-white"
                            : "text-[#394956] hover:text-[#142B42]"
                        }`}
                      >
                        Q&amp;A Explanation
                      </button>
                      <button
                        type="button"
                        onClick={() => setActiveMode("section")}
                        disabled={!sectionDetail}
                        className={`rounded-md px-3 py-1.5 font-medium transition-colors disabled:opacity-40 ${
                          activeMode === "section"
                            ? "bg-[#142B42] text-white"
                            : "text-[#394956] hover:text-[#142B42]"
                        }`}
                      >
                        Section Text
                      </button>
                    </div>
                  )}
                </div>

                {/* Suggested BNS Prompts */}
                <div className="mt-4 border-t border-[#EFEAE0] pt-3">
                  <p className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                    <Sparkles className="h-3 w-3 text-[#8C7042]" />
                    <span>Sample Queries</span>
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {SUGGESTED_QUESTIONS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        disabled={asking}
                        onClick={() => void handleAsk(prompt)}
                        className="rounded-full border border-[#DCD4C0] bg-[#FAF8F2] px-3 py-1 text-xs text-[#142B42] transition-colors hover:border-[#B79A60] hover:bg-white disabled:opacity-50"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* Error Banners with Retry */}
              {activeMode === "section" && sectionError && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-xs text-red-900"
                >
                  <div className="flex items-start gap-2">
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
                    <span>{sectionError}</span>
                  </div>
                  {lastFailedSection && (
                    <button
                      type="button"
                      onClick={() => void handleSectionLookup(lastFailedSection)}
                      className="inline-flex items-center gap-1 rounded-lg border border-red-300 bg-white px-3 py-1 font-semibold text-red-800 hover:bg-red-100"
                    >
                      <RotateCcw className="h-3 w-3" />
                      Retry Lookup
                    </button>
                  )}
                </div>
              )}

              {activeMode === "answer" && askError && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-xs text-red-900"
                >
                  <div className="flex items-start gap-2">
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
                    <span>{askError}</span>
                  </div>
                  {lastFailedQuestion && (
                    <button
                      type="button"
                      onClick={() => void handleAsk(lastFailedQuestion)}
                      className="inline-flex items-center gap-1 rounded-lg border border-red-300 bg-white px-3 py-1 font-semibold text-red-800 hover:bg-red-100"
                    >
                      <RotateCcw className="h-3 w-3" />
                      Retry Question
                    </button>
                  )}
                </div>
              )}

              {/* Loading States */}
              {(asking || loadingSection) && (
                <div className="rounded-xl border border-[#DFD8C8] bg-white p-8 shadow-2xs">
                  <LoadingIndicator
                    label={
                      loadingSection
                        ? "Loading exact statutory section from BNS 2023 corpus..."
                        : "Retrieving BNS provisions and preparing grounded explanation..."
                    }
                  />
                </div>
              )}

              {/* Active Content */}
              {!asking &&
                !loadingSection &&
                activeMode === "section" &&
                sectionDetail && (
                  <BNSSectionDetailCard
                    detail={sectionDetail}
                    onAskAboutSection={(sec, title) =>
                      void handleAsk(
                        `Explain BNS Section ${sec}${title ? ` (${title})` : ""} including any commencement status distinctions.`
                      )
                    }
                  />
                )}

              {!asking &&
                !loadingSection &&
                activeMode === "answer" &&
                activeAnswer && (
                  <BNSAnswerView
                    result={activeAnswer}
                    onSelectSection={(sec) => void handleSectionLookup(sec)}
                  />
                )}

              {/* Initial Empty State */}
              {!asking &&
                !loadingSection &&
                ((activeMode === "answer" && !activeAnswer) ||
                  (activeMode === "section" && !sectionDetail)) && (
                  <EmptyState
                    icon={<Gavel className="h-6 w-6 text-[#142B42]" />}
                    title="Ask a BNS 2023 Question or Inspect a Section"
                    description="Submit any criminal-law question below, enter a section number (1–358), or search by offence title. All answers cite retrieved Gazette text and enforce Section 106(2) non-commencement status."
                    action={
                      <button
                        type="button"
                        onClick={() => void handleSectionLookup("106")}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[#142B42] bg-[#142B42] px-4 py-2 text-xs font-semibold text-white hover:bg-[#203C56]"
                      >
                        <BookOpen className="h-3.5 w-3.5 text-[#D4BE90]" />
                        <span>Inspect Section 106 &amp; 106(2) Status</span>
                      </button>
                    }
                  />
                )}
            </div>
          </div>

          {/* Bottom Question Composer */}
          <div className="border-t border-[#E3DCCB] bg-white px-4 py-3 sm:px-8">
            <div className="mx-auto max-w-4xl">
              <ChatInput
                value={questionInput}
                onChange={(val) => {
                  setQuestionInput(val);
                  if (askError) setAskError(null);
                }}
                onSend={() => void handleAsk()}
                disabled={asking}
                isSending={asking}
                showAttachments={false}
                showVoice={false}
                placeholder="Ask about any BNS 2023 section, punishment, definition, or commencement status..."
                footerLeftExtra={
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="inline-flex items-center gap-1.5 rounded-lg border border-[#DCD4C0] bg-[#FAF8F2] px-2.5 py-1 text-xs">
                      <Globe className="h-3.5 w-3.5 text-[#142B42]" />
                      <label htmlFor="bns-lang" className="sr-only">
                        Response Language
                      </label>
                      <select
                        id="bns-lang"
                        value={language}
                        onChange={(e) =>
                          setLanguage(e.target.value as SupportedLanguage)
                        }
                        className="bg-transparent font-medium text-[#142B42] focus:outline-none"
                      >
                        {LANGUAGE_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="inline-flex items-center gap-1.5 rounded-lg border border-[#DCD4C0] bg-[#FAF8F2] px-2.5 py-1 text-xs">
                      <label htmlFor="bns-topk" className="text-[#64748B]">
                        Sources:
                      </label>
                      <select
                        id="bns-topk"
                        value={topK}
                        onChange={(e) => setTopK(Number(e.target.value))}
                        className="bg-transparent font-medium text-[#142B42] focus:outline-none"
                      >
                        <option value={3}>3</option>
                        <option value={5}>5</option>
                        <option value={8}>8</option>
                      </select>
                    </div>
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

export default function BNSPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[#F7F5EF] p-6">
          <LoadingIndicator label="Loading BNS 2023 Legal Assistant..." />
        </div>
      }
    >
      <BNSPageContent />
    </Suspense>
  );
}
