import test from "node:test";
import assert from "node:assert/strict";
import { bnsService } from "@/services/bnsService";
import { formatBNSPageRange } from "@/services/mappers";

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

test("bnsService.askQuestion submits /bns/ask and maps citations, provenance, and retrieval metadata", async () => {
  let capturedUrl = "";
  let postedBody: Record<string, unknown> | null = null;
  const restore = installFetchMock(async (url, init) => {
    capturedUrl = url;
    postedBody = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
    return new Response(
      JSON.stringify({
        question: "What is the punishment for murder under BNS?",
        answer: "Section 103(1) prescribes death or imprisonment for life, and fine.",
        has_sufficient_context: true,
        primary_section: "103",
        related_sections: ["101"],
        commencement_status: "in_force",
        legal_disclaimer:
          "NyayaAI provides preliminary legal information only and does not replace a qualified advocate.",
        warnings: [],
        language: "en",
        structured_explanation: {
          statutory_text_summary: "Section 103(1) punishment for murder.",
          plain_explanation: "Prescribes death or life imprisonment with fine.",
          commencement_notice: "In force from 1 July 2024.",
          key_points: ["Applies to murder", "Fine also applies"],
          limitations: null,
        },
        retrieval_metadata: {
          retrieval_method: "bns_offline_bm25",
          corpus_chunk_count: 450,
          returned_chunk_count: 1,
          relevance_score: 148.76,
          abstention_reason: null,
          llm_provider: "gemini",
          llm_model: "gemini-3.8-flash",
          corpus_isolated_from_constitution: true,
        },
        citations: [
          {
            act_name: "THE BHARATIYA NYAYA SANHITA, 2023",
            act_number: "No. 45 of 2023",
            chapter_number: "VI",
            chapter_title: "OF OFFENCES AFFECTING THE HUMAN BODY",
            section_number: "103",
            subsection_number: null,
            clause_number: null,
            section_title: "Punishment for murder.",
            source_page: 34,
            source_page_start: 34,
            source_page_end: 34,
            source_file: "bns_2023_official_gazette_original.pdf",
            chunk_id: "bns_2023_s103_c00_4be2cdee723d88ba",
            chunk_index: 0,
            chunk_type: "section_full",
            gazette_identifier: "CG-DL-E-25122023-250883",
            source_sha256: "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b",
            commencement_status: "in_force",
            commencement_note: "In force from 2024-07-01 under S.O. 850(E).",
            excluded_subsections: [],
            excerpt: "103. (1) Whoever commits murder shall be punished with death...",
            score: 148.76,
            rank: 1,
          },
        ],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const res = await bnsService.askQuestion({
      question: "What is the punishment for murder under BNS?",
      topK: 5,
      language: "en",
    });

    assert.equal(res.ok, true);
    assert.ok(capturedUrl.endsWith("/bns/ask"));
    assert.deepEqual(postedBody, {
      question: "What is the punishment for murder under BNS?",
      top_k: 5,
      language: "en",
    });
    assert.equal(res.data?.hasSufficientContext, true);
    assert.equal(res.data?.primarySection, "103");
    assert.equal(res.data?.commencementStatus, "in_force");
    assert.equal(res.data?.structuredExplanation?.keyPoints.length, 2);
    assert.equal(res.data?.retrievalMetadata.corpusChunkCount, 450);
    assert.equal(res.data?.retrievalMetadata.corpusIsolatedFromConstitution, true);

    const cit = res.data?.citations[0];
    assert.equal(cit?.actName, "THE BHARATIYA NYAYA SANHITA, 2023");
    assert.equal(cit?.actNumber, "No. 45 of 2023");
    assert.equal(cit?.chapterNumber, "VI");
    assert.equal(cit?.sectionTitle, "Punishment for murder.");
    assert.equal(cit?.sourcePage, 34);
    assert.equal(cit?.chunkId, "bns_2023_s103_c00_4be2cdee723d88ba");
    assert.equal(
      cit?.sourceSha256,
      "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"
    );
    assert.equal(formatBNSPageRange(34, 34), "PDF page 34");
    assert.equal(formatBNSPageRange(78, 79), "PDF pages 78–79");
  } finally {
    restore();
  }
});

test("bnsService.searchProvisions calls /bns/search and maps ranked hits with commencement status", async () => {
  let capturedUrl = "";
  const restore = installFetchMock(async (url) => {
    capturedUrl = url;
    return new Response(
      JSON.stringify({
        query: "difference between robbery and dacoity",
        total_results: 1,
        has_sufficient_context: true,
        primary_section: "310",
        related_sections: ["309"],
        commencement_status: "in_force",
        retrieval_method: "bns_offline_bm25",
        relevance_score: 117.78,
        warnings: [],
        abstention_reason: null,
        results: [
          {
            act_name: "THE BHARATIYA NYAYA SANHITA, 2023",
            act_number: "No. 45 of 2023",
            chapter_number: "XVII",
            chapter_title: "OF OFFENCES AGAINST PROPERTY",
            section_number: "310",
            subsection_number: null,
            clause_number: null,
            section_title: "Dacoity.",
            source_page: 82,
            source_page_start: 82,
            source_page_end: 82,
            source_file: "bns_2023_official_gazette_original.pdf",
            chunk_id: "bns_2023_s310_c00_38047446d5398163",
            chunk_index: 0,
            chunk_type: "section_full",
            gazette_identifier: "CG-DL-E-25122023-250883",
            source_sha256: "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b",
            commencement_status: "in_force",
            excluded_subsections: [],
            excerpt: "310. (1) When five or more persons conjointly commit robbery...",
            score: 117.78,
            rank: 1,
          },
        ],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const res = await bnsService.searchProvisions("difference between robbery and dacoity", 5);
    assert.equal(res.ok, true);
    assert.ok(
      capturedUrl.includes("/bns/search?q=difference%20between%20robbery%20and%20dacoity&limit=5")
    );
    assert.equal(res.data?.totalResults, 1);
    assert.equal(res.data?.primarySection, "310");
    assert.deepEqual(res.data?.relatedSections, ["309"]);
    assert.equal(res.data?.results[0].sectionNumber, "310");
  } finally {
    restore();
  }
});

test("bnsService.getSectionDetail preserves Section 106(1) vs 106(2) commencement breakdown", async () => {
  let capturedUrl = "";
  const restore = installFetchMock(async (url) => {
    capturedUrl = url;
    return new Response(
      JSON.stringify({
        act_name: "THE BHARATIYA NYAYA SANHITA, 2023",
        act_number: "No. 45 of 2023",
        chapter_number: "VI",
        chapter_title: "OF OFFENCES AFFECTING THE HUMAN BODY",
        section_number: "106",
        section_title: "Causing death by negligence.",
        source_file: "bns_2023_official_gazette_original.pdf",
        source_page_start: 34,
        source_page_end: 34,
        gazette_identifier: "CG-DL-E-25122023-250883",
        source_sha256: "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b",
        commencement_status: "not_in_force",
        subsection_commencement: [
          {
            subsection: "106(1)",
            commencement_status: "in_force",
            effective_date: "2024-07-01",
            notification: "S.O. 850(E)",
            note: "Section 106(1) commenced on 2024-07-01.",
          },
          {
            subsection: "106(2)",
            commencement_status: "not_in_force",
            effective_date: null,
            notification: "S.O. 850(E)",
            note: "Section 106(2) is excluded by S.O. 850(E) and NOT IN FORCE.",
          },
        ],
        content: "106. Causing death by negligence.\n106. (1) ... (2) ...",
        chunks: [],
        warnings: ["Section 106(2) is NOT IN FORCE under MHA Notification S.O. 850(E)."],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const res = await bnsService.getSectionDetail("106");
    assert.equal(res.ok, true);
    assert.ok(capturedUrl.endsWith("/bns/sections/106"));
    assert.equal(res.data?.commencementStatus, "not_in_force");
    assert.equal(res.data?.subsectionCommencement.length, 2);
    assert.equal(res.data?.subsectionCommencement[0].commencementStatus, "in_force");
    assert.equal(res.data?.subsectionCommencement[1].subsection, "106(2)");
    assert.equal(res.data?.subsectionCommencement[1].commencementStatus, "not_in_force");
    assert.equal(res.data?.warnings.length, 1);
  } finally {
    restore();
  }
});

test("bnsService.askQuestion preserves honest abstention without inventing citations", async () => {
  const restore = installFetchMock(async () =>
    new Response(
      JSON.stringify({
        question: "What is Section 24A?",
        answer:
          "The requested statutory section was not found in the indexed Bharatiya Nyaya Sanhita (BNS), 2023 corpus (Sections 1–358).",
        has_sufficient_context: false,
        primary_section: null,
        related_sections: [],
        citations: [],
        commencement_status: "status_unverified",
        legal_disclaimer: "Preliminary legal information only.",
        retrieval_metadata: {
          retrieval_method: "bns_offline_bm25_abstained",
          corpus_chunk_count: 450,
          returned_chunk_count: 0,
          relevance_score: 0,
          abstention_reason: "requested_section_not_found",
          llm_provider: null,
          llm_model: null,
          corpus_isolated_from_constitution: true,
        },
        warnings: ["Requested BNS section(s) not found in the indexed BNS 2023 corpus: 24A."],
        language: "en",
        structured_explanation: null,
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    )
  );

  try {
    const res = await bnsService.askQuestion({ question: "What is Section 24A?" });
    assert.equal(res.ok, true);
    assert.equal(res.data?.hasSufficientContext, false);
    assert.equal(res.data?.primarySection, null);
    assert.equal(res.data?.citations.length, 0);
    assert.equal(res.data?.commencementStatus, "status_unverified");
    assert.equal(res.data?.retrievalMetadata.abstentionReason, "requested_section_not_found");
  } finally {
    restore();
  }
});

test("bnsService validates inputs locally and handles 401/404/503 API errors cleanly", async () => {
  let fetchCalled = false;
  const restoreValidation = installFetchMock(async () => {
    fetchCalled = true;
    return new Response("{}", { status: 200 });
  });

  try {
    const blankAsk = await bnsService.askQuestion({ question: "   " });
    assert.equal(blankAsk.ok, false);
    assert.equal(blankAsk.error?.status, 422);

    const badTopK = await bnsService.askQuestion({ question: "Section 103", topK: 99 });
    assert.equal(badTopK.ok, false);
    assert.equal(badTopK.error?.status, 422);

    const blankSearch = await bnsService.searchProvisions("   ");
    assert.equal(blankSearch.ok, false);
    assert.equal(blankSearch.error?.status, 422);

    const badSection = await bnsService.getSectionDetail("abc");
    assert.equal(badSection.ok, false);
    assert.equal(badSection.error?.status, 422);

    assert.equal(fetchCalled, false);
  } finally {
    restoreValidation();
  }

  const restore503 = installFetchMock(async () =>
    new Response(
      JSON.stringify({ detail: "BNS legal information service is temporarily unavailable." }),
      { status: 503, headers: { "Content-Type": "application/json" } }
    )
  );
  try {
    const errRes = await bnsService.askQuestion({ question: "Explain Section 103." });
    assert.equal(errRes.ok, false);
    assert.equal(errRes.error?.status, 503);
    assert.equal(
      errRes.error?.message,
      "BNS legal information service is temporarily unavailable."
    );
  } finally {
    restore503();
  }

  const restore404 = installFetchMock(async () =>
    new Response(
      JSON.stringify({ detail: "BNS Section '999' was not found in the indexed BNS 2023 corpus." }),
      { status: 404, headers: { "Content-Type": "application/json" } }
    )
  );
  try {
    const notFoundRes = await bnsService.getSectionDetail("999");
    assert.equal(notFoundRes.ok, false);
    assert.equal(notFoundRes.error?.status, 404);
  } finally {
    restore404();
  }
});
