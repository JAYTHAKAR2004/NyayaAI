"use client";

import { Loader2 } from "lucide-react";

interface LoadingIndicatorProps {
  label?: string;
  size?: "sm" | "md" | "lg";
  className?: string;
}

export function LoadingIndicator({
  label = "Loading...",
  size = "md",
  className = "",
}: LoadingIndicatorProps) {
  const iconSizes = {
    sm: "h-4 w-4",
    md: "h-5 w-5",
    lg: "h-7 w-7",
  };

  return (
    <div
      role="status"
      aria-live="polite"
      className={`inline-flex items-center gap-2.5 text-sm text-[#64748B] ${className}`}
    >
      <Loader2 className={`${iconSizes[size]} animate-spin text-[#8C7042]`} />
      <span>{label}</span>
    </div>
  );
}

