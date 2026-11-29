"use client";

import { useState } from "react";
import { BookOpen, Search, Eye, RotateCcw } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ChatMessage } from "@/components/chat/ChatMessage";
import { ChatInput } from "@/components/chat/ChatInput";
import { SuggestedPrompt } from "@/components/chat/SuggestedPrompt";
import { ConstitutionAnswerCard } from "@/components/constitution/ConstitutionAnswerCard";
import { LoadingIndicator } from "@/components/common/LoadingIndicator";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { DemoBadge } from "@/components/common/StatusBadge";
import {
  CONSTITUTION_SUGGESTED_QUESTIONS,
  DEMO_CONSTITUTION_PREVIEW,
  DEMO_CONVERSATIONS,
} from "@/data/demoData";
import { constitutionService } from "@/services/constitutionService";
import { ChatMessageItem } from "@/types";

const INITIAL_CONSTITUTION_MESSAGE: ChatMessageItem = {
  id: "welcome-constitution",
  role: "assistant",
  content:
    "Welcome to Indian Constitution AI. Ask about any Article, Part, Schedule, Fundamental Right, or Directive Principle of the Constitution of India. Original constitutional text is always presented separately from judicial interpretations.",
  timestamp: "Just now",
};

const QUICK_PARTS = [
  { label: "Part III", title: "Fundamental Rights (Arts. 12–35)" },
  { label: "Part IV", title: "Directive Principles — DPSP (Arts. 36–51)" },
  { label: "Part IVA", title: "Fundamental Duties (Art. 51A)" },
  { label: "Part V", title: "The Union Executive & Judiciary" },
];

