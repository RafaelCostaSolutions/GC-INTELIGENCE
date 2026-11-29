from fastapi import APIRouter
from app.api.v1.endpoints.health import router as health_router
from app.legacy.server import router as legacy_router

api_router = APIRouter()
api_router.include_router(health_router, tags=["health"])
api_router.include_router(legacy_router)
