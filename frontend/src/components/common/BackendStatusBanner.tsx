"use client";

import { WifiOff, RefreshCw } from "lucide-react";
import { API_BASE_URL } from "@/services/api";

interface BackendStatusBannerProps {
  message?: string;
  onRetry?: () => void;
  retrying?: boolean;
  className?: string;
}

export function BackendStatusBanner({
  message,
  onRetry,
  retrying = false,
  className = "",
}: BackendStatusBannerProps) {
  return (
    <div
      role="alert"
      className={`flex flex-col gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-[#172B3A] sm:flex-row sm:items-center sm:justify-between ${className}`}
    >
      <div className="flex items-start gap-2.5">
        <WifiOff className="mt-0.5 h-4 w-4 shrink-0 text-[#64748B]" />
        <div>
          <p className="font-medium text-[#142B42]">
            FastAPI Backend Not Connected ({API_BASE_URL})
          </p>
          <p className="mt-0.5 text-[#64748B]">
            {message ||
              "Live AI legal analysis, citation verification, and OCR require the NyayaAI Python FastAPI backend. Demonstration UI previews are clearly labelled."}
          </p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          disabled={retrying}
          className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#172B3A] transition-colors hover:bg-[#F7F9FC] disabled:opacity-50 sm:self-center"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${retrying ? "animate-spin" : ""}`} />
          {retrying ? "Checking..." : "Retry Connection"}
        </button>
      )}
    </div>
  );
}

