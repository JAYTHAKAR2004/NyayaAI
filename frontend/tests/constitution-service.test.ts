import test from "node:test";
import assert from "node:assert/strict";
import { constitutionService } from "@/services/constitutionService";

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

test("constitutionService.askQuestion preserves conversation_id, language, verbatim text, and limitations", async () => {
  let postedBody: Record<string, unknown> | null = null;
  const restore = installFetchMock(async (_url, init) => {
    postedBody = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
    return new Response(
      JSON.stringify({
        conversation_id: "conv-const-42",
        message: {
          id: "msg-const-2",
          role: "assistant",
          content: "Article 21 guarantees life and personal liberty.",
          stage: "constitution_answer",
          is_emergency: false,
          created_at: "2026-12-09T09:00:00Z",
          citations: [],
        },
        answer: {
          text: "No citizen or non-citizen may be deprived of life except by fair legal procedure.",
          has_sufficient_context: true,
          verbatim_excerpts: [
            {
              source_id: "CONST_ART_21",
              article_number: "Article 21",
              article_title: "Protection of life and personal liberty",
              unit_type: "article",
              pdf_start_page: 41,
              pdf_end_page: 41,
              printed_page_range: "10",
              is_synthetic: false,
              text: "No person shall be deprived of his life or personal liberty except according to procedure established by law.",
            },
          ],
          disclaimer: "Preliminary legal information only.",
        },
        citations: [
          {
            source_id: "CONST_ART_21",
            source: "Constitution of India",
            article_number: "Article 21",
            article_title: "Protection of life and personal liberty",
            printed_page_range: "10",
            pdf_start_page: 41,
            pdf_end_page: 41,
            is_synthetic: false,
            retrieval_channels: ["bm25"],
            excerpt: "No person shall be deprived of his life...",
          },
        ],
        relevant_articles: [
          {
            article_number: "Article 21",
            article_title: "Protection of life and personal liberty",
            part_number: "III",
            unit_type: "article",
          },
          {
            article_number: "Article 21A",
            article_title: "Right to education",
            part_number: "III",
            unit_type: "article",
          },
        ],
        source_metadata: {
          corpus: "constitution_v2",
          retrieval_mode: "bm25_offline_801",
          language: "hi",
        },
        limitations: ["Case law citations are omitted unless explicitly retrieved."],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const res = await constitutionService.askQuestion({
      conversationId: "conv-const-42",
      question: "अनुच्छेद 21 क्या है?",
      language: "hi",
    });

    assert.equal(res.ok, true);
    assert.deepEqual(postedBody, {
      question: "अनुच्छेद 21 क्या है?",
      language: "hi",
      conversation_id: "conv-const-42",
    });
    assert.equal(res.data?.conversationId, "conv-const-42");
    assert.equal(res.data?.answer.articleNumber, "Article 21");
    assert.equal(
      res.data?.answer.originalText.includes("procedure established by law"),
      true
    );
    assert.equal(res.data?.answer.simpleExplanation.includes("fair legal procedure"), true);
    assert.equal(res.data?.answer.relatedArticles.length, 2);
    assert.equal(res.data?.answer.relatedArticles[1].articleNumber, "Article 21A");
    assert.equal(res.data?.answer.hasSufficientContext, true);
    assert.equal(res.data?.answer.sources.length, 1);
    assert.equal(res.data?.answer.limitations?.length, 1);
  } finally {
    restore();
  }
});

test("constitutionService.askQuestion surfaces insufficient context cleanly without fabricating text", async () => {
  const restore = installFetchMock(async () =>
    new Response(
      JSON.stringify({
        conversation_id: "conv-empty",
        message: {
          id: "m-empty",
          role: "assistant",
          content: "Insufficient constitutional context found.",
          created_at: "2026-12-09T09:05:00Z",
        },
        answer: {
          text: "No matching constitutional provision was found in the corpus.",
          has_sufficient_context: false,
          verbatim_excerpts: [],
          disclaimer: "Preliminary legal information only.",
        },
        citations: [],
        relevant_articles: [],
        source_metadata: { retrieval_mode: "bm25_offline_801" },
        limitations: ["No corpus chunk exceeded relevance threshold."],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    )
  );

  try {
    const res = await constitutionService.askQuestion({
      question: "Explain space mining treaty taxation",
      language: "gu",
    });
    assert.equal(res.ok, true);
    assert.equal(res.data?.answer.hasSufficientContext, false);
    assert.equal(res.data?.answer.sources.length, 0);
    assert.equal(res.data?.answer.limitations?.[0], "No corpus chunk exceeded relevance threshold.");
  } finally {
    restore();
  }
});

test("constitutionService.searchArticles and conversation history endpoints map responses", async () => {
  const urls: string[] = [];
  const restore = installFetchMock(async (url) => {
    urls.push(url);
    if (url.includes("/constitution/search")) {
      return new Response(
        JSON.stringify({
          query: "Article 32",
          total_results: 1,
          results: [
            {
              source_id: "CONST_ART_32",
              article_number: "Article 32",
              article_title: "Remedies for enforcement of rights",
              unit_type: "article",
              part_number: "III",
              excerpt: "The right to move the Supreme Court...",
              page_metadata: {
                source: "Constitution of India",
                pdf_start_page: 52,
                pdf_end_page: 52,
                printed_page_range: "21",
              },
              retrieval_score: 9.8,
              match_type: "bm25",
              is_synthetic: false,
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    if (url.endsWith("/constitution/conversations")) {
      return new Response(
        JSON.stringify([
          {
            id: "c-1",
            title: "Article 32 Study",
            module: "constitution",
            language: "en",
            created_at: "2026-12-08T10:00:00Z",
            updated_at: "2026-12-08T11:00:00Z",
          },
        ]),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    return new Response(
      JSON.stringify({
        id: "c-1",
        title: "Article 32 Study",
        language: "en",
        created_at: "2026-12-08T10:00:00Z",
        updated_at: "2026-12-08T11:00:00Z",
        messages: [
          {
            id: "m-1",
            role: "user",
            content: "Explain Article 32",
            created_at: "2026-12-08T10:00:00Z",
            citations: [],
          },
        ],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const hits = await constitutionService.searchArticles("Article 32", 5);
    assert.equal(hits.ok, true);
    assert.equal(hits.data?.length, 1);
    assert.equal(hits.data?.[0].articleNumber, "Article 32");
    assert.equal(hits.data?.[0].pageMetadata.printedPageRange, "21");

    const list = await constitutionService.listConversations();
    assert.equal(list.ok, true);
    assert.equal(list.data?.[0].module, "constitution");

    const detail = await constitutionService.getConversation("c-1");
    assert.equal(detail.ok, true);
    assert.equal(detail.data?.messages.length, 1);
    assert.equal(urls.some((u) => u.includes("q=Article%2032&limit=5")), true);
  } finally {
    restore();
  }
});

test("constitutionService enforces client query length bounds and handles 503 safely", async () => {
  let fetchCalls = 0;
  const restore = installFetchMock(async () => {
    fetchCalls += 1;
    return new Response(
      JSON.stringify({
        detail: "Constitutional answer generation is temporarily unavailable.",
      }),
      { status: 503, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const shortAsk = await constitutionService.askQuestion({ question: "a" });
    assert.equal(shortAsk.ok, false);
    assert.equal(shortAsk.error?.status, 422);

    const longAsk = await constitutionService.askQuestion({
      question: "x".repeat(4001),
    });
    assert.equal(longAsk.ok, false);
    assert.equal(longAsk.error?.status, 422);

    const blankSearch = await constitutionService.searchArticles("   ");
    assert.equal(blankSearch.ok, true);
    assert.deepEqual(blankSearch.data, []);

    const longSearch = await constitutionService.searchArticles("a".repeat(201));
    assert.equal(longSearch.ok, false);
    assert.equal(longSearch.error?.status, 422);

    assert.equal(fetchCalls, 0);

    const unavailable = await constitutionService.askQuestion({
      question: "What does Article 14 state?",
      language: "en",
    });
    assert.equal(fetchCalls, 1);
    assert.equal(unavailable.ok, false);
    assert.equal(unavailable.error?.status, 503);
    assert.equal(
      unavailable.error?.message,
      "Constitutional answer generation is temporarily unavailable."
    );
  } finally {
    restore();
  }
});

test("constitutionService.getConversation hydrates persisted verbatim excerpts and citations when present", async () => {
  const restore = installFetchMock(async () =>
    new Response(
      JSON.stringify({
        id: "conv-replay-1",
        title: "Article 21 History Replay",
        module: "constitution",
        language: "en",
        created_at: "2026-12-09T10:00:00Z",
        updated_at: "2026-12-09T10:01:00Z",
        messages: [
          {
            id: "u-1",
            role: "user",
            content: "Explain Article 21",
            created_at: "2026-12-09T10:00:00Z",
            citations: [],
            answer: null,
          },
          {
            id: "a-1",
            role: "assistant",
            content: "Article 21 protects life and personal liberty.",
            created_at: "2026-12-09T10:00:01Z",
            citations: [
              {
                source_id: "const_v2_e3062f6f1011bdc6ea1a8db5",
                source: "constitution.pdf",
                article_number: "21",
                article_title: "Protection of life and personal liberty",
                pdf_start_page: 42,
                pdf_end_page: 42,
                printed_page_range: "11",
                is_synthetic: false,
                retrieval_channels: ["bm25"],
                excerpt: "No person shall be deprived of his life...",
              },
            ],
            answer: {
              text: "Article 21 protects life and personal liberty.",
              has_sufficient_context: true,
              verbatim_excerpts: [
                {
                  source_id: "const_v2_e3062f6f1011bdc6ea1a8db5",
                  article_number: "21",
                  article_title: "Protection of life and personal liberty",
                  unit_type: "article",
                  pdf_start_page: 42,
                  pdf_end_page: 42,
                  printed_page_range: "11",
                  is_synthetic: false,
                  text: "No person shall be deprived of his life or personal liberty except according to procedure established by law.",
                },
              ],
              disclaimer: "Preliminary legal information only.",
            },
            relevant_articles: [
              {
                article_number: "21",
                article_title: "Protection of life and personal liberty",
                part_number: "III",
                unit_type: "article",
              },
            ],
            source_metadata: { bm25_corpus_chunks: 801, retrieval_mode: "bm25_only" },
            limitations: ["BM25 offline coverage only."],
          },
          {
            id: "a-legacy",
            role: "assistant",
            content: "Legacy turn without assessment snapshot.",
            created_at: "2026-12-09T10:01:00Z",
            citations: [],
          },
        ],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    )
  );

  try {
    const detail = await constitutionService.getConversation("conv-replay-1");
    assert.equal(detail.ok, true);
    assert.equal(detail.data?.messages.length, 3);
    assert.equal(detail.data?.messages[0].constitutionAnswer, undefined);

    const replayed = detail.data?.messages[1].constitutionAnswer;
    assert.ok(replayed);
    assert.equal(replayed.articleNumber, "Article 21");
    assert.equal(replayed.verbatimExcerpts?.length, 1);
    assert.equal(
      replayed.originalText.includes("procedure established by law"),
      true
    );
    assert.equal(replayed.sources.length, 1);
    assert.equal(replayed.sources[0].pageLabel, "PDF page 42 · Printed page 11");
    assert.equal(replayed.originalText.includes("PDF page 42 · Printed page 11"), true);
    assert.equal(replayed.limitations?.[0], "BM25 offline coverage only.");

    // Graceful fallback when legacy message lacks answer snapshot
    assert.equal(detail.data?.messages[2].constitutionAnswer, undefined);
  } finally {
    restore();
  }
});

test("constitutionService preserves structured educational payload on Gujarati follow-up and history replay", async () => {
  const capturedBodies: Record<string, unknown>[] = [];
  const restore = installFetchMock(async (_url, init) => {
    if (init?.method === "POST") {
      capturedBodies.push(JSON.parse(String(init.body || "{}")));
      return new Response(
        JSON.stringify({
          conversation_id: "conv-gu-99",
          message: {
            id: "m-gu-1",
            role: "assistant",
            content: "અનુચ્છેદ ૨૧ જીવન અને વ્યક્તિગત સ્વતંત્રતાનું રક્ષણ કરે છે.",
            created_at: "2026-12-09T11:10:00Z",
          },
          answer: {
            text: "અનુચ્છેદ ૨૧ જીવન અને વ્યક્તિગત સ્વતંત્રતાનું રક્ષણ કરે છે.",
            has_sufficient_context: true,
            verbatim_excerpts: [
              {
                source_id: "const_v2_art21",
                source: "constitution.pdf",
                article_number: "21",
                article_title: "Protection of life and personal liberty",
                part_number: "III",
                part_title: "FUNDAMENTAL RIGHTS",
                pdf_start_page: 42,
                pdf_end_page: 42,
                printed_page_range: "11",
                is_synthetic: false,
                text: "21. Protection of life and personal liberty.—No person shall be deprived of his life or personal liberty except according to procedure established by law.",
              },
            ],
            educational: {
              heading: "અનુચ્છેદ ૨૧ ની સમજ",
              introduction: "આ અનુચ્છેદ દરેક વ્યક્તિના જીવન અને સ્વતંત્રતાનું રક્ષણ કરે છે.",
              protections: [
                {
                  title: "જીવનનો અધિકાર",
                  description: "કાયદેસર પ્રક્રિયા વિના જીવન છીનવી શકાય નહીં.",
                },
              ],
              key_takeaway: "માત્ર કાયદા દ્વારા સ્થાપિત પ્રક્રિયાથી જ મર્યાદા મૂકી શકાય.",
              legal_context_note: "ન્યાયિક ચુકાદાઓ આ દસ્તાવેજ સંગ્રહની બહાર છે.",
            },
            disclaimer: "Preliminary legal information only.",
          },
          citations: [],
          relevant_articles: [
            {
              article_number: "21",
              article_title: "Protection of life and personal liberty",
              part_number: "III",
              unit_type: "article",
            },
          ],
          source_metadata: { bm25_corpus_chunks: 801, retrieval_mode: "bm25_only" },
          limitations: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }

    return new Response(
      JSON.stringify({
        id: "conv-gu-99",
        title: "Article 21 Gujarati",
        language: "gu",
        created_at: "2026-12-09T11:10:00Z",
        updated_at: "2026-12-09T11:10:00Z",
        messages: [
          {
            id: "m-gu-user",
            role: "user",
            content: "Explain Article 21 in Gujarati",
            created_at: "2026-12-09T11:09:50Z",
            citations: [],
          },
          {
            id: "m-gu-1",
            role: "assistant",
            content: "અનુચ્છેદ ૨૧ જીવન અને વ્યક્તિગત સ્વતંત્રતાનું રક્ષણ કરે છે.",
            created_at: "2026-12-09T11:10:00Z",
            answer: {
              text: "અનુચ્છેદ ૨૧ જીવન અને વ્યક્તિગત સ્વતંત્રતાનું રક્ષણ કરે છે.",
              has_sufficient_context: true,
              verbatim_excerpts: [],
              educational: {
                heading: "અનુચ્છેદ ૨૧ ની સમજ",
                introduction: "આ અનુચ્છેદ દરેક વ્યક્તિના જીવન અને સ્વતંત્રતાનું રક્ષણ કરે છે.",
                protections: [],
                key_takeaway: "માત્ર કાયદા દ્વારા સ્થાપિત પ્રક્રિયાથી જ મર્યાદા મૂકી શકાય.",
              },
              disclaimer: "Preliminary legal information only.",
            },
          },
        ],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const askRes = await constitutionService.askQuestion({
      conversationId: "conv-gu-99",
      question: "Explain Article 21 in Gujarati",
      language: "gu",
    });
    assert.equal(askRes.ok, true);
    assert.equal(capturedBodies[0]?.conversation_id, "conv-gu-99");
    assert.equal(capturedBodies[0]?.language, "gu");
    assert.equal(askRes.data?.answer.partLabel, "Part III — FUNDAMENTAL RIGHTS");
    assert.equal(askRes.data?.answer.educational?.heading, "અનુચ્છેદ ૨૧ ની સમજ");
    assert.equal(askRes.data?.answer.educational?.protections.length, 1);

    const replay = await constitutionService.getConversation("conv-gu-99");
    assert.equal(replay.ok, true);
    assert.equal(
      replay.data?.messages[1].constitutionAnswer?.educational?.heading,
      "અનુચ્છેદ ૨૧ ની સમજ"
    );
  } finally {
    restore();
  }
});
