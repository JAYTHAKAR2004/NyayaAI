
import re


class LegalStructureExtractor:
    """
    Extracts Indian legal document structure.

    Supports:
    - Parts and Chapters
    - Articles and Sections
    - Nested clauses: (1), (a), (i), (A), (I)
    - Multiline clause content
    """

    PART_PATTERN = re.compile(
        r"(?im)^\s*(PART\s+[IVXLCDM]+)\s*[-—.:]?\s*(.*)$"
    )

    CHAPTER_PATTERN = re.compile(
        r"(?im)^\s*(CHAPTER\s+[IVXLCDM0-9]+)\s*[-—.:]?\s*(.*)$"
    )

    ARTICLE_PATTERN = re.compile(
        r"(?im)^\s*Article\s+(\d+[A-Z]?)\s*[.:\-—]?\s*(.*)$"
    )

    SECTION_PATTERN = re.compile(
        r"(?im)^\s*Section\s+(\d+[A-Z]?)\s*[.:\-—]?\s*(.*)$"
    )

    CLAUSE_PATTERN = re.compile(
        r"(?m)^([ \t]*)\(([A-Za-z0-9]+)\)[ \t]*(.*)$"
    )

    ROMAN_NUMERALS = {
        "i", "ii", "iii", "iv", "v",
        "vi", "vii", "viii", "ix", "x"
    }

    def _get_clause_level(self, marker):
        """
        Determine nesting level from clause marker.

        (1) -> 0
        (a) -> 1
        (i) -> 2
        (A) -> 3
        (I) -> 4
        """

        value = marker.strip()

        if value.isdigit():
            return 0

        if value in self.ROMAN_NUMERALS:
            return 2

        if value.upper() in {
            roman.upper() for roman in self.ROMAN_NUMERALS
        }:
            return 4

        if value.islower():
            return 1

        if value.isupper():
            return 3

        return 0

    def _extract_clauses(self, text):

        matches = list(self.CLAUSE_PATTERN.finditer(text))

        if not matches:
            return []

        root = {"children": []}
        stack = [(-1, root)]

        for index, match in enumerate(matches):

            indentation = len(match.group(1).expandtabs(4))
            marker = match.group(2)
            first_line_text = match.group(3).strip()

            next_start = (
                matches[index + 1].start()
                if index + 1 < len(matches)
                else len(text)
            )

            continuation_text = text[
                match.end():next_start
            ].strip()

            clause_text = "\n".join(
                part for part in [
                    first_line_text,
                    continuation_text
                ]
                if part
            )

            marker_level = self._get_clause_level(marker)

            # Marker hierarchy is the primary signal.
            # Indentation helps when a marker is ambiguous.
            level = marker_level

            if indentation > 0:
                indentation_level = indentation // 4

                if indentation_level > level:
                    level = indentation_level

            while stack and stack[-1][0] >= level:
                stack.pop()

            if not stack:
                stack = [(-1, root)]

            parent = stack[-1][1]

            clause = {
                "clause_id": f"({marker})",
                "level": level,
                "text": clause_text,
                "children": []
            }

            parent["children"].append(clause)
            stack.append((level, clause))

        return root["children"]

    def extract(self, text: str) -> dict:

        if not text or not text.strip():
            return {
                "part": None,
                "part_title": None,
                "chapter": None,
                "chapter_title": None,
                "article": None,
                "section": None,
                "heading": None,
                "clauses": [],
                "content": ""
            }

        text = text.strip()

        part_match = self.PART_PATTERN.search(text)
        chapter_match = self.CHAPTER_PATTERN.search(text)
        article_match = self.ARTICLE_PATTERN.search(text)
        section_match = self.SECTION_PATTERN.search(text)

        legal_match = article_match or section_match

        return {
            "part": (
                part_match.group(1).strip()
                if part_match else None
            ),
            "part_title": (
                part_match.group(2).strip()
                if part_match else None
            ),
            "chapter": (
                chapter_match.group(1).strip()
                if chapter_match else None
            ),
            "chapter_title": (
                chapter_match.group(2).strip()
                if chapter_match else None
            ),
            "article": (
                article_match.group(1)
                if article_match else None
            ),
            "section": (
                section_match.group(1)
                if section_match else None
            ),
            "heading": (
                legal_match.group(2).strip()
                if legal_match else None
            ),
            "clauses": self._extract_clauses(text),
            "content": text
        }
