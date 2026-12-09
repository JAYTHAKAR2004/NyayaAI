import test from "node:test";
import assert from "node:assert/strict";
import { authService } from "@/services/authService";
import { userService } from "@/services/userService";
import {
  citationToSourceReference,
  formatSourcePageDisplay,
  mapAuthUser,
  mapCitation,
} from "@/services/mappers";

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

test("authService.login posts to /api/auth/login and maps snake_case user DTO", async () => {
  let capturedUrl = "";
  let capturedBody = "";
  const restore = installFetchMock(async (url, init) => {
    capturedUrl = url;
    capturedBody = String(init?.body ?? "");
    return new Response(
      JSON.stringify({
        authenticated: true,
        user: {
          id: "u-123",
          full_name: "Meera Nair",
          email: "meera@example.com",
          role: "citizen",
          is_active: true,
          created_at: "2026-12-01T10:00:00Z",
        },
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const res = await authService.login({
      email: " meera@example.com ",
      password: "Password123!",
    });
    assert.equal(capturedUrl, "/api/auth/login");
    assert.deepEqual(JSON.parse(capturedBody), {
      email: "meera@example.com",
      password: "Password123!",
    });
    assert.equal(res.ok, true);
    assert.equal(res.data?.fullName, "Meera Nair");
    assert.equal(res.data?.isActive, true);
  } finally {
    restore();
  }
});

test("authService.register, getSession, and logout call dedicated cookie routes", async () => {
  const visited: string[] = [];
  const restore = installFetchMock(async (url) => {
    visited.push(url);
    if (url === "/api/auth/logout") {
      return new Response(JSON.stringify({ authenticated: false }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(
      JSON.stringify({
        authenticated: true,
        user: {
          id: "u-1",
          full_name: "Aarav Patel",
          email: "aarav@example.com",
          role: "citizen",
          is_active: true,
          created_at: "2026-12-01T10:00:00Z",
        },
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const reg = await authService.register({
      fullName: "Aarav Patel",
      email: "aarav@example.com",
      password: "Password123!",
    });
    assert.equal(reg.ok, true);
    assert.equal(reg.data?.fullName, "Aarav Patel");

    const session = await authService.getSession();
    assert.equal(session.ok, true);
    assert.equal(session.data?.id, "u-1");

    const logout = await authService.logout();
    assert.equal(logout.ok, true);

    assert.deepEqual(visited, [
      "/api/auth/register",
      "/api/auth/session",
      "/api/auth/logout",
    ]);
  } finally {
    restore();
  }
});

test("userService updates profile and changes password with snake_case fields", async () => {
  const bodies: Record<string, unknown>[] = [];
  const restore = installFetchMock(async (_url, init) => {
    if (init?.body) {
      bodies.push(JSON.parse(String(init.body)) as Record<string, unknown>);
    }
    if (String(_url).endsWith("/change-password")) {
      return new Response(
        JSON.stringify({ message: "Password updated successfully." }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    return new Response(
      JSON.stringify({
        id: "u-9",
        full_name: "Priya Verma",
        email: "priya@example.com",
        role: "citizen",
        is_active: true,
        created_at: "2026-12-02T09:00:00Z",
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  });

  try {
    const updated = await userService.updateProfile({ fullName: "Priya Verma" });
    assert.equal(updated.ok, true);
    assert.equal(updated.data?.fullName, "Priya Verma");

    const pw = await userService.changePassword({
      currentPassword: "oldPassword1",
      newPassword: "newPassword2",
    });
    assert.equal(pw.ok, true);
    assert.deepEqual(bodies[0], { full_name: "Priya Verma" });
    assert.deepEqual(bodies[1], {
      current_password: "oldPassword1",
      new_password: "newPassword2",
    });
  } finally {
    restore();
  }
});

test("mappers transform AuthUser and StructuredCitation metadata accurately", () => {
  const user = mapAuthUser({
    id: "u-22",
    full_name: "Devika Rao",
    email: "devika@example.com",
    role: "advocate",
    is_active: false,
    created_at: "2026-11-15T00:00:00Z",
  });
  assert.equal(user.isActive, false);
  assert.equal(user.fullName, "Devika Rao");

  const cit = mapCitation({
    source_id: "CONST_ART_21",
    source: "Constitution of India",
    unit_type: "article",
    article_number: "Article 21",
    article_title: "Protection of life and personal liberty",
    part_number: "III",
    part_title: "Fundamental Rights",
    clause_paths: ["(1)"],
    pdf_start_page: 41,
    pdf_end_page: 41,
    printed_page_range: "10",
    is_synthetic: false,
    retrieval_channels: ["bm25"],
    bm25_rank: 1,
    bm25_score: 12.4,
    rrf_score: 0.016,
    excerpt: "No person shall be deprived of his life or personal liberty...",
  });
  assert.equal(cit.sourceId, "CONST_ART_21");
  assert.equal(cit.printedPageRange, "10");

  const ref = citationToSourceReference(cit);
  assert.equal(ref.title, "Article 21 — Protection of life and personal liberty");
  assert.equal(ref.pageLabel, "PDF page 41 · Printed page 10");
  assert.equal(ref.isSynthetic, false);
});

test("formatSourcePageDisplay shows PDF page and Printed page distinctly without inferring missing pages", () => {
  assert.equal(
    formatSourcePageDisplay({
      pdfStartPage: 42,
      pdfEndPage: 42,
      printedPageRange: "11",
    }),
    "PDF page 42 · Printed page 11"
  );
  assert.equal(
    formatSourcePageDisplay({
      pdfStartPage: 40,
      pdfEndPage: 42,
      printedPageRange: "9-10",
    }),
    "PDF pages 40-42 · Printed pages 9-10"
  );
  assert.equal(
    formatSourcePageDisplay({
      pdfStartPage: 37,
      pdfEndPage: null,
      printedPageRange: null,
    }),
    "PDF page 37"
  );
  assert.equal(
    formatSourcePageDisplay({
      pdfStartPage: 0,
      pdfEndPage: 0,
      printedPageRange: null,
    }),
    undefined
  );
});

test("mapConstitutionAskResponse maps structured educational sections and Part metadata", async () => {
  const { mapConstitutionAskResponse } = await import("../src/services/mappers");
  const mapped = mapConstitutionAskResponse({
    conversation_id: "conv-edu-1",
    message: {
      id: "m-edu-1",
      role: "assistant",
      content: "Article 21 protects life and personal liberty.",
      created_at: "2026-12-09T11:00:00Z",
    },
    answer: {
      text: "Article 21 protects life and personal liberty.",
      has_sufficient_context: true,
      verbatim_excerpts: [
        {
          source_id: "const_v2_art21",
          source: "constitution.pdf",
          article_number: "21",
          article_title: "Protection of life and personal liberty",
          part_number: "III",
          part_title: "Fundamental Rights",
          pdf_start_page: 42,
          pdf_end_page: 42,
          printed_page_range: "11",
          text: "No person shall be deprived of his life or personal liberty except according to procedure established by law.",
        },
      ],
      educational: {
        heading: "Understanding Article 21",
        introduction: "Article 21 guarantees core protection for life and personal liberty.",
        protections: [
          {
            title: "Right to Life",
            description: "Applies to every person without arbitrary deprivation.",
          },
        ],
        clarification_heading: "Procedure established by law",
        clarification_text: "Any restriction must follow validly enacted law.",
        key_takeaway: "Life and liberty cannot be taken arbitrarily.",
        legal_context_note: "Judicial rulings are outside the Constitution text corpus.",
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
    source_metadata: { bm25_corpus_chunks: 801 },
    limitations: [],
  });

  assert.equal(mapped.answer.partLabel, "Part III — Fundamental Rights");
  assert.equal(mapped.answer.educational?.heading, "Understanding Article 21");
  assert.equal(mapped.answer.educational?.protections.length, 1);
  assert.equal(mapped.answer.educational?.keyTakeaway, "Life and liberty cannot be taken arbitrarily.");
  assert.equal(mapped.answer.verbatimExcerpts?.[0].partNumber, "III");
});
