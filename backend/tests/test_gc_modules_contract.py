"""Contract tests for GC module models and route registration."""
from app.modules.models import AuditEvent, FinanceTransaction, IntegrationEvent


def test_gc_module_models_are_registered():
    assert {
        "audit_events", "finance_transactions", "integration_events",
        "report_jobs", "role_permission_grants", "webhook_endpoints",
    }.issubset(set(AuditEvent.metadata.tables))


def test_finance_model_is_tenant_scoped():
    assert "hospital_id" in FinanceTransaction.__table__.columns
    assert "amount" in FinanceTransaction.__table__.columns


def test_integration_outbox_is_tenant_scoped():
    assert "hospital_id" in IntegrationEvent.__table__.columns
    assert "attempts" in IntegrationEvent.__table__.columns


def test_default_rbac_restricts_finance_and_signature():
    from app.legacy.auth.rbac import Permission, Role, has_permission
    assert not has_permission(Role.MEDICO.value, Permission.FINANCE_READ.value)
    assert not has_permission(Role.RECEPCIONISTA.value, Permission.LAUDO_SIGN.value)
    assert has_permission(Role.ADMIN.value, Permission.FINANCE_WRITE.value)



def test_processing_integration_event_cannot_be_retried_concurrently():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    hospital = client.post("/api/v1/hospitals", json={"name": "H Retry Processing"}).json()["id"]
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "hospital_id": hospital,
            "name": "Admin",
            "email": "retry-processing@teste.com",
            "password": "senha12345",
            "role": "admin",
        },
    )
    assert registered.status_code == 201, registered.text
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    queued = client.post(
        "/api/v1/integrations/events",
        headers=headers,
        json={"event_type": "patient.updated", "payload": {"id": 1}},
    )
    assert queued.status_code == 202, queued.text
    event_id = queued.json()["id"]

    from app.db.session import SessionLocal
    from app.modules.models import IntegrationEvent
    db = SessionLocal()
    try:
        db.query(IntegrationEvent).filter_by(id=event_id, hospital_id=hospital).update(
            {"status": "processing"}
        )
        db.commit()
    finally:
        db.close()

    retry = client.post(f"/api/v1/integrations/events/{event_id}/retry", headers=headers)
    assert retry.status_code == 409
