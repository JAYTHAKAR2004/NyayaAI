"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Search,
  Plus,
  ArrowUpDown,
  Briefcase,
  Calendar,
  Eye,
  RefreshCw,
  AlertCircle,
  X,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CaseStatusBadge } from "@/components/common/StatusBadge";
import { EmptyState } from "@/components/common/EmptyState";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { LoadingIndicator } from "@/components/common/LoadingIndicator";
import { useAuth } from "@/context/AuthContext";
import { caseService } from "@/services/caseService";
import { BackendCaseStatus, LegalCase } from "@/types";

const STATUS_OPTIONS: (BackendCaseStatus | "All")[] = [
  "All",
  "draft",
  "submitted",
  "under_review",
  "resolved",
];

export default function CasesPage() {
  const { isAuthenticated, isLoading: authLoading } = useAuth();
  const [cases, setCases] = useState<LegalCase[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<BackendCaseStatus | "All">(
    "All"
  );
  const [sortBy, setSortBy] = useState<"updatedAt" | "createdAt" | "title">(
    "updatedAt"
  );

  // Create Case Modal State
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newCategory, setNewCategory] = useState("General Legal Matter");
  const [newDescription, setNewDescription] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const loadCases = useCallback(async () => {
    setLoading(true);
    setError(null);
    const res = await caseService.listCases();
    if (res.ok && res.data) {
      setCases(res.data);
    } else if (res.error) {
      setError(res.error.message);
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    if (authLoading || !isAuthenticated) return;
    let active = true;
    const fetchInitial = async () => {
      const res = await caseService.listCases();
      if (!active) return;
      if (res.ok && res.data) {
        setCases(res.data);
        setError(null);
      } else if (res.error) {
        setError(res.error.message);
      }
      setLoading(false);
    };
    void fetchInitial();
    return () => {
      active = false;
    };
  }, [authLoading, isAuthenticated]);

  const handleCreateCase = async (e: FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim() || !newDescription.trim()) return;
    setCreating(true);
    setCreateError(null);

    const res = await caseService.createCase({
      title: newTitle.trim(),
      category: newCategory.trim() || "General Legal Matter",
      description: newDescription.trim(),
    });
    setCreating(false);

    if (res.ok && res.data) {
      setCases((prev) => [res.data!, ...prev]);
      setNewTitle("");
      setNewDescription("");
      setShowCreateModal(false);
      return;
    }
    setCreateError(res.error?.message ?? "Unable to create complaint case.");
  };

  const filteredCases = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return cases
      .filter((c) => {
        const matchesQuery =
          !query ||
          c.title.toLowerCase().includes(query) ||
          c.category.toLowerCase().includes(query) ||
          c.summary.toLowerCase().includes(query);
        const matchesStatus =
          statusFilter === "All" || c.status === statusFilter;
        return matchesQuery && matchesStatus;
      })
      .sort((a, b) => {
        if (sortBy === "title") return a.title.localeCompare(b.title);
        if (sortBy === "createdAt")
          return b.createdAt.localeCompare(a.createdAt);
        return b.updatedAt.localeCompare(a.updatedAt);
      });
  }, [cases, searchQuery, statusFilter, sortBy]);

  return (
    <AppShell
      title="My Legal Cases"
      subtitle="Manage saved complaint records, structured facts, and statuses in PostgreSQL"
      headerActions={
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void loadCases()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#E2E8F0] bg-white px-3 py-2 text-xs font-semibold text-[#142B42] hover:bg-[#F7F9FC] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span className="hidden sm:inline">Refresh</span>
          </button>
          <button
            type="button"
            onClick={() => setShowCreateModal(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#142B42] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#203C56]"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New Case</span>
          </button>
        </div>
      }
    >
      <div className="space-y-6">
        {/* Search and Filters */}
        <div className="flex flex-col gap-3 rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-2xs md:flex-row md:items-center md:justify-between">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search cases by title, category, or summary..."
              className="w-full rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] py-2 pl-9 pr-3 text-sm text-[#172B3A] placeholder:text-[#64748B] focus:border-[#2563EB] focus:bg-white focus:outline-none"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) =>
                setStatusFilter(e.target.value as BackendCaseStatus | "All")
              }
              className="rounded-xl border border-[#E2E8F0] bg-white px-3 py-2 text-xs font-medium text-[#172B3A] focus:border-[#2563EB] focus:outline-none"
            >
              {STATUS_OPTIONS.map((status) => (
                <option key={status} value={status}>
                  Status: {status}
                </option>
              ))}
            </select>

            <div className="inline-flex items-center gap-1.5 rounded-xl border border-[#E2E8F0] bg-white px-3 py-2">
              <ArrowUpDown className="h-3.5 w-3.5 text-[#64748B]" />
              <select
                aria-label="Sort cases"
                value={sortBy}
                onChange={(e) =>
                  setSortBy(
                    e.target.value as "updatedAt" | "createdAt" | "title"
                  )
                }
                className="bg-transparent text-xs font-medium text-[#172B3A] focus:outline-none"
              >
                <option value="updatedAt">Sort: Last Updated</option>
                <option value="createdAt">Sort: Creation Date</option>
                <option value="title">Sort: Title (A–Z)</option>
              </select>
            </div>
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3.5 text-xs text-red-800"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
            <span>{error}</span>
          </div>
        )}

        {/* Cases List */}
        {loading ? (
          <div className="flex justify-center rounded-2xl border border-[#E2E8F0] bg-white p-10">
            <LoadingIndicator label="Loading saved cases from FastAPI..." />
          </div>
        ) : filteredCases.length === 0 ? (
          <EmptyState
            icon={<Briefcase className="h-6 w-6" />}
            title="No matching cases found"
            description="Create a new case record or start an intake conversation in the Legal Complaint Assistant."
            action={
              <div className="flex flex-wrap justify-center gap-2">
                {(searchQuery || statusFilter !== "All") && (
                  <button
                    type="button"
                    onClick={() => {
                      setSearchQuery("");
                      setStatusFilter("All");
                    }}
                    className="rounded-xl border border-[#E2E8F0] bg-white px-4 py-2 text-xs font-semibold text-[#142B42] hover:bg-[#F7F9FC]"
                  >
                    Reset Filters
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setShowCreateModal(true)}
                  className="rounded-xl bg-[#142B42] px-4 py-2 text-xs font-semibold text-white hover:bg-[#203C56]"
                >
                  Create Case
                </button>
              </div>
            }
          />
        ) : (
          <div className="overflow-hidden rounded-2xl border border-[#E2E8F0] bg-white shadow-2xs">
            {/* Desktop Table */}
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-[#E2E8F0] bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wider text-[#64748B]">
                  <tr>
                    <th className="px-5 py-3.5">Case Title</th>
                    <th className="px-5 py-3.5">Category</th>
                    <th className="px-5 py-3.5">Created</th>
                    <th className="px-5 py-3.5">Last Updated</th>
                    <th className="px-5 py-3.5">Status</th>
                    <th className="px-5 py-3.5 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]">
                  {filteredCases.map((item) => (
                    <tr
                      key={item.id}
                      className="transition-colors hover:bg-[#F7F9FC]/70"
                    >
                      <td className="px-5 py-4">
                        <Link
                          href={`/cases/${item.id}`}
                          className="font-semibold text-[#142B42] hover:text-[#2563EB]"
                        >
                          {item.title}
                        </Link>
                        <p className="mt-0.5 line-clamp-1 text-xs text-[#64748B]">
                          {item.summary}
                        </p>
                      </td>
                      <td className="px-5 py-4 text-xs font-medium text-[#203C56]">
                        {item.category}
                      </td>
                      <td className="px-5 py-4 text-xs text-[#64748B]">
                        {item.createdAt}
                      </td>
                      <td className="px-5 py-4 text-xs text-[#64748B]">
                        {item.updatedAt}
                      </td>
                      <td className="px-5 py-4">
                        <CaseStatusBadge status={item.status} />
                      </td>
                      <td className="px-5 py-4 text-right">
                        <Link
                          href={`/cases/${item.id}`}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-semibold text-[#142B42] hover:border-[#2563EB]/50 hover:text-[#2563EB]"
                        >
                          <Eye className="h-3.5 w-3.5" />
                          <span>View Details</span>
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Mobile Card View */}
            <div className="divide-y divide-[#E2E8F0] md:hidden">
              {filteredCases.map((item) => (
                <div key={item.id} className="space-y-2.5 p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <Link
                        href={`/cases/${item.id}`}
                        className="text-sm font-semibold text-[#142B42]"
                      >
                        {item.title}
                      </Link>
                      <p className="text-xs text-[#64748B]">{item.category}</p>
                    </div>
                    <CaseStatusBadge status={item.status} />
                  </div>
                  <div className="flex items-center justify-between text-xs text-[#64748B]">
                    <span className="inline-flex items-center gap-1">
                      <Calendar className="h-3.5 w-3.5" />
                      Updated {item.updatedAt}
                    </span>
                    <Link
                      href={`/cases/${item.id}`}
                      className="font-semibold text-[#2563EB]"
                    >
                      View Details →
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Create Case Modal */}
        {showCreateModal && (
          <div
            role="dialog"
            aria-modal="true"
            className="fixed inset-0 z-50 flex items-center justify-center bg-[#142B42]/45 p-4"
          >
            <div className="w-full max-w-lg rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-xl">
              <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
                <h2 className="text-base font-bold text-[#142B42]">
                  Create Formal Complaint Record
                </h2>
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="rounded-lg p-1 text-[#64748B] hover:bg-[#F7F9FC]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <form
                onSubmit={(e) => void handleCreateCase(e)}
                className="mt-4 space-y-4"
              >
                <div>
                  <label
                    htmlFor="case-title"
                    className="block text-xs font-medium text-[#172B3A]"
                  >
                    Case Title
                  </label>
                  <input
                    id="case-title"
                    type="text"
                    required
                    minLength={3}
                    value={newTitle}
                    onChange={(e) => setNewTitle(e.target.value)}
                    placeholder="e.g., Unpaid Invoice Dispute — Jan 2025"
                    className="mt-1.5 w-full rounded-xl border border-[#E2E8F0] px-3 py-2 text-sm text-[#172B3A] focus:border-[#2563EB] focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor="case-category"
                    className="block text-xs font-medium text-[#172B3A]"
                  >
                    Category
                  </label>
                  <input
                    id="case-category"
                    type="text"
                    required
                    value={newCategory}
                    onChange={(e) => setNewCategory(e.target.value)}
                    placeholder="Consumer Dispute, Cyber Fraud, Property..."
                    className="mt-1.5 w-full rounded-xl border border-[#E2E8F0] px-3 py-2 text-sm text-[#172B3A] focus:border-[#2563EB] focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor="case-description"
                    className="block text-xs font-medium text-[#172B3A]"
                  >
                    Fact Summary / Description
                  </label>
                  <textarea
                    id="case-description"
                    rows={4}
                    required
                    minLength={10}
                    value={newDescription}
                    onChange={(e) => setNewDescription(e.target.value)}
                    placeholder="Summarize dates, locations, parties involved, and events..."
                    className="mt-1.5 w-full rounded-xl border border-[#E2E8F0] px-3 py-2 text-sm text-[#172B3A] focus:border-[#2563EB] focus:outline-none"
                  />
                </div>

                {createError && (
                  <p className="rounded-xl border border-red-200 bg-red-50 p-2.5 text-xs text-red-700">
                    {createError}
                  </p>
                )}

                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setShowCreateModal(false)}
                    className="rounded-xl border border-[#E2E8F0] bg-white px-4 py-2 text-xs font-semibold text-[#142B42] hover:bg-[#F7F9FC]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={creating}
                    className="rounded-xl bg-[#142B42] px-4 py-2 text-xs font-semibold text-white hover:bg-[#203C56] disabled:opacity-60"
                  >
                    {creating ? "Creating..." : "Create Case"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        <DisclaimerBanner compact />
      </div>
    </AppShell>
  );
}
