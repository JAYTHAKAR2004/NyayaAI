/**
 * Safe Markdown normalization and AST parser for BNS legal answers.
 *
 * Security & Fidelity guarantees:
 * 1. Never uses HTML serialization or dangerouslySetInnerHTML.
 * 2. Strips dangerous raw HTML/script vectors before React text rendering.
 * 3. Unescapes backslash-escaped Markdown artifacts (\###, \**, \*, \-, \1.)
 *    produced by LLM responses while never altering verbatim Gazette text
 *    when callers pass original statutory strings directly without this helper.
 */

export type MarkdownBlock =
  | { type: "heading"; level: 2 | 3 | 4; text: string }
  | { type: "paragraph"; text: string }
  | { type: "blockquote"; text: string }
  | { type: "bullet_list"; items: string[] }
  | { type: "ordered_list"; items: { marker: string; text: string }[] }
  | { type: "divider" };

export type InlineToken =
  | { type: "text"; text: string }
  | { type: "bold"; text: string }
  | { type: "italic"; text: string }
  | { type: "code"; text: string };

const DANGEROUS_BLOCK_RE =
  /<\s*(script|style|iframe|object|embed|svg|math|noscript)\b[^>]*>[\s\S]*?<\s*\/\s*\1\s*>/gi;
const RAW_HTML_TAG_RE = /<\/?[a-zA-Z][a-zA-Z0-9-]*(?:\s+[^<>]*)?\/?>/g;

/**
 * Strip untrusted HTML tags and executable script blocks so untrusted HTML can
 * never render or leak raw tags into legal UI copy.
 */
export function sanitizeMarkdownInput(raw: string): string {
  if (!raw) return "";
  let cleaned = raw.replace(/\r\n?/g, "\n");
  cleaned = cleaned.replace(DANGEROUS_BLOCK_RE, " ");
  cleaned = cleaned.replace(RAW_HTML_TAG_RE, " ");
  cleaned = cleaned.replace(/javascript\s*:/gi, "");
  return cleaned.replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
}

/**
 * Normalize escaped Markdown emitted by LLMs (e.g. `\### Heading`, `\*\*103(1)\*\*`,
 * `\- item`, `1\. point`) into clean standard Markdown.
 */
