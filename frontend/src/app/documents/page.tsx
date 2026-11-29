"use client";

import { useState } from "react";
import { FileText, Eye, Trash2, X } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { DocumentUpload } from "@/components/documents/DocumentUpload";
import {
  DocumentStatusBadge,
  DemoBadge,
} from "@/components/common/StatusBadge";
import { EmptyState } from "@/components/common/EmptyState";
import { ConfirmationModal } from "@/components/common/ConfirmationModal";
import { BackendStatusBanner } from "@/components/common/BackendStatusBanner";
import { DEMO_DOCUMENTS } from "@/data/demoData";
import { documentService } from "@/services/documentService";
import { LegalDocument } from "@/types";

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function DocumentsPage() {
  const [documents, setDocuments] = useState<LegalDocument[]>(DEMO_DOCUMENTS);
  const [uploading, setUploading] = useState(false);
  const [uploadNotice, setUploadNotice] = useState<string | null>(null);
  const [viewingDoc, setViewingDoc] = useState<LegalDocument | null>(null);
  const [deletingDocId, setDeletingDocId] = useState<string | null>(null);

  const handleFilesSelected = async (files: File[]) => {
    setUploading(true);
    setUploadNotice(null);

    const addedDocs: LegalDocument[] = [];
    let backendOffline = false;

    for (const file of files) {
      const res = await documentService.uploadDocument(file);
      if (res.ok && res.data) {
        addedDocs.push(res.data);
      } else {
        backendOffline = true;
        addedDocs.push({
          id: `local-${Date.now()}-${file.name}`,
          name: file.name,
          fileType: file.type || "application/octet-stream",
          sizeBytes: file.size,
          uploadedAt: new Date().toISOString().slice(0, 10),
          status: "Processing Failed (Backend Offline)",
          linkedCaseTitle: "Unassigned (Local Session Only)",
          isDemoData: false,
        });
      }
    }

    setDocuments((prev) => [...addedDocs, ...prev]);
    setUploading(false);

    if (backendOffline) {
      setUploadNotice(
        "File added to your local view only — the FastAPI backend is currently unreachable, so OCR extraction has NOT been performed."
      );
    }
  };

  const handleConfirmDelete = () => {
    if (!deletingDocId) return;
    setDocuments((prev) => prev.filter((d) => d.id !== deletingDocId));
    setDeletingDocId(null);
  };

  return (
    <AppShell
      title="Document Center"
      subtitle="Upload, organize, and review supporting evidence and legal records"
    >
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-bold text-[#142B42]">
                Document Center
              </h1>
              <DemoBadge label="OCR Requires Backend" />
            </div>
            <p className="mt-1 text-sm text-[#64748B]">
              Attach agreements, invoices, notices, or screenshots for your
              cases. OCR status is reported strictly by the backend.
            </p>
          </div>
        </div>

        <DocumentUpload
          onFilesSelected={handleFilesSelected}
          uploading={uploading}
        />

        {uploadNotice && <BackendStatusBanner message={uploadNotice} />}

        {/* Document List */}
        <section className="rounded-2xl border border-[#E2E8F0] bg-white shadow-2xs">
          <div className="flex items-center justify-between border-b border-[#E2E8F0] px-5 py-4">
            <h2 className="text-sm font-semibold text-[#142B42]">
              Uploaded Documents ({documents.length})
            </h2>
            <span className="text-xs text-[#64748B]">
              Encrypted private storage via FastAPI backend
            </span>
          </div>

          {documents.length === 0 ? (
            <div className="p-6">
              <EmptyState
                icon={<FileText className="h-6 w-6" />}
                title="No documents uploaded"
                description="Upload PDF or image documents above to organize evidence for your cases."
              />
            </div>
          ) : (
            <div className="divide-y divide-[#E2E8F0]">
              {documents.map((doc) => (
                <div
                  key={doc.id}
                  className="flex flex-col gap-3 px-5 py-4 transition-colors hover:bg-[#F7F9FC]/60 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="flex min-w-0 items-start gap-3">
                    <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#F7F9FC] text-[#142B42]">
                      <FileText className="h-4 w-4 text-[#2563EB]" />
                    </div>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="truncate text-sm font-semibold text-[#172B3A]">
                          {doc.name}
                        </p>
                        {doc.isDemoData && <DemoBadge label="Demo" />}
                      </div>
                      <p className="mt-0.5 text-xs text-[#64748B]">
                        {formatFileSize(doc.sizeBytes)} · Uploaded{" "}
                        {doc.uploadedAt}
                        {doc.linkedCaseTitle ? ` · ${doc.linkedCaseTitle}` : ""}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2.5 sm:shrink-0">
                    <DocumentStatusBadge status={doc.status} />
                    <button
                      type="button"
                      onClick={() => setViewingDoc(doc)}
                      className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#172B3A] hover:bg-[#F7F9FC]"
                    >
                      <Eye className="h-3.5 w-3.5" />
                      <span>View</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setDeletingDocId(doc.id)}
                      aria-label={`Delete ${doc.name}`}
                      className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-white px-2.5 py-1.5 text-xs font-medium text-red-600 hover:bg-red-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      <span>Delete</span>
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Document Preview Modal */}
        {viewingDoc && (
          <div
            role="dialog"
            aria-modal="true"
            className="fixed inset-0 z-50 flex items-center justify-center bg-[#142B42]/45 p-4"
          >
            <div className="w-full max-w-lg rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-xl">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h3 className="text-base font-bold text-[#142B42]">
                    {viewingDoc.name}
                  </h3>
                  <p className="mt-0.5 text-xs text-[#64748B]">
                    {formatFileSize(viewingDoc.sizeBytes)} · Uploaded{" "}
                    {viewingDoc.uploadedAt}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setViewingDoc(null)}
                  className="rounded-lg p-1 text-[#64748B] hover:bg-[#F7F9FC]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="mt-4 space-y-3 rounded-xl border border-[#E2E8F0] bg-[#F7F9FC] p-4 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-[#64748B]">Processing Status</span>
                  <DocumentStatusBadge status={viewingDoc.status} />
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[#64748B]">File Type</span>
                  <span className="font-mono text-[#172B3A]">
                    {viewingDoc.fileType}
                  </span>
                </div>
                <p className="border-t border-[#E2E8F0] pt-3 leading-relaxed text-[#64748B]">
                  Extracted OCR text and fact confirmation will appear here only
                  after the FastAPI Document Processor (Tesseract / PaddleOCR)
                  reports successful processing.
                </p>
              </div>

              <div className="mt-5 flex justify-end">
                <button
                  type="button"
                  onClick={() => setViewingDoc(null)}
                  className="rounded-xl bg-[#142B42] px-4 py-2 text-xs font-semibold text-white hover:bg-[#203C56]"
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        )}

        <ConfirmationModal
          isOpen={deletingDocId !== null}
          title="Delete document?"
          description="Are you sure you want to remove this document from your workspace? When connected to the backend, this permanently deletes the encrypted file."
          confirmLabel="Delete Document"
          onConfirm={handleConfirmDelete}
          onCancel={() => setDeletingDocId(null)}
        />
      </div>
    </AppShell>
  );
}