export default function ConstitutionAIPage() {
  const [messages, setMessages] = useState<ChatMessageItem[]>([
    INITIAL_CONSTITUTION_MESSAGE,
  ]);
  const [input, setInput] = useState("");
  const [articleSearch, setArticleSearch] = useState("");
  const [isSending, setIsSending] = useState(false);

  const constitutionHistory = DEMO_CONVERSATIONS.filter(
    (c) => c.module === "constitution"
  );

  const handleReset = () => {
    setMessages([INITIAL_CONSTITUTION_MESSAGE]);
    setInput("");
  };

  const handleShowPreview = () => {
    const previewMsg: ChatMessageItem = {
      id: `const-preview-${Date.now()}`,
      role: "assistant",
      content:
        "Below is a demonstration preview of how Constitution AI presents an Article with clear separation between original constitutional text and judicial interpretations. Live answers require the FastAPI backend.",
      timestamp: "Preview",
      isDemo: true,
      constitutionAnswer: DEMO_CONSTITUTION_PREVIEW,
    };
    setMessages((prev) => [...prev, previewMsg]);
  };

  const handleAsk = async (overrideQuestion?: string) => {
    const question = (overrideQuestion ?? input).trim();
    if (!question || isSending) return;

    const nowLabel = new Date().toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });

    const userMsg: ChatMessageItem = {
      id: `const-user-${Date.now()}`,
      role: "user",
      content: question,
      timestamp: nowLabel,
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setIsSending(true);

    const response = await constitutionService.askQuestion({
      question,
      language: "en",
    });
    setIsSending(false);

    if (response.ok && response.data) {
      setMessages((prev) => [
        ...prev,
        {
          ...response.data!.message,
          constitutionAnswer: response.data!.answer,
        },
      ]);
    } else {
      const errorMsg: ChatMessageItem = {
        id: `const-err-${Date.now()}`,
        role: "assistant",
        content:
          response.error?.message ||
          "Unable to connect to the NyayaAI FastAPI backend to retrieve verified Constitutional Articles. Please start the FastAPI server at http://localhost:8000/api/v1, or click 'Preview Answer Format' to inspect the 7-section Article layout.",
        timestamp: nowLabel,
        isError: true,
      };
      setMessages((prev) => [...prev, errorMsg]);
    }
  };

  const handleQuickArticleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    if (!articleSearch.trim()) return;
    handleAsk(`Explain ${articleSearch.trim()} of the Constitution of India`);
    setArticleSearch("");
  };

  return (
    <AppShell
      title="Indian Constitution AI"
      subtitle="Explore the Constitution of India, one Article at a time."
      fullBleed
      headerActions={
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleShowPreview}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#142B42] hover:bg-[#F7F9FC]"
          >
            <Eye className="h-3.5 w-3.5 text-[#16A34A]" />
            <span className="hidden sm:inline">Preview Answer Format</span>
          </button>
          <button
            type="button"
            onClick={handleReset}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#64748B] hover:bg-[#F7F9FC] hover:text-[#172B3A]"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">New Session</span>
          </button>
        </div>
      }
    >
      <div className="flex min-h-[calc(100vh-4rem)] flex-1 overflow-hidden">
        {/* Left Constitutional Reference Rail (Desktop lg+) */}
        <aside className="hidden w-72 shrink-0 flex-col border-r border-[#E2E8F0] bg-white lg:flex">
          <div className="border-b border-[#E2E8F0] p-4">
            <span className="inline-flex items-center gap-1.5 rounded-md bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#16A34A]">
              <BookOpen className="h-3 w-3" />
              Module 2 · Constitution Tutor
            </span>
            <h2 className="mt-2 text-sm font-bold text-[#142B42]">
              Article &amp; Topic Lookup
            </h2>

            <form onSubmit={handleQuickArticleSearch} className="relative mt-3">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#64748B]" />
              <input
                type="text"
                value={articleSearch}
                onChange={(e) => setArticleSearch(e.target.value)}
                placeholder="e.g. Article 21, Article 32..."
                className="w-full rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] py-2 pl-8 pr-3 text-xs text-[#172B3A] placeholder:text-[#64748B] focus:border-[#16A34A] focus:bg-white focus:outline-none"
              />
            </form>
          </div>

          <div className="flex-1 space-y-5 overflow-y-auto p-4">
            <div>
              <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                Key Constitutional Parts
              </p>
              <div className="space-y-1.5">
                {QUICK_PARTS.map((part) => (
                  <button
                    key={part.label}
                    type="button"
                    onClick={() =>
                      handleAsk(`Explain ${part.label}: ${part.title}`)
                    }
                    className="w-full rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] px-3 py-2 text-left transition-colors hover:border-[#16A34A]/50 hover:bg-emerald-50/40"
                  >
                    <p className="font-mono text-xs font-semibold text-[#142B42]">
                      {part.label}
                    </p>
                    <p className="text-[11px] text-[#64748B]">{part.title}</p>
                  </button>
                ))}
              </div>
            </div>

            <div>
              <div className="mb-2 flex items-center justify-between">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                  Recent Study Sessions
                </p>
                <DemoBadge label="Demo" />
              </div>
              <div className="space-y-1.5">
                {constitutionHistory.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => handleAsk(item.title)}
                    className="w-full rounded-xl border border-transparent px-2.5 py-2 text-left transition-colors hover:border-[#E2E8F0] hover:bg-[#F7F9FC]"
                  >
                    <p className="truncate text-xs font-medium text-[#172B3A]">
                      {item.title}
                    </p>
                    <p className="text-[11px] text-[#64748B]">
                      {item.updatedAt}
                    </p>
                  </button>
                ))}
              </div>
            </div>
          </div>
        </aside>

        {/* Main Constitutional Study Chat */}
        <div className="flex min-w-0 flex-1 flex-col bg-[#F7F9FC]">
          {/* Header Banner */}
          <div className="border-b border-[#E2E8F0] bg-white px-4 py-3.5 sm:px-6">
            <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  <span className="rounded-md bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#16A34A]">
                    Module 2
                  </span>
                  <h2 className="text-sm font-semibold text-[#142B42] lg:hidden">
                    Indian Constitution AI
                  </h2>
                </div>
                <p className="mt-0.5 text-xs text-[#64748B]">
                  Explore the Constitution of India, one Article at a time.
                </p>
              </div>
              <DisclaimerBanner compact className="hidden md:flex" />
            </div>
          </div>

          {/* Messages */}
          <div className="flex-1 overflow-y-auto px-4 py-5 sm:px-6">
            <div className="mx-auto max-w-4xl space-y-5">
              {messages.map((msg) => (
                <ChatMessage
                  key={msg.id}
                  message={msg}
                  extraContent={
                    msg.constitutionAnswer ? (
                      <ConstitutionAnswerCard
                        answer={msg.constitutionAnswer}
                        onSelectRelatedArticle={(prompt) => handleAsk(prompt)}
                      />
                    ) : undefined
                  }
                />
              ))}

              {messages.length === 1 && (
                <div className="pt-2">
                  <p className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-[#64748B]">
                    Suggested constitutional questions
                  </p>
                  <div className="grid gap-2.5 sm:grid-cols-2">
                    {CONSTITUTION_SUGGESTED_QUESTIONS.map((q) => (
                      <SuggestedPrompt
                        key={q}
                        text={q}
                        onSelect={(text) => handleAsk(text)}
                      />
                    ))}
                  </div>
                </div>
              )}

              {isSending && (
                <div className="pl-11">
                  <LoadingIndicator label="Querying Constitutional Corpus via FastAPI..." />
                </div>
              )}
            </div>
          </div>

          {/* Input */}
          <div className="border-t border-[#E2E8F0] bg-white p-3 sm:p-4">
            <div className="mx-auto max-w-4xl">
              <ChatInput
                value={input}
                onChange={setInput}
                onSend={() => handleAsk()}
                disabled={isSending}
                showAttachments={false}
                placeholder="Ask about an Article, Fundamental Right, or Constitutional concept..."
              />
            </div>
          </div>
        </div>
      </div>
    </AppShell>
  );
}

