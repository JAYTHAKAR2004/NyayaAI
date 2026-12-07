
from pprint import pprint

from app.rag.chunking.legal_aware_chunker import (
    LegalAwareChunker
)


def main():

    chunker = LegalAwareChunker(
        max_chunk_size=1200,
        overlap=150
    )

    sample_document = {
        "content": """
PART III — FUNDAMENTAL RIGHTS

Article 19. Protection of certain rights.

(1) All citizens shall have the right—

    (a) First sub-clause—

        (i) First nested provision;

        (ii) Second nested provision.

    (b) Second sub-clause.

(2) Nothing in this article shall affect existing law.

Article 21. Protection of life and personal liberty.

No person shall be deprived of life or personal liberty
except according to procedure established by law.
""",
        "metadata": {
            "source": "constitution.pdf",
            "page_number": 38
        }
    }

    chunks = chunker.chunk_document(
        sample_document
    )

    print("\n========== LEGAL CHUNKING RESULTS ==========\n")

    print("Total chunks:", len(chunks))

    for index, chunk in enumerate(chunks, start=1):

        print(f"\n========== CHUNK {index} ==========")

        print("ID:", chunk["id"])
        print("Content length:", len(chunk["content"]))

        print("\nMetadata:")
        pprint(chunk["metadata"])

        print("\nContent:")
        print(chunk["content"])


if __name__ == "__main__":
    main()
