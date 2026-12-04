from dotenv import load_dotenv
load_dotenv()

from app.rag.retrieval.vector_retriever import VectorRetriever

retriever = VectorRetriever()

print("Connected to Docker ChromaDB!")

print(
    "Collection count:",
    retriever.vector_store._collection.count()
)