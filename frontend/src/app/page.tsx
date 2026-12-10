import Link from "next/link";
import {
  Scale,
  MessageSquareText,
  BookOpen,
  FileSearch,
  Briefcase,
  ArrowRight,
  CheckCircle2,
  ShieldCheck,
  PhoneCall,
  Landmark,
  FileCheck2,
} from "lucide-react";
import { Navbar } from "@/components/navigation/Navbar";
import { Footer } from "@/components/layout/Footer";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";

const FEATURES = [
  {
    title: "AI Legal Complaint Assistant",
    module: "Module 1",
    description:
      "Describe your legal issue in plain language. NyayaAI helps organize facts, identify missing details, surface potentially relevant Indian statutes, and prepare structured drafts for advocate review.",
    icon: MessageSquareText,
    href: "/complaint",
  },
  {
    title: "Constitution AI Tutor",
    module: "Module 2",
    description:
      "Explore the Constitution of India Article by Article. View original constitutional text alongside plain-language explanations, related Articles, and verified judicial interpretations.",
    icon: BookOpen,
    href: "/constitution",
  },
  {
    title: "Legal Document Intelligence",
    module: "Evidence & OCR",
    description:
      "Upload agreements, notices, invoices, and supporting evidence in one private workspace. Organize case files for structured review once backend OCR processing is enabled.",
    icon: FileSearch,
    href: "/documents",
  },
  {
    title: "Case Guidance and Tracking",
    module: "Case Workspace",
    description:
      "Track active matters, monitor pending information requests, review evidence checklists, and revisit past conversations from a single organized dashboard.",
    icon: Briefcase,
    href: "/cases",
  },
];

const HOW_IT_WORKS = [
  {
    step: "01",
    title: "Explain your legal concern.",
    description:
      "Share your situation in natural language or ask a question about any Article of the Indian Constitution.",
  },
  {
    step: "02",
    title: "Understand relevant laws and provisions.",
    description:
      "Review structured fact summaries, potentially applicable statutory provisions with citations, and plain-language explanations.",
  },
  {
    step: "03",
    title: "Explore possible next steps.",
    description:
      "Follow evidence checklists, organize documents, and prepare structured notes to consult a qualified advocate.",
  },
];

