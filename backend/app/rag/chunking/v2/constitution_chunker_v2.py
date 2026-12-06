"""Production Legal-Aware Chunker v2 orchestrator for the Constitution of India."""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter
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
        for art in reconstructed_articles:
            chunks.extend(self._chunk_article(art))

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
            structure_data=structure_data,
            metadata_scalar_valid=metadata_scalar_valid,
        )
        return chunks, report

    # ------------------------------------------------------------------
    # Article Splitting Helpers
    # ------------------------------------------------------------------

    def _chunk_article(self, article: ReconstructedArticle) -> list[LegalChunkV2]:
        """Keep complete Articles intact up to soft_max; otherwise split cleanly by clause."""
        if len(article.body_text) <= self.soft_max_chunk_size or not article.clauses:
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
        ctx_parts = [f"Constitution of India", f"Part {article.part_number}"]
        if article.chapter_number:
            ctx_parts.append(f"Chapter {article.chapter_number}")
        ctx_parts.append(f"Article {article.article_number}: {article.title}")
        base_header = "[" + " | ".join(ctx_parts) + "]"

        # Extract heading intro before the first clause
        first_clause_start = article.clauses[0].start_offset
        heading_intro = article.body_text[:first_clause_start].strip()

        # Flatten leaf/branch segments bounded by target_chunk_size
        segments: list[tuple[str, list[str], str, int, int]] = []
        self._collect_split_segments(
            article.clauses,
            parent_header=base_header,
            parent_path="",
            out=segments,
        )

        # Group adjacent segments up to target_chunk_size
        grouped: list[tuple[str, list[str], str, int, int]] = []
        cur_texts: list[str] = [heading_intro] if heading_intro else []
        cur_paths: list[str] = []
        cur_parent = ""
        cur_start = 0
        cur_end = first_clause_start

        for seg_text, seg_paths, seg_parent, s_off, e_off in segments:
            cur_len = sum(len(t) for t in cur_texts) + len(cur_texts) * 2
            if cur_texts and (cur_len + len(seg_text) > self.target_chunk_size) and cur_paths:
                grouped.append(
                    (
                        "\n".join(cur_texts).strip(),
                        cur_paths,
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
                cur_texts.append(seg_text)
                cur_paths.extend(seg_paths)
                cur_end = e_off

        if cur_texts:
            grouped.append(
                (
                    "\n".join(cur_texts).strip(),
                    cur_paths,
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

    def _collect_split_segments(
        self,
        nodes: list[ClauseNode],
        parent_header: str,
        parent_path: str,
        out: list[tuple[str, list[str], str, int, int]],
    ) -> None:
        """Recursively break oversized clauses at child clause or sentence boundaries."""
        for node in nodes:
            node_paths = [node.path] + collect_clause_paths(node.children)
            if len(node.text) <= self.target_chunk_size:
                out.append(
                    (node.text, node_paths, parent_path, node.start_offset, node.end_offset)
                )
            elif node.children:
                # Include text before first child if non-empty
                intro_end = node.children[0].start_offset
                if intro_end > node.start_offset:
                    intro = node.text[: intro_end - node.start_offset].strip()
                    if intro:
                        out.append(
                            (intro, [node.path], parent_path, node.start_offset, intro_end)
                        )
                self._collect_split_segments(
                    node.children,
                    parent_header=parent_header,
                    parent_path=node.path,
                    out=out,
                )
            else:
                # Sentence-level fallback for a single very long leaf clause
                sentences = re.split(r"(?<=[.!?।])\s+", node.text)
                buf = ""
                for sent in sentences:
                    cand = f"{buf} {sent}".strip()
                    if buf and len(cand) > self.target_chunk_size:
                        out.append(
                            (buf, [node.path], parent_path or node.path, node.start_offset, node.end_offset)
                        )
                        buf = sent
                    else:
                        buf = cand
                if buf:
                    out.append(
                        (buf, [node.path], parent_path or node.path, node.start_offset, node.end_offset)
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
            if re.search(r"(?m)^\s*\d+\.\s+Subs\.\s+by\b", c.content)
        )

        # Deterministic ID uniqueness check
        id_counts = Counter(c.id for c in chunks)
        duplicate_ids = sum(1 for cnt in id_counts.values() if cnt > 1)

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
        )
