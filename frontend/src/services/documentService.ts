import { apiClient } from "./api";
import { ApiResult, LegalDocument } from "@/types";

export const documentService = {
  listDocuments: (): Promise<ApiResult<LegalDocument[]>> =>
    apiClient.get<LegalDocument[]>("/documents"),

  uploadDocument: (
    file: File,
    caseId?: string
  ): Promise<ApiResult<LegalDocument>> => {
    const formData = new FormData();
    formData.append("file", file);
    if (caseId) {
      formData.append("case_id", caseId);
    }
    return apiClient.post<LegalDocument>("/documents/upload", formData);
  },

  deleteDocument: (documentId: string): Promise<ApiResult<void>> =>
    apiClient.delete<void>(`/documents/${documentId}`),
};

