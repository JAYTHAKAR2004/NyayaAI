"""Production Legal-Aware Chunker v2 orchestrator for the Constitution of India."""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from .article_reconstructor import reconstruct_articles
from .clause_parser import collect_clause_paths
from .models import (
    DEFAULT_CORPUS_VERSION,
    DEFAULT_SOURCE_PDF,
    RECONSTRUCTION_VERSION,
    AmendmentNote,
    ChunkingReport,
    ClauseNode,
    LegalChunkV2,
    ReconstructedArticle,
    SourceSpan,
    compute_source_hash,
    make_chunk_id,
)
from .schedule_appendix_chunker import (
    chunk_appendices,
    chunk_preamble,
    chunk_schedules,
)
from .text_cleaner import CleanedPage, load_cleaned_pages


class ConstitutionChunkerV2:
    """Structure-guided, clause-aware, footnote-linked chunker for constitution.pdf."""

    def __init__(
        self,
        target_chunk_size: int = 1200,
        soft_max_chunk_size: int = 1500,
        corpus_version: str = DEFAULT_CORPUS_VERSION,
        source_pdf: str = DEFAULT_SOURCE_PDF,
    ) -> None:
        if target_chunk_size <= 0 or soft_max_chunk_size < target_chunk_size:
            raise ValueError(
                "target_chunk_size must be positive and <= soft_max_chunk_size"
            )
        self.target_chunk_size = target_chunk_size
        self.soft_max_chunk_size = soft_max_chunk_size
        self.corpus_version = corpus_version
        self.source_pdf = source_pdf

    def run(
        self,
        structure_json_path: Path,
        page_text_jsonl_path: Path,
    ) -> tuple[list[LegalChunkV2], ChunkingReport]:
        """Execute full v2 reconstruction and chunking without touching ChromaDB."""
        structure_data = json.loads(structure_json_path.read_text(encoding="utf-8"))
        cleaned_pages = load_cleaned_pages(page_text_jsonl_path)

        chunks: list[LegalChunkV2] = []

        # 1. Preamble
        preamble_chunks = chunk_preamble(
            cleaned_pages=cleaned_pages,
            regions=structure_data.get("regions", []),
            corpus_version=self.corpus_version,
            source_pdf=self.source_pdf,
        )
        chunks.extend(preamble_chunks)

        # 2. Main Constitution Articles (multi-page reconstruction + clause splitting)
        reconstructed_articles = reconstruct_articles(structure_data, cleaned_pages)
        article_chunks_by_num: dict[str, list[LegalChunkV2]] = {}
        for art in reconstructed_articles:
            art_chunks = self._chunk_article(art)
            article_chunks_by_num[art.article_number] = art_chunks
            chunks.extend(art_chunks)

        # 3. Synthetic explanatory record for Article 238 / Part VII (never invented PDF location)
        synthetic_chunks = self._build_synthetic_explanatory_records(structure_data)
        chunks.extend(synthetic_chunks)

        # 4. Schedules I–XII
        sched_chunks = chunk_schedules(
            structure_data=structure_data,
            cleaned_pages=cleaned_pages,
            target_size=self.target_chunk_size,
            soft_max=self.soft_max_chunk_size,
            corpus_version=self.corpus_version,
            source_pdf=self.source_pdf,
        )
        chunks.extend(sched_chunks)

        # 5. Appendices I–III
        app_chunks = chunk_appendices(
            structure_data=structure_data,
            cleaned_pages=cleaned_pages,
            target_size=self.target_chunk_size,
            soft_max=self.soft_max_chunk_size,
            corpus_version=self.corpus_version,
            source_pdf=self.source_pdf,
        )
        chunks.extend(app_chunks)

        # Validate scalar ChromaDB compatibility on every chunk
        metadata_scalar_valid = True
        for ch in chunks:
            ch.to_vector_dict()

        report = self._build_report(
            chunks=chunks,
            reconstructed_articles=reconstructed_articles,
            article_chunks_by_num=article_chunks_by_num,
            structure_data=structure_data,
            metadata_scalar_valid=metadata_scalar_valid,
        )
        return chunks, report

    # ------------------------------------------------------------------
    # Article Splitting Helpers
    # ------------------------------------------------------------------

    def _chunk_article(self, article: ReconstructedArticle) -> list[LegalChunkV2]:
        """Keep complete Articles intact up to soft_max; otherwise split cleanly without data loss."""
        if len(article.body_text) <= self.soft_max_chunk_size:
            all_paths = collect_clause_paths(article.clauses)
            return [
                self._make_article_chunk(
                    article=article,
                    content=article.body_text,
                    clause_paths=all_paths,
                    parent_clause_path="",
                    chunk_index=0,
                    total_chunks=1,
                    chunk_type="complete_provision",
                    spans=article.source_spans,
                )
            ]

        # Build context header for continuation chunks
        ctx_parts = ["Constitution of India", f"Part {article.part_number}"]
        if article.chapter_number:
            ctx_parts.append(f"Chapter {article.chapter_number}")
        ctx_parts.append(f"Article {article.article_number}: {article.title}")
        base_header = "[" + " | ".join(ctx_parts) + "]"

        if not article.clauses:
            # Split long non-clause Articles cleanly at sentence boundaries without losing text
            segments = self._split_text_slice(
                text=article.body_text,
                base_offset=0,
                clause_paths=[],
                parent_path="",
            )
            heading_intro = ""
            first_clause_start = 0
        else:
            first_clause_start = article.clauses[0].start_offset
            heading_intro = article.body_text[:first_clause_start].strip()
            segments = []
            self._collect_split_segments(
                article.clauses,
                parent_path="",
                out=segments,
            )

        # Group adjacent segments up to target_chunk_size without dropping any segment
        grouped: list[tuple[str, list[str], str, int, int]] = []
        cur_texts: list[str] = [heading_intro] if heading_intro else []
        cur_paths: list[str] = []
        cur_parent = ""
        cur_start = 0
        cur_end = first_clause_start

        for seg_text, seg_paths, seg_parent, s_off, e_off in segments:
            had_ws_before = s_off <= 0 or article.body_text[s_off - 1].isspace()
            cur_len = sum(len(t) for t in cur_texts) + max(0, len(cur_texts) - 1)
            can_flush = (
                bool(cur_texts)
                and bool(cur_paths)
                and had_ws_before
                and (cur_len + len(seg_text) > self.target_chunk_size)
                and (cur_len >= 250 or cur_len + len(seg_text) > self.soft_max_chunk_size)
            )
            if can_flush:
                grouped.append(
                    (
                        "\n".join(cur_texts).strip(),
                        list(dict.fromkeys(cur_paths)),
                        cur_parent,
                        cur_start,
                        cur_end,
                    )
                )
                breadcrumb = (
                    f"{base_header} [Continued | Parent: {seg_parent}]"
                    if seg_parent
                    else f"{base_header} [Continued]"
                )
                cur_texts = [breadcrumb, seg_text]
                cur_paths = list(seg_paths)
                cur_parent = seg_parent
                cur_start = s_off
                cur_end = e_off
            else:
                if not cur_texts:
                    cur_start = s_off
                    cur_parent = seg_parent
                elif not cur_paths and seg_parent and not cur_parent:
                    cur_parent = seg_parent

                if (
                    cur_texts
                    and not had_ws_before
                    and not cur_texts[-1].startswith("[Constitution of India |")
                ):
                    cur_texts[-1] = f"{cur_texts[-1]}{seg_text}"
                else:
                    cur_texts.append(seg_text)
                cur_paths.extend(seg_paths)
                cur_end = e_off

        if cur_texts:
            grouped.append(
                (
                    "\n".join(cur_texts).strip(),
                    list(dict.fromkeys(cur_paths)),
                    cur_parent,
                    cur_start,
                    cur_end,
                )
            )

        total = len(grouped)
        results: list[LegalChunkV2] = []
        for idx, (content, c_paths, p_path, g_start, g_end) in enumerate(grouped):
            sub_spans = self._slice_article_spans(article.source_spans, g_start, g_end)
            c_type = (
                "complete_provision"
                if total == 1
                else ("clause_group" if c_paths else "provision_continuation")
            )
            results.append(
                self._make_article_chunk(
                    article=article,
                    content=content,
                    clause_paths=c_paths,
                    parent_clause_path=p_path,
                    chunk_index=idx,
                    total_chunks=total,
                    chunk_type=c_type,
                    spans=sub_spans or article.source_spans,
                )
            )
        return results

    def _split_text_slice(
        self,
        *,
        text: str,
        base_offset: int,
        clause_paths: list[str],
        parent_path: str,
    ) -> list[tuple[str, list[str], str, int, int]]:
        """Split a long leaf or un-claused text at sentence boundaries while preserving all text."""
        if len(text) <= self.target_chunk_size:
            return [(text, list(clause_paths), parent_path, base_offset, base_offset + len(text))]

        sep_matches = list(re.finditer(r"(?<=[.!?।])\s+", text))
        if not sep_matches:
            return [(text, list(clause_paths), parent_path, base_offset, base_offset + len(text))]

        atom_spans: list[tuple[int, int]] = []
        pos = 0
        for m in sep_matches:
            if m.start() > pos:
                atom_spans.append((pos, m.start()))
            pos = m.end()
        if pos < len(text):
            atom_spans.append((pos, len(text)))

        out: list[tuple[str, list[str], str, int, int]] = []
        group_start = atom_spans[0][0]
        group_end = atom_spans[0][1]

        for a_start, a_end in atom_spans[1:]:
            candidate = text[group_start:a_end].strip()
            if len(candidate) > self.target_chunk_size and text[group_start:group_end].strip():
                seg = text[group_start:group_end].strip()
                out.append(
                    (
                        seg,
                        list(clause_paths),
                        parent_path,
                        base_offset + group_start,
                        base_offset + group_end,
                    )
                )
                group_start = a_start
                group_end = a_end
            else:
                group_end = a_end

        tail = text[group_start:group_end].strip()
        if tail:
            out.append(
                (
                    tail,
                    list(clause_paths),
                    parent_path,
                    base_offset + group_start,
                    base_offset + group_end,
                )
            )
        return out

    def _collect_split_segments(
        self,
        nodes: list[ClauseNode],
        parent_path: str,
        out: list[tuple[str, list[str], str, int, int]],
    ) -> None:
        """Traverse all clause nodes pre-order and always recurse into nested children.

        `ClauseNode.text` holds only a node's own text up to its first child, so
        parent nodes with short introductory text MUST still emit their intro
        once and recurse unconditionally into all children, provisos, and
        explanations without dropping or duplicating any statutory text.
        """
        for node in nodes:
            if node.text.strip():
                if len(node.text) <= self.target_chunk_size:
                    out.append(
                        (node.text, [node.path], parent_path, node.start_offset, node.end_offset)
                    )
                else:
                    split_parent = parent_path or node.path
                    out.extend(
                        self._split_text_slice(
                            text=node.text,
                            base_offset=node.start_offset,
                            clause_paths=[node.path],
                            parent_path=split_parent,
                        )
                    )

            if node.children:
                self._collect_split_segments(
                    node.children,
                    parent_path=node.path,
                    out=out,
                )

    @staticmethod
    def _slice_article_spans(
        article_spans: list[SourceSpan],
        rel_start: int,
        rel_end: int,
    ) -> list[SourceSpan]:
        sliced: list[SourceSpan] = []
        for sp in article_spans:
            ov_start = max(rel_start, sp.char_start)
            ov_end = min(rel_end, sp.char_end)
            if ov_start < ov_end:
                sliced.append(
                    SourceSpan(
                        pdf_page_number=sp.pdf_page_number,
                        printed_page_number=sp.printed_page_number,
                        char_start=ov_start - rel_start,
                        char_end=ov_end - rel_start,
                        source_char_start=sp.source_char_start + (ov_start - sp.char_start),
                        source_char_end=sp.source_char_start + (ov_end - sp.char_start),
                    )
                )
        return sliced

    def _make_article_chunk(
        self,
        *,
        article: ReconstructedArticle,
        content: str,
        clause_paths: list[str],
        parent_clause_path: str,
        chunk_index: int,
        total_chunks: int,
        chunk_type: str,
        spans: list[SourceSpan],
    ) -> LegalChunkV2:
        span_pages = {s.pdf_page_number for s in spans}
        chunk_resolved = [a for a in article.amendments if a.pdf_page_number in span_pages]
        chunk_unresolved = [
            u for u in article.unresolved_footnotes if u.pdf_page_number in span_pages
        ]

        if chunk_unresolved:
            fn_status = "has_unresolved"
        elif chunk_resolved:
            fn_status = "all_resolved"
        else:
            fn_status = "none"

        pdf_start = min(span_pages) if span_pages else article.pdf_pages[0]
        pdf_end = max(span_pages) if span_pages else article.pdf_pages[-1]
        printed_vals = [s.printed_page_number for s in spans if s.printed_page_number]
        printed_range = (
            ""
            if not printed_vals
            else (
                printed_vals[0]
                if printed_vals[0] == printed_vals[-1]
                else f"{printed_vals[0]}-{printed_vals[-1]}"
            )
        )

        clause_scope = "; ".join(clause_paths) if clause_paths else "full"
        chunk_id = make_chunk_id(
            corpus_version=self.corpus_version,
            region_code="main_constitution",
            unit_type="article",
            unit_id=article.article_number,
            clause_scope=clause_scope,
            chunk_index=chunk_index,
            content=content,
        )

        amendment_summary = "; ".join(
            f"[p.{n.pdf_page_number} fn.{n.marker}] {n.text}" for n in chunk_resolved
        )

        metadata: dict[str, str | int | float | bool] = {
            "schema_version": "2.0",
            "reconstruction_version": RECONSTRUCTION_VERSION,
            "corpus_version": self.corpus_version,
            "source": self.source_pdf,
            "document_region": "main_constitution",
            "unit_type": "article",
            "is_synthetic": False,
            "part_number": article.part_number,
            "part_title": article.part_title,
            "chapter_number": article.chapter_number or "",
            "chapter_title": article.chapter_title or "",
            "topic_subheading": article.topic_subheading or "",
            "article_number": article.article_number,
            "article_base_number": article.base_number,
            "article_suffix": article.suffix,
            "article_title": article.title,
            "schedule_number": "",
            "schedule_section": "",
            "appendix_number": "",
            "appendix_title": "",
            "provision_status": article.provision_status,
            "editorial_origin": article.editorial_origin,
            "is_active": article.is_active,
            "is_omitted": article.is_omitted,
            "is_repealed": article.is_repealed,
            "is_inserted": article.is_inserted,
            "is_substituted": article.is_substituted,
            "omission_evidence": article.omission_evidence,
            "manual_review_status": article.manual_review_status,
            "clause_paths_csv": "; ".join(clause_paths),
            "parent_clause_path": parent_clause_path,
            "chunk_index": chunk_index,
            "total_chunks": total_chunks,
            "chunk_type": chunk_type,
            "chunk_char_length": len(content),
            "pdf_start_page": pdf_start,
            "pdf_end_page": pdf_end,
            "printed_page_range": printed_range,
            "source_text_hash": article.source_text_hash,
            "boundary_validation_status": article.boundary_validation_status,
            "footnote_resolution_status": fn_status,
            "footnote_markers_csv": "; ".join(n.marker for n in chunk_resolved),
            "amendment_notes_count": len(chunk_resolved),
            "unresolved_footnotes_count": len(chunk_unresolved),
            "amendment_notes": amendment_summary,
        }

        return LegalChunkV2(
            id=chunk_id,
            content=content,
            metadata=metadata,
            source_spans=spans,
            clause_paths=clause_paths,
            amendments=chunk_resolved + chunk_unresolved,
        )

    def _build_synthetic_explanatory_records(
        self,
        structure_data: dict[str, Any],
    ) -> list[LegalChunkV2]:
        """Build clearly segregated synthetic records for absent omitted Articles (e.g. Art. 238)."""
        absent_items = structure_data.get("validation", {}).get(
            "known_omitted_articles_absent_from_pdf", []
        )
        part_vii = next(
            (p for p in structure_data.get("parts", []) if p.get("part_number") == "VII"),
            None,
        )
        part_page = int(part_vii["start_page"]) if part_vii else 0

        records: list[LegalChunkV2] = []
        for item in absent_items:
            art_no = str(item["article_number"])
            basis = item.get("basis", "")
            content = (
                f"[Synthetic Explanatory Record — Not Extracted From Body Text] "
                f"Article {art_no} (Part VII — The States in Part B of the First Schedule): "
                f"{basis}. No standalone Article {art_no} heading appears in {self.source_pdf}."
            )
            chunk_id = make_chunk_id(
                corpus_version=self.corpus_version,
                region_code="synthetic_explanatory",
                unit_type="synthetic_explanatory_record",
                unit_id=art_no,
                clause_scope="omitted_notice",
                chunk_index=0,
                content=content,
            )
            metadata: dict[str, str | int | float | bool] = {
                "schema_version": "2.0",
                "reconstruction_version": RECONSTRUCTION_VERSION,
                "corpus_version": self.corpus_version,
                "source": self.source_pdf,
                "document_region": "synthetic_explanatory",
                "unit_type": "synthetic_explanatory_record",
                "is_synthetic": True,
                "part_number": "VII",
                "part_title": part_vii.get("title", "") if part_vii else "",
                "chapter_number": "",
                "chapter_title": "",
                "article_number": art_no,
                "article_base_number": int(art_no) if art_no.isdigit() else 0,
                "article_suffix": "",
                "article_title": "[The States in Part B of the First Schedule]",
                "provision_status": "omitted",
                "editorial_origin": "original",
                "is_active": False,
                "is_omitted": True,
                "is_repealed": False,
                "is_inserted": False,
                "is_substituted": False,
                "omission_evidence": basis,
                "manual_review_status": "verified_manual_review",
                "clause_paths_csv": "",
                "parent_clause_path": "",
                "chunk_index": 0,
                "total_chunks": 1,
                "chunk_type": "synthetic_explanatory_record",
                "chunk_char_length": len(content),
                "pdf_start_page": 0,
                "pdf_end_page": 0,
                "related_part_pdf_page": part_page,
                "printed_page_range": "",
                "source_text_hash": compute_source_hash(content),
                "boundary_validation_status": "not_applicable_synthetic",
                "footnote_resolution_status": "none",
                "footnote_markers_csv": "",
                "amendment_notes_count": 0,
                "unresolved_footnotes_count": 0,
                "amendment_notes": "",
            }
            records.append(LegalChunkV2(id=chunk_id, content=content, metadata=metadata))
        return records

    # ------------------------------------------------------------------
    # Audit Report Generation
    # ------------------------------------------------------------------

    def _build_report(
        self,
        *,
        chunks: list[LegalChunkV2],
        reconstructed_articles: list[ReconstructedArticle],
        article_chunks_by_num: dict[str, list[LegalChunkV2]],
        structure_data: dict[str, Any],
        metadata_scalar_valid: bool,
    ) -> ChunkingReport:
        source_chunks = [c for c in chunks if not c.metadata.get("is_synthetic")]
        synthetic_chunks = [c for c in chunks if c.metadata.get("is_synthetic")]

        by_region = dict(Counter(str(c.metadata["document_region"]) for c in chunks))
        by_unit_type = dict(Counter(str(c.metadata["unit_type"]) for c in chunks))

        audit_art_nums = [a["article_number"] for a in structure_data.get("articles", [])]
        chunked_art_nums = {
            str(c.metadata["article_number"])
            for c in source_chunks
            if c.metadata["unit_type"] == "article"
        }
        missing_from_chunks = [n for n in audit_art_nums if n not in chunked_art_nums]

        multi_page_count = sum(1 for a in reconstructed_articles if len(a.pdf_pages) > 1)
        uncertain_boundaries = [
            {
                "article_number": a.article_number,
                "status": a.boundary_validation_status,
                "pdf_pages": a.pdf_pages,
                "notes": a.boundary_notes,
            }
            for a in reconstructed_articles
            if a.boundary_validation_status != "verified_exact"
        ]

        unresolved_fn_records: list[dict[str, Any]] = []
        for ch in chunks:
            for note in ch.amendments:
                if note.resolution_status != "resolved_same_page":
                    unresolved_fn_records.append(
                        {
                            "chunk_id": ch.id,
                            "unit_type": ch.metadata["unit_type"],
                            "unit_id": (
                                ch.metadata.get("article_number")
                                or ch.metadata.get("schedule_number")
                                or ch.metadata.get("appendix_number")
                                or "preamble"
                            ),
                            "pdf_page_number": note.pdf_page_number,
                            "marker": note.marker,
                            "resolution_status": note.resolution_status,
                            "note": note.note,
                        }
                    )

        ambig_clauses: list[dict[str, Any]] = []
        for a in reconstructed_articles:
            for ac in a.ambiguous_clauses:
                ambig_clauses.append({"article_number": a.article_number, **ac})

        sched_cov = [
            {
                "schedule_number": s["schedule_number"],
                "chunks": sum(
                    1
                    for c in source_chunks
                    if c.metadata.get("schedule_number") == s["schedule_number"]
                ),
            }
            for s in structure_data.get("schedules", [])
        ]
        app_cov = [
            {
                "appendix_number": a["appendix_number"],
                "chunks": sum(
                    1
                    for c in source_chunks
                    if c.metadata.get("appendix_number") == a["appendix_number"]
                ),
            }
            for a in structure_data.get("appendices", [])
        ]

        lengths = sorted(len(c.content) for c in source_chunks)
        p95_idx = min(len(lengths) - 1, int(len(lengths) * 0.95)) if lengths else 0
        size_dist = {
            "count": len(lengths),
            "min": lengths[0] if lengths else 0,
            "median": int(statistics.median(lengths)) if lengths else 0,
            "mean": round(statistics.mean(lengths), 1) if lengths else 0.0,
            "p95": lengths[p95_idx] if lengths else 0,
            "max": lengths[-1] if lengths else 0,
            "above_1200_count": sum(1 for ln in lengths if ln > 1200),
            "above_1500_count": sum(1 for ln in lengths if ln > 1500),
            "below_150_count": sum(1 for ln in lengths if ln < 150),
        }

        # Contamination checks
        running_header_leaks = sum(
            1 for c in source_chunks if "THE CONSTITUTION OF INDIA" in c.content
        )
        contents_leaks = sum(
            1
            for c in source_chunks
            if 1 <= int(c.metadata.get("pdf_start_page", 0)) <= 31
        )
        footnote_block_leaks = sum(
            1
            for c in source_chunks
            if re.search(
                r"(?m)^\s*\d{1,2}\.?\s+(?:(?:\*{1,2}\s*)?"
                r"(?:Subs?\.|Ins\.|Omitted|Rep\.|Entry\s+\d+\s+relating|"
                r"Fourth\s+Schedule\s+Subs\.|Paragraph\s+\d+\s+has\s+been\s+amended))",
                c.content,
            )
        )

        # Deterministic ID uniqueness check
        id_counts = Counter(c.id for c in chunks)
        duplicate_ids = sum(1 for cnt in id_counts.values() if cnt > 1)

        # Zero-text-loss validation across all reconstructed Articles
        article_loss_rows: list[dict[str, Any]] = []
        mismatches: list[dict[str, Any]] = []
        for art in reconstructed_articles:
            row = validate_article_zero_text_loss(
                art, article_chunks_by_num.get(art.article_number, [])
            )
            article_loss_rows.append(row)
            if row["validation_status"] != "pass":
                mismatches.append(row)

        zero_loss_summary = {
            "total_articles": len(article_loss_rows),
            "passed_articles": sum(
                1 for r in article_loss_rows if r["validation_status"] == "pass"
            ),
            "failed_articles": sum(
                1
                for r in article_loss_rows
                if r["validation_status"].startswith("fail_")
            ),
            "uncertain_articles": sum(
                1 for r in article_loss_rows if r["validation_status"] == "uncertain_empty"
            ),
            "total_missing_characters": sum(
                int(r["missing_characters"]) for r in article_loss_rows
            ),
            "total_duplicate_characters": sum(
                int(r["duplicate_characters"]) for r in article_loss_rows
            ),
            "total_unmatched_characters": sum(
                int(r["unmatched_characters"]) for r in article_loss_rows
            ),
            "mismatches": mismatches,
            "articles": article_loss_rows,
        }

        return ChunkingReport(
            reconstruction_version=RECONSTRUCTION_VERSION,
            corpus_version=self.corpus_version,
            source_pdf=self.source_pdf,
            total_chunks=len(chunks),
            source_derived_chunks=len(source_chunks),
            synthetic_records_count=len(synthetic_chunks),
            chunks_by_region=by_region,
            chunks_by_unit_type=by_unit_type,
            article_coverage={
                "audited_articles_total": len(audit_art_nums),
                "reconstructed_articles_total": len(reconstructed_articles),
                "chunked_unique_articles": len(chunked_art_nums),
                "missing_from_chunks": missing_from_chunks,
                "active_articles": sum(1 for a in reconstructed_articles if a.is_active),
                "omitted_articles": sum(1 for a in reconstructed_articles if a.is_omitted),
                "inserted_articles": sum(1 for a in reconstructed_articles if a.is_inserted),
                "substituted_articles": sum(
                    1 for a in reconstructed_articles if a.is_substituted
                ),
            },
            multi_page_articles_reconstructed=multi_page_count,
            schedule_coverage=sched_cov,
            appendix_coverage=app_cov,
            uncertain_or_overlapping_boundaries=uncertain_boundaries,
            unresolved_or_ambiguous_footnotes=unresolved_fn_records,
            ambiguous_clause_markers=ambig_clauses,
            chunk_size_distribution=size_dist,
            deterministic_id_verified=(duplicate_ids == 0),
            contamination_checks={
                "running_header_leaks": running_header_leaks,
                "front_matter_or_contents_leaks": contents_leaks,
                "footnote_block_leaks": footnote_block_leaks,
                "duplicate_chunk_ids": duplicate_ids,
            },
            metadata_scalar_valid=metadata_scalar_valid,
            zero_text_loss_validation=zero_loss_summary,
        )


