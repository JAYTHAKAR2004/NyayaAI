
from fastapi import APIRouter

from app.core.config import settings

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health_check():
    """Check whether the NyayaAI API is running."""

    return {
        "status": "healthy",
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


@router.get("/ready")
async def readiness_check():
    """Check whether the application has initialized."""

    return {
        "status": "ready",
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }
