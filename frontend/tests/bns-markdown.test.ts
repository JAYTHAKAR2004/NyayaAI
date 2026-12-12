import test from "node:test";
import assert from "node:assert/strict";

import {
  deriveQuickAnswerFromText,
  parseInlineTokens,
  parseMarkdownBlocks,
  sanitizeMarkdownInput,
  unescapeMarkdownArtifacts,
} from "@/lib/bnsMarkdown";
import {
  formatBNSCitationCopyText,
  mapBNSAskResponse,
  partitionBNSCitations,
} from "@/services/mappers";

const SECTION_103_GAZETTE_FULL =
  "103. Punishment for murder.\n" +
  "103. (1) Whoever commits murder shall be punished with death or imprisonment for life, and shall also be liable to fine.\n" +
  "(2) When a group of five or more persons acting in concert commits murder on the ground of race, caste or community, sex, place of birth, language, personal belief or any other similar ground each member of such group shall be punished with death or with imprisonment for life, and shall also be liable to fine.";

test("unescapeMarkdownArtifacts cleans escaped Section 103 Gemini Markdown artifacts", () => {
  const escapedSection103 = [
    "\\### BNS Section 103 — Punishment for Murder",
    "",
    "\\*\\*Subsection 103(1)\\*\\*:",
    "\\- Punishment: Death or imprisonment for life, and \\*also\\* fine.",
    "1\\. Applies to individual murder under Section 100.",
    "",
    "> Whoever commits murder shall be punished with death or imprisonment for life.",
  ].join("\n");

  const cleaned = unescapeMarkdownArtifacts(escapedSection103);
  assert.equal(cleaned.includes("\\###"), false);
  assert.equal(cleaned.includes("\\*\\*"), false);
  assert.equal(cleaned.includes("\\-"), false);
  assert.equal(cleaned.includes("1\\."), false);
  assert.ok(cleaned.includes("### BNS Section 103 — Punishment for Murder"));
  assert.ok(cleaned.includes("**Subsection 103(1)**:"));

  const blocks = parseMarkdownBlocks(escapedSection103);
  assert.equal(blocks[0].type, "heading");
  assert.equal(blocks[0].text, "BNS Section 103 — Punishment for Murder");
  assert.equal(blocks[1].type, "paragraph");
  assert.equal(blocks[2].type, "bullet_list");
  assert.equal(blocks[3].type, "ordered_list");
  assert.equal(blocks[4].type, "blockquote");

  const inline = parseInlineTokens("**Subsection 103(1)** and `Section 100` with *fine*.");
  assert.deepEqual(inline, [
    { type: "bold", text: "Subsection 103(1)" },
    { type: "text", text: " and " },
    { type: "code", text: "Section 100" },
    { type: "text", text: " with " },
    { type: "italic", text: "fine" },
    { type: "text", text: "." },
  ]);
});

test("sanitizeMarkdownInput neutralizes raw HTML and XSS script vectors", () => {
  const malicious =
    'Legal note <script>alert("xss")</script><img src=x onerror=alert(1)>' +
    '<a href="javascript:evil()">click</a>\n\n### Safe Heading';

  const sanitized = sanitizeMarkdownInput(malicious);
  assert.equal(sanitized.includes("<script"), false);
  assert.equal(sanitized.includes("alert(\"xss\")"), false);
  assert.equal(sanitized.includes("<img"), false);
  assert.equal(sanitized.includes("javascript:"), false);
  assert.ok(sanitized.includes("Legal note"));
  assert.ok(sanitized.includes("### Safe Heading"));
});

