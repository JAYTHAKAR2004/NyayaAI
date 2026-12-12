import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db

router = APIRouter(tags=["Health"])
logger = logging.getLogger(__name__)


@router.get("/health")
async def health_check():
    """Liveness check - does not depend on external services."""

    return {
        "status": "healthy",
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


@router.get("/ready")
async def readiness_check(db: Session = Depends(get_db)):
    """Readiness check - verifies required dependencies (PostgreSQL)."""

    # Check PostgreSQL connectivity
    db_ready = False
    try:
        db.execute(text("SELECT 1"))
        db_ready = True
    except Exception as e:
        # Log the actual error server-side without exposing credentials or connection details
        logger.warning("Readiness check: PostgreSQL connection failed", extra={"error_type": type(e).__name__})
        db_ready = False

    # ChromaDB is optional - report separately
    chroma_status = "not_checked"
    if settings.RAG_ENABLE_V2_VECTOR_RETRIEVAL:
        chroma_status = "optional_not_verified"

    if not db_ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "not_ready",
                "application": settings.APP_NAME,
                "version": settings.APP_VERSION,
                "dependencies": {
                    "postgresql": {"ready": False},
                    "chromadb": {"ready": None, "status": chroma_status},
                },
            }
        )

    return {
        "status": "ready",
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "dependencies": {
            "postgresql": {"ready": True},
            "chromadb": {"ready": None, "status": chroma_status},
        },
    }
