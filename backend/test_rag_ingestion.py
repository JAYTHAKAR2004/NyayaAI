import os
import sys

from dotenv import load_dotenv

from app.rag.pipeline.ingestion_service import RAGIngestionService


def main():
    load_dotenv()

    if not os.getenv("GOOGLE_API_KEY"):
        raise ValueError("GOOGLE_API_KEY is missing.")

    if len(sys.argv) < 2:
        print(
            "Usage: python test_rag_ingestion.py "
            '"path/to/legal_document.pdf"'
        )
        return

    pdf_path = sys.argv[1]

    service = RAGIngestionService()

    print("\n========== PDF INGESTION ==========\n")

    result = service.ingest_pdf(pdf_path)

    for key, value in result.items():
        print(f"{key}: {value}")

    print("\n========== HYBRID SEARCH ==========\n")

    query = input("Enter a legal question: ")

    results = service.search(query, k=5)

    if not results:
        print("No relevant documents found.")
        return

    for index, result in enumerate(results, start=1):
        print(f"\nResult {index}")
        print("-" * 50)
        print("Content:", result["content"][:500])
        print("Metadata:", result["metadata"])
        print("RRF Score:", result["rrf_score"])


if __name__ == "__main__":
    main()