import logging
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.redis_client import RedisClientError, format_safe_redis_target, sanitize_redis_error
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
async def readiness_check(request: Request, db: Session = Depends(get_db)):
    """Readiness check - verifies required dependencies (PostgreSQL and configured Redis store)."""
    app_settings = getattr(request.app.state, "app_settings", settings)

    # Check PostgreSQL connectivity
    db_ready = False
    try:
        db.execute(text("SELECT 1"))
        db_ready = True
    except Exception as e:
        # Log the actual error server-side without exposing credentials or connection details
        logger.warning("Readiness check: PostgreSQL connection failed", extra={"error_type": type(e).__name__})
        db_ready = False

    # Check Redis rate-limit backend when configured
    rate_limit_backend = getattr(
        request.app.state,
        "rate_limit_backend",
        app_settings.RATE_LIMIT_BACKEND,
    )
    redis_required = rate_limit_backend == "redis"
    redis_ready = True
    if redis_required:
        rate_limit_store = getattr(request.app.state, "rate_limit_store", None)
        redis_manager = getattr(request.app.state, "redis_client_manager", None)
        redis_ready = False
        if rate_limit_store is not None:
            try:
                redis_ready = bool(await rate_limit_store.ping())
            except Exception as exc:
                logger.warning(
                    "Readiness check: Redis PING failed",
                    extra={"error_type": type(exc).__name__},
                )
                redis_ready = False

            if (
                not redis_ready
                and redis_manager is not None
                and redis_manager.client is None
                and getattr(request.app.state, "redis_lifespan_active", False)
            ):
                # Recover cleanly when app started before Redis became reachable.
                raw_url = redis_manager._get_raw_url_if_available()
                safe_target = format_safe_redis_target(raw_url)
                try:
                    await redis_manager.startup(verify_ping=True)
                    redis_ready = redis_manager.client is not None
                except RedisClientError as exc:
                    logger.warning(
                        "Readiness check: Redis startup probe failed",
                        extra={
                            "redis_target": safe_target,
                            "error_type": type(exc).__name__,
                            "detail": sanitize_redis_error(exc, redis_url=raw_url),
                        },
                    )
                    redis_ready = False

        redis_dependency: dict[str, object] = {
            "ready": redis_ready,
            "backend": "redis",
        }
    else:
        redis_dependency = {
            "ready": None,
            "status": "not_configured",
            "backend": str(rate_limit_backend),
        }

    # ChromaDB is optional - report separately
    chroma_status = "not_checked"
    if app_settings.RAG_ENABLE_V2_VECTOR_RETRIEVAL:
        chroma_status = "optional_not_verified"

    if not db_ready or (redis_required and not redis_ready):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "not_ready",
                "application": app_settings.APP_NAME,
                "version": app_settings.APP_VERSION,
                "dependencies": {
                    "postgresql": {"ready": db_ready},
                    "redis": redis_dependency,
                    "chromadb": {"ready": None, "status": chroma_status},
                },
            }
        )

    return {
        "status": "ready",
        "application": app_settings.APP_NAME,
        "version": app_settings.APP_VERSION,
        "dependencies": {
            "postgresql": {"ready": True},
            "redis": redis_dependency,
            "chromadb": {"ready": None, "status": chroma_status},
        },
    }
