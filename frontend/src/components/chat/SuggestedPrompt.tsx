"use client";

import { ArrowUpRight } from "lucide-react";

interface SuggestedPromptProps {
  text: string;
  onSelect: (text: string) => void;
}

export function SuggestedPrompt({ text, onSelect }: SuggestedPromptProps) {
  return (
    <button
      type="button"
      onClick={() => onSelect(text)}
      className="group flex items-center justify-between gap-2 rounded-xl border border-[#E2E8F0] bg-white px-3.5 py-2.5 text-left text-xs font-medium text-[#172B3A] shadow-2xs transition-all hover:border-[#2563EB]/50 hover:bg-[#F7F9FC]"
    >
      <span className="leading-snug">{text}</span>
      <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-[#64748B] transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-[#2563EB]" />
    </button>
  );
}

