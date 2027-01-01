import test from "node:test";
import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import {
  buildLegalAnswerRequest,
  formatLegalAnswerError,
  isAnswerLegallyVerified,
  legalAnswerService,
  mapGroundedAnswerResponse,
} from "@/services/legalAnswerService";
import { CitationCard } from "@/components/legal-assistant/CitationCard";
import { LegalWarning } from "@/components/legal-assistant/LegalWarning";
import { AbstentionMessage } from "@/components/legal-assistant/AbstentionMessage";
import { ChatLoading } from "@/components/legal-assistant/ChatLoading";
import { AssistantAnswerMessage } from "@/components/legal-assistant/AssistantAnswerMessage";
import type { GroundedAnswerResponseDto } from "@/types/legalAnswer";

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

function makeConstDto(
  overrides: Partial<GroundedAnswerResponseDto> = {}
): GroundedAnswerResponseDto {
  const src = {
    chunk_id: "const_v2_e3062f6f1011bdc6ea1a8db5",
    document_id: "constitution_of_india_v2",
    corpus: "constitution",
    act_name: "Constitution of India",
    provision_type: "article",
    provision_number: "21",
    clause_or_subsection: null,
    part: "III",
    chapter: null,
    effective_from: "1950-01-26",
    commencement_status: null,
    not_in_force: false,
    source_authority: "Legislative Department, Ministry of Law and Justice",
    source_reference: "constitution.pdf",
    source_sha256: "a".repeat(64),
    citation_label: "Constitution of India — Article 21",
    verbatim_text:
      "21. Protection of life and personal liberty.—No person shall be deprived of his life or personal liberty except according to procedure established by law.",
    verified: true,
    injection_warning: false,
  };
  return {
    query_id: "corr-test-const-001",
    question: "What does Article 21 protect?",
    status: "grounded",
    abstained: false,
    abstention_reason: null,
    law_framework: "constitution",
    retrieval_mode: "bm25_only",
    verbatim_sources: [src],
    explanation: "Article 21 protects life and personal liberty.",
    claims: [
      {
        statement: "Deprivation requires procedure established by law.",
        cited_chunk_ids: [src.chunk_id],
        cited_provisions: [src.citation_label],
        not_in_force: false,
      },
    ],
    verified_citations: [src],
    citation_validation: {
      is_valid: true,
      accepted_chunk_ids: [src.chunk_id],
      rejected_citations: [],
      warnings: [],
    },
    legal_status_warnings: [],
    temporal_warnings: [],
    missing_source_warnings: [],
    prompt_injection_warnings: [],
    disclaimer:
      "NyayaAI provides preliminary legal information for educational purposes only.",
    ...overrides,
  };
}

function makeBns106Dto(): GroundedAnswerResponseDto {
  const src = {
    chunk_id: "bns_2023_s106_c00_0eb0b03de9b98f43",
    document_id: "bns_2023",
    corpus: "bns",
    act_name: "THE BHARATIYA NYAYA SANHITA, 2023",
    provision_type: "section",
    provision_number: "106",
    clause_or_subsection: "2",
    part: null,
    chapter: "VI",
    effective_from: "2024-07-01",
    commencement_status: "not_in_force",
    not_in_force: true,
    source_authority: "Ministry of Law and Justice, Government of India",
    source_reference: "bns_2023_official_gazette_original.pdf",
    source_sha256: "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b",
    citation_label: "THE BHARATIYA NYAYA SANHITA, 2023 — Section 106 [NOT IN FORCE]",
    verbatim_text: "106. (2) Whoever causes death by rash and negligent driving...",
    verified: true,
    injection_warning: false,
  };
  return {
    query_id: "corr-test-bns-106",
    question: "Explain Section 106(2) BNS",
    status: "grounded",
    abstained: false,
    abstention_reason: null,
    law_framework: "bns",
    retrieval_mode: "bm25_only",
    verbatim_sources: [src],
    explanation: "Section 106(2) addresses hit-and-run causing death.",
    claims: [
      {
        statement: "This provision is currently excluded from commencement.",
        cited_chunk_ids: [src.chunk_id],
        cited_provisions: [src.citation_label],
        not_in_force: true,
      },
    ],
    verified_citations: [src],
    citation_validation: {
      is_valid: true,
      accepted_chunk_ids: [src.chunk_id],
      rejected_citations: [],
      warnings: ["Claim cites a [NOT IN FORCE] provision per verified corpus metadata."],
    },
    legal_status_warnings: [
      "[NOT IN FORCE] THE BHARATIYA NYAYA SANHITA, 2023 — Section 106 is excluded by S.O. 850(E).",
    ],
    temporal_warnings: [],
    missing_source_warnings: [],
    prompt_injection_warnings: [],
    disclaimer:
      "NyayaAI provides preliminary legal information for educational purposes only.",
  };
}

