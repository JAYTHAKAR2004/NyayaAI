
import re
import spacy


class LegalTextProcessor:
    """
    NLP preprocessing for Indian legal documents.

    Uses spaCy for English sentence segmentation,
    tokenization and named entity recognition.

    Preserves Hindi text without passing it through
    an English-only NLP model.
    """

    def __init__(self, model_name="en_core_web_sm"):
        try:
            self.nlp = spacy.load(model_name)
        except OSError as exc:
            raise RuntimeError(
                f"spaCy model '{model_name}' is not installed. "
                f"Run: python -m spacy download {model_name}"
            ) from exc

    @staticmethod
    def _is_hindi_text(text: str) -> bool:
        if not text:
            return False

        devanagari_count = len(
            re.findall(r"[\u0900-\u097F]", text)
        )

        alphabetic_count = len(
            re.findall(r"[A-Za-z\u0900-\u097F]", text)
        )

        return (
            alphabetic_count > 0
            and devanagari_count / alphabetic_count > 0.3
        )

    @staticmethod
    def _fallback_sentence_split(text: str) -> list[str]:
        """
        Lightweight sentence splitting for Hindi or
        text that should not use the English model.
        """
        parts = re.split(
            r"(?<=[.!?।])\s+|\n+",
            text
        )

        return [
            part.strip()
            for part in parts
            if part.strip()
        ]

    def process(self, text: str) -> dict:
        if not text or not text.strip():
            return {
                "sentences": [],
                "tokens": [],
                "entities": [],
                "language": "unknown"
            }

        text = text.strip()

        # Avoid incorrect English NLP processing of Hindi.
        if self._is_hindi_text(text):
            return {
                "sentences": self._fallback_sentence_split(text),
                "tokens": [],
                "entities": [],
                "language": "hi"
            }

        doc = self.nlp(text)

        sentences = [
            sentence.text.strip()
            for sentence in doc.sents
            if sentence.text.strip()
        ]

        tokens = [
            token.text
            for token in doc
            if not token.is_space
        ]

        entities = [
            {
                "text": entity.text,
                "label": entity.label_,
                "start": entity.start_char,
                "end": entity.end_char
            }
            for entity in doc.ents
        ]

        return {
            "sentences": sentences,
            "tokens": tokens,
            "entities": entities,
            "language": "en"
        }
