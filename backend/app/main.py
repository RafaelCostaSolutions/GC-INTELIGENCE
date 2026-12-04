from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.observability import instrument_app
from app.core.platform_security import EdgeSecurityMiddleware
from app.legacy.errors import register_error_handlers
from app.legacy.logs import setup_logging

app = FastAPI(
    title=settings.app_name,
    version="0.3.0",
    description="API modular do GC Intelligence.",
    docs_url="/docs" if settings.environment != "production" else None,
    redoc_url="/redoc" if settings.environment != "production" else None,
    openapi_url="/openapi.json" if settings.environment != "production" else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Hospital-Id"],
)
setup_logging(app)
instrument_app(app)
app.add_middleware(EdgeSecurityMiddleware)
register_error_handlers(app)
app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/health", tags=["health"], include_in_schema=False)
def legacy_health() -> dict[str, str]:
    return {"status": "ok"}
