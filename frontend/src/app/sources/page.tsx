"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Library,
  Search,
  ShieldAlert,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { LoadingIndicator } from "@/components/common/LoadingIndicator";
import { useAuth } from "@/context/AuthContext";
import { legalAnswerService } from "@/services/legalAnswerService";
import type { SourceProvisionItemDto, SourceRegistryItemDto } from "@/types/legalAnswer";

function statusBadge(status: string) {
  switch (status) {
    case "in_force":
      return "border-[#BBF7D0] bg-[#F0FDF4] text-[#166534]";
    case "partially_in_force":
      return "border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]";
    case "repealed":
    case "not_in_force":
      return "border-[#FECACA] bg-[#FEF2F2] text-[#991B1B]";
    default:
      return "border-[#CBD5E1] bg-[#F8FAFC] text-[#475569]";
  }
}

export default function SourceExplorerPage() {
  const { isAuthenticated, isLoading: authLoading } = useAuth();
  const [sources, setSources] = useState<SourceRegistryItemDto[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 15;
  const [provisions, setProvisions] = useState<SourceProvisionItemDto[]>([]);
  const [totalProvisions, setTotalProvisions] = useState(0);
  const [provLoading, setProvLoading] = useState(false);
  const [provError, setProvError] = useState<string | null>(null);

  useEffect(() => {
    if (authLoading || !isAuthenticated) return;
    let active = true;
    void legalAnswerService.listSources().then((res) => {
      if (!active) return;
      if (res.ok && res.data) {
        setSources(res.data.sources);
        if (res.data.sources.length > 0) {
          setSelectedId(res.data.sources[0].source_id);
        }
        setError(null);
      } else {
        setError("Unable to load registered legal sources.");
      }
      setLoading(false);
    });
    return () => {
      active = false;
    };
  }, [authLoading, isAuthenticated]);

  useEffect(() => {
    if (!selectedId || authLoading || !isAuthenticated) return;
    let active = true;
    void legalAnswerService
      .listSourceProvisions(selectedId, { q: query, limit, offset })
      .then((res) => {
        if (!active) return;
        if (res.ok && res.data) {
          setProvisions(res.data.items);
          setTotalProvisions(res.data.total);
          setProvError(null);
        } else {
          setProvisions([]);
          setTotalProvisions(0);
          setProvError(
            res.error?.status === 404
              ? "No extracted provisions are available for this source yet (missing or deferred corpus)."
              : "Unable to load provisions for this source."
          );
        }
        setProvLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedId, query, offset, authLoading, isAuthenticated]);

  const selectedSource = sources.find((s) => s.source_id === selectedId) ?? null;

  return (
    <AppShell
      title="Legal Source Explorer"
      subtitle="Inspect authoritative provenance, checksums, legal status, and extracted provisions."
    >
      <div className="space-y-6">
        <DisclaimerBanner compact />

        {loading ? (
          <div className="flex justify-center rounded-2xl border border-[#E2E8F0] bg-white p-10">
            <LoadingIndicator label="Loading registered legal sources..." />
          </div>
        ) : error ? (
          <div
            role="alert"
            className="flex items-center gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] p-4 text-xs text-[#991B1B]"
          >
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            {/* Source list */}
            <div className="space-y-3 lg:col-span-1">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-[#475569]">
                Registered Legal Sources ({sources.length})
              </h2>
              {sources.map((src) => {
                const isActive = src.source_id === selectedId;
                const urlVerified = src.official_source_url.startsWith("https://");
                return (
                  <button
                    key={src.source_id}
                    type="button"
                    onClick={() => {
                      setSelectedId(src.source_id);
                      setOffset(0);
                      setProvLoading(true);
                    }}
                    className={`w-full rounded-xl border p-4 text-left transition-colors ${
                      isActive
                        ? "border-[#142B42] bg-[#FAF8F2]"
                        : "border-[#E2E8F0] bg-white hover:border-[#B79A60]"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="flex items-center gap-1.5 text-sm font-semibold text-[#142B42]">
                        <Library className="h-4 w-4 shrink-0" />
                        {src.source_name}
                      </span>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${statusBadge(src.legal_status)}`}
                      >
                        {src.legal_status.replaceAll("_", " ")}
                      </span>
                      <span className="rounded border border-[#E2E8F0] bg-white px-1.5 py-0.5 text-[10px] font-medium text-[#475569]">
                        Review: {src.legal_review_status}
                      </span>
                    </div>
                    <p className="mt-2 flex items-center gap-1 text-[11px] text-[#64748B]">
                      {urlVerified ? (
                        <>
                          <CheckCircle2 className="h-3 w-3 text-[#16A34A]" />
                          Official source URL recorded
                        </>
                      ) : (
                        <>
                          <AlertTriangle className="h-3 w-3 text-[#D97706]" />
                          {src.local_filename ? "Local artifact — URL unverified" : "Source missing"}
                        </>
                      )}
                    </p>
                  </button>
                );
              })}
            </div>

            {/* Source detail + provisions */}
            <div className="space-y-4 lg:col-span-2">
              {selectedSource && (
                <div className="rounded-2xl border border-[#E2E8F0] bg-white p-5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h2 className="constitution-serif text-xl font-bold text-[#142B42]">
                        {selectedSource.source_name}
                      </h2>
                      <p className="mt-0.5 text-xs text-[#64748B]">
                        {selectedSource.issuing_authority} · {selectedSource.jurisdiction}
                      </p>
                    </div>
                    <span
                      className={`rounded-md border px-2 py-1 text-[11px] font-semibold uppercase ${statusBadge(selectedSource.legal_status)}`}
                    >
                      {selectedSource.legal_status.replaceAll("_", " ")}
                    </span>
                  </div>

                  <dl className="mt-4 grid grid-cols-1 gap-x-6 gap-y-2 border-t border-[#F1F5F9] pt-3 text-xs text-[#334155] sm:grid-cols-2">
                    <div>
                      <dt className="font-medium text-[#64748B]">Source ID</dt>
                      <dd className="font-mono text-[11px]">{selectedSource.source_id}</dd>
                    </div>
                    <div>
                      <dt className="font-medium text-[#64748B]">Version</dt>
                      <dd className="font-mono text-[11px]">{selectedSource.amendment_version}</dd>
                    </div>
                    <div>
                      <dt className="font-medium text-[#64748B]">Effective / Commencement</dt>
                      <dd>{selectedSource.effective_date ?? "Unverified"}</dd>
                    </div>
                    <div>
                      <dt className="font-medium text-[#64748B]">Publication Date</dt>
                      <dd>{selectedSource.publication_date ?? "Unrecorded"}</dd>
                    </div>
                    <div className="sm:col-span-2">
                      <dt className="font-medium text-[#64748B]">Provenance Status</dt>
                      <dd>{selectedSource.provenance_status}</dd>
                    </div>
                    {selectedSource.sha256_checksum && (
                      <div className="sm:col-span-2">
                        <dt className="font-medium text-[#64748B]">SHA-256 Checksum</dt>
                        <dd className="break-all font-mono text-[10px]">
                          {selectedSource.sha256_checksum}
                        </dd>
                      </div>
                    )}
                    {selectedSource.official_source_url.startsWith("https://") && (
                      <div className="sm:col-span-2">
                        <dt className="font-medium text-[#64748B]">Official Source URL</dt>
                        <dd>
                          <a
                            href={selectedSource.official_source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-[#2563EB] hover:underline"
                          >
                            {selectedSource.official_source_url}
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        </dd>
                      </div>
                    )}
                  </dl>
                </div>
              )}

              {/* Provision browser */}
              <div className="rounded-2xl border border-[#E2E8F0] bg-white p-5">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <h3 className="flex items-center gap-1.5 text-sm font-bold text-[#142B42]">
                    <BookOpen className="h-4 w-4" />
                    Provisions ({totalProvisions})
                  </h3>
                  <div className="relative w-full sm:w-64">
                    <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#64748B]" />
                    <input
                      type="text"
                      value={query}
                      onChange={(e) => {
                        setQuery(e.target.value);
                        setOffset(0);
                      }}
                      placeholder="Filter by article, section, or text..."
                      className="w-full rounded-lg border border-[#E2E8F0] bg-[#FAF8F2] py-1.5 pl-8 pr-3 text-xs focus:border-[#142B42] focus:bg-white focus:outline-none"
                    />
                  </div>
                </div>

                {provLoading ? (
                  <div className="py-6 text-center text-xs text-[#64748B]">
                    Loading provisions...
                  </div>
                ) : provError ? (
                  <p className="rounded-lg border border-[#FDE68A] bg-[#FFFBEB] p-3 text-xs text-[#92400E]">
                    {provError}
                  </p>
                ) : provisions.length === 0 ? (
                  <p className="py-6 text-center text-xs text-[#64748B]">
                    No matching provisions found.
                  </p>
                ) : (
                  <div className="space-y-2.5">
                    {provisions.map((p) => (
                      <article
                        key={p.chunk_id}
                        className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold capitalize text-[#142B42]">
                            {p.provision_type} {p.provision_number}
                          </span>
                          <span className="text-[#475569]">{p.title}</span>
                          {p.legal_status === "not_in_force" && (
                            <span className="rounded bg-[#FEF2F2] px-1.5 py-0.5 text-[10px] font-semibold text-[#991B1B]">
                              [NOT IN FORCE]
                            </span>
                          )}
                          {p.is_synthetic && (
                            <span className="rounded bg-[#FFFBEB] px-1.5 py-0.5 text-[10px] font-semibold text-[#92400E]">
                              Synthetic Placeholder
                            </span>
                          )}
                        </div>
                        <p className="mt-1.5 line-clamp-3 font-serif leading-relaxed text-[#334155]">
                          {p.excerpt}
                        </p>
                        <p className="mt-1 font-mono text-[10px] text-[#94A3B8]">
                          {p.chunk_id}
                        </p>
                      </article>
                    ))}
                  </div>
                )}

                {totalProvisions > limit && (
                  <div className="mt-4 flex items-center justify-between text-xs text-[#475569]">
                    <span>
                      Showing {offset + 1}–{Math.min(offset + limit, totalProvisions)} of{" "}
                      {totalProvisions}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={offset === 0}
                        onClick={() => setOffset(Math.max(0, offset - limit))}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1 disabled:opacity-40"
                      >
                        <ChevronLeft className="h-3.5 w-3.5" />
                        Prev
                      </button>
                      <button
                        type="button"
                        disabled={offset + limit >= totalProvisions}
                        onClick={() => setOffset(offset + limit)}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1 disabled:opacity-40"
                      >
                        Next
                        <ChevronRight className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
