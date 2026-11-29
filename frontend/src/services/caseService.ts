import { apiClient } from "./api";
import { ApiResult, CaseStatus, LegalCase } from "@/types";

export interface CaseFilterParams {
  search?: string;
  status?: CaseStatus | "All";
  category?: string;
}

export const caseService = {
  listCases: (params?: CaseFilterParams): Promise<ApiResult<LegalCase[]>> => {
    const query = new URLSearchParams();
    if (params?.search) query.set("search", params.search);
    if (params?.status && params.status !== "All") query.set("status", params.status);
    if (params?.category && params.category !== "All") query.set("category", params.category);
    const qs = query.toString();
    return apiClient.get<LegalCase[]>(`/cases${qs ? `?${qs}` : ""}`);
  },

  getCaseById: (caseId: string): Promise<ApiResult<LegalCase>> =>
    apiClient.get<LegalCase>(`/cases/${caseId}`),

  updateCaseStatus: (
    caseId: string,
    status: CaseStatus
  ): Promise<ApiResult<LegalCase>> =>
    apiClient.patch<LegalCase>(`/cases/${caseId}`, { status }),

  deleteCase: (caseId: string): Promise<ApiResult<void>> =>
    apiClient.delete<void>(`/cases/${caseId}`),
};