export function unescapeMarkdownArtifacts(raw: string): string {
  if (!raw) return "";
  let text = sanitizeMarkdownInput(raw);

  // Unescape escaped ATX headings at line starts: \###, \#\#\#, \##, \#
  text = text.replace(
    /^([ \t]*)(?:\\#){1,6}([ \t]+)/gm,
    (_m, indent: string, space: string, offset: number, full: string) => {
      const lineStart = full.lastIndexOf("\n", offset);
      const rawPrefix = full.slice(lineStart === -1 ? 0 : lineStart + 1, offset + indent.length + 12);
      const hashCount = (rawPrefix.match(/\\#/g) ?? []).length || 3;
      return `${indent}${"#".repeat(Math.min(6, hashCount))}${space}`;
    }
  );
  // Also handle single-backslash prefix like `\### Heading` where only the first # is escaped
  text = text.replace(/^([ \t]*)\\(#{1,6})([ \t]+)/gm, "$1$2$3");

  // Unescape escaped bold/italic/code/quote/list punctuation
  text = text.replace(/\\\*\\\*/g, "**");
  text = text.replace(/\\([*_`>~\[\]()\\])/g, "$1");
  text = text.replace(/^([ \t]*)\\([-+*])([ \t]+)/gm, "$1$2$3");
  text = text.replace(/^([ \t]*\d+)\\\.([ \t]+)/gm, "$1.$2");

  // Clean stray trailing backslash line-breaks (`foo\`) except intentional markdown
  text = text.replace(/\\+\n/g, "\n");
  return text.replace(/\n{3,}/g, "\n\n").trim();
}

/**
 * Parse cleaned Markdown text into structured block nodes.
 */
export function parseMarkdownBlocks(raw: string): MarkdownBlock[] {
  const normalized = unescapeMarkdownArtifacts(raw);
  if (!normalized) return [];

  const lines = normalized.split("\n");
  const blocks: MarkdownBlock[] = [];
  let i = 0;

  const isBlockBoundary = (line: string): boolean => {
    const trimmed = line.trim();
    if (!trimmed) return true;
    if (/^#{1,6}\s+/.test(trimmed)) return true;
    if (/^(?:---|\*\*\*|___)\s*$/.test(trimmed)) return true;
    if (/^>\s?/.test(trimmed)) return true;
    if (/^[-+*]\s+/.test(trimmed)) return true;
    if (/^\d+[.)]\s+/.test(trimmed)) return true;
    return false;
  };

  while (i < lines.length) {
    const trimmed = lines[i].trim();
    if (!trimmed) {
      i += 1;
      continue;
    }

    // Horizontal divider
    if (/^(?:---|\*\*\*|___)\s*$/.test(trimmed)) {
      blocks.push({ type: "divider" });
      i += 1;
      continue;
    }

    // ATX Heading (# .. ###### mapped cleanly to editorial levels 2..4)
    const headingMatch = trimmed.match(/^(#{1,6})\s+(.+)$/);
    if (headingMatch) {
      const hashes = headingMatch[1].length;
      const level: 2 | 3 | 4 = hashes <= 2 ? 2 : hashes === 3 ? 3 : 4;
      blocks.push({ type: "heading", level, text: headingMatch[2].trim() });
      i += 1;
      continue;
    }

    // Blockquote
    if (/^>\s?/.test(trimmed)) {
      const quoteLines: string[] = [];
      while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i += 1;
      }
      const quoteText = quoteLines.join("\n").trim();
      if (quoteText) {
        blocks.push({ type: "blockquote", text: quoteText });
      }
      continue;
    }

    // Bullet list (-, *, +)
    if (/^[-+*]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length) {
        const current = lines[i];
        const currentTrimmed = current.trim();
        const bulletMatch = currentTrimmed.match(/^[-+*]\s+(.+)$/);
        if (bulletMatch) {
          items.push(bulletMatch[1].trim());
          i += 1;
          continue;
        }
        // Continuation line indented inside current bullet item
        if (/^[ \t]{2,}\S/.test(current) && items.length > 0 && !isBlockBoundary(current)) {
          items[items.length - 1] = `${items[items.length - 1]} ${currentTrimmed}`;
          i += 1;
          continue;
        }
        break;
      }
      if (items.length > 0) {
        blocks.push({ type: "bullet_list", items });
      }
      continue;
    }

    // Ordered list (1. or 1))
    if (/^\d+[.)]\s+/.test(trimmed)) {
      const items: { marker: string; text: string }[] = [];
      while (i < lines.length) {
        const current = lines[i];
        const currentTrimmed = current.trim();
        const ordMatch = currentTrimmed.match(/^(\d+[.)])\s+(.+)$/);
        if (ordMatch) {
          items.push({ marker: ordMatch[1], text: ordMatch[2].trim() });
          i += 1;
          continue;
        }
        if (/^[ \t]{2,}\S/.test(current) && items.length > 0 && !isBlockBoundary(current)) {
          items[items.length - 1].text = `${items[items.length - 1].text} ${currentTrimmed}`;
          i += 1;
          continue;
        }
        break;
      }
      if (items.length > 0) {
        blocks.push({ type: "ordered_list", items });
      }
      continue;
    }

    // Paragraph (join contiguous non-boundary lines cleanly)
    const paraLines: string[] = [trimmed];
    i += 1;
    while (i < lines.length && !isBlockBoundary(lines[i])) {
      paraLines.push(lines[i].trim());
      i += 1;
    }
    blocks.push({ type: "paragraph", text: paraLines.join(" ") });
  }

  return blocks;
}

/**
 * Parse inline formatting (`**bold**`, `*italic*`, `` `code` ``) safely into
 * flat tokens. Never produces HTML nodes.
 */
export function parseInlineTokens(text: string): InlineToken[] {
  if (!text) return [];
  const tokens: InlineToken[] = [];
  // Match **bold**, `code`, or *italic* (avoid matching mid-word underscores)
  const INLINE_RE = /(\*\*[^*\n]+?\*\*|`[^`\n]+?`|\*[^*\n]+?\*)/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;

  while ((match = INLINE_RE.exec(text)) !== null) {
    if (match.index > lastIdx) {
      tokens.push({ type: "text", text: text.slice(lastIdx, match.index) });
    }
    const raw = match[0];
    if (raw.startsWith("**") && raw.endsWith("**") && raw.length > 4) {
      tokens.push({ type: "bold", text: raw.slice(2, -2) });
    } else if (raw.startsWith("`") && raw.endsWith("`") && raw.length > 2) {
      tokens.push({ type: "code", text: raw.slice(1, -1) });
    } else if (raw.startsWith("*") && raw.endsWith("*") && raw.length > 2) {
      tokens.push({ type: "italic", text: raw.slice(1, -1) });
    } else {
      tokens.push({ type: "text", text: raw });
    }
    lastIdx = INLINE_RE.lastIndex;
  }

  if (lastIdx < text.length) {
    tokens.push({ type: "text", text: text.slice(lastIdx) });
  }
  return tokens;
}

/**
 * Derive a clean quick-answer sentence only from retrieved explanation text when
 * the backend did not supply an explicit `quick_answer` field. Never fabricates text.
 */
export function deriveQuickAnswerFromText(text: string | null | undefined): string | null {
  if (!text) return null;
  const normalized = unescapeMarkdownArtifacts(text);
  const blocks = parseMarkdownBlocks(normalized);
  for (const block of blocks) {
    if (block.type === "paragraph") {
      const stripped = block.text.replace(/[*_`]/g, "").trim();
      if (!stripped) continue;
      // Take up to two short sentences so lead summary stays scannable
      const sentences = stripped.match(/[^.!?]+[.!?]+/g);
      if (sentences && sentences.length > 0) {
        const lead = sentences
          .slice(0, 2)
          .map((s) => s.trim())
          .join(" ")
          .trim();
        return lead.length <= 320 ? lead : `${lead.slice(0, 317).trimEnd()}...`;
      }
      return stripped.length <= 320 ? stripped : `${stripped.slice(0, 317).trimEnd()}...`;
    }
  }
  return null;
}
