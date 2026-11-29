"use client";

import { AlertTriangle, PhoneCall, ShieldAlert } from "lucide-react";

interface EmergencyGuidanceBannerProps {
  onAcknowledgeSafe?: () => void;
}

export function EmergencyGuidanceBanner({
  onAcknowledgeSafe,
}: EmergencyGuidanceBannerProps) {
  return (
    <div
      role="alert"
      className="rounded-2xl border-2 border-red-300 bg-red-50 p-5 shadow-sm"
    >
      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-red-600 text-white">
          <ShieldAlert className="h-5 w-5" />
        </div>
        <div className="flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-bold text-red-900">
              Immediate Safety &amp; Emergency Notice (India)
            </h3>
            <span className="rounded-full bg-red-600 px-2.5 py-0.5 text-xs font-bold text-white">
              DIAL 112 NOW
            </span>
          </div>
          <p className="mt-2 text-sm leading-relaxed text-red-900">
            If you or anyone else is in immediate physical danger, experiencing
            violence, or witnessing an ongoing crime,{" "}
            <strong>
              do not delay contacting emergency services while interacting with
              NyayaAI.
            </strong>
          </p>

          <div className="mt-4 grid gap-2.5 sm:grid-cols-3">
            <a
              href="tel:112"
              className="flex items-center gap-2.5 rounded-xl border border-red-200 bg-white px-3.5 py-2.5 transition-colors hover:bg-red-100/50"
            >
              <PhoneCall className="h-4 w-4 text-red-600" />
              <div>
                <p className="text-sm font-bold text-red-700">112</p>
                <p className="text-[11px] text-[#64748B]">
                  National Emergency (All India)
                </p>
              </div>
            </a>
            <a
              href="tel:100"
              className="flex items-center gap-2.5 rounded-xl border border-red-200 bg-white px-3.5 py-2.5 transition-colors hover:bg-red-100/50"
            >
              <PhoneCall className="h-4 w-4 text-red-600" />
              <div>
                <p className="text-sm font-bold text-red-700">100</p>
                <p className="text-[11px] text-[#64748B]">Police Helpline</p>
              </div>
            </a>
            <a
              href="tel:1091"
              className="flex items-center gap-2.5 rounded-xl border border-red-200 bg-white px-3.5 py-2.5 transition-colors hover:bg-red-100/50"
            >
              <PhoneCall className="h-4 w-4 text-red-600" />
              <div>
                <p className="text-sm font-bold text-red-700">1091 / 1930</p>
                <p className="text-[11px] text-[#64748B]">
                  Women / Cybercrime Helpline
                </p>
              </div>
            </a>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-red-200 pt-3">
            <p className="flex items-center gap-1.5 text-xs text-red-800">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              Move to a safe place and reach out to trusted family, police, or
              medical responders first.
            </p>
            {onAcknowledgeSafe && (
              <button
                type="button"
                onClick={onAcknowledgeSafe}
                className="rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-100"
              >
                I am safe — continue reviewing legal info
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

