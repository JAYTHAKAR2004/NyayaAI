
from pathlib import Path
from collections import Counter

from pypdf import PdfReader

from app.rag.chunking.legal_aware_chunker import (
    LegalAwareChunker
)


PDF_PATH = Path("data/legal_docs/constitution.pdf")

START_PAGE = 38
END_PAGE = 55


def main():

    if not PDF_PATH.exists():
        raise FileNotFoundError(
            f"Constitution PDF not found: {PDF_PATH.resolve()}"
        )

    reader = PdfReader(str(PDF_PATH))

    if END_PAGE > len(reader.pages):
        raise ValueError(
            f"PDF has only {len(reader.pages)} pages."
        )

    chunker = LegalAwareChunker(
        max_chunk_size=1200,
        overlap=150
    )

    all_chunks = []
    page_without_articles = []
    article_counts = Counter()

    print("\n========== REAL CONSTITUTION PDF TEST ==========")
    print(f"PDF: {PDF_PATH}")
    print(f"Total PDF pages: {len(reader.pages)}")
    print(f"Testing pages: {START_PAGE}-{END_PAGE}")

    for page_number in range(START_PAGE, END_PAGE + 1):

        page = reader.pages[page_number - 1]
        text = page.extract_text() or ""

        if not text.strip():
            print(f"\nPage {page_number}: No extractable text")
            continue

        document = {
            "content": text,
            "metadata": {
                "source": PDF_PATH.name,
                "page_number": page_number
            }
        }

        chunks = chunker.chunk_document(document)

        all_chunks.extend(chunks)

        articles_on_page = []

        for chunk in chunks:

            metadata = chunk["metadata"]
            article = metadata.get("article")
            section = metadata.get("section")

            if article:
                articles_on_page.append(article)
                article_counts[article] += 1

            print("\n----------------------------------------")
            print("PDF Page:", page_number)
            print("Provision Type:", metadata.get("provision_type"))
            print("Article:", article)
            print("Section:", section)
            print("Part:", metadata.get("part"))
            print("Chapter:", metadata.get("chapter"))
            print("Chunk Length:", len(chunk["content"]))
            print("Chunk Type:", metadata.get("chunk_type"))
            print("Clause Paths:", metadata.get("clause_paths"))

            preview = chunk["content"][:250].replace("\n", " ")
            print("Preview:", preview)

        if not articles_on_page:
            page_without_articles.append(page_number)

    print("\n========== FINAL SUMMARY ==========")

    print("Total chunks:", len(all_chunks))
    print("Unique Articles:", len(article_counts))
    print("Article chunk counts:", dict(article_counts))

    print(
        "Chunks below 150 characters:",
        sum(
            1 for chunk in all_chunks
            if len(chunk["content"]) < 150
        )
    )

    print(
        "Chunks above 1200 characters:",
        sum(
            1 for chunk in all_chunks
            if len(chunk["content"]) > 1200
        )
    )

    print(
        "Pages without detected Article headings:",
        page_without_articles
    )

    print("\n========== TEST COMPLETED ==========")


if __name__ == "__main__":
    main()
