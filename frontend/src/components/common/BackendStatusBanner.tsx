"use client";

import { Wifi, WifiOff, RefreshCw } from "lucide-react";
import { API_BASE_URL } from "@/services/api";

interface BackendStatusBannerProps {
  status?: "checking" | "connected" | "error";
  message?: string;
  onRetry?: () => void;
  retrying?: boolean;
  className?: string;
}

export function BackendStatusBanner({
  status = "error",
  message,
  onRetry,
  retrying = false,
  className = "",
}: BackendStatusBannerProps) {
  const isConnected = status === "connected";
  const isChecking = status === "checking";

  const containerStyle = isConnected
    ? "border-emerald-200 bg-emerald-50/70 text-[#172B3A]"
    : "border-slate-200 bg-slate-50 text-[#172B3A]";

  const title = isConnected
    ? `FastAPI Backend Connected (${API_BASE_URL})`
    : isChecking
      ? `Checking FastAPI Backend (${API_BASE_URL})...`
      : `FastAPI Backend Not Connected (${API_BASE_URL})`;

  const defaultMessage = isConnected
    ? "Authenticated API proxy, PostgreSQL persistence, and offline-corpus BM25 Constitution RAG are active."
    : isChecking
      ? "Verifying FastAPI health endpoint..."
      : "Live AI legal analysis and conversation persistence require the NyayaAI Python FastAPI backend.";

  return (
    <div
      role={isConnected ? "status" : "alert"}
      className={`flex flex-col gap-2 rounded-xl border px-4 py-3 text-xs sm:flex-row sm:items-center sm:justify-between ${containerStyle} ${className}`}
    >
      <div className="flex items-start gap-2.5">
        {isConnected ? (
          <Wifi className="mt-0.5 h-4 w-4 shrink-0 text-[#16A34A]" />
        ) : (
          <WifiOff className="mt-0.5 h-4 w-4 shrink-0 text-[#64748B]" />
        )}
        <div>
          <p className="font-medium text-[#142B42]">{title}</p>
          <p className="mt-0.5 text-[#64748B]">{message || defaultMessage}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          disabled={retrying || isChecking}
          className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#172B3A] transition-colors hover:bg-[#F7F9FC] disabled:opacity-50 sm:self-center"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${retrying || isChecking ? "animate-spin" : ""}`}
          />
          {retrying || isChecking ? "Checking..." : "Refresh Status"}
        </button>
      )}
    </div>
  );
}

