"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  Plus,
  MessageSquare,
  PanelRightOpen,
  Briefcase,
  RefreshCw,
  RotateCcw,
  Globe,
  AlertCircle,
  Info,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ChatMessage } from "@/components/chat/ChatMessage";
import { ChatInput } from "@/components/chat/ChatInput";
import { LoadingIndicator } from "@/components/common/LoadingIndicator";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { EmergencyGuidanceBanner } from "@/components/complaint/EmergencyGuidanceBanner";
import { CaseInformationPanel } from "@/components/complaint/CaseInformationPanel";
import { LegalAssessmentView } from "@/components/complaint/LegalAssessmentView";
import { CitationCard } from "@/components/complaint/CitationCard";
import { useAuth } from "@/context/AuthContext";
import { complaintService } from "@/services/complaintService";
import { caseService } from "@/services/caseService";
import { citationToSourceReference } from "@/services/mappers";
import {
  CaseInformation,
  ChatMessageItem,
  ConversationSummary,
  LegalCase,
  SupportedLanguage,
} from "@/types";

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

const INITIAL_WELCOME_MESSAGE: ChatMessageItem = {
  id: "msg-welcome",
  role: "assistant",
  content:
    "Welcome to the NyayaAI Legal Complaint Assistant. Describe your legal issue or incident in plain language — including approximate date, location, and key facts. I will extract structured details, retrieve available constitutional context, and highlight missing information. (Preliminary legal information only; not a substitute for an advocate.)",
  timestamp: "Ready",
};

const EMPTY_CASE_INFORMATION: CaseInformation = {
  caseCategory: "Awaiting intake",
  incidentDate: "Not provided",
  location: "Not provided",
  partiesInvolved: [],
  extractedFacts: [],
  missingInformation: [],
  evidenceUploaded: [],
  analysisStatus: "Analysis Pending",
  stage: "initial_complaint",
};

const LANGUAGE_OPTIONS: { value: SupportedLanguage; label: string }[] = [
  { value: "en", label: "English" },
  { value: "hi", label: "हिन्दी (Hindi)" },
  { value: "gu", label: "ગુજરાતી (Gujarati)" },
];

const SUGGESTED_STARTERS = [
  "On 15 August 2024 in Mumbai, someone threatened me online and demanded money. What legal steps should I document?",
  "A buyer did not pay after receiving goods in January 2025. What facts and documents should I organize?",
  "I want to understand constitutional safeguards around police arrest and detention in India.",
];

