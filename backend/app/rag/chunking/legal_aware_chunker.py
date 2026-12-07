
import hashlib
import re

from app.rag.nlp.legal_structure_extractor import (
    LegalStructureExtractor
)


class LegalAwareChunker:
    """
    Splits legal documents into meaningful legal provisions.

    Features:
    - Article and Section based splitting
    - Preserves Part and Chapter context
    - Removes standalone Part/Chapter heading chunks
    - Preserves nested clause paths
    - Splits oversized provisions at paragraph/sentence boundaries
    - Adds legal metadata
    - Generates deterministic chunk IDs
    """

    PROVISION_PATTERN = re.compile(
        r"(?im)^[ \t]*(Article|Section)\s+(\d+[A-Z]?)"
        r"\s*[.:\-—]?[ \t]*(.*)$"
    )

    PART_PATTERN = re.compile(
        r"(?im)^[ \t]*(PART\s+[IVXLCDM]+)\s*[-—.:]?\s*(.*)$"
    )

    CHAPTER_PATTERN = re.compile(
        r"(?im)^[ \t]*(CHAPTER\s+[IVXLCDM0-9]+)"
        r"\s*[-—.:]?\s*(.*)$"
    )

    def __init__(self, max_chunk_size=1200, overlap=150):

        if max_chunk_size <= 0:
            raise ValueError(
                "max_chunk_size must be positive"
            )

        if overlap < 0 or overlap >= max_chunk_size:
            raise ValueError(
                "overlap must be non-negative "
                "and smaller than max_chunk_size"
            )

        self.max_chunk_size = max_chunk_size
        self.overlap = overlap

        self.structure_extractor = LegalStructureExtractor()

    @staticmethod
    def _make_id(
        source,
        provision_type,
        provision_number,
        index,
        content
    ):
        """Generate a deterministic chunk ID."""

        raw = (
            f"{source}|{provision_type}|"
            f"{provision_number}|{index}|{content}"
        )

        return hashlib.sha256(
            raw.encode("utf-8")
        ).hexdigest()[:24]

    @staticmethod
    def _get_latest_context(pattern, text, position):
        """Find the latest Part or Chapter before a provision."""

        matches = list(
            pattern.finditer(text, 0, position)
        )

        if not matches:
            return None, None

        match = matches[-1]

        return (
            match.group(1).strip(),
            match.group(2).strip() or None
        )

    def _split_into_provisions(self, text):
        """
        Split text into Articles and Sections.

        Part and Chapter headings are retained as metadata,
        not emitted as independent chunks.

        Meaningful introductory text is retained as preamble.
        """

        matches = list(
            self.PROVISION_PATTERN.finditer(text)
        )

        if not matches:
            return [{
                "type": "document",
                "number": None,
                "text": text.strip(),
                "position": 0
            }]

        provisions = []

        # Get text before the first Article or Section.
        preamble = text[:matches[0].start()].strip()

        # Remove standalone Part and Chapter headings.
        clean_preamble = self.PART_PATTERN.sub(
            "",
            preamble
        )

        clean_preamble = self.CHAPTER_PATTERN.sub(
            "",
            clean_preamble
        )

        clean_preamble = clean_preamble.strip()

        # Keep only meaningful introductory content.
        if clean_preamble:
            provisions.append({
                "type": "preamble",
                "number": None,
                "text": clean_preamble,
                "position": 0
            })

        # Extract each Article or Section.
        for index, match in enumerate(matches):

            start = match.start()

            end = (
                matches[index + 1].start()
                if index + 1 < len(matches)
                else len(text)
            )

            provisions.append({
                "type": match.group(1).lower(),
                "number": match.group(2),
                "text": text[start:end].strip(),
                "position": start
            })

        return provisions

    def _split_oversized_text(self, text):
        """
        Split oversized provisions at paragraph boundaries.

        If a paragraph exceeds the size limit, use sentence
        boundaries as a fallback.

        Overlap is not applied in this version.
        """

        paragraphs = [
            paragraph.strip()
            for paragraph in re.split(
                r"\n\s*\n",
                text
            )
            if paragraph.strip()
        ]

        chunks = []
        current = ""

        for paragraph in paragraphs:

            # Handle an oversized paragraph.
            if len(paragraph) > self.max_chunk_size:

                if current:
                    chunks.append(current)
                    current = ""

                sentences = re.split(
                    r"(?<=[.!?।])\s+",
                    paragraph
                )

                sentence_group = ""

                for sentence in sentences:

                    candidate = (
                        f"{sentence_group} {sentence}".strip()
                    )

                    if (
                        len(candidate) > self.max_chunk_size
                        and sentence_group
                    ):
                        chunks.append(sentence_group)
                        sentence_group = sentence

                    else:
                        sentence_group = candidate

                if sentence_group:
                    chunks.append(sentence_group)

                continue

            candidate = (
                f"{current}\n\n{paragraph}".strip()
            )

            if (
                len(candidate) > self.max_chunk_size
                and current
            ):
                chunks.append(current)
                current = paragraph

            else:
                current = candidate

        if current:
            chunks.append(current)

        return chunks

    @staticmethod
    def _collect_clause_paths(
        clauses,
        parent_path=None
    ):
        """
        Collect hierarchical clause paths.

        Example:
        (1)
        (1)/(a)
        (1)/(a)/(i)
        """

        paths = []

        for clause in clauses:

            current_path = (
                f"{parent_path}/{clause['clause_id']}"
                if parent_path
                else clause["clause_id"]
            )

            paths.append(current_path)

            paths.extend(
                LegalAwareChunker._collect_clause_paths(
                    clause["children"],
                    current_path
                )
            )

        return paths

    def _create_chunks(
        self,
        provision,
        document_metadata,
        full_text
    ):
        """Create chunks and attach legal metadata."""

        provision_type = provision["type"]
        provision_number = provision["number"]
        provision_text = provision["text"]
        position = provision["position"]

        structure = self.structure_extractor.extract(
            provision_text
        )

        # Find the latest Part and Chapter context.
        part, part_title = self._get_latest_context(
            self.PART_PATTERN,
            full_text,
            position
        )

        chapter, chapter_title = self._get_latest_context(
            self.CHAPTER_PATTERN,
            full_text,
            position
        )

        clause_paths = self._collect_clause_paths(
            structure["clauses"]
        )

        source = document_metadata.get(
            "source",
            "unknown"
        )

        # Keep a complete provision together if it fits.
        if len(provision_text) <= self.max_chunk_size:
            text_chunks = [provision_text]

        else:
            text_chunks = self._split_oversized_text(
                provision_text
            )

        results = []

        for index, chunk_text in enumerate(text_chunks):

            chunk_metadata = {
                **document_metadata,

                "part": part,
                "part_title": part_title,

                "chapter": chapter,
                "chapter_title": chapter_title,

                "article": (
                    provision_number
                    if provision_type == "article"
                    else None
                ),

                "section": (
                    provision_number
                    if provision_type == "section"
                    else None
                ),

                "provision_type": provision_type,
                "provision_number": provision_number,

                "heading": structure.get("heading"),

                "clause_paths": clause_paths,

                "chunk_index": index,
                "total_chunks": len(text_chunks),

                "chunk_type": (
                    "complete_provision"
                    if len(text_chunks) == 1
                    else "provision_continuation"
                )
            }

            chunk_id = self._make_id(
                source,
                provision_type,
                provision_number,
                index,
                chunk_text
            )

            results.append({
                "id": chunk_id,
                "content": chunk_text,
                "metadata": chunk_metadata
            })

        return results

    def chunk_document(self, document):
        """
        Input format:

        {
            "content": "...",
            "metadata": {
                "source": "constitution.pdf",
                "page_number": 10
            }
        }
        """

        if not isinstance(document, dict):
            raise TypeError(
                "document must be a dictionary"
            )

        text = document.get("content", "")

        if not isinstance(text, str) or not text.strip():
            return []

        metadata = document.get(
            "metadata",
            {}
        ).copy()

        provisions = self._split_into_provisions(
            text
        )

        chunks = []

        for provision in provisions:

            chunks.extend(
                self._create_chunks(
                    provision,
                    metadata,
                    text
                )
            )

        return chunks

    def chunk_documents(self, documents):
        """Process multiple documents."""

        all_chunks = []

        for document in documents:

            all_chunks.extend(
                self.chunk_document(document)
            )

        return all_chunks
