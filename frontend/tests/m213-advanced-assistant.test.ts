import test from "node:test";
import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { AssistantAnswerMessage } from "@/components/legal-assistant/AssistantAnswerMessage";
import { AbstentionMessage } from "@/components/legal-assistant/AbstentionMessage";
import {
  legalAnswerService,
  mapGroundedAnswerResponse,
} from "@/services/legalAnswerService";
import type { GroundedAnswerResponseDto } from "@/types/legalAnswer";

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

test("M2-13 AssistantAnswerMessage renders language, evidence quality, resolved follow-up, and Sources link", () => {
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
    source_authority: "Legislative Department",
    source_reference: "constitution.pdf",
    source_sha256: "a".repeat(64),
    citation_label: "Constitution of India — Article 21",
    verbatim_text: "21. Protection of life and personal liberty...",
    verified: true,
    injection_warning: false,
  };
  const dto: GroundedAnswerResponseDto = {
    query_id: "q-m213-ui",
    conversation_id: null,
    question: "What are its exceptions?",
    resolved_query: "Article 21 — What are its exceptions?",
    detected_language: "hi",
    evidence_quality: "Strong source match",
    status: "grounded",
    abstained: false,
    abstention_reason: null,
    law_framework: "constitution",
    retrieval_mode: "bm25_only",
    verbatim_sources: [src],
    explanation: "Article 21 allows deprivation only by procedure established by law.",
    claims: [],
    verified_citations: [src],
    citation_validation: { is_valid: true, accepted_chunk_ids: [src.chunk_id], rejected_citations: [], warnings: [] },
    legal_status_warnings: [],
    temporal_warnings: ["Official English statutory text remains authoritative."],
    missing_source_warnings: [],
    prompt_injection_warnings: [],
    disclaimer: "Preliminary legal information only.",
  };

  const mapped = mapGroundedAnswerResponse(dto);
  const html = renderToStaticMarkup(createElement(AssistantAnswerMessage, { result: mapped }));
  assert.match(html, /Strong source match/);
  assert.match(html, /Hindi/);
  assert.match(html, /Follow-up context resolved/);
  assert.match(html, /Article 21 — What are its exceptions\?/);
  assert.match(html, /href="\/sources"/);
});

test("M2-13 AbstentionMessage renders ambiguous_followup clarification state cleanly", () => {
  const dto: GroundedAnswerResponseDto = {
    query_id: "q-amb",
    conversation_id: null,
    question: "Explain its applicability.",
    status: "abstained",
    abstained: true,
    abstention_reason: "ambiguous_followup",
    law_framework: "unknown",
    retrieval_mode: "clarification_required",
    verbatim_sources: [],
    explanation: "Multiple provisions were discussed earlier (Article 21, Section 103 BNS). Which one?",
    claims: [],
    verified_citations: [],
    citation_validation: { is_valid: true, accepted_chunk_ids: [], rejected_citations: [], warnings: [] },
    legal_status_warnings: [],
    temporal_warnings: [],
    missing_source_warnings: [],
    prompt_injection_warnings: [],
    disclaimer: "Preliminary legal information only.",
  };
  const html = renderToStaticMarkup(createElement(AbstentionMessage, { result: mapGroundedAnswerResponse(dto) }));
  assert.match(html, /Clarification Needed — Multiple Provisions Discussed/);
});

test("M2-13 legalAnswerService calls Source Explorer, citations, and related-provisions APIs", async () => {
  const urls: string[] = [];
  const restore = installFetchMock(async (url) => {
    urls.push(url);
    return new Response(JSON.stringify({ ok: true, sources: [], items: [], related: [], total: 0 }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  try {
    await legalAnswerService.listSources();
    await legalAnswerService.getSourceDetail("bns_2023");
    await legalAnswerService.listSourceProvisions("bns_2023", { q: "106", limit: 10, offset: 0 });
    await legalAnswerService.getCitationDetail("chunk_123");
    await legalAnswerService.getRelatedProvisions("chunk_123", 5);
    assert.ok(urls[0].endsWith("/sources"));
    assert.ok(urls[1].endsWith("/sources/bns_2023"));
    assert.ok(urls[2].includes("/sources/bns_2023/provisions?q=106&limit=10&offset=0"));
    assert.ok(urls[3].endsWith("/citations/chunk_123"));
    assert.ok(urls[4].includes("/retrieval/related-provisions?chunk_id=chunk_123&top_k=5"));
  } finally {
    restore();
  }
});
