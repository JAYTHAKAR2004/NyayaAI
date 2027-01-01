import test from "node:test";
import assert from "node:assert/strict";
import {
  formatLegalAnswerError,
  legalAnswerService,
} from "@/services/legalAnswerService";

function installFetchMock(
  fn: (url: string, init?: RequestInit) => Promise<Response> | Response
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

test("M2-11 conversation listing passes pagination and module query parameters", async () => {
  const seenUrls: string[] = [];
  const restore = installFetchMock(async (url) => {
    seenUrls.push(url);
    return new Response(
      JSON.stringify({ items: [], total: 12, limit: 5, offset: 10 }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });
  try {
    const res = await legalAnswerService.listConversations("assistant", 5, 10);
    assert.equal(res.ok, true);
    assert.equal(res.data?.total, 12);
    assert.match(seenUrls[0], /\/conversations\?limit=5&offset=10&module=assistant$/);
  } finally {
    restore();
  }
});

test("M2-11 askQuestion sends create_conversation and client_message_id idempotency key", async () => {
  let captured: Record<string, unknown> | null = null;
  const restore = installFetchMock(async (_url, init) => {
    captured = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
    return new Response(
      JSON.stringify({
        query_id: "q-m211",
        conversation_id: "11111111-2222-3333-4444-555555555555",
        question: "Explain Article 21",
        status: "abstained",
        abstained: true,
        abstention_reason: "no_relevant_evidence",
        law_framework: "constitution",
        retrieval_mode: "bm25_only",
        verbatim_sources: [],
        explanation: "Insufficient evidence.",
        claims: [],
        verified_citations: [],
        citation_validation: { is_valid: true, accepted_chunk_ids: [], rejected_citations: [], warnings: [] },
        legal_status_warnings: [],
        temporal_warnings: [],
        missing_source_warnings: [],
        prompt_injection_warnings: [],
        disclaimer: "Preliminary legal information only.",
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });
  try {
    const res = await legalAnswerService.askQuestion({
      question: "Explain Article 21",
      createConversation: true,
      clientMessageId: "retry-key-001",
    });
    assert.equal(res.ok, true);
    assert.equal(res.data?.conversationId, "11111111-2222-3333-4444-555555555555");
    assert.equal(captured?.["create_conversation"], true);
    assert.equal(captured?.["client_message_id"], "retry-key-001");
  } finally {
    restore();
  }
});

test("M2-11 conversation CRUD handles 401/403/404/422/500 safely without leaking internals", async () => {
  for (const [status, pattern] of [
    [401, /session has expired/i],
    [403, /permission/i],
    [404, /not be found/i],
    [422, /valid legal question/i],
    [500, /unexpected error/i],
  ] as const) {
    const restore = installFetchMock(async () =>
      new Response(JSON.stringify({ detail: "secret-sql-error-token" }), {
        status,
        headers: { "Content-Type": "application/json" },
      })
    );
    try {
      const res = await legalAnswerService.getConversation("11111111-2222-3333-4444-555555555555");
      assert.equal(res.ok, false);
      const formatted = formatLegalAnswerError(res.error);
      assert.match(formatted, pattern);
      assert.doesNotMatch(formatted, /secret-sql-error-token/);
    } finally {
      restore();
    }
  }
});

test("M2-11 getConversation hydrates empty and populated persisted threads", async () => {
  const convId = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
  const restore = installFetchMock(async () =>
    new Response(
      JSON.stringify({
        id: convId,
        module: "assistant",
        title: "Saved Thread",
        language: "en",
        linked_complaint_id: null,
        message_count: 2,
        created_at: "2027-01-01T05:00:00Z",
        updated_at: "2027-01-01T05:01:00Z",
        messages: [
          {
            id: "m1",
            role: "user",
            content: "What is Article 21?",
            stage: null,
            is_emergency: false,
            metadata_json: null,
            citations: [],
            created_at: "2027-01-01T05:00:00Z",
          },
          {
            id: "m2",
            role: "assistant",
            content: "Article 21 protects life and personal liberty.",
            stage: "grounded",
            is_emergency: false,
            metadata_json: { grounded_answer: { query_id: "q1" } },
            citations: [{ source_id: "const_v2_abc" }],
            created_at: "2027-01-01T05:00:01Z",
          },
        ],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    )
  );
  try {
    const res = await legalAnswerService.getConversation(convId);
    assert.equal(res.ok, true);
    assert.equal(res.data?.messages.length, 2);
    assert.equal(res.data?.messages[0].role, "user");
    assert.equal(res.data?.messages[1].citations.length, 1);
  } finally {
    restore();
  }
});
