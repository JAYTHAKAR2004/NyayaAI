"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import {
  Search,
  Plus,
  Briefcase,
  ArrowUpDown,
  Eye,
  Calendar,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CaseStatusBadge, DemoBadge } from "@/components/common/StatusBadge";
import { EmptyState } from "@/components/common/EmptyState";
import { DisclaimerBanner } from "@/components/common/DisclaimerBanner";
import { DEMO_CASES } from "@/data/demoData";
import { CaseStatus } from "@/types";

const STATUS_OPTIONS: (CaseStatus | "All")[] = [
  "All",
  "Active",
  "Information Required",
  "Analysis Pending",
  "Draft Generated",
  "Archived",
];

export default function CasesPage() {
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<CaseStatus | "All">("All");
  const [sortBy, setSortBy] = useState<"updatedAt" | "createdAt" | "title">(
    "updatedAt"
  );

  const filteredCases = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return DEMO_CASES.filter((c) => {
      const matchesSearch =
        !q ||
        c.title.toLowerCase().includes(q) ||
        c.category.toLowerCase().includes(q) ||
        c.location.toLowerCase().includes(q);
      const matchesStatus = statusFilter === "All" || c.status === statusFilter;
      return matchesSearch && matchesStatus;
    }).sort((a, b) => {
      if (sortBy === "title") return a.title.localeCompare(b.title);
      return b[sortBy].localeCompare(a[sortBy]);
    });
  }, [searchQuery, statusFilter, sortBy]);

  return (
    <AppShell
      title="My Cases"
      subtitle="Track legal matters, review missing details, and inspect case progress"
      headerActions={
        <Link
          href="/complaint"
          className="inline-flex items-center gap-1.5 rounded-xl bg-[#142B42] px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#203C56]"
        >
          <Plus className="h-4 w-4" />
          <span>New Case</span>
        </Link>
      }
    >
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-bold text-[#142B42]">
                Case Management
              </h1>
              <DemoBadge label="Demonstration Cases" />
            </div>
            <p className="mt-1 text-sm text-[#64748B]">
              Click any case to view extracted facts, missing information, and
              supporting documents.
            </p>
          </div>
        </div>

        {/* Search, Filter & Sort Controls */}
        <div className="flex flex-col gap-3 rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-2xs md:flex-row md:items-center md:justify-between">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by case title, category, or city..."
              className="w-full rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] py-2 pl-9 pr-3 text-sm text-[#172B3A] placeholder:text-[#64748B] focus:border-[#2563EB] focus:bg-white focus:outline-none"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) =>
                setStatusFilter(e.target.value as CaseStatus | "All")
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

        {/* Cases List */}
        {filteredCases.length === 0 ? (
          <EmptyState
            icon={<Briefcase className="h-6 w-6" />}
            title="No matching cases found"
            description="Try adjusting your search query or status filter, or start a new matter in the Legal Complaint Assistant."
            action={
              <button
                type="button"
                onClick={() => {
                  setSearchQuery("");
                  setStatusFilter("All");
                }}
                className="rounded-xl bg-[#142B42] px-4 py-2 text-xs font-semibold text-white hover:bg-[#203C56]"
              >
                Reset Filters
              </button>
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
                        <p className="mt-0.5 text-xs text-[#64748B]">
                          {item.location}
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

        <DisclaimerBanner compact />
      </div>
    </AppShell>
  );
}