function ComplaintAssistantContent() {
  const searchParams = useSearchParams();
  const requestedConversationId = searchParams.get("conversationId");
  const { isAuthenticated, isLoading: authLoading } = useAuth();

  const [messages, setMessages] = useState<ChatMessageItem[]>([
    INITIAL_WELCOME_MESSAGE,
  ]);
  const [input, setInput] = useState("");
  const [language, setLanguage] = useState<SupportedLanguage>("en");
  const [activeConversationId, setActiveConversationId] = useState<string | null>(
    null
  );
  const [caseInfo, setCaseInfo] = useState<CaseInformation>(EMPTY_CASE_INFORMATION);
  const [attachedFile, setAttachedFile] = useState<string | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [isEmergency, setIsEmergency] = useState(false);
  const [emergencyDismissed, setEmergencyDismissed] = useState(false);
  const [lastFailedMessage, setLastFailedMessage] = useState<string | null>(null);

  // History + Cases sidebar state
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [savedCases, setSavedCases] = useState<LegalCase[]>([]);
  const [loadingSidebar, setLoadingSidebar] = useState(false);
  const [loadingThread, setLoadingThread] = useState(false);
  const [sidebarError, setSidebarError] = useState<string | null>(null);

  // Mobile/Responsive Panel Toggles
  const [showRightPanel, setShowRightPanel] = useState(true);
  const [mobileHistoryOpen, setMobileHistoryOpen] = useState(false);

  const loadSidebarData = useCallback(async () => {
    setLoadingSidebar(true);
    setSidebarError(null);
    const [convRes, caseRes] = await Promise.all([
      complaintService.listConversations(),
      caseService.listCases(),
    ]);

    if (convRes.ok && convRes.data) {
      setConversations(convRes.data);
    } else if (convRes.error) {
      setSidebarError(convRes.error.message);
    }

    if (caseRes.ok && caseRes.data) {
      setSavedCases(caseRes.data);
    }
    setLoadingSidebar(false);
  }, []);

  const handleLoadConversation = useCallback(async (conversationId: string) => {
    setLoadingThread(true);
    setSidebarError(null);
    setLastFailedMessage(null);
    const res = await complaintService.getConversation(conversationId);
    setLoadingThread(false);

    if (!res.ok || !res.data) {
      setSidebarError(
        res.error?.message ?? "Unable to load selected complaint conversation."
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
        : [INITIAL_WELCOME_MESSAGE]
    );

    const hasEmergencyMsg = res.data.messages.some((m) => m.isEmergency);
    setIsEmergency(hasEmergencyMsg);
    setEmergencyDismissed(false);

    const lastAssessmentMsg = [...res.data.messages]
      .reverse()
      .find((m) => Boolean(m.assessment));

    if (res.data.caseInformation) {
      setCaseInfo(res.data.caseInformation);
    } else if (lastAssessmentMsg?.assessment) {
      setCaseInfo({
        caseCategory: res.data.title,
        incidentDate: "Review narrative",
        location: "Review narrative",
        partiesInvolved: [],
        extractedFacts: [lastAssessmentMsg.assessment.complaintSummary],
        missingInformation: lastAssessmentMsg.assessment.missingInformation,
        evidenceUploaded: [],
        analysisStatus: hasEmergencyMsg
          ? "Emergency Flagged"
          : "Information Required",
        stage: hasEmergencyMsg ? "emergency_triage" : "preliminary_assessment",
        temporalStatuteGuidance:
          lastAssessmentMsg.assessment.ipcBnsTemporalNote,
      });
    } else {
      setCaseInfo({
        ...EMPTY_CASE_INFORMATION,
        caseCategory: res.data.title,
        analysisStatus: hasEmergencyMsg ? "Emergency Flagged" : "Active",
      });
    }

    setMobileHistoryOpen(false);
  }, []);

  useEffect(() => {
    if (authLoading || !isAuthenticated) return;
    let active = true;
    const fetchInitialSidebar = async () => {
      const [convRes, caseRes] = await Promise.all([
        complaintService.listConversations(),
        caseService.listCases(),
      ]);
      if (!active) return;

      if (convRes.ok && convRes.data) {
        setConversations(convRes.data);
      } else if (convRes.error) {
        setSidebarError(convRes.error.message);
      }

      if (caseRes.ok && caseRes.data) {
        setSavedCases(caseRes.data);
      }
      setLoadingSidebar(false);
    };
    void fetchInitialSidebar();
    return () => {
      active = false;
    };
  }, [authLoading, isAuthenticated]);

  useEffect(() => {
    if (authLoading || !isAuthenticated || !requestedConversationId) return;
    let active = true;
    const fetchRequestedThread = async () => {
      const res = await complaintService.getConversation(requestedConversationId);
      if (!active) return;
      if (!res.ok || !res.data) {
        setSidebarError(
          res.error?.message ?? "Unable to load selected complaint conversation."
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
          : [INITIAL_WELCOME_MESSAGE]
      );

      const hasEmergencyMsg = res.data.messages.some((m) => m.isEmergency);
      setIsEmergency(hasEmergencyMsg);
      setEmergencyDismissed(false);

      const lastAssessmentMsg = [...res.data.messages]
        .reverse()
        .find((m) => Boolean(m.assessment));

      if (res.data.caseInformation) {
        setCaseInfo(res.data.caseInformation);
      } else if (lastAssessmentMsg?.assessment) {
        setCaseInfo({
          caseCategory: res.data.title,
          incidentDate: "Review narrative",
          location: "Review narrative",
          partiesInvolved: [],
          extractedFacts: [lastAssessmentMsg.assessment.complaintSummary],
          missingInformation: lastAssessmentMsg.assessment.missingInformation,
          evidenceUploaded: [],
          analysisStatus: hasEmergencyMsg
            ? "Emergency Flagged"
            : "Information Required",
          stage: hasEmergencyMsg
            ? "emergency_triage"
            : "preliminary_assessment",
          temporalStatuteGuidance:
            lastAssessmentMsg.assessment.ipcBnsTemporalNote,
        });
      } else {
        setCaseInfo({
          ...EMPTY_CASE_INFORMATION,
          caseCategory: res.data.title,
          analysisStatus: hasEmergencyMsg ? "Emergency Flagged" : "Active",
        });
      }
      setMobileHistoryOpen(false);
    };
    void fetchRequestedThread();
    return () => {
      active = false;
    };
  }, [authLoading, isAuthenticated, requestedConversationId]);

  const handleAttachFile = (file: File) => {
    setAttachedFile(file.name);
    setCaseInfo((prev) => ({
      ...prev,
      evidenceUploaded: prev.evidenceUploaded.includes(file.name)
        ? prev.evidenceUploaded
        : [...prev.evidenceUploaded, `${file.name} (local ref — OCR pending)`],
    }));
  };

  const handleNewConversation = () => {
    setActiveConversationId(null);
    setMessages([INITIAL_WELCOME_MESSAGE]);
    setCaseInfo(EMPTY_CASE_INFORMATION);
    setAttachedFile(null);
    setIsEmergency(false);
    setEmergencyDismissed(false);
    setLastFailedMessage(null);
    setMobileHistoryOpen(false);
  };

  const handleSend = async (overrideMessage?: string) => {
    const trimmed = (overrideMessage ?? input).trim();
    if (!trimmed || isSending) return;

    setLastFailedMessage(null);

    const meta = createLocalMessageMeta("user");
    const userMsg: ChatMessageItem = {
      id: meta.id,
      role: "user",
      content: attachedFile
        ? `${trimmed}\n\n[Local file noted: ${attachedFile} — Document OCR/upload is not processed on backend yet]`
        : trimmed,
      timestamp: meta.timestamp,
    };

    setMessages((prev) => [...prev, userMsg]);
    if (!overrideMessage) setInput("");
    setAttachedFile(null);
    setIsSending(true);

    const res = await complaintService.sendMessage({
      conversationId: activeConversationId ?? undefined,
      message: trimmed,
      language,
    });

    setIsSending(false);

    if (res.ok && res.data) {
      setActiveConversationId(res.data.conversationId);
      setCaseInfo((prev) => ({
        ...res.data!.caseInformation,
        evidenceUploaded:
          res.data!.caseInformation.evidenceUploaded.length > 0
            ? res.data!.caseInformation.evidenceUploaded
            : prev.evidenceUploaded,
      }));

      if (res.data.isEmergency) {
        setIsEmergency(true);
        setEmergencyDismissed(false);
      }

      const assistantMsg: ChatMessageItem = {
        ...res.data.message,
        assessment: res.data.assessment,
      };
      setMessages((prev) => [...prev, assistantMsg]);
      void loadSidebarData();
      return;
    }

    setLastFailedMessage(trimmed);
    const errMeta = createLocalMessageMeta("err");
    setMessages((prev) => [
      ...prev,
      {
        id: errMeta.id,
        role: "assistant",
        content:
          res.error?.message ||
          "Unable to reach the FastAPI complaint assistant endpoint. Please verify the backend server is running and retry.",
        timestamp: errMeta.timestamp,
        isError: true,
      },
    ]);
  };

  return (
    <AppShell
      title="Legal Complaint Assistant"
      subtitle="Structured legal intake, fact organization & grounded constitutional information"
      fullBleed
      headerActions={
        <div className="flex items-center gap-2">
          <div className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] px-2.5 py-1 text-xs">
            <Globe className="h-3.5 w-3.5 text-[#203C56]" />
            <label htmlFor="complaint-lang" className="sr-only">
              Response Language
            </label>
            <select
              id="complaint-lang"
              value={language}
              onChange={(e) => setLanguage(e.target.value as SupportedLanguage)}
              className="bg-transparent font-medium text-[#142B42] focus:outline-none"
            >
              {LANGUAGE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
          <button
            type="button"
            onClick={() => setMobileHistoryOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#142B42] hover:bg-[#F7F9FC] xl:hidden"
          >
            <MessageSquare className="h-3.5 w-3.5" />
            History
          </button>
          <button
            type="button"
            onClick={() => setShowRightPanel((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#142B42] hover:bg-[#F7F9FC]"
          >
            <PanelRightOpen className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">
              {showRightPanel ? "Hide Case Panel" : "Show Case Panel"}
            </span>
          </button>
        </div>
      }
    >
      <div className="flex h-[calc(100vh-4rem)] min-h-[540px] flex-1 overflow-hidden">
        {/* Left Sidebar: Saved Cases & Conversations (Desktop) */}
        <aside className="hidden w-68 shrink-0 flex-col border-r border-[#E2E8F0] bg-white xl:flex">
          <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3.5">
            <span className="text-xs font-semibold uppercase tracking-wider text-[#64748B]">
              Complaint Threads
            </span>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => void loadSidebarData()}
                disabled={loadingSidebar}
                title="Refresh conversations"
                className="rounded-lg p-1.5 text-[#64748B] hover:bg-[#F7F9FC] hover:text-[#142B42]"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${loadingSidebar ? "animate-spin" : ""}`}
                />
              </button>
              <button
                type="button"
                onClick={handleNewConversation}
                className="inline-flex items-center gap-1 rounded-lg bg-[#142B42] px-2.5 py-1 text-xs font-medium text-white hover:bg-[#203C56]"
              >
                <Plus className="h-3.5 w-3.5" />
                New
              </button>
            </div>
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto p-3">
            {sidebarError && (
              <div className="flex items-start gap-1.5 rounded-lg border border-red-200 bg-red-50 p-2 text-[11px] text-red-700">
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{sidebarError}</span>
              </div>
            )}

            <div>
              <p className="mb-1.5 px-1 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                Conversations
              </p>
              {loadingSidebar && conversations.length === 0 ? (
                <LoadingIndicator size="sm" label="Loading..." />
              ) : conversations.length === 0 ? (
                <p className="rounded-xl border border-dashed border-[#E2E8F0] p-3 text-xs text-[#64748B]">
                  No complaint conversations yet.
                </p>
              ) : (
                <div className="space-y-1.5">
                  {conversations.map((conv) => (
                    <button
                      key={conv.id}
                      type="button"
                      onClick={() => void handleLoadConversation(conv.id)}
                      className={`w-full rounded-xl border p-2.5 text-left transition-colors ${activeConversationId === conv.id
                        ? "border-[#2563EB] bg-blue-50/60"
                        : "border-[#E2E8F0] bg-[#F7F9FC] hover:bg-slate-100/70"
                        }`}
                    >
                      <p className="truncate text-xs font-semibold text-[#142B42]">
                        {conv.title}
                      </p>
                      <p className="mt-0.5 truncate text-[11px] text-[#64748B]">
                        {conv.preview || "Saved intake conversation"}
                      </p>
                      <span className="mt-1 block text-[10px] text-[#64748B]">
                        {conv.updatedAt}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div>
              <p className="mb-1.5 px-1 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                Saved Complaints
              </p>
              {savedCases.length === 0 ? (
                <p className="rounded-xl border border-dashed border-[#E2E8F0] p-3 text-xs text-[#64748B]">
                  No formal complaints filed yet.
                </p>
              ) : (
                <div className="space-y-1.5">
                  {savedCases.map((c) => (
                    <div
                      key={c.id}
                      className="rounded-xl border border-[#E2E8F0] bg-white p-2.5 text-xs"
                    >
                      <div className="flex items-center gap-1.5 font-semibold text-[#142B42]">
                        <Briefcase className="h-3.5 w-3.5 text-[#2563EB]" />
                        <span className="truncate">{c.title}</span>
                      </div>
                      <p className="mt-0.5 text-[11px] text-[#64748B]">
                        {c.category} · {c.status}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </aside>

        {/* Mobile History Slide-down Bar */}
        {mobileHistoryOpen && (
          <div className="fixed inset-x-0 top-16 z-40 border-b border-[#E2E8F0] bg-white p-4 shadow-lg xl:hidden">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold text-[#142B42]">
                Your Complaint Conversations
              </span>
              <button
                type="button"
                onClick={handleNewConversation}
                className="inline-flex items-center gap-1 rounded-lg bg-[#142B42] px-2.5 py-1 text-xs font-medium text-white"
              >
                <Plus className="h-3.5 w-3.5" /> New
              </button>
            </div>
            {conversations.length === 0 ? (
              <p className="text-xs text-[#64748B]">
                No saved complaint conversations yet.
              </p>
            ) : (
              <div className="grid max-h-56 gap-2 overflow-y-auto sm:grid-cols-2">
                {conversations.map((conv) => (
                  <button
                    key={conv.id}
                    type="button"
                    onClick={() => void handleLoadConversation(conv.id)}
                    className="rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] p-2.5 text-left"
                  >
                    <p className="truncate text-xs font-semibold text-[#142B42]">
                      {conv.title}
                    </p>
                    <p className="mt-0.5 text-[11px] text-[#64748B]">
                      {conv.updatedAt}
                    </p>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Center: Main Legal Chat Workspace */}
        <div className="flex min-w-0 flex-1 flex-col bg-[#F7F9FC]">
          <div className="flex-1 overflow-y-auto px-4 py-5 sm:px-6">
            <div className="mx-auto max-w-3xl space-y-5">
              {/* Honest Corpus & OCR Scope Notice */}
              <div className="flex items-start gap-2.5 rounded-xl border border-[#E2E8F0] bg-white px-3.5 py-2.5 text-xs text-[#64748B]">
                <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#2563EB]" />
                <span>
                  Current RAG index covers the <strong>Constitution of India</strong>.
                  Criminal/statutory datasets (BNS, BNSS, BSA, IPC, CrPC) and
                  uploaded-document OCR are not yet indexed; limitations are
                  disclosed explicitly in every assessment.
                </span>
              </div>

              {isEmergency && !emergencyDismissed && (
                <EmergencyGuidanceBanner
                  onAcknowledgeSafe={() => setEmergencyDismissed(true)}
                />
              )}

              {loadingThread ? (
                <div className="flex justify-center py-8">
                  <LoadingIndicator label="Loading complaint conversation history..." />
                </div>
              ) : (
                messages.map((msg) => {
                  const extraContent = msg.assessment ? (
                    <LegalAssessmentView assessment={msg.assessment} />
                  ) : (msg.citations && msg.citations.length > 0) ||
                    (msg.limitations && msg.limitations.length > 0) ? (
                    <div className="space-y-2.5">
                      {msg.limitations && msg.limitations.length > 0 && (
                        <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-xs text-amber-900">
                          <p className="font-semibold">Scope &amp; Corpus Limitations</p>
                          <ul className="mt-1 list-disc space-y-0.5 pl-4">
                            {msg.limitations.map((lim, idx) => (
                              <li key={idx}>{lim}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {msg.citations && msg.citations.length > 0 && (
                        <div className="space-y-2">
                          {msg.citations.map((cit) => (
                            <CitationCard
                              key={cit.sourceId}
                              source={citationToSourceReference(cit)}
                            />
                          ))}
                        </div>
                      )}
                    </div>
                  ) : undefined;

                  return (
                    <ChatMessage
                      key={msg.id}
                      message={msg}
                      extraContent={extraContent}
                    />
                  );
                })
              )}

              {messages.length === 1 && !activeConversationId && (
                <div className="rounded-2xl border border-[#E2E8F0] bg-white p-4">
                  <p className="text-xs font-semibold text-[#142B42]">
                    Try a structured intake prompt
                  </p>
                  <div className="mt-2.5 space-y-2">
                    {SUGGESTED_STARTERS.map((starter) => (
                      <button
                        key={starter}
                        type="button"
                        onClick={() => void handleSend(starter)}
                        disabled={isSending}
                        className="block w-full rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] px-3 py-2 text-left text-xs text-[#172B3A] transition-colors hover:border-[#2563EB]/40 hover:bg-blue-50/40"
                      >
                        {starter}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {lastFailedMessage && !isSending && (
                <div className="flex justify-start pl-11">
                  <button
                    type="button"
                    onClick={() => void handleSend(lastFailedMessage)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-white px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    Retry Last Message
                  </button>
                </div>
              )}

              {isSending && (
                <div className="flex items-start gap-3">
                  <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#142B42] text-white text-xs font-bold">
                    AI
                  </div>
                  <div className="rounded-2xl border border-[#E2E8F0] bg-white px-4 py-3">
                    <LoadingIndicator
                      size="sm"
                      label="Organizing facts and checking legal safeguards..."
                    />
                  </div>
                </div>
              )}

              <DisclaimerBanner compact />
            </div>
          </div>

          {/* Bottom Message Input */}
          <div className="border-t border-[#E2E8F0] bg-white px-4 py-3 sm:px-6">
            <div className="mx-auto max-w-3xl">
              <ChatInput
                value={input}
                onChange={setInput}
                onSend={() => void handleSend()}
                disabled={isSending || loadingThread}
                onAttachFile={handleAttachFile}
                attachedFileName={attachedFile}
                onClearAttachment={() => setAttachedFile(null)}
                placeholder="Describe what happened, dates, location, and documents you hold..."
              />
            </div>
          </div>
        </div>

        {/* Right Side Panel: Live Case Analysis Panel */}
        {showRightPanel && (
          <div className="hidden lg:flex">
            <CaseInformationPanel
              caseInfo={caseInfo}
              onClose={() => setShowRightPanel(false)}
            />
          </div>
        )}
      </div>
    </AppShell>
  );
}

export default function ComplaintAssistantPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[#F7F9FC] p-6">
          <LoadingIndicator label="Loading Legal Complaint Assistant..." />
        </div>
      }
    >
      <ComplaintAssistantContent />
    </Suspense>
  );
}
