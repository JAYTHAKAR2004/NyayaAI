
from app.rag.nlp.text_processor import LegalTextProcessor


def main():
    processor = LegalTextProcessor()

    english_text = """
    Article 21. Protection of life and personal liberty.

    No person shall be deprived of his life or personal
    liberty except according to procedure established by law.
    """

    hindi_text = """
    भारत का संविधान।

    भारत एक सम्पूर्ण प्रभुत्व-संपन्न समाजवादी पंथनिरपेक्ष
    लोकतंत्रात्मक गणराज्य है।
    """

    print("\n========== ENGLISH NLP ==========")

    result = processor.process(english_text)

    print("Language:", result["language"])

    print("\nSentences:")
    for sentence in result["sentences"]:
        print("-", sentence)

    print("\nEntities:")
    for entity in result["entities"]:
        print(entity)

    print("\nToken count:", len(result["tokens"]))

    print("\n========== HINDI NLP ==========")

    result = processor.process(hindi_text)

    print("Language:", result["language"])

    print("\nSentences:")
    for sentence in result["sentences"]:
        print("-", sentence)


if __name__ == "__main__":
    main()
