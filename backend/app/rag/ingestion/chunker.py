import re
import hashlib
from langchain_text_splitters import RecursiveCharacterTextSplitter


class LegalDocumentChunker:

    def __init__(
        self,
        chunk_size: int = 1200,
        chunk_overlap: int = 200
    ):
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", ". ", " ", ""],
            length_function=len
        )

    def _split_legal_units(self, text: str) -> list[str]:
        # Recognize common Indian legal document headings.
        pattern = re.compile(
            r"(?im)^(?=(?:Article|ARTICLE|Section|SECTION)\s+\d+[A-Z]?\b)"
        )

        positions = [match.start() for match in pattern.finditer(text)]

        if not positions:
            return [text]

        units = []

        if positions[0] > 0:
            units.append(text[:positions[0]].strip())

        for index, start in enumerate(positions):
            end = (
                positions[index + 1]
                if index + 1 < len(positions)
                else len(text)
            )

            unit = text[start:end].strip()

            if unit:
                units.append(unit)

        return units

    def chunk_documents(self, documents: list[dict]) -> list[dict]:
        chunks = []

        for document in documents:
            content = document["content"]
            metadata = document["metadata"]

            legal_units = self._split_legal_units(content)

            chunk_index = 0

            for unit in legal_units:
                text_chunks = self.splitter.split_text(unit)

                for chunk in text_chunks:
                    if not chunk.strip():
                        continue

                    chunk_id = hashlib.sha256(
                        (
                            f"{metadata.get('source', '')}|"
                            f"{metadata.get('page_number', '')}|"
                            f"{chunk_index}|{chunk}"
                        ).encode("utf-8")
                    ).hexdigest()

                    chunks.append({
                        "id": chunk_id,
                        "content": chunk,
                        "metadata": {
                            **metadata,
                            "chunk_index": chunk_index,
                            "chunk_id": chunk_id
                        }
                    })

                    chunk_index += 1

        return chunks