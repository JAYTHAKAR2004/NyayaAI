
from fastapi import APIRouter

from app.api.v1.endpoints import (
    health,
    auth,
    users,
    complaints,
    constitution,
    conversations,
    legal_provisions,
    bns,
    documents,
    retrieval,
    sources,
)

api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(complaints.router)
api_router.include_router(constitution.router)
api_router.include_router(conversations.router)
api_router.include_router(legal_provisions.router)
api_router.include_router(bns.router)
api_router.include_router(documents.router)
api_router.include_router(retrieval.router)
api_router.include_router(sources.router)