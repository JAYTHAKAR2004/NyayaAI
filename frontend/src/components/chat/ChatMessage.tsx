"use client";

import { ReactNode } from "react";
import { Scale, User, AlertTriangle } from "lucide-react";
import { ChatMessageItem } from "@/types";
import { DemoBadge } from "@/components/common/StatusBadge";

interface ChatMessageProps {
  message: ChatMessageItem;
  extraContent?: ReactNode;
  hideContentBubble?: boolean;
}

export function ChatMessage({
  message,
  extraContent,
  hideContentBubble = false,
}: ChatMessageProps) {
  const isUser = message.role === "user";
  const showBubble = !(hideContentBubble && extraContent && !isUser && !message.isError);

  return (
    <div
      className={`flex gap-3 ${isUser ? "flex-row-reverse" : "flex-row"}`}
    >
      {/* Avatar */}
      <div
        className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${
          isUser
            ? "bg-[#203C56] text-white"
            : message.isError
              ? "bg-red-50 text-red-600 border border-red-200"
              : "border border-[#B79A60]/40 bg-[#142B42] text-[#F7F5EF]"
        }`}
      >
        {isUser ? (
          <User className="h-4 w-4" />
        ) : message.isError ? (
          <AlertTriangle className="h-4 w-4" />
        ) : (
          <Scale className="h-4 w-4" />
        )}
      </div>

      {/* Bubble */}
      <div
        className={`flex max-w-[88%] flex-col space-y-2 sm:max-w-[82%] ${
          isUser ? "items-end" : "items-start"
        }`}
      >
        {showBubble && (
          <div
            className={`rounded-xl px-4 py-3 text-sm leading-relaxed ${
              isUser
                ? "bg-[#142B42] text-white"
                : message.isError
                  ? "border border-red-200 bg-red-50/70 text-red-900"
                  : "border border-[#E2E8F0] bg-white text-[#172B3A]"
            }`}
          >
            {message.isDemo && !isUser && (
              <div className="mb-2">
                <DemoBadge label="UI Preview — Backend Required for Live Analysis" />
              </div>
            )}
            <p className="whitespace-pre-wrap">{message.content}</p>
          </div>
        )}

        {extraContent && <div className="w-full">{extraContent}</div>}

        <span className="px-1 text-[11px] text-[#64748B]">
          {message.timestamp}
        </span>
      </div>
    </div>
  );
}

