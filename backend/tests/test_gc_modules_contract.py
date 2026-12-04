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