export default function LandingPage() {
  return (
    <div className="flex min-h-screen flex-col bg-[#F7F9FC] text-[#172B3A]">
      <Navbar />

      <main className="flex-1">
        {/* Hero Section */}
        <section className="border-b border-[#E2E8F0] bg-white">
          <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 sm:py-20 lg:px-8 lg:py-24">
            <div className="grid items-center gap-12 lg:grid-cols-12">
              <div className="lg:col-span-6">
                <div className="inline-flex items-center gap-2 rounded-full border border-[#D8D0BE] bg-[#F7F5EF] px-3.5 py-1.5 text-xs font-medium text-[#142B42]">
                  <Landmark className="h-3.5 w-3.5 text-[#8C7042]" />
                  <span>Built for Indian Law &amp; Constitutional Literacy</span>
                </div>

                <h1 className="constitution-serif mt-6 text-4xl font-bold leading-tight tracking-tight text-[#142B42] sm:text-5xl">
                  Understand Your Rights. Navigate the Law with Confidence.
                </h1>

                <p className="mt-5 max-w-xl text-base leading-relaxed text-[#64748B] sm:text-lg">
                  An AI-powered Indian legal assistance platform that helps you
                  understand legal provisions, explore your options and access
                  constitutional knowledge.
                </p>

                <div className="mt-8 flex flex-col gap-3 sm:flex-row">
                  <Link
                    href="/complaint"
                    className="inline-flex items-center justify-center gap-2 rounded-lg bg-[#142B42] px-6 py-3.5 text-sm font-semibold text-white transition-colors hover:bg-[#203C56]"
                  >
                    <span>Explore Legal Assistance</span>
                    <ArrowRight className="h-4 w-4" />
                  </Link>
                  <Link
                    href="/constitution"
                    className="inline-flex items-center justify-center gap-2 rounded-lg border border-[#D8D0BE] bg-[#FAF8F2] px-6 py-3.5 text-sm font-semibold text-[#142B42] transition-colors hover:border-[#B79A60] hover:bg-[#F7F5EF]"
                  >
                    <BookOpen className="h-4 w-4 text-[#8C7042]" />
                    <span>Ask Constitution AI</span>
                  </Link>
                </div>

                <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-[#64748B]">
                  <span className="inline-flex items-center gap-1.5">
                    <CheckCircle2 className="h-4 w-4 text-[#16A34A]" />
                    Dual AI Modules
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <CheckCircle2 className="h-4 w-4 text-[#16A34A]" />
                    Citation-Grounded Design
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <CheckCircle2 className="h-4 w-4 text-[#16A34A]" />
                    Emergency 112 Safety Routing
                  </span>
                </div>
              </div>

              {/* Structured Legal Intelligence Visual Representation */}
              <div className="lg:col-span-6">
                <div className="rounded-xl border border-[#DFD8C8] bg-[#FAF8F2] p-5 sm:p-6">
                  <div className="flex items-center justify-between border-b border-[#E7E2D6] pb-4">
                    <div className="flex items-center gap-2.5">
                      <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#B79A60]/40 bg-[#142B42] text-[#F7F5EF]">
                        <Scale className="h-4 w-4" />
                      </div>
                      <div>
                        <p className="text-xs font-semibold text-[#142B42]">
                          NyayaAI Intelligence Architecture
                        </p>
                        <p className="text-[11px] text-[#64748B]">
                          Two Dedicated Modules · Citation Verification Ready
                        </p>
                      </div>
                    </div>
                    <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-medium text-[#16A34A]">
                      Structured Workflow
                    </span>
                  </div>

                  {/* Two Distinct Module Cards inside Visual */}
                  <div className="mt-4 grid gap-3 sm:grid-cols-2">
                    <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
                      <div className="flex items-center justify-between">
                        <span className="rounded bg-[#F7F5EF] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#203C56] border border-[#E7E2D6]">
                          Module 1
                        </span>
                        <MessageSquareText className="h-4 w-4 text-[#203C56]" />
                      </div>
                      <p className="mt-2.5 text-sm font-semibold text-[#142B42]">
                        Legal Complaint Assistant
                      </p>
                      <ul className="mt-2.5 space-y-1.5 text-xs text-[#64748B]">
                        <li className="flex items-center gap-1.5">
                          <span className="h-1.5 w-1.5 rounded-full bg-[#8C7042]" />
                          Fact extraction &amp; follow-ups
                        </li>
                        <li className="flex items-center gap-1.5">
                          <span className="h-1.5 w-1.5 rounded-full bg-[#8C7042]" />
                          IPC / BNS temporal screening
                        </li>
                        <li className="flex items-center gap-1.5">
                          <span className="h-1.5 w-1.5 rounded-full bg-[#8C7042]" />
                          Evidence checklist &amp; drafts
                        </li>
                      </ul>
                    </div>

                    <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
                      <div className="flex items-center justify-between">
                        <span className="rounded bg-[#F7F5EF] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#8C7042] border border-[#E7E2D6]">
                          Module 2
                        </span>
                        <BookOpen className="h-4 w-4 text-[#8C7042]" />
                      </div>
                      <p className="mt-2.5 text-sm font-semibold text-[#142B42]">
                        Constitution AI Tutor
                      </p>
                      <ul className="mt-2.5 space-y-1.5 text-xs text-[#64748B]">
                        <li className="flex items-center gap-1.5">
                          <span className="h-1.5 w-1.5 rounded-full bg-[#142B42]" />
                          Original Constitutional Text
                        </li>
                        <li className="flex items-center gap-1.5">
                          <span className="h-1.5 w-1.5 rounded-full bg-[#142B42]" />
                          Plain-language explanations
                        </li>
                        <li className="flex items-center gap-1.5">
                          <span className="h-1.5 w-1.5 rounded-full bg-[#142B42]" />
                          Judicial interpretation separation
                        </li>
                      </ul>
                    </div>
                  </div>

                  {/* Shared Trust Layer */}
                  <div className="mt-3 rounded-lg border border-[#E2E8F0] bg-white p-4">
                    <div className="flex items-center justify-between text-xs font-semibold text-[#142B42]">
                      <span className="flex items-center gap-1.5">
                        <FileCheck2 className="h-4 w-4 text-[#8C7042]" />
                        Safety &amp; Verification Guardrails
                      </span>
                      <span className="text-[11px] font-normal text-[#64748B]">
                        FastAPI Ready
                      </span>
                    </div>
                    <div className="mt-2.5 grid grid-cols-3 gap-2 text-center text-[11px]">
                      <div className="rounded border border-[#E7E2D6] bg-[#FAF8F2] px-2 py-2 font-medium text-[#203C56]">
                        Citation Checks
                      </div>
                      <div className="rounded border border-[#E7E2D6] bg-[#FAF8F2] px-2 py-2 font-medium text-[#203C56]">
                        Privacy Controls
                      </div>
                      <div className="rounded border border-red-200 bg-red-50/70 px-2 py-2 font-medium text-red-700">
                        Emergency 112
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Feature Cards */}
        <section id="about" className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-20">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#8C7042]">
              Platform Capabilities
            </p>
            <h2 className="constitution-serif mt-2 text-2xl font-bold tracking-tight text-[#142B42] sm:text-3xl">
              Purpose-built for clarity in Indian legal matters
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-[#64748B] sm:text-base">
              NyayaAI separates personal legal complaint guidance from
              constitutional study so you always have the right workspace and
              structured context.
            </p>
          </div>

          <div className="mt-10 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
            {FEATURES.map((feature) => {
              const Icon = feature.icon;
              return (
                <Link
                  key={feature.title}
                  href={feature.href}
                  className="group flex flex-col justify-between rounded-xl border border-[#E2E8F0] bg-white p-6 transition-colors hover:border-[#B79A60] hover:bg-[#FAF8F2]/60"
                >
                  <div>
                    <div className="flex items-center justify-between">
                      <div className="flex h-11 w-11 items-center justify-center rounded-lg border border-[#E7E2D6] bg-[#F7F5EF] text-[#142B42] transition-colors group-hover:bg-[#142B42] group-hover:text-white">
                        <Icon className="h-5 w-5" />
                      </div>
                      <span className="rounded border border-[#E7E2D6] bg-[#FAF8F2] px-2 py-0.5 text-[11px] font-medium text-[#64748B]">
                        {feature.module}
                      </span>
                    </div>
                    <h3 className="mt-5 text-base font-semibold text-[#142B42]">
                      {feature.title}
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-[#64748B]">
                      {feature.description}
                    </p>
                  </div>
                  <div className="mt-5 inline-flex items-center gap-1.5 text-xs font-semibold text-[#142B42] group-hover:text-[#8C7042]">
                    <span>Open workspace</span>
                    <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
                  </div>
                </Link>
              );
            })}
          </div>
        </section>

        {/* How It Works */}
        <section className="border-y border-[#E2E8F0] bg-white">
          <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8 lg:py-20">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#8C7042]">
                How It Works
              </p>
              <h2 className="constitution-serif mt-2 text-2xl font-bold tracking-tight text-[#142B42] sm:text-3xl">
                Three structured steps from uncertainty to clarity
              </h2>
            </div>

            <div className="mt-10 grid gap-6 md:grid-cols-3">
              {HOW_IT_WORKS.map((item) => (
                <div
                  key={item.step}
                  className="rounded-xl border border-[#DFD8C8] bg-[#FAF8F2] p-6"
                >
                  <span className="font-mono text-xs font-bold text-[#8C7042]">
                    STEP {item.step}
                  </span>
                  <h3 className="mt-3 text-lg font-semibold text-[#142B42]">
                    {item.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[#64748B]">
                    {item.description}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Trust & Legal Disclaimer Section */}
        <section
          id="disclaimer"
          className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8"
        >
          <div className="rounded-xl border border-[#E2E8F0] bg-white p-6 sm:p-8">
            <div className="grid gap-8 lg:grid-cols-12 lg:items-center">
              <div className="lg:col-span-7">
                <div className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] text-[#203C56]">
                  <ShieldCheck className="h-4 w-4 text-[#16A34A]" />
                  <span>Trust, Transparency &amp; Scope</span>
                </div>
                <h2 className="constitution-serif mt-2 text-2xl font-bold text-[#142B42]">
                  Designed to inform citizens — never to replace advocates
                </h2>
                <p className="mt-3 text-sm leading-relaxed text-[#64748B]">
                  NyayaAI provides preliminary legal information, structured fact
                  organization, and educational access to the Constitution of
                  India. It does not offer formal legal representation,
                  guarantee legal outcomes, or replace advice from a qualified
                  advocate.
                </p>
                <div className="mt-5">
                  <DisclaimerBanner />
                </div>
              </div>

              <div className="lg:col-span-5">
                <div className="rounded-xl border border-red-200 bg-red-50/70 p-5">
                  <div className="flex items-center gap-2 text-sm font-semibold text-red-800">
                    <PhoneCall className="h-4 w-4" />
                    <span>Urgent Safety Notice (India)</span>
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-red-900/90">
                    If you or someone nearby is facing immediate physical
                    danger, violence, or a crime in progress, do not wait to use
                    an AI platform. Contact Indian emergency services
                    immediately:
                  </p>
                  <div className="mt-4 grid grid-cols-3 gap-2 text-center">
                    <div className="rounded-lg border border-red-200 bg-white px-2 py-2.5">
                      <p className="text-lg font-bold text-red-700">112</p>
                      <p className="text-[11px] text-[#64748B]">National Emergency</p>
                    </div>
                    <div className="rounded-lg border border-red-200 bg-white px-2 py-2.5">
                      <p className="text-lg font-bold text-red-700">100</p>
                      <p className="text-[11px] text-[#64748B]">Police Helpline</p>
                    </div>
                    <div className="rounded-lg border border-red-200 bg-white px-2 py-2.5">
                      <p className="text-lg font-bold text-red-700">1091</p>
                      <p className="text-[11px] text-[#64748B]">Women Helpline</p>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
