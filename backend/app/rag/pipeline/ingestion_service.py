
import json
import time
from pathlib import Path

from app.rag.ingestion.loader import load_pdf
from app.rag.ingestion.cleaner import clean_documents
from app.rag.ingestion.chunker import LegalDocumentChunker
from app.rag.retrieval.hybrid_retriever import HybridRetriever


class RAGIngestionService:

    def __init__(
        self,
        host="localhost",
        port=8002,
        corpus_file="storage/rag_corpus.jsonl",
    ):
        self.corpus_file = Path(corpus_file)
        self.corpus_file.parent.mkdir(parents=True, exist_ok=True)

        self.chunker = LegalDocumentChunker()
        self.retriever = HybridRetriever(host=host, port=port)

        # Recover the corpus from ChromaDB, which is the
        # persistent source of truth for vector-indexed chunks.
        self.corpus = self._recover_corpus_from_chroma()

        if self.corpus:
            self._save_corpus()
            self.retriever.bm25.index_documents(self.corpus)
            self.retriever.indexed = True
            print(f"BM25 restored with {len(self.corpus)} chunks.")

    def _save_corpus(self):
        with self.corpus_file.open("w", encoding="utf-8") as file:
            for chunk in self.corpus:
                file.write(json.dumps(chunk, ensure_ascii=False) + "\n")

    def _recover_corpus_from_chroma(self):
        print("Recovering existing chunks from ChromaDB...")

        stored = self.retriever.vector.vector_store.get(
            include=["documents", "metadatas"]
        )

        ids = stored.get("ids", [])
        documents = stored.get("documents", [])
        metadatas = stored.get("metadatas", [])

        recovered = []

        for index, chroma_id in enumerate(ids):
            content = documents[index]
            metadata = metadatas[index] or {}

            if not content:
                continue

            recovered.append({
                "id": metadata.get("chunk_id", chroma_id),
                "content": content,
                "metadata": metadata,
            })

        print(f"Recovered {len(recovered)} chunks from ChromaDB.")
        return recovered

    def ingest_pdf(self, file_path):
        print("\nLoading PDF...")
        raw_documents = load_pdf(file_path)

        print(f"Extracted pages: {len(raw_documents)}")

        cleaned_documents = clean_documents(raw_documents)
        print(f"Cleaned pages: {len(cleaned_documents)}")

        new_chunks = self.chunker.chunk_documents(cleaned_documents)
        print(f"Generated chunks: {len(new_chunks)}")

        existing_ids = {chunk["id"] for chunk in self.corpus}

        unique_chunks = [
            chunk for chunk in new_chunks
            if chunk["id"] not in existing_ids
        ]

        print(f"Already indexed: {len(existing_ids)}")
        print(f"New chunks to process: {len(unique_chunks)}")

        batch_size = 20
        total_batches = (
            len(unique_chunks) + batch_size - 1
        ) // batch_size

        added_count = 0

        for batch_number, start in enumerate(
            range(0, len(unique_chunks), batch_size),
            start=1,
        ):
            batch = unique_chunks[start:start + batch_size]

            print(
                f"\nProcessing batch {batch_number}/{total_batches} "
                f"({len(batch)} chunks)..."
            )

            # One outer batch at a time. If embedding fails,
            # the already completed batches remain recoverable.
            self.retriever.vector.add_documents(
                batch,
                batch_size=len(batch),
                max_retries=1,
            )

            # Re-read ChromaDB after every successful batch.
            # This also handles partial insertion safely.
            self.corpus = self._recover_corpus_from_chroma()
            self._save_corpus()

            if self.corpus:
                self.retriever.bm25.index_documents(self.corpus)
                self.retriever.indexed = True

            added_count += len(batch)

            print(
                f"Corpus checkpoint saved. "
                f"ChromaDB currently contains {len(self.corpus)} chunks."
            )

            # Pace Gemini requests between batches.
            if batch_number < total_batches:
                time.sleep(32)

        return {
            "pdf": str(file_path),
            "total_chunks_generated": len(new_chunks),
            "chunks_added_this_run": added_count,
            "total_chunks_in_chroma": len(self.corpus),
            "corpus_file": str(self.corpus_file),
        }

    def search(self, query, k=5):
        if not self.retriever.indexed:
            raise RuntimeError(
                "RAG index is not initialized. Ingest a document first."
            )

        return self.retriever.search(query, k=k)
