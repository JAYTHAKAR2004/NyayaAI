"use client";

import { useState } from "react";
import { CheckSquare, Square } from "lucide-react";
import { EvidenceItem } from "@/types";

interface EvidenceChecklistProps {
  items: EvidenceItem[];
}

export function EvidenceChecklist({ items }: EvidenceChecklistProps) {
  const [checkedIds, setCheckedIds] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(items.map((item) => [item.id, item.collected]))
  );

  const toggleItem = (id: string) => {
    setCheckedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const completedCount = Object.values(checkedIds).filter(Boolean).length;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between text-xs text-[#64748B]">
        <span>Track documents you have ready for your advocate</span>
        <span className="font-semibold text-[#142B42]">
          {completedCount} / {items.length} ready
        </span>
      </div>

      <div className="space-y-2">
        {items.map((item) => {
          const isChecked = !!checkedIds[item.id];
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => toggleItem(item.id)}
              className={`flex w-full items-start gap-3 rounded-xl border p-3 text-left transition-colors ${
                isChecked
                  ? "border-emerald-200 bg-emerald-50/50"
                  : "border-[#E2E8F0] bg-white hover:bg-[#F7F9FC]"
              }`}
            >
              {isChecked ? (
                <CheckSquare className="mt-0.5 h-4 w-4 shrink-0 text-[#16A34A]" />
              ) : (
                <Square className="mt-0.5 h-4 w-4 shrink-0 text-[#64748B]" />
              )}
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span
                    className={`text-xs font-semibold ${
                      isChecked
                        ? "text-[#16A34A] line-through"
                        : "text-[#172B3A]"
                    }`}
                  >
                    {item.label}
                  </span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                      item.priority === "High"
                        ? "bg-amber-50 text-[#D97706]"
                        : "bg-slate-100 text-[#64748B]"
                    }`}
                  >
                    {item.priority} Priority
                  </span>
                </div>
                <p className="mt-1 text-xs text-[#64748B]">{item.description}</p>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

