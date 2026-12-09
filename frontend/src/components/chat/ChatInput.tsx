"use client";

import { KeyboardEvent, ReactNode, useRef } from "react";
import { Send, Paperclip, Mic, Loader2 } from "lucide-react";

interface ChatInputProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  placeholder?: string;
  disabled?: boolean;
  isSending?: boolean;
  onAttachFile?: (file: File) => void;
  showAttachments?: boolean;
  showVoice?: boolean;
  footerLeftExtra?: ReactNode;
  attachedFileName?: string | null;
  onClearAttachment?: () => void;
}

export function ChatInput({
  value,
  onChange,
  onSend,
  placeholder = "Type your message...",
  disabled = false,
  isSending = false,
  onAttachFile,
  showAttachments = true,
  showVoice = true,
  footerLeftExtra,
  attachedFileName,
  onClearAttachment,
}: ChatInputProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (value.trim() && !disabled) {
        onSend();
      }
    }
  };

  return (
    <div className="rounded-2xl border border-[#E2E8F0] bg-white p-2.5 shadow-sm focus-within:border-[#2563EB] focus-within:ring-2 focus-within:ring-[#2563EB]/15">
      {attachedFileName && (
        <div className="mb-2 flex items-center justify-between rounded-lg border border-blue-200 bg-blue-50/70 px-3 py-1.5 text-xs text-[#142B42]">
          <span className="truncate font-medium">
            Attached: {attachedFileName} (Local preview — awaits backend OCR)
          </span>
          {onClearAttachment && (
            <button
              type="button"
              onClick={onClearAttachment}
              className="ml-2 text-[#64748B] hover:text-[#172B3A]"
            >
              Remove
            </button>
          )}
        </div>
      )}

      <textarea
        rows={2}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={placeholder}
        disabled={disabled}
        className="w-full resize-none bg-transparent px-2 py-1 text-sm text-[#172B3A] placeholder:text-[#64748B] focus:outline-none disabled:opacity-60"
      />

      <div className="mt-1.5 flex items-center justify-between border-t border-[#E2E8F0]/70 pt-2">
        <div className="flex items-center gap-1">
          {showAttachments && (
            <>
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,.doc,.docx"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file && onAttachFile) {
                    onAttachFile(file);
                  }
                  e.target.value = "";
                }}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                disabled={disabled}
                title="Attach supporting document (PDF, Image)"
                className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-[#64748B] transition-colors hover:bg-[#F7F9FC] hover:text-[#172B3A] disabled:opacity-50"
              >
                <Paperclip className="h-4 w-4" />
                <span className="hidden sm:inline">Attach</span>
              </button>
            </>
          )}
          {showVoice && (
            <button
              type="button"
              disabled
              title="Voice input (coming in a future update)"
              className="inline-flex cursor-not-allowed items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-400"
            >
              <Mic className="h-4 w-4" />
              <span className="hidden sm:inline">Voice (Soon)</span>
            </button>
          )}
          {footerLeftExtra}
        </div>

        <div className="flex items-center gap-2">
          <span className="hidden text-[11px] text-[#64748B] sm:inline">
            Shift + Enter for new line
          </span>
          <button
            type="button"
            onClick={onSend}
            disabled={disabled || !value.trim()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#142D46] px-4 py-2 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-[#203C56] disabled:cursor-not-allowed disabled:bg-slate-300"
          >
            {isSending ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>Generating...</span>
              </>
            ) : (
              <>
                <span>Send</span>
                <Send className="h-3.5 w-3.5" />
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}

