from dotenv import load_dotenv
load_dotenv()

from app.rag.embeddings.embedding_service import EmbeddingService

service = EmbeddingService()

vector = service.embed_query(
    "What are the fundamental rights in the Indian Constitution?"
)

print("Gemini embeddings working!")
print("Vector dimensions:", len(vector))