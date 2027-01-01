import test from "node:test";
import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { NextRequest } from "next/server";

import { POST as proxyPost } from "@/app/api/v1/[...path]/route";
import { AUTH_COOKIE_NAME } from "@/lib/serverBackend";
import {
  formatLegalAnswerError,
  isAnswerLegallyVerified,
  legalAnswerService,
  mapGroundedAnswerResponse,
} from "@/services/legalAnswerService";
import { AssistantAnswerMessage } from "@/components/legal-assistant/AssistantAnswerMessage";
import { AbstentionMessage } from "@/components/legal-assistant/AbstentionMessage";
import { ChatLoading } from "@/components/legal-assistant/ChatLoading";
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

test("M2-10 BFF forwards valid x-correlation-id request header, drops invalid ones, and forwards Retry-After", async () => {
  const forwardedCorrIds: Array<string | null> = [];
  const restore = installFetchMock(async (_url, init) => {
    const hdrs = new Headers(init?.headers);
    forwardedCorrIds.push(hdrs.get("x-correlation-id"));
    return new Response(JSON.stringify({ detail: "Too many requests" }), {
      status: 429,
      headers: {
        "Content-Type": "application/json",
        "Retry-After": "42",
        "X-Correlation-ID": "srv-corr-123",
      },
    });
  });

  try {
    const validReq = new NextRequest("http://localhost:3000/api/v1/retrieval/answer", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        origin: "http://localhost:3000",
        "sec-fetch-site": "same-origin",
        "x-correlation-id": "client-corr-abc_01",
        cookie: `${AUTH_COOKIE_NAME}=fake-cookie-token`,
      },
      body: JSON.stringify({ question: "Article 21" }),
    });
    const res1 = await proxyPost(validReq, { params: Promise.resolve({ path: ["retrieval", "answer"] }) });
    assert.equal(res1.status, 429);
    assert.equal(forwardedCorrIds[0], "client-corr-abc_01");
    assert.equal(res1.headers.get("retry-after"), "42");
    assert.equal(res1.headers.get("x-correlation-id"), "srv-corr-123");

    // Malformed correlation ID (CRLF / spaces / special chars) must NOT be forwarded
    const badReq = new NextRequest("http://localhost:3000/api/v1/retrieval/answer", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        origin: "http://localhost:3000",
        "sec-fetch-site": "same-origin",
        "x-correlation-id": "bad id; drop table",
        cookie: `${AUTH_COOKIE_NAME}=fake-cookie-token`,
      },
      body: JSON.stringify({ question: "Article 21" }),
    });
    await proxyPost(badReq, { params: Promise.resolve({ path: ["retrieval", "answer"] }) });
    assert.equal(forwardedCorrIds[1], null);
  } finally {
    restore();
  }
});

test("M2-10 legal assistant handles grounded, [NOT IN FORCE], abstention, loading, and 503/429 UI safely", async () => {
  const bnsDto: GroundedAnswerResponseDto = {
    query_id: "m210-fe-bns",
    conversation_id: null,
    question: "Explain Section 106(2) BNS",
    status: "grounded",
    abstained: false,
    abstention_reason: null,
    law_framework: "bns",
    retrieval_mode: "bm25_only",
    verbatim_sources: [
      {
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
        source_authority: "Ministry of Law and Justice",
        source_reference: "bns_2023_official_gazette_original.pdf",
        source_sha256: "6".repeat(64),
        citation_label: "BNS 2023 — Section 106(2) [NOT IN FORCE]",
        verbatim_text: "106. (2) Whoever causes death by rash and negligent driving...",
        verified: true,
        injection_warning: false,
      },
    ],
    explanation: "Section 106(2) has not been commenced.",
    claims: [
      {
        statement: "Excluded from commencement under S.O. 850(E).",
        cited_chunk_ids: ["bns_2023_s106_c00_0eb0b03de9b98f43"],
        cited_provisions: ["BNS 2023 — Section 106(2) [NOT IN FORCE]"],
        not_in_force: true,
      },
    ],
    verified_citations: [
      {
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
        source_authority: "Ministry of Law and Justice",
        source_reference: "bns_2023_official_gazette_original.pdf",
        source_sha256: "6".repeat(64),
        citation_label: "BNS 2023 — Section 106(2) [NOT IN FORCE]",
        verbatim_text: "106. (2) Whoever causes death by rash and negligent driving...",
        verified: true,
        injection_warning: false,
      },
    ],
    citation_validation: {
      is_valid: true,
      accepted_chunk_ids: ["bns_2023_s106_c00_0eb0b03de9b98f43"],
      rejected_citations: [],
      warnings: [],
    },
    legal_status_warnings: ["[NOT IN FORCE] Excluded by S.O. 850(E)."],
    temporal_warnings: [],
    missing_source_warnings: [],
    prompt_injection_warnings: [],
    disclaimer: "Preliminary legal information only.",
  };

  const mapped = mapGroundedAnswerResponse(bnsDto);
  assert.equal(isAnswerLegallyVerified(mapped), true);
  const html = renderToStaticMarkup(createElement(AssistantAnswerMessage, { result: mapped }));
  assert.match(html, /Citations Verified/);
  assert.match(html, /\[NOT IN FORCE\]/);
  assert.match(html, /Explore verified cross-referenced provisions/);

  const ipcAbst = mapGroundedAnswerResponse({
    ...bnsDto,
    status: "abstained",
    abstained: true,
    abstention_reason: "ipc_source_unavailable",
    law_framework: "ipc",
    verbatim_sources: [],
    verified_citations: [],
    claims: [],
    legal_status_warnings: [],
    missing_source_warnings: ["IPC 1860 source is unavailable."],
  });
  const absHtml = renderToStaticMarkup(createElement(AbstentionMessage, { result: ipcAbst }));
  assert.match(absHtml, /IPC \(1860\) Source Unavailable/);

  const loadHtml = renderToStaticMarkup(createElement(ChatLoading));
  assert.match(loadHtml, /Searching verified legal sources/);

  // 503 error must NOT leak raw backend internals
  const restore503 = installFetchMock(async () =>
    new Response(JSON.stringify({ detail: "postgresql://secret-password@internal" }), {
      status: 503,
      headers: { "Content-Type": "application/json" },
    })
  );
  try {
    const res = await legalAnswerService.askQuestion({ question: "Article 21" });
    assert.equal(res.ok, false);
    const msg = formatLegalAnswerError(res.error);
    assert.doesNotMatch(msg, /secret-password/);
    assert.match(msg, /temporarily unavailable/i);
  } finally {
    restore503();
  }
});
