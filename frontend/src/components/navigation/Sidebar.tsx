"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Scale,
  Gavel,
  LayoutDashboard,
  MessageSquareText,
  BookOpen,
  Briefcase,
  FileText,
  History,
  Library,
  Settings,
  Sparkles,
  X,
  PhoneCall,
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";

interface SidebarProps {
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
}

const NAV_ITEMS = [
  { href: "/dashboard", label: "Overview", icon: LayoutDashboard },
  {
    href: "/assistant",
    label: "Legal Assistant",
    icon: Sparkles,
    badge: "Unified",
  },
  {
    href: "/complaint",
    label: "Legal Complaint Assistant",
    icon: MessageSquareText,
    badge: "Module 1",
  },
  {
    href: "/constitution",
    label: "Constitution AI",
    icon: BookOpen,
    badge: "Module 2",
  },
  {
    href: "/bns",
    label: "BNS 2023 Assistant",
    icon: Gavel,
    badge: "BNS",
  },
  { href: "/cases", label: "My Cases", icon: Briefcase },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/sources", label: "Source Explorer", icon: Library },
  { href: "/history", label: "Chat History", icon: History },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function Sidebar({
  mobileOpen = false,
  onCloseMobile,
  collapsed = false,
  onToggleCollapse,
}: SidebarProps) {
  const pathname = usePathname();

  const isActive = (href: string) => {
    if (href === "/dashboard") return pathname === "/dashboard";
    return pathname === href || pathname.startsWith(`${href}/`);
  };

  const renderSidebarContent = (isCompact: boolean, isMobileDrawer: boolean) => (
    <div className="flex h-full flex-col bg-[#142B42] text-white">
      {/* Brand header */}
      <div
        className={`flex h-16 items-center border-b border-white/10 ${
          isCompact ? "justify-center px-2" : "justify-between px-5"
        }`}
      >
        <Link
          href="/"
          className="flex items-center gap-2.5"
          title={isCompact ? "NyayaAI — Legal Intelligence" : undefined}
        >
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#B79A60]/40 bg-white/10 text-[#F7F5EF]">
            <Scale className="h-4 w-4" />
          </div>
          {!isCompact && (
            <div>
              <span className="constitution-serif text-base font-bold tracking-tight text-white">
                NyayaAI
              </span>
              <p className="text-[10px] font-medium uppercase tracking-wider text-[#D4BE90]">
                Legal Intelligence
              </p>
            </div>
          )}
        </Link>

        {!isMobileDrawer && onToggleCollapse && (
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label={isCompact ? "Expand navigation sidebar" : "Collapse navigation sidebar"}
            title={isCompact ? "Expand sidebar" : "Collapse sidebar"}
            className={`hidden rounded-lg p-1.5 text-slate-300 transition-colors hover:bg-white/10 hover:text-white lg:inline-flex ${
              isCompact ? "ml-1" : ""
            }`}
          >
            {isCompact ? (
              <PanelLeftOpen className="h-4 w-4" />
            ) : (
              <PanelLeftClose className="h-4 w-4" />
            )}
          </button>
        )}

        {isMobileDrawer && onCloseMobile && (
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close sidebar"
            className="rounded-lg p-1.5 text-slate-300 hover:bg-white/10 hover:text-white lg:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        )}
      </div>

      {/* Navigation */}
      <nav
        className={`flex-1 space-y-1 overflow-y-auto py-4 ${
          isCompact ? "px-2" : "px-3"
        }`}
        aria-label="Workspace navigation"
      >
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = isActive(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={isMobileDrawer ? onCloseMobile : undefined}
              title={isCompact ? item.label : undefined}
              className={`group flex items-center rounded-lg py-2.5 text-sm font-medium transition-colors ${
                isCompact ? "justify-center px-2" : "justify-between px-3"
              } ${
                active
                  ? "border-l-2 border-[#B79A60] bg-[#203C56] text-white"
                  : "text-slate-200 hover:bg-[#203C56]/70 hover:text-white"
              }`}
            >
              <span className="flex items-center gap-3 truncate">
                <Icon
                  className={`h-4 w-4 shrink-0 ${
                    active ? "text-[#D4BE90]" : "text-slate-300 group-hover:text-white"
                  }`}
                />
                {!isCompact && <span className="truncate">{item.label}</span>}
              </span>
              {!isCompact && item.badge && (
                <span
                  className={`ml-2 shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-medium ${
                    active
                      ? "border-[#B79A60]/40 bg-white/10 text-[#F7F5EF]"
                      : "border-white/10 bg-white/5 text-slate-300"
                  }`}
                >
                  {item.badge}
                </span>
              )}
            </Link>
          );
        })}
      </nav>

      {/* Emergency Quick Reference & Disclaimer */}
      <div className="border-t border-white/10 p-3">
        {isCompact ? (
          <div
            className="flex flex-col items-center gap-1 rounded-xl border border-red-400/25 bg-red-500/10 py-2 text-red-200"
            title="Emergency in India? Dial 112"
          >
            <PhoneCall className="h-3.5 w-3.5" />
            <span className="text-[10px] font-bold">112</span>
          </div>
        ) : (
          <div className="p-1">
            <div className="rounded-xl border border-red-400/25 bg-red-500/10 p-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-red-200">
                <PhoneCall className="h-3.5 w-3.5" />
                <span>Emergency in India? Dial 112</span>
              </div>
              <p className="mt-1 text-[11px] leading-relaxed text-slate-300">
                For immediate physical danger or crime in progress, contact emergency
                services immediately.
              </p>
            </div>
            <p className="mt-3 text-[11px] text-slate-400">
              Preliminary legal information only. Not a substitute for a qualified advocate.
            </p>
          </div>
        )}
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop persistent sidebar */}
      <aside
        className={`hidden shrink-0 transition-all duration-200 lg:block ${
          collapsed ? "w-20" : "w-64"
        }`}
      >
        {renderSidebarContent(collapsed, false)}
      </aside>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-[#142B42]/50 backdrop-blur-[1px]"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <div className="relative z-10 w-72 max-w-[85vw] shadow-2xl">
            {renderSidebarContent(false, true)}
          </div>
        </div>
      )}
    </>
  );
}

