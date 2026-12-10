import { ReactNode } from "react";
import Link from "next/link";

interface DashboardCardProps {
  title: string;
  value: string | number;
  subtitle?: string;
  icon: ReactNode;
  href?: string;
  accentClass?: string;
}

export function DashboardCard({
  title,
  value,
  subtitle,
  icon,
  href,
  accentClass = "border border-[#E7E2D6] bg-[#FAF8F2] text-[#142B42]",
}: DashboardCardProps) {
  const content = (
    <div className="flex items-start justify-between rounded-xl border border-[#E2E8F0] bg-white p-5 transition-colors hover:border-[#B79A60]/70">
      <div>
        <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
          {title}
        </p>
        <p className="mt-2 text-3xl font-bold tracking-tight text-[#142B42]">
          {value}
        </p>
        {subtitle && (
          <p className="mt-1 text-xs text-[#64748B]">{subtitle}</p>
        )}
      </div>
      <div
        className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-lg ${accentClass}`}
      >
        {icon}
      </div>
    </div>
  );

  if (href) {
    return (
      <Link href={href} className="block">
        {content}
      </Link>
    );
  }

  return content;
}

