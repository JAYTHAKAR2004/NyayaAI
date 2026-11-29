"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Plus,
  Search,
  MessageSquareText,
  Briefcase,
  PanelRightOpen,
  PanelLeftOpen,
  FileSearch,
  ShieldAlert,
  X,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ChatMessage } from "@/components/chat/ChatMessage";
import { ChatInput } from "@/components/chat/ChatInput";
import { SuggestedPrompt } from "@/components/chat/SuggestedPrompt";
import { CaseInformationPanel } from "@/components/complaint/CaseInformationPanel";
import { LegalAssessmentView } from "@/components/complaint/LegalAssessmentView";
import { EmergencyGuidanceBanner } from "@/components/complaint/EmergencyGuidanceBanner";
import { LoadingIndicator } from "@/components/common/LoadingIndicator";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { DemoBadge } from "@/components/common/StatusBadge";
import {
  COMPLAINT_SUGGESTED_PROMPTS,
  DEMO_CASE_INFORMATION,
  DEMO_CASES,
  DEMO_CONVERSATIONS,
  DEMO_LEGAL_ASSESSMENT_TEMPLATE,
  EMERGENCY_KEYWORDS,
} from "@/data/demoData";
import { complaintService } from "@/services/complaintService";
import { CaseInformation, ChatMessageItem } from "@/types";

const INITIAL_WELCOME_MESSAGE: ChatMessageItem = {
  id: "welcome-complaint",
  role: "assistant",
  content:
    "Hello! I'm NyayaAI's Legal Complaint Assistant. You can describe your situation in your own words. I'll help you organize the facts and understand potentially relevant legal provisions.",
  timestamp: "Just now",
  stage: "initial_complaint",
};

