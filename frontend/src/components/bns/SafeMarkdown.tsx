"use client";

import { Fragment } from "react";
import {
  parseInlineTokens,
  parseMarkdownBlocks,
  type InlineToken,
  type MarkdownBlock,
} from "@/lib/bnsMarkdown";

interface SafeMarkdownProps {
  content: string;
  className?: string;
}

function renderInlineTokens(text: string, keyPrefix: string) {
  const tokens: InlineToken[] = parseInlineTokens(text);
  return tokens.map((token, idx) => {
    const key = `${keyPrefix}-${idx}`;
    if (token.type === "bold") {
      return (
        <strong key={key} className="font-semibold text-[#142B42]">
          {token.text}
        </strong>
      );
    }
    if (token.type === "italic") {
      return (
        <em key={key} className="italic text-[#203C56]">
          {token.text}
        </em>
      );
    }
    if (token.type === "code") {
      return (
        <code
          key={key}
          className="rounded border border-[#DFD8C8] bg-[#FAF8F2] px-1.5 py-0.5 font-mono text-[0.85em] text-[#142B42]"
        >
          {token.text}
        </code>
      );
    }
    return <Fragment key={key}>{token.text}</Fragment>;
  });
}

function renderBlock(block: MarkdownBlock, idx: number) {
  const key = `md-block-${idx}`;

  if (block.type === "divider") {
    return <hr key={key} className="my-3 border-[#DFD8C8]" />;
  }

  if (block.type === "heading") {
    if (block.level === 2) {
      return (
        <h3
          key={key}
          className="constitution-serif mt-4 border-b border-[#EFEAE0] pb-1 text-base font-bold text-[#142B42] first:mt-0"
        >
          {renderInlineTokens(block.text, key)}
        </h3>
      );
    }
    if (block.level === 3) {
      return (
        <h4
          key={key}
          className="mt-3 text-sm font-bold tracking-tight text-[#142B42] first:mt-0"
        >
          {renderInlineTokens(block.text, key)}
        </h4>
      );
    }
    return (
      <h5
        key={key}
        className="mt-2.5 text-xs font-bold uppercase tracking-wider text-[#8C7042] first:mt-0"
      >
        {renderInlineTokens(block.text, key)}
      </h5>
    );
  }

  if (block.type === "blockquote") {
    return (
      <blockquote
        key={key}
        className="my-2.5 rounded-r-lg border-l-[3px] border-[#B79A60] bg-[#FAF8F2] px-3.5 py-2.5 font-serif text-[13.5px] leading-relaxed text-[#142B42]"
      >
        {block.text.split("\n").map((line, lIdx) => (
          <p key={`${key}-q-${lIdx}`} className={lIdx > 0 ? "mt-1.5" : undefined}>
            {renderInlineTokens(line, `${key}-q-${lIdx}`)}
          </p>
        ))}
      </blockquote>
    );
  }

  if (block.type === "bullet_list") {
    return (
      <ul key={key} className="my-2 space-y-1.5 pl-1 text-sm leading-relaxed text-[#172B3A]">
        {block.items.map((item, itemIdx) => (
          <li key={`${key}-li-${itemIdx}`} className="flex items-start gap-2.5">
            <span
              aria-hidden="true"
              className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[#B79A60]"
            />
            <span className="min-w-0 flex-1">
              {renderInlineTokens(item, `${key}-li-${itemIdx}`)}
            </span>
          </li>
        ))}
      </ul>
    );
  }

  if (block.type === "ordered_list") {
    return (
      <ol key={key} className="my-2 space-y-2 pl-1 text-sm leading-relaxed text-[#172B3A]">
        {block.items.map((item, itemIdx) => (
          <li key={`${key}-oli-${itemIdx}`} className="flex items-start gap-2.5">
            <span className="mt-0.5 min-w-[1.5rem] shrink-0 font-mono text-xs font-bold text-[#8C7042]">
              {item.marker}
            </span>
            <span className="min-w-0 flex-1">
              {renderInlineTokens(item.text, `${key}-oli-${itemIdx}`)}
            </span>
          </li>
        ))}
      </ol>
    );
  }

  return (
    <p key={key} className="text-sm leading-relaxed text-[#172B3A]">
      {renderInlineTokens(block.text, key)}
    </p>
  );
}

/**
 * Pure React Markdown renderer for AI-generated BNS legal explanations.
 * Never uses dangerouslySetInnerHTML; untrusted HTML is sanitized and rendered as text only.
 */
export function SafeMarkdown({ content, className = "" }: SafeMarkdownProps) {
  const blocks = parseMarkdownBlocks(content);
  if (blocks.length === 0) return null;

  return <div className={`space-y-2.5 ${className}`}>{blocks.map(renderBlock)}</div>;
}
