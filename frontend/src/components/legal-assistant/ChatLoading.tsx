"use client";

import { Loader2 } from "lucide-react";

export function ChatLoading() {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center gap-3 rounded-2xl border border-[#E2E8F0] bg-white px-4 py-3 text-sm text-[#475569] shadow-xs"
    >
      <Loader2 className="h-4 w-4 shrink-0 animate-spin text-[#142B42]" />
      <span>Searching verified legal sources and validating citations…</span>
    </div>
  );
}