export default function ComplaintAssistantPage() {
  const [messages, setMessages] = useState<ChatMessageItem[]>([
    INITIAL_WELCOME_MESSAGE,
  ]);
  const [input, setInput] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [showCasePanel, setShowCasePanel] = useState(true);
  const [showHistoryDrawer, setShowHistoryDrawer] = useState(false);
  const [historySearch, setHistorySearch] = useState("");
  const [attachedFile, setAttachedFile] = useState<File | null>(null);
  const [showEmergencyNotice, setShowEmergencyNotice] = useState(false);
  const [caseInfo, setCaseInfo] = useState<CaseInformation>(
    DEMO_CASE_INFORMATION
  );

  const complaintHistory = DEMO_CONVERSATIONS.filter(
    (c) =>
      c.module === "complaint" &&
      c.title.toLowerCase().includes(historySearch.toLowerCase())
  );

  const detectEmergency = (text: string) => {
    const lower = text.toLowerCase();
    return EMERGENCY_KEYWORDS.some((kw) => lower.includes(kw));
  };

  const handleNewComplaint = () => {
    setMessages([INITIAL_WELCOME_MESSAGE]);
    setInput("");
    setAttachedFile(null);
    setShowEmergencyNotice(false);
    setCaseInfo({
      ...DEMO_CASE_INFORMATION,
      stage: "initial_complaint",
    });
    setShowHistoryDrawer(false);
  };

  const handlePreviewAssessment = () => {
    const previewMsg: ChatMessageItem = {
      id: `demo-assessment-${Date.now()}`,
      role: "assistant",
      content:
        "Below is a demonstration preview of NyayaAI's 8-section structured legal assessment layout. Connect the FastAPI backend to generate live, citation-verified assessments.",
      timestamp: "Preview",
      isDemo: true,
      stage: "preliminary_assessment",
      assessment: DEMO_LEGAL_ASSESSMENT_TEMPLATE,
    };
    setMessages((prev) => [...prev, previewMsg]);
    setCaseInfo((prev) => ({
      ...prev,
      stage: "preliminary_assessment",
    }));
  };

  const handleSend = async (overrideText?: string) => {
    const text = (overrideText ?? input).trim();
    if (!text || isSending) return;

    const nowLabel = new Date().toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });

    const userMsg: ChatMessageItem = {
      id: `user-${Date.now()}`,
      role: "user",
      content: attachedFile ? `${text}\n\n[Attached file: ${attachedFile.name}]` : text,
      timestamp: nowLabel,
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");

    if (attachedFile) {
      setCaseInfo((prev) => ({
        ...prev,
        evidenceUploaded: [
          ...prev.evidenceUploaded,
          `${attachedFile.name} (Local preview — awaiting backend OCR)`,
        ],
      }));
      setAttachedFile(null);
    }

    // Immediate client-side safety guardrail for urgent danger keywords
    if (detectEmergency(text)) {
      setShowEmergencyNotice(true);
    }

    setIsSending(true);
    const response = await complaintService.sendMessage({
      message: text,
      language: "en",
    });
    setIsSending(false);

    if (response.ok && response.data) {
      if (response.data.isEmergency) {
        setShowEmergencyNotice(true);
      }
      if (response.data.caseInformation) {
        setCaseInfo(response.data.caseInformation);
      }
      setMessages((prev) => [...prev, response.data!.message]);
    } else {
      const errorMsg: ChatMessageItem = {
        id: `err-${Date.now()}`,
        role: "assistant",
        content:
          response.error?.message ||
          "Unable to reach the NyayaAI FastAPI backend. No live legal analysis was performed. Start the FastAPI server at http://localhost:8000/api/v1, or use 'Preview Assessment Layout' above to inspect the structured output UI.",
        timestamp: nowLabel,
        isError: true,
      };
      setMessages((prev) => [...prev, errorMsg]);
    }
  };

  const leftSidebarContent = (
    <div className="flex h-full flex-col border-r border-[#E2E8F0] bg-white">
      <div className="border-b border-[#E2E8F0] p-3.5">
        <button
          type="button"
          onClick={handleNewComplaint}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#142B42] px-3.5 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-[#203C56]"
        >
          <Plus className="h-4 w-4" />
          <span>New Complaint</span>
        </button>

        <div className="relative mt-3">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#64748B]" />
          <input
            type="text"
            value={historySearch}
            onChange={(e) => setHistorySearch(e.target.value)}
            placeholder="Search history..."
            className="w-full rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] py-1.5 pl-8 pr-2.5 text-xs text-[#172B3A] placeholder:text-[#64748B] focus:border-[#2563EB] focus:bg-white focus:outline-none"
          />
        </div>
      </div>

      <div className="flex-1 space-y-5 overflow-y-auto p-3.5">
        {/* Previous Conversations */}
        <div>
          <div className="mb-2 flex items-center justify-between">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              Previous Conversations
            </p>
            <DemoBadge label="Demo" />
          </div>
          <div className="space-y-1.5">
            {complaintHistory.map((conv) => (
              <button
                key={conv.id}
                type="button"
                onClick={() => {
                  setShowHistoryDrawer(false);
                }}
                className="flex w-full items-start gap-2 rounded-xl border border-transparent px-2.5 py-2 text-left transition-colors hover:border-[#E2E8F0] hover:bg-[#F7F9FC]"
              >
                <MessageSquareText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#2563EB]" />
                <div className="min-w-0">
                  <p className="truncate text-xs font-medium text-[#172B3A]">
                    {conv.title}
                  </p>
                  <p className="text-[11px] text-[#64748B]">{conv.updatedAt}</p>
                </div>
              </button>
            ))}
          </div>
        </div>

        {/* Saved Cases */}
        <div>
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Saved Cases
          </p>
          <div className="space-y-1.5">
            {DEMO_CASES.slice(0, 3).map((item) => (
              <Link
                key={item.id}
                href={`/cases/${item.id}`}
                className="flex items-start gap-2 rounded-xl border border-transparent px-2.5 py-2 transition-colors hover:border-[#E2E8F0] hover:bg-[#F7F9FC]"
              >
                <Briefcase className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#203C56]" />
                <div className="min-w-0">
                  <p className="truncate text-xs font-medium text-[#172B3A]">
                    {item.title}
                  </p>
                  <p className="text-[11px] text-[#64748B]">{item.status}</p>
                </div>
              </Link>
            ))}
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <AppShell
      title="AI Legal Complaint Assistant"
      subtitle="Explain your situation. Let's understand the legal issues together."
      fullBleed
      headerActions={
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowHistoryDrawer((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#172B3A] hover:bg-[#F7F9FC] xl:hidden"
          >
            <PanelLeftOpen className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">History</span>
          </button>
          <button
            type="button"
            onClick={handlePreviewAssessment}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#142B42] hover:bg-[#F7F9FC]"
          >
            <FileSearch className="h-3.5 w-3.5 text-[#2563EB]" />
            <span className="hidden sm:inline">Preview Assessment UI</span>
          </button>
          <button
            type="button"
            onClick={() => setShowEmergencyNotice((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs font-medium text-red-700 hover:bg-red-100"
            title="Toggle Emergency 112 Guidance"
          >
            <ShieldAlert className="h-3.5 w-3.5" />
            <span className="hidden md:inline">Emergency 112</span>
          </button>
          {!showCasePanel && (
            <button
              type="button"
              onClick={() => setShowCasePanel(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#142B42] px-2.5 py-1.5 text-xs font-medium text-white hover:bg-[#203C56]"
            >
              <PanelRightOpen className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Case Panel</span>
            </button>
          )}
        </div>
      }
    >
      <div className="relative flex min-h-[calc(100vh-4rem)] flex-1 overflow-hidden">
        {/* Left Complaint Sidebar (Desktop xl+) */}
        <div className="hidden w-64 shrink-0 xl:block">{leftSidebarContent}</div>

        {/* Mobile/Tablet History Drawer */}
        {showHistoryDrawer && (
          <div className="fixed inset-0 z-40 flex xl:hidden">
            <div
              className="fixed inset-0 bg-[#142B42]/40"
              onClick={() => setShowHistoryDrawer(false)}
            />
            <div className="relative z-10 flex w-72 max-w-[85vw] flex-col bg-white shadow-xl">
              <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
                <span className="text-xs font-semibold text-[#142B42]">
                  Complaints &amp; Saved Cases
                </span>
                <button
                  type="button"
                  onClick={() => setShowHistoryDrawer(false)}
                  className="rounded-lg p-1 text-[#64748B] hover:bg-[#F7F9FC]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="flex-1 overflow-hidden">{leftSidebarContent}</div>
            </div>
          </div>
        )}

        {/* Main Chat Area */}
        <div className="flex min-w-0 flex-1 flex-col bg-[#F7F9FC]">
          {/* Module Header Strip (mobile/tablet visibility) */}
          <div className="border-b border-[#E2E8F0] bg-white px-4 py-3 lg:px-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  <span className="rounded-md bg-blue-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#2563EB]">
                    Module 1
                  </span>
                  <h2 className="text-sm font-semibold text-[#142B42] lg:hidden">
                    AI Legal Complaint Assistant
                  </h2>
                </div>
                <p className="mt-0.5 text-xs text-[#64748B]">
                  Explain your situation. Let&apos;s understand the legal issues
                  together.
                </p>
              </div>
              <DisclaimerBanner compact className="hidden md:flex" />
            </div>
          </div>

          {/* Messages Scroll Area */}
          <div className="flex-1 space-y-5 overflow-y-auto px-4 py-5 sm:px-6">
            {showEmergencyNotice && (
              <EmergencyGuidanceBanner
                onAcknowledgeSafe={() => setShowEmergencyNotice(false)}
              />
            )}

            {messages.map((msg) => (
              <ChatMessage
                key={msg.id}
                message={msg}
                extraContent={
                  msg.assessment ? (
                    <LegalAssessmentView assessment={msg.assessment} />
                  ) : undefined
                }
              />
            ))}

            {/* Suggested Prompts when starting */}
            {messages.length === 1 && (
              <div className="pt-2">
                <p className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-[#64748B]">
                  Suggested starting points
                </p>
                <div className="grid gap-2.5 sm:grid-cols-2">
                  {COMPLAINT_SUGGESTED_PROMPTS.map((prompt) => (
                    <SuggestedPrompt
                      key={prompt}
                      text={prompt}
                      onSelect={(text) => handleSend(text)}
                    />
                  ))}
                </div>
              </div>
            )}

            {isSending && (
              <div className="pl-11">
                <LoadingIndicator label="Connecting to NyayaAI backend..." />
              </div>
            )}
          </div>

          {/* Chat Input Area */}
          <div className="border-t border-[#E2E8F0] bg-white p-3 sm:p-4">
            <div className="mx-auto max-w-4xl">
              <ChatInput
                value={input}
                onChange={setInput}
                onSend={() => handleSend()}
                disabled={isSending}
                placeholder="Describe your legal concern in detail..."
                onAttachFile={(file) => setAttachedFile(file)}
                attachedFileName={attachedFile?.name ?? null}
                onClearAttachment={() => setAttachedFile(null)}
              />
            </div>
          </div>
        </div>

        {/* Right Collapsible Case Analysis Panel */}
        {showCasePanel && (
          <div className="hidden lg:block">
            <CaseInformationPanel
              caseInfo={caseInfo}
              onClose={() => setShowCasePanel(false)}
            />
          </div>
        )}
      </div>
    </AppShell>
  );
}