test("legalAnswerService sends exact M2-08 request schema including credentials and conversation_id", async () => {
  let capturedUrl = "";
  let capturedBody: Record<string, unknown> | null = null;
  let capturedCredentials: RequestCredentials | undefined;
  const convId = "11111111-2222-3333-4444-555555555555";

  const restore = installFetchMock(async (url, init) => {
    capturedUrl = url;
    capturedCredentials = init?.credentials;
    capturedBody = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
    return new Response(JSON.stringify(makeConstDto()), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });

  try {
    const res = await legalAnswerService.askQuestion({
      question: "  What does Article 21 protect?  ",
      language: "en",
      topK: 5,
      documentType: "constitution",
      conversationId: convId,
    });
    assert.equal(res.ok, true);
    assert.ok(capturedUrl.endsWith("/retrieval/answer"));
    assert.equal(capturedCredentials, "include");
    assert.deepEqual(capturedBody, {
      question: "What does Article 21 protect?",
      language: "en",
      top_k: 5,
      filters: { document_type: "constitution" },
      include_related_frameworks: false,
      conversation_id: convId,
    });
    assert.equal(res.data?.verifiedCitations[0].chunkId, "const_v2_e3062f6f1011bdc6ea1a8db5");
    assert.equal(isAnswerLegallyVerified(res.data!), true);
  } finally {
    restore();
  }
});

test("buildLegalAnswerRequest validates empty, oversized, bad top_k, and invalid UUID locally", () => {
  assert.equal(buildLegalAnswerRequest({ question: "   " }).error?.status, 422);
  assert.equal(buildLegalAnswerRequest({ question: "x".repeat(1001) }).error?.status, 422);
  assert.equal(buildLegalAnswerRequest({ question: "Art 21", topK: 99 }).error?.status, 422);
  assert.equal(
    buildLegalAnswerRequest({ question: "Art 21", conversationId: "bad-id" }).error?.status,
    422
  );
  const allCorpus = buildLegalAnswerRequest({ question: "Art 21", documentType: "all" });
  assert.equal(allCorpus.body?.filters, undefined);
});

test("formatLegalAnswerError handles 400/401/403/404/422/429(Retry-After)/500/503 safely", () => {
  const base = { isNetworkError: false, endpoint: "/retrieval/answer", message: "raw internal detail" };
  assert.match(formatLegalAnswerError({ ...base, status: 400 }), /raw internal detail/);
  assert.match(formatLegalAnswerError({ ...base, status: 401 }), /session has expired/i);
  assert.match(formatLegalAnswerError({ ...base, status: 403 }), /permission/i);
  assert.match(formatLegalAnswerError({ ...base, status: 404 }), /not be found/i);
  assert.match(formatLegalAnswerError({ ...base, status: 422 }), /1–1,000/);
  assert.match(formatLegalAnswerError({ ...base, status: 429, retryAfter: "45" }), /45 seconds/);
  assert.match(formatLegalAnswerError({ ...base, status: 429 }), /wait a moment/i);
  assert.doesNotMatch(formatLegalAnswerError({ ...base, status: 500 }), /raw internal detail/);
  assert.doesNotMatch(formatLegalAnswerError({ ...base, status: 503 }), /raw internal detail/);
});

test("isAnswerLegallyVerified rejects validation_failed, abstained, provider_error, and empty citations", () => {
  const valFailed = mapGroundedAnswerResponse(
    makeConstDto({
      status: "validation_failed",
      citation_validation: {
        is_valid: false,
        accepted_chunk_ids: [],
        rejected_citations: [{ reason: "fabricated_article", value: "Article 999" }],
        warnings: [],
      },
    })
  );
  assert.equal(isAnswerLegallyVerified(valFailed), false);

  const abstained = mapGroundedAnswerResponse(
    makeConstDto({
      status: "abstained",
      abstained: true,
      abstention_reason: "ipc_source_unavailable",
      verified_citations: [],
    })
  );
  assert.equal(isAnswerLegallyVerified(abstained), false);

  const providerErr = mapGroundedAnswerResponse(
    makeConstDto({ status: "provider_error", verified_citations: [] })
  );
  assert.equal(isAnswerLegallyVerified(providerErr), false);
});

test("legalAnswerService captures Retry-After on 429 and forwards health check without auth logout", async () => {
  const restore429 = installFetchMock(
    async () =>
      new Response(JSON.stringify({ detail: "Rate limit exceeded" }), {
        status: 429,
        headers: { "Content-Type": "application/json", "Retry-After": "30" },
      })
  );
  try {
    const res = await legalAnswerService.askQuestion({ question: "Article 21" });
    assert.equal(res.ok, false);
    assert.equal(res.error?.status, 429);
    assert.equal(res.error?.retryAfter, "30");
    assert.match(formatLegalAnswerError(res.error), /30 seconds/);
  } finally {
    restore429();
  }

  const restoreHealth = installFetchMock(
    async () =>
      new Response(
        JSON.stringify({
          status: "healthy",
          constitution_bm25_loaded: true,
          bns_bm25_loaded: true,
          vector_enabled: false,
          vector_collection: null,
          constitution_vector_enabled: false,
          bns_vector_enabled: false,
          vector_coverage: {},
          rrf_constant: 60,
          reranker: "deterministic_identifier_reranker_v1",
          index_versions: {},
          metrics: {},
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
  );
  try {
    const h = await legalAnswerService.getHealth();
    assert.equal(h.ok, true);
    assert.equal(h.data?.constitutionBm25Loaded, true);
    assert.equal(h.data?.bnsBm25Loaded, true);
  } finally {
    restoreHealth();
  }
});

test("SSR rendering verifies Constitution, BNS [NOT IN FORCE], abstention, warnings, and loading UI", () => {
  const constResult = mapGroundedAnswerResponse(makeConstDto());
  const constHtml = renderToStaticMarkup(
    createElement(AssistantAnswerMessage, { result: constResult })
  );
  assert.match(constHtml, /Citations Verified/);
  assert.match(constHtml, /Constitution of India — Article 21/);
  assert.match(constHtml, /const_v2_e3062f6f1011bdc6ea1a8db5/);
  assert.match(constHtml, /View verbatim statutory text/);

  const bnsResult = mapGroundedAnswerResponse(makeBns106Dto());
  const bnsHtml = renderToStaticMarkup(
    createElement(AssistantAnswerMessage, { result: bnsResult })
  );
  assert.match(bnsHtml, /\[NOT IN FORCE\]/);
  assert.match(bnsHtml, /BNS 2023/);
  assert.match(bnsHtml, /bns_2023_official_gazette_original\.pdf/);
  assert.match(bnsHtml, /2024-07-01/);

  const absResult = mapGroundedAnswerResponse(
    makeConstDto({
      status: "abstained",
      abstained: true,
      abstention_reason: "ipc_source_unavailable",
      law_framework: "ipc",
      explanation: "IPC corpus is unavailable; BNS is not substituted.",
      verbatim_sources: [],
      verified_citations: [],
      claims: [],
      missing_source_warnings: [
        "Authoritative IPC (1860) corpus is SOURCE NOT AVAILABLE.",
      ],
      temporal_warnings: ["IPC and BNS are legally distinct."],
    })
  );
  const absHtml = renderToStaticMarkup(
    createElement(AbstentionMessage, { result: absResult })
  );
  assert.match(absHtml, /Abstained — No Unsupported Answer Generated/);
  assert.match(absHtml, /IPC \(1860\) Source Unavailable/);
  assert.match(absHtml, /SOURCE NOT AVAILABLE/);
  assert.match(absHtml, /IPC and BNS are legally distinct/);

  const warnHtml = renderToStaticMarkup(
    createElement(LegalWarning, {
      promptInjectionWarnings: ["Untrusted text detected"],
    })
  );
  assert.match(warnHtml, /Untrusted text detected/);

  const citeHtml = renderToStaticMarkup(
    createElement(CitationCard, { source: bnsResult.verifiedCitations[0], index: 0 })
  );
  assert.match(citeHtml, /Source Verified/);
  assert.match(citeHtml, /\[NOT IN FORCE\]/);

  const loadHtml = renderToStaticMarkup(createElement(ChatLoading));
  assert.match(loadHtml, /Searching verified legal sources/);
});

test("legalAnswerService conversation CRUD maps list, create, rename, and delete cleanly", async () => {
  const convId = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
  const calls: Array<{ url: string; method: string; body?: string }> = [];
  const restore = installFetchMock(async (url, init) => {
    calls.push({ url, method: init?.method ?? "GET", body: init?.body ? String(init.body) : undefined });
    if (init?.method === "DELETE") {
      return new Response(null, { status: 204 });
    }
    if (url.includes("/conversations?")) {
      return new Response(
        JSON.stringify({
          items: [
            {
              id: convId,
              module: "assistant",
              title: "Article 21 Notes",
              language: "en",
              linked_complaint_id: null,
              message_count: 2,
              created_at: "2026-12-31T10:00:00Z",
              updated_at: "2026-12-31T10:05:00Z",
            },
          ],
          total: 1,
          limit: 50,
          offset: 0,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    return new Response(
      JSON.stringify({
        id: convId,
        module: "assistant",
        title: "Renamed Title",
        language: "en",
        linked_complaint_id: null,
        message_count: 2,
        created_at: "2026-12-31T10:00:00Z",
        updated_at: "2026-12-31T10:06:00Z",
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const listed = await legalAnswerService.listConversations("assistant");
    assert.equal(listed.ok, true);
    assert.equal(listed.data?.total, 1);
    assert.equal(listed.data?.items[0].messageCount, 2);

    const created = await legalAnswerService.createConversation({ title: "  New  " });
    assert.equal(created.ok, true);
    assert.equal(JSON.parse(calls[1].body ?? "{}").title, "New");

    const renamed = await legalAnswerService.renameConversation(convId, "  Renamed Title  ");
    assert.equal(renamed.ok, true);
    assert.equal(renamed.data?.title, "Renamed Title");
    assert.equal(calls[2].method, "PATCH");

    const deleted = await legalAnswerService.deleteConversation(convId);
    assert.equal(deleted.ok, true);
    assert.equal(calls[3].method, "DELETE");
  } finally {
    restore();
  }
});
