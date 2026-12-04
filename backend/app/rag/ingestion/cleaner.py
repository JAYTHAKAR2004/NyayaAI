import re
import unicodedata


def clean_text(text: str) -> str:
    if not text:
        return ""

    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r" *\n *", "\n", text)

    return text.strip()


def clean_documents(documents: list[dict]) -> list[dict]:
    cleaned_documents = []

    for document in documents:
        content = clean_text(document["content"])

        if not content:
            continue

        cleaned_documents.append({
            "content": content,
            "metadata": document["metadata"]
        })

    return cleaned_documents