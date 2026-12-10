"use client";

import { useState } from "react";
import Link from "next/link";
import { Scale, Menu, X } from "lucide-react";

export function Navbar() {
  const [mobileOpen, setMobileOpen] = useState(false);

  const navLinks = [
    { href: "/", label: "Home" },
    { href: "/complaint", label: "Legal Assistance" },
    { href: "/constitution", label: "Constitution AI" },
    { href: "/#about", label: "About" },
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-[#E2E8F0] bg-white/95 backdrop-blur-xs">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        {/* Brand */}
        <Link href="/" className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#B79A60]/40 bg-[#142B42] text-[#F7F5EF]">
            <Scale className="h-4 w-4" />
          </div>
          <div className="flex flex-col">
            <span className="constitution-serif text-lg font-bold tracking-tight text-[#142B42]">
              NyayaAI
            </span>
            <span className="-mt-1 text-[10px] font-medium uppercase tracking-[0.14em] text-[#8C7042]">
              Indian Legal Intelligence
            </span>
          </div>
        </Link>

        {/* Desktop Nav */}
        <nav className="hidden items-center gap-7 md:flex" aria-label="Main navigation">
          {navLinks.map((link) => (
            <Link
              key={link.href}
              href={link.href}
              className="text-sm font-medium text-[#64748B] transition-colors hover:text-[#142B42]"
            >
              {link.label}
            </Link>
          ))}
        </nav>

        {/* Desktop Actions */}
        <div className="hidden items-center gap-2.5 md:flex">
          <Link
            href="/login"
            className="rounded-lg border border-transparent px-4 py-2 text-sm font-medium text-[#172B3A] transition-colors hover:border-[#E2E8F0] hover:bg-[#F7F5EF]"
          >
            Login
          </Link>
          <Link
            href="/dashboard"
            className="rounded-lg bg-[#142B42] px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-[#203C56]"
          >
            Get Started
          </Link>
        </div>

        {/* Mobile menu button */}
        <button
          type="button"
          onClick={() => setMobileOpen((prev) => !prev)}
          aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
          aria-expanded={mobileOpen}
          className="inline-flex items-center justify-center rounded-lg p-2 text-[#172B3A] hover:bg-[#F7F9FC] md:hidden"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {/* Mobile Dropdown */}
      {mobileOpen && (
        <div className="border-t border-[#E2E8F0] bg-white px-4 pb-5 pt-3 md:hidden">
          <nav className="flex flex-col space-y-1">
            {navLinks.map((link) => (
              <Link
                key={link.href}
                href={link.href}
                onClick={() => setMobileOpen(false)}
                className="rounded-lg px-3 py-2.5 text-sm font-medium text-[#172B3A] hover:bg-[#F7F9FC]"
              >
                {link.label}
              </Link>
            ))}
          </nav>
          <div className="mt-4 flex flex-col gap-2 border-t border-[#E2E8F0] pt-4">
            <Link
              href="/login"
              onClick={() => setMobileOpen(false)}
              className="rounded-lg border border-[#E2E8F0] px-4 py-2.5 text-center text-sm font-medium text-[#172B3A] hover:bg-[#F7F9FC]"
            >
              Login
            </Link>
            <Link
              href="/dashboard"
              onClick={() => setMobileOpen(false)}
              className="rounded-lg bg-[#142B42] px-4 py-2.5 text-center text-sm font-medium text-white hover:bg-[#203C56]"
            >
              Get Started
            </Link>
          </div>
        </div>
      )}
    </header>
  );
}

