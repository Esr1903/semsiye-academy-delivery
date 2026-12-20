from fastapi import FastAPI

from .advisor import router as advisor_router
from .lab import router as lab_router
from .student import router as student_router

from .catalog import router as catalog_router
from .opportunities import router as opportunities_router
from .config import settings
from .health import router as health_router

app = FastAPI(title="Şemsiye Academy", version=settings.version)
app.include_router(lab_router, prefix="/api", tags=["AI Lab"])
app.include_router(student_router, prefix="/api", tags=["Öğrenci"])
app.include_router(advisor_router, prefix="/api", tags=["Akademik danışman"])
app.include_router(health_router, prefix="/api", tags=["Sistem"])
app.include_router(catalog_router, prefix="/api", tags=["Üniversite keşfi"])
app.include_router(opportunities_router, prefix="/api", tags=["Eğitim fırsatları"])
