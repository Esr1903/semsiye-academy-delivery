from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from .config import settings
from .database import DatabaseHealth, database_health

router = APIRouter()


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str


@router.get("/health", summary="Sunucu bağlantısını kontrol et")
def get_health() -> HealthResponse:
    """Çalışan servisin kimliğini ve sürümünü döndürür."""
    return HealthResponse(status="ok", service=settings.service, version=settings.version)


@router.get(
    "/health/database",
    summary="SQLite bağlantısını ve şema sürümünü kontrol et",
    responses={503: {"model": DatabaseHealth, "description": "Veritabanı hazır değil"}},
)
def get_database_health(response: Response) -> DatabaseHealth:
    health = database_health(settings.database_file)
    if health.schema != "ready":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return health
