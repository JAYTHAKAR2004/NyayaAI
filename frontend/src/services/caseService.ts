import { apiClient } from "./api";
import { mapComplaintCrudToLegalCase, type ComplaintCrudDto } from "./mappers";
import type { ApiResult, BackendCaseStatus, CaseStatus, LegalCase } from "@/types";

export interface CaseFilterParams {
  search?: string;
  status?: CaseStatus | "All";
  category?: string;
}

export interface CreateComplaintPayload {
  title: string;
  description: string;
  category: string;
  location?: string;
  incidentDate?: string;
}

export const caseService = {
  async listCases(params?: CaseFilterParams): Promise<ApiResult<LegalCase[]>> {
    const res = await apiClient.get<ComplaintCrudDto[]>("/complaints");
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }

    let items = res.data.map(mapComplaintCrudToLegalCase);
    if (params?.search?.trim()) {
      const q = params.search.trim().toLowerCase();
      items = items.filter(
        (c) =>
          c.title.toLowerCase().includes(q) ||
          c.category.toLowerCase().includes(q) ||
          c.location.toLowerCase().includes(q) ||
          c.summary.toLowerCase().includes(q)
      );
    }
    if (params?.status && params.status !== "All") {
      items = items.filter((c) => c.status === params.status);
    }
    if (params?.category && params.category !== "All") {
      items = items.filter((c) => c.category === params.category);
    }
    return { ok: true, data: items };
  },

  async getCaseById(caseId: string): Promise<ApiResult<LegalCase>> {
    const res = await apiClient.get<ComplaintCrudDto>(`/complaints/${caseId}`);
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapComplaintCrudToLegalCase(res.data) };
  },

  async createCase(payload: CreateComplaintPayload): Promise<ApiResult<LegalCase>> {
    const res = await apiClient.post<ComplaintCrudDto>("/complaints", {
      title: payload.title,
      description: payload.description,
      category: payload.category,
      location: payload.location ?? null,
      incident_date: payload.incidentDate ?? null,
    });
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapComplaintCrudToLegalCase(res.data) };
  },

  async updateCaseStatus(
    caseId: string,
    status: BackendCaseStatus
  ): Promise<ApiResult<LegalCase>> {
    const res = await apiClient.patch<ComplaintCrudDto>(
      `/complaints/${caseId}/status`,
      { status }
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapComplaintCrudToLegalCase(res.data) };
  },

  async deleteCase(caseId: string): Promise<ApiResult<void>> {
    return apiClient.delete<void>(`/complaints/${caseId}`);
  },
};
