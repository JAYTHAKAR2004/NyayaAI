import test from "node:test";
import assert from "node:assert/strict";
import { complaintService } from "@/services/complaintService";
import { caseService } from "@/services/caseService";

function installFetchMock(
  fn: (url: string, init?: RequestInit) => Promise<Response>
): () => void {
  const original = globalThis.fetch;
  globalThis.fetch = ((input: string | URL | Request, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    return fn(url, init);
  }) as typeof fetch;
  return () => {
    globalThis.fetch = original;
  };
}

test("complaintService.sendMessage handles emergency 112 flag, IPC/BNS temporal note, and limitations", async () => {
  let postedBody: Record<string, unknown> | null = null;
  const restore = installFetchMock(async (_url, init) => {
    postedBody = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
    return new Response(
      JSON.stringify({
        conversation_id: "comp-conv-1",
        message: {
          id: "comp-msg-1",
          role: "assistant",
          content: "Please contact emergency helpline 112 immediately.",
          stage: "emergency_triage",
          is_emergency: true,
          created_at: "2026-12-09T09:15:00Z",
          citations: [],
        },
        case_information: {
          category: "Urgent Physical Threat",
          incident_date: "2026-12-09",
          location: "Pune",
          parties_involved: ["Complainant"],
          extracted_facts: ["Caller threatened complainant in person today."],
          missing_information: ["Police station jurisdiction"],
          analysis_status: "Emergency Flagged",
          stage: "emergency_triage",
          temporal_statute_guidance:
            "Offences occurring on or after 1 July 2024 fall under BNS, not IPC.",
        },
        legal_assessment: {
          complaint_summary: "Immediate safety risk reported.",
          has_sufficient_context: false,
          provisions: [],
          applicability_explanation:
            "Constitution-only index is active; statutory BNS text is not indexed.",
          missing_information: ["Exact time and police station details"],
          evidence_checklist: [],
          recommended_next_steps: ["Dial 112 immediately if in danger."],
          ipc_bns_temporal_note:
            "BNS (2023) applies from 1 July 2024; IPC (1860) applies only to earlier incidents.",
          limitations: [
            "BNS/BNSS/BSA statutory codes are not indexed in this phase.",
            "Attachment OCR is not implemented.",
          ],
          disclaimer: "Preliminary legal information only.",
        },
        citations: [],
        limitations: ["BNS/BNSS/BSA statutory codes are not indexed in this phase."],
        is_emergency: true,
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const res = await complaintService.sendMessage({
      conversationId: "comp-conv-1",
      message: "Someone is outside threatening to harm me right now in Pune.",
      language: "en",
    });

    assert.equal(res.ok, true);
    assert.deepEqual(postedBody, {
      message: "Someone is outside threatening to harm me right now in Pune.",
      language: "en",
      conversation_id: "comp-conv-1",
    });
    assert.equal(res.data?.isEmergency, true);
    assert.equal(res.data?.caseInformation.stage, "emergency_triage");
    assert.equal(res.data?.caseInformation.location, "Pune");
    assert.equal(
      res.data?.assessment.ipcBnsTemporalNote?.includes("1 July 2024"),
      true
    );
    assert.equal(res.data?.assessment.limitations?.length, 2);
  } finally {
    restore();
  }
});

test("complaintService lists and loads complaint conversations cleanly", async () => {
  const restore = installFetchMock(async (url) => {
    if (url.endsWith("/complaints/conversations")) {
      return new Response(
        JSON.stringify([
          {
            id: "c-comp-7",
            title: "Payment Dispute",
            module: "complaint",
            language: "en",
            created_at: "2026-12-08T10:00:00Z",
            updated_at: "2026-12-08T12:00:00Z",
          },
        ]),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    return new Response(
      JSON.stringify({
        id: "c-comp-7",
        title: "Payment Dispute",
        language: "en",
        case_information: {
          case_category: "Commercial Dispute",
          extracted_facts: ["Invoice unpaid since Oct 2024"],
          missing_information: [],
          analysis_status: "Information Required",
          stage: "preliminary_assessment",
        },
        messages: [
          {
            id: "cm-1",
            role: "user",
            content: "Customer did not pay invoice.",
            created_at: "2026-12-08T10:00:00Z",
            citations: [],
          },
        ],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const list = await complaintService.listConversations();
    assert.equal(list.ok, true);
    assert.equal(list.data?.[0].id, "c-comp-7");

    const detail = await complaintService.getConversation("c-comp-7");
    assert.equal(detail.ok, true);
    assert.equal(detail.data?.caseInformation?.caseCategory, "Commercial Dispute");
    assert.equal(detail.data?.messages.length, 1);
  } finally {
    restore();
  }
});

test("caseService CRUD maps backend statuses and filters accurately", async () => {
  const restore = installFetchMock(async (url, init) => {
    if (url.endsWith("/complaints") && (!init?.method || init.method === "GET")) {
      return new Response(
        JSON.stringify([
          {
            id: "case-1",
            title: "Deposit Refusal",
            description: "Landlord withheld security deposit.",
            category: "Housing",
            status: "submitted",
            location: "Bengaluru",
            incident_date: "2026-11-10T00:00:00Z",
            created_at: "2026-11-12T00:00:00Z",
            updated_at: "2026-11-13T00:00:00Z",
          },
          {
            id: "case-2",
            title: "Warranty Refusal",
            description: "Laptop defect not serviced.",
            category: "Consumer",
            status: "draft",
            created_at: "2026-11-12T00:00:00Z",
            updated_at: "2026-11-12T00:00:00Z",
          },
        ]),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    if (url.endsWith("/status")) {
      return new Response(
        JSON.stringify({
          id: "case-1",
          title: "Deposit Refusal",
          description: "Landlord withheld security deposit.",
          category: "Housing",
          status: "under_review",
          location: "Bengaluru",
          created_at: "2026-11-12T00:00:00Z",
          updated_at: "2026-11-14T00:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    return new Response(null, { status: 204 });
  });

  try {
    const filtered = await caseService.listCases({ status: "submitted" });
    assert.equal(filtered.ok, true);
    assert.equal(filtered.data?.length, 1);
    assert.equal(filtered.data?.[0].id, "case-1");

    const updated = await caseService.updateCaseStatus("case-1", "under_review");
    assert.equal(updated.ok, true);
    assert.equal(updated.data?.status, "under_review");

    const del = await caseService.deleteCase("case-1");
    assert.equal(del.ok, true);
  } finally {
    restore();
  }
});
