from app.modules.privacy_messaging import _mask_phone
from app.modules.privacy_messaging_models import (
    DataSubjectRequest, LabPatientJourneyMessage, MaintenanceImpact,
    ProcessingActivity, ProcessingActivityEvent, ProcessingConsent,
)


def test_phone_masking_never_exposes_full_destination() -> None:
    assert _mask_phone("+55 (61) 99999-1234") == "***1234"
    assert _mask_phone("123") == "***"


def test_privacy_and_journey_models_are_tenant_scoped() -> None:
    for model in (
        ProcessingActivity, ProcessingConsent, DataSubjectRequest,
        ProcessingActivityEvent, LabPatientJourneyMessage, MaintenanceImpact,
    ):
        assert "hospital_id" in model.__table__.columns
