"use client";

import { ReactNode, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { LogOut, Menu, Scale } from "lucide-react";
import { Sidebar } from "@/components/navigation/Sidebar";
import { AuthGuard, getUserInitials, useAuth } from "@/context/AuthContext";

interface AppShellProps {
  children: ReactNode;
  title?: string;
  subtitle?: string;
  headerActions?: ReactNode;
  fullBleed?: boolean;
  defaultSidebarCollapsed?: boolean;
  surfaceClassName?: string;
}

export function AppShell({
  children,
  title,
  subtitle,
  headerActions,
  fullBleed = false,
  defaultSidebarCollapsed = false,
  surfaceClassName,
}: AppShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(defaultSidebarCollapsed);
  const { user, logout } = useAuth();
  const router = useRouter();
  const initials = getUserInitials(user);

  const handleLogout = async () => {
    await logout();
    router.replace("/login");
  };

  return (
    <AuthGuard>
      <div className={`flex min-h-screen text-[#172B3A] ${surfaceClassName ?? "bg-[#F7F9FC]"}`}>
        <Sidebar
          mobileOpen={mobileOpen}
          onCloseMobile={() => setMobileOpen(false)}
          collapsed={sidebarCollapsed}
          onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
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

            <div className="flex items-center gap-2.5">
              {headerActions}
              {user && (
                <span className="hidden text-xs font-medium text-[#64748B] md:inline">
                  {user.fullName}
                </span>
              )}
              <Link
                href="/settings"
                className="flex h-8 w-8 items-center justify-center rounded-full border border-[#D8D0BE] bg-[#F7F5EF] text-xs font-semibold text-[#142B42] hover:border-[#B79A60]"
                title={user ? `Account Settings (${user.email})` : "Account Settings"}
              >
                {initials}
              </Link>
              <button
                type="button"
                onClick={() => void handleLogout()}
                aria-label="Sign out"
                title="Sign out"
                className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#64748B] transition-colors hover:border-[#CBD5E1] hover:bg-[#F7F5EF] hover:text-[#142B42]"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Sign out</span>
              </button>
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
    </AuthGuard>
  );
}

