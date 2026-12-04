
import json
from pathlib import Path

from app.rag.ingestion.loader import load_pdf
from app.rag.ingestion.cleaner import clean_documents
from app.rag.ingestion.chunker import LegalDocumentChunker

from app.rag.retrieval.hybrid_retriever import HybridRetriever


class RAGIngestionService:

    def __init__(
        self,
        host: str = "localhost",
        port: int = 8002,
        corpus_file: str = "storage/rag_corpus.jsonl"
    ):
        # Persistent local corpus used to rebuild BM25 after restart.
        self.corpus_file = Path(corpus_file)

        self.corpus_file.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.chunker = LegalDocumentChunker()

        # Connect to Docker-based ChromaDB.
        self.retriever = HybridRetriever(
            host=host,
            port=port
        )

        # Load previously ingested chunks.
        self.corpus = self._load_saved_corpus()

        # Rebuild BM25 index from saved chunks after restart.
        if self.corpus:
            self.retriever.bm25.index_documents(self.corpus)
            self.retriever.indexed = True

    def _load_saved_corpus(self) -> list[dict]:
        if not self.corpus_file.exists():
            return []

        documents = []

        with self.corpus_file.open("r", encoding="utf-8") as file:
            for line in file:
                if line.strip():
                    documents.append(json.loads(line))

        return documents

    def _save_corpus(self):
        temporary_file = self.corpus_file.with_suffix(".tmp")

        with temporary_file.open("w", encoding="utf-8") as file:
            for chunk in self.corpus:
                file.write(
                    json.dumps(chunk, ensure_ascii=False) + "\n"
                )

        temporary_file.replace(self.corpus_file)

    def ingest_pdf(self, file_path: str) -> dict:
        print(f"Loading PDF: {file_path}")

        # 1. Extract PDF text page by page.
        raw_documents = load_pdf(file_path)

        if not raw_documents:
            raise ValueError(
                "No extractable text found in the PDF. "
                "The PDF may require OCR."
            )

        print(f"Extracted pages: {len(raw_documents)}")

        # 2. Clean extracted text.
        cleaned_documents = clean_documents(raw_documents)

        if not cleaned_documents:
            raise ValueError("No usable text found after cleaning.")

        print(f"Cleaned pages: {len(cleaned_documents)}")

        # 3. Create legal document chunks.
        new_chunks = self.chunker.chunk_documents(cleaned_documents)

        if not new_chunks:
            raise ValueError("No chunks were generated.")

        print(f"Generated chunks: {len(new_chunks)}")

        # 4. Avoid duplicate chunks using deterministic IDs.
        existing_ids = {
            chunk["id"] for chunk in self.corpus
        }

        unique_chunks = [
            chunk for chunk in new_chunks
            if chunk["id"] not in existing_ids
        ]

        if not unique_chunks:
            return {
                "status": "already_ingested",
                "source": Path(file_path).name,
                "pages_processed": len(cleaned_documents),
                "new_chunks": 0,
                "total_chunks": len(self.corpus)
            }

        # 5. Generate embeddings and store chunks in Docker ChromaDB.
        self.retriever.vector.add_documents(unique_chunks)

        # 6. Update persistent local corpus.
        self.corpus.extend(unique_chunks)
        self._save_corpus()

        # 7. Rebuild BM25 over the complete corpus.
        self.retriever.bm25.index_documents(self.corpus)
        self.retriever.indexed = True

        return {
            "status": "success",
            "source": Path(file_path).name,
            "pages_processed": len(cleaned_documents),
            "new_chunks": len(unique_chunks),
            "total_chunks": len(self.corpus)
        }

    def search(self, query: str, k: int = 5) -> list[dict]:
        if not self.retriever.indexed:
            raise RuntimeError(
                "No corpus indexed. Ingest a PDF first."
            )

        return self.retriever.search(query, k=k)
