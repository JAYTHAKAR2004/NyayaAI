"use client";

import { DragEvent, useRef, useState } from "react";
import { UploadCloud, FileText, ShieldAlert } from "lucide-react";

interface DocumentUploadProps {
  onFilesSelected: (files: File[]) => void;
  uploading?: boolean;
}

const ACCEPTED_EXTENSIONS = ".pdf,.png,.jpg,.jpeg,.doc,.docx";

export function DocumentUpload({
  onFilesSelected,
  uploading = false,
}: DocumentUploadProps) {
  const [isDragging, setIsDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = () => {
    setIsDragging(false);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    const files = Array.from(e.dataTransfer.files);
    if (files.length > 0) {
      onFilesSelected(files);
    }
  };

  return (
    <div className="space-y-3">
      <div
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition-colors ${
          isDragging
            ? "border-[#2563EB] bg-blue-50/60"
            : "border-[#E2E8F0] bg-white hover:border-slate-300"
        }`}
      >
        <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-[#F7F9FC] text-[#142B42]">
          <UploadCloud className="h-6 w-6 text-[#2563EB]" />
        </div>
        <h3 className="mt-4 text-sm font-semibold text-[#142B42]">
          Drag and drop legal documents here
        </h3>
        <p className="mt-1 text-xs text-[#64748B]">
          Supported formats: PDF, PNG, JPG, JPEG, DOC, DOCX (max 15 MB per file)
        </p>

        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPTED_EXTENSIONS}
          className="hidden"
          onChange={(e) => {
            const files = e.target.files ? Array.from(e.target.files) : [];
            if (files.length > 0) {
              onFilesSelected(files);
            }
            e.target.value = "";
          }}
        />

        <button
          type="button"
          disabled={uploading}
          onClick={() => inputRef.current?.click()}
          className="mt-4 inline-flex items-center gap-2 rounded-xl bg-[#142B42] px-4 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-[#203C56] disabled:opacity-50"
        >
          <FileText className="h-4 w-4" />
          <span>{uploading ? "Uploading..." : "Select Files from Device"}</span>
        </button>
      </div>

      {/* Sensitive Information Privacy Notice */}
      <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 p-3.5 text-xs text-amber-950">
        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[#D97706]" />
        <p className="leading-relaxed">
          <strong>Privacy Notice:</strong> Uploaded legal documents may contain
          sensitive personal information (such as Aadhaar/PAN numbers, bank
          account details, or home addresses). Avoid uploading unnecessary
          identity numbers. OCR text extraction and document analysis occur only
          after the encrypted FastAPI backend confirms successful processing.
        </p>
      </div>
    </div>
  );
}

