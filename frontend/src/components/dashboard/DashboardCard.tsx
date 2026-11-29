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
  accentClass = "bg-[#F7F9FC] text-[#142B42]",
}: DashboardCardProps) {
  const content = (
    <div className="flex items-start justify-between rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-2xs transition-all hover:border-slate-300 hover:shadow-sm">
      <div>
        <p className="text-xs font-medium uppercase tracking-wider text-[#64748B]">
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
        className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${accentClass}`}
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

