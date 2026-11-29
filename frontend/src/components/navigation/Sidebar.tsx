"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Scale,
  LayoutDashboard,
  MessageSquareText,
  BookOpen,
  Briefcase,
  FileText,
  History,
  Settings,
  X,
  PhoneCall,
} from "lucide-react";

interface SidebarProps {
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
}

const NAV_ITEMS = [
  { href: "/dashboard", label: "Overview", icon: LayoutDashboard },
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
  { href: "/cases", label: "My Cases", icon: Briefcase },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/history", label: "Chat History", icon: History },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function Sidebar({ mobileOpen = false, onCloseMobile }: SidebarProps) {
  const pathname = usePathname();

  const isActive = (href: string) => {
    if (href === "/dashboard") return pathname === "/dashboard";
    return pathname === href || pathname.startsWith(`${href}/`);
  };

  const sidebarContent = (
    <div className="flex h-full flex-col bg-[#142B42] text-white">
      {/* Brand header */}
      <div className="flex h-16 items-center justify-between border-b border-white/10 px-5">
        <Link href="/" className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-white/10 text-white">
            <Scale className="h-4 w-4" />
          </div>
          <div>
            <span className="text-base font-bold tracking-tight text-white">
              NyayaAI
            </span>
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-300">
              Legal Intelligence
            </p>
          </div>
        </Link>
        {onCloseMobile && (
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
      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4" aria-label="Workspace navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = isActive(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onCloseMobile}
              className={`group flex items-center justify-between rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
                active
                  ? "bg-[#2563EB] text-white shadow-sm"
                  : "text-slate-200 hover:bg-[#203C56] hover:text-white"
              }`}
            >
              <span className="flex items-center gap-3 truncate">
                <Icon
                  className={`h-4 w-4 shrink-0 ${
                    active ? "text-white" : "text-slate-300 group-hover:text-white"
                  }`}
                />
                <span className="truncate">{item.label}</span>
              </span>
              {item.badge && (
                <span
                  className={`ml-2 shrink-0 rounded-md px-1.5 py-0.5 text-[10px] font-medium ${
                    active
                      ? "bg-white/20 text-white"
                      : "bg-white/10 text-slate-300"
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
      <div className="border-t border-white/10 p-4">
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
    </div>
  );

  return (
    <>
      {/* Desktop persistent sidebar */}
      <aside className="hidden w-64 shrink-0 lg:block">{sidebarContent}</aside>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-[#142B42]/50 backdrop-blur-[1px]"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <div className="relative z-10 w-72 max-w-[85vw] shadow-2xl">
            {sidebarContent}
          </div>
        </div>
      )}
    </>
  );
}

