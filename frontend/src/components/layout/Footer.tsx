import Link from "next/link";
import { Scale } from "lucide-react";

export function Footer() {
  return (
    <footer className="border-t-2 border-[#B79A60]/40 bg-[#142B42] text-slate-300">
      <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="grid gap-8 md:grid-cols-4">
          <div className="md:col-span-2">
            <Link href="/" className="flex items-center gap-2.5 text-white">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#B79A60]/40 bg-white/10 text-[#F7F5EF]">
                <Scale className="h-4 w-4" />
              </div>
              <div>
                <span className="constitution-serif text-lg font-bold tracking-tight">
                  NyayaAI
                </span>
                <p className="text-[11px] text-[#D4BE90]">
                  Indian Legal Intelligence Platform
                </p>
              </div>
            </Link>
            <p className="mt-4 max-w-md text-sm leading-relaxed text-slate-300">
              Helping Indian citizens, students, and researchers organize legal
              facts, explore potentially relevant Indian statutes, and study the
              Constitution of India with structured clarity.
            </p>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[#D4BE90]">
              Platform
            </h3>
            <ul className="mt-3 space-y-2.5 text-sm">
              <li>
                <Link href="/#about" className="hover:text-white">
                  About NyayaAI
                </Link>
              </li>
              <li>
                <Link href="/complaint" className="hover:text-white">
                  AI Legal Complaint Assistant
                </Link>
              </li>
              <li>
                <Link href="/constitution" className="hover:text-white">
                  Constitution AI Tutor
                </Link>
              </li>
              <li>
                <Link href="/dashboard" className="hover:text-white">
                  Workspace Dashboard
                </Link>
              </li>
            </ul>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[#D4BE90]">
              Legal &amp; Trust
            </h3>
            <ul className="mt-3 space-y-2.5 text-sm">
              <li>
                <Link href="/#disclaimer" className="hover:text-white">
                  Legal Disclaimer
                </Link>
              </li>
              <li>
                <Link href="/settings#privacy" className="hover:text-white">
                  Privacy Policy
                </Link>
              </li>
              <li>
                <Link href="/#disclaimer" className="hover:text-white">
                  Terms of Use
                </Link>
              </li>
              <li>
                <a
                  href="mailto:contact@nyayaai.example"
                  className="hover:text-white"
                >
                  Contact
                </a>
              </li>
            </ul>
          </div>
        </div>

        <div className="mt-10 border-t border-white/10 pt-6 text-xs text-slate-400 sm:flex sm:items-center sm:justify-between">
          <p>© 2026 NyayaAI. All rights reserved.</p>
          <p className="mt-2 sm:mt-0">
            Provides preliminary legal information only. Does not replace a
            qualified advocate.
          </p>
        </div>
      </div>
    </footer>
  );
}