_SYNTHETIC_CONT_HEADER_RE = re.compile(
    r"^\[Constitution of India \| .+?\] \[Continued(?: \| Parent: [^\]]+)?\]\s*"
)


def _norm_ws_only(text: str) -> str:
    """Normalize only whitespace and line-wrap differences without altering content."""
    return re.sub(r"\s+", " ", text).strip()


def validate_article_zero_text_loss(
    article: ReconstructedArticle,
    article_chunks: list[LegalChunkV2],
) -> dict[str, Any]:
    """Verify exact statutory text preservation between reconstructed Article and emitted chunks.

    - Strips ONLY synthetic continuation breadcrumb headers from continuation chunks.
    - Excludes separately stored amendment footnotes.
    - Normalizes ONLY whitespace/line-wraps (never legal words, numbers, or punctuation).
    - Separately reports missing, duplicate, and unmatched characters without silent passes.
    """
    recon_norm = _norm_ws_only(article.body_text)
    stripped_parts: list[str] = []
    for ch in sorted(article_chunks, key=lambda c: int(c.metadata.get("chunk_index", 0))):
        if ch.metadata.get("is_synthetic"):
            continue
        txt = ch.content
        if int(ch.metadata.get("chunk_index", 0)) > 0:
            txt = _SYNTHETIC_CONT_HEADER_RE.sub("", txt, count=1)
        stripped_parts.append(txt.strip())

    emit_norm = _norm_ws_only(" ".join(p for p in stripped_parts if p))

    if not recon_norm or not emit_norm:
        missing_chars = len(recon_norm)
        return {
            "article_number": article.article_number,
            "reconstructed_characters": len(recon_norm),
            "emitted_characters": len(emit_norm),
            "missing_characters": missing_chars,
            "duplicate_characters": 0,
            "unmatched_characters": len(emit_norm),
            "validation_status": "uncertain_empty",
            "missing_snippets": [recon_norm[:120]] if recon_norm else [],
            "duplicate_snippets": [],
            "unmatched_snippets": [emit_norm[:120]] if emit_norm else [],
        }

    if recon_norm == emit_norm:
        return {
            "article_number": article.article_number,
            "reconstructed_characters": len(recon_norm),
            "emitted_characters": len(emit_norm),
            "missing_characters": 0,
            "duplicate_characters": 0,
            "unmatched_characters": 0,
            "validation_status": "pass",
            "missing_snippets": [],
            "duplicate_snippets": [],
            "unmatched_snippets": [],
        }

    matcher = SequenceMatcher(None, recon_norm, emit_norm, autojunk=False)
    missing_chars = 0
    duplicate_chars = 0
    unmatched_chars = 0
    missing_snips: list[str] = []
    duplicate_snips: list[str] = []
    unmatched_snips: list[str] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag in ("delete", "replace"):
            del_seg = recon_norm[i1:i2].strip()
            if del_seg:
                missing_chars += i2 - i1
                if len(missing_snips) < 5:
                    missing_snips.append(del_seg[:120])
        if tag in ("insert", "replace"):
            ins_seg = emit_norm[j1:j2].strip()
            if ins_seg:
                # Classify extra emitted text as duplicate if already present in source
                if len(ins_seg) >= 3 and ins_seg in recon_norm:
                    duplicate_chars += j2 - j1
                    if len(duplicate_snips) < 5:
                        duplicate_snips.append(ins_seg[:120])
                else:
                    unmatched_chars += j2 - j1
                    if len(unmatched_snips) < 5:
                        unmatched_snips.append(ins_seg[:120])

    if missing_chars == 0 and duplicate_chars == 0 and unmatched_chars == 0:
        # Pure single-space difference around punctuation/chunk join boundary
        # Still count raw length delta as unmatched so nothing is silently passed
        unmatched_chars = abs(len(emit_norm) - len(recon_norm)) or 1
        unmatched_snips.append("whitespace_boundary_delta")

    failure_modes = [
        flag
        for flag, cond in (
            ("missing", missing_chars > 0),
            ("duplicate", duplicate_chars > 0),
            ("unmatched", unmatched_chars > 0),
        )
        if cond
    ]
    if len(failure_modes) > 1:
        status = "fail_mixed_mismatch"
    elif failure_modes == ["missing"]:
        status = "fail_missing_text"
    elif failure_modes == ["duplicate"]:
        status = "fail_duplicate_text"
    else:
        status = "fail_unmatched_text"

    return {
        "article_number": article.article_number,
        "reconstructed_characters": len(recon_norm),
        "emitted_characters": len(emit_norm),
        "missing_characters": missing_chars,
        "duplicate_characters": duplicate_chars,
        "unmatched_characters": unmatched_chars,
        "validation_status": status,
        "missing_snippets": missing_snips,
        "duplicate_snippets": duplicate_snips,
        "unmatched_snippets": unmatched_snips,
    }
