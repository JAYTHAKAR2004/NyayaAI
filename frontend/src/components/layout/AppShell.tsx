"use client";

import { ReactNode, useState } from "react";
import Link from "next/link";
import { Menu, Scale } from "lucide-react";
import { Sidebar } from "@/components/navigation/Sidebar";

interface AppShellProps {
  children: ReactNode;
  title?: string;
  subtitle?: string;
  headerActions?: ReactNode;
  fullBleed?: boolean;
}

export function AppShell({
  children,
  title,
  subtitle,
  headerActions,
  fullBleed = false,
}: AppShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="flex min-h-screen bg-[#F7F9FC] text-[#172B3A]">
      <Sidebar
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top bar (always visible on mobile, optional structured header on desktop) */}
        <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between border-b border-[#E2E8F0] bg-white px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="inline-flex items-center justify-center rounded-lg p-2 text-[#172B3A] hover:bg-[#F7F9FC] lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>

            <Link
              href="/dashboard"
              className="flex items-center gap-2 lg:hidden"
            >
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#142B42] text-white">
                <Scale className="h-3.5 w-3.5" />
              </div>
              <span className="text-sm font-bold text-[#142B42]">NyayaAI</span>
            </Link>

            {title && (
              <div className="hidden min-w-0 lg:block">
                <h1 className="truncate text-base font-semibold text-[#142B42]">
                  {title}
                </h1>
                {subtitle && (
                  <p className="truncate text-xs text-[#64748B]">{subtitle}</p>
                )}
              </div>
            )}
          </div>

          <div className="flex items-center gap-3">
            {headerActions}
            <Link
              href="/settings"
              className="flex h-8 w-8 items-center justify-center rounded-full border border-[#E2E8F0] bg-[#F7F9FC] text-xs font-semibold text-[#142B42] hover:bg-slate-200/70"
              title="Account Settings"
            >
              NA
            </Link>
          </div>
        </header>

        {/* Main Workspace */}
        <main
          className={
            fullBleed
              ? "flex min-h-0 flex-1 flex-col"
              : "mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6 lg:p-8"
          }
        >
          {children}
        </main>
      </div>
    </div>
  );
}