test("Section 103 response preserves untruncated statutoryText, subsection breakdown, and primary/related split", () => {
  const mapped = mapBNSAskResponse({
    question: "What is the punishment for murder under BNS?",
    answer: "\\### Murder under Section 103",
    has_sufficient_context: true,
    primary_section: "103",
    related_sections: ["100", "101"],
    commencement_status: "in_force",
    legal_disclaimer: "Preliminary legal information only.",
    citations: [
      {
        act_name: "THE BHARATIYA NYAYA SANHITA, 2023",
        act_number: "No. 45 of 2023",
        chapter_number: "VI",
        chapter_title: "OF OFFENCES AFFECTING THE HUMAN BODY",
        section_number: "103",
        section_title: "Punishment for murder.",
        source_page: 34,
        source_page_start: 34,
        source_page_end: 34,
        source_file: "bns_2023_official_gazette_original.pdf",
        chunk_id: "bns_2023_s103_c00_full",
        chunk_index: 102,
        chunk_type: "full_section",
        gazette_identifier: "CG-DL-E-25122023-250883",
        source_sha256: "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b",
        commencement_status: "in_force",
        excerpt: `${SECTION_103_GAZETTE_FULL.slice(0, 357)}...`,
        statutory_text: SECTION_103_GAZETTE_FULL,
        score: 18.4,
        rank: 1,
      },
      {
        act_name: "THE BHARATIYA NYAYA SANHITA, 2023",
        act_number: "No. 45 of 2023",
        chapter_number: "VI",
        chapter_title: "OF OFFENCES AFFECTING THE HUMAN BODY",
        section_number: "100",
        section_title: "Culpable homicide.",
        source_page: 32,
        source_page_start: 32,
        source_page_end: 32,
        source_file: "bns_2023_official_gazette_original.pdf",
        chunk_id: "bns_2023_s100_c00_full",
        chunk_index: 99,
        chunk_type: "full_section",
        gazette_identifier: "CG-DL-E-25122023-250883",
        source_sha256: "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b",
        commencement_status: "in_force",
        excerpt: "100. Whoever causes death by doing an act...",
        statutory_text: "100. Whoever causes death by doing an act with the intention of causing death...",
        score: 11.2,
        rank: 2,
      },
    ],
    structured_explanation: {
      quick_answer:
        "Under BNS Section 103(1), murder is punishable with death or imprisonment for life, and fine.",
      statutory_text_summary: "Section 103 specifies punishment for murder in subsections (1) and (2).",
      plain_explanation: "\\### Overview\nSection 103 covers individual and group murder.",
      subsection_breakdown: [
        {
          label: "Section 103(1) — Individual Murder",
          summary: "Punishes whoever commits murder with death or life imprisonment and fine.",
          ingredients: ["Death or imprisonment for life", "Liability to fine"],
        },
        {
          label: "Section 103(2) — Group / Mob Murder",
          summary: "Applies to five or more persons acting in concert on specified grounds.",
          ingredients: ["Group of five or more persons", "Death or life imprisonment, plus fine"],
        },
      ],
      commencement_notice: "In force w.e.f. 1 July 2024.",
      key_points: ["Distinct subsections 103(1) and 103(2)."],
      limitations: null,
    },
  });

  // Verbatim full Gazette text is completely preserved without truncation or modification
  assert.equal(mapped.citations[0].statutoryText, SECTION_103_GAZETTE_FULL);
  assert.ok(mapped.citations[0].statutoryText!.includes("(2) When a group of five or more persons"));
  assert.equal(
    mapped.structuredExplanation?.quickAnswer,
    "Under BNS Section 103(1), murder is punishable with death or imprisonment for life, and fine."
  );
  assert.equal(mapped.structuredExplanation?.subsectionBreakdown.length, 2);

  // Primary and related sources are cleanly separated without duplication
  const partitioned = partitionBNSCitations(mapped.citations, mapped.primarySection);
  assert.equal(partitioned.primary.length, 1);
  assert.equal(partitioned.primary[0].sectionNumber, "103");
  assert.equal(partitioned.related.length, 1);
  assert.equal(partitioned.related[0].sectionNumber, "100");

  // Copy citation helper preserves authoritative citation & chunk provenance
  const copyText = formatBNSCitationCopyText(partitioned.primary[0]);
  assert.ok(copyText.includes("Section 103"));
  assert.ok(copyText.includes("PDF page 34"));
  assert.ok(copyText.includes("CG-DL-E-25122023-250883"));
  assert.ok(copyText.includes("bns_2023_s103_c00_full"));
});

test("deriveQuickAnswerFromText extracts existing lead sentence cleanly without fabricating", () => {
  const lead = deriveQuickAnswerFromText(
    "\\### Section 303(2)\n\\*\\*Theft\\*\\* is punishable with imprisonment up to three years or fine or both. Subsequent conviction carries enhanced punishment."
  );
  assert.equal(
    lead,
    "Theft is punishable with imprisonment up to three years or fine or both. Subsequent conviction carries enhanced punishment."
  );
});
