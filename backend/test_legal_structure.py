
from pprint import pprint

from app.rag.nlp.legal_structure_extractor import (
    LegalStructureExtractor
)


def display_tree(clauses, indent=0):
    for clause in clauses:
        print(
            " " * indent,
            clause["clause_id"],
            f"(Level {clause['level']})",
            "->",
            clause["text"][:100]
        )

        display_tree(
            clause["children"],
            indent + 4
        )


def main():

    extractor = LegalStructureExtractor()

    sample = """
PART III — FUNDAMENTAL RIGHTS

Article 19. Protection of certain rights.

(1) All citizens shall have the right—

    (a) First sub-clause—

        (i) First nested provision;

        (ii) Second nested provision.

    (b) Second sub-clause.

(2) Nothing in this article shall affect existing law.
"""

    result = extractor.extract(sample)

    print("\n========== EXTRACTED STRUCTURE ==========\n")
    pprint(result, sort_dicts=False)

    print("\n========== CLAUSE TREE ==========\n")
    display_tree(result["clauses"])


if __name__ == "__main__":
    main()
