from fastapi import APIRouter

from app.api.v1.endpoints.health import router as health_router
from app.legacy.server import router as legacy_router
from app.modules.clinical import router as clinical_router
from app.modules.consents.router import router as consents_router
from app.modules.clinic_lab_extensions import router as clinic_lab_extensions_router
from app.modules.lab import router as lab_router
from app.modules.lab_integrations import router as lab_integrations_router\nfrom app.modules.intelligence_reporting import router as intelligence_reporting_router\nfrom app.modules.privacy_messaging import router as privacy_messaging_router
from app.modules.operations import router as operations_router
from app.modules.router import router as modules_router

api_router = APIRouter()
api_router.include_router(health_router, tags=["health"])
api_router.include_router(legacy_router)
api_router.include_router(modules_router)
api_router.include_router(operations_router)
api_router.include_router(clinical_router)
api_router.include_router(consents_router)
api_router.include_router(clinic_lab_extensions_router)
api_router.include_router(lab_router)
api_router.include_router(lab_integrations_router)\napi_router.include_router(intelligence_reporting_router)\napi_router.include_router(privacy_messaging_router)
