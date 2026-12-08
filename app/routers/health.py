import logging

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.health import (
    HealthResponse,
    ReadinessChecks,
    ReadinessResponse,
)
from app.services.health import database_is_ready

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(application=settings.app_name)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse}},
)
def readiness(db: Session = Depends(get_db)) -> ReadinessResponse | Response:
    try:
        database_is_ready(db)
    except Exception as exc:
        logger.warning("Database readiness check failed: %s", type(exc).__name__)
        payload = ReadinessResponse(
            status="not_ready",
            checks=ReadinessChecks(database="unavailable"),
        )
        return JSONResponse(status_code=503, content=payload.model_dump())

    return ReadinessResponse(
        status="ready",
        checks=ReadinessChecks(database="ok"),
    )
