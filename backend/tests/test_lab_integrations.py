"""Acceptance tests for the persisted lab integration workflows."""
from fastapi.testclient import TestClient

from app.main import app
from app.db.base import Base

client = TestClient(app)


def tenant(name: str):
    hospital = client.post("/api/v1/hospitals", json={"name": name}).json()["id"]
    created = client.post("/api/v1/auth/register", json={
        "hospital_id": hospital, "name": "Lab Manager",
        "email": f"{name.lower().replace(' ', '')}@example.com",
        "password": "senha12345", "role": "gestor",
    })
    assert created.status_code == 201, created.text
    return {"Authorization": f"Bearer {created.json()['access_token']}"}


def test_lab_support_referral_persists_dispatch_and_result():
    headers = tenant("Lab Integration Flow")
    patient = client.post("/api/v1/patients", headers=headers, json={"name": "Patient Integration"}).json()
    professional = client.post("/api/v1/professionals", headers=headers, json={
        "name": "Requesting Doctor", "kind": "medico",
    }).json()
    exam = client.post("/api/v1/lab/exams", headers=headers, json={
        "code": "CBC-01", "name": "Hemograma", "area": "Hematologia",
        "specimen_type": "sangue",
    })
    assert exam.status_code == 201, exam.text
    order = client.post("/api/v1/lab/orders", headers=headers, json={
        "patient_id": patient["id"], "requester_professional_id": professional["id"],
        "exam_ids": [exam.json()["id"]], "priority": "urgent",
    })
    assert order.status_code == 201, order.text
    support = client.post("/api/v1/lab/support-labs", headers=headers, json={
        "name": "External Reference Lab", "contact": "integration@example.com",
    })
    assert support.status_code == 201, support.text
    referral = client.post(
        f"/api/v1/lab/orders/{order.json()['id']}/support-referrals",
        headers=headers, json={"support_lab_id": support.json()["id"], "adapter_key": "mock"},
    )
    assert referral.status_code == 201, referral.text
    referral_id = referral.json()["id"]
    sent = client.post(f"/api/v1/lab/support-referrals/{referral_id}/dispatch",
                       headers=headers, json={"external_reference": "MOCK-123"})
    assert sent.status_code == 200, sent.text
    assert sent.json()["external_call_performed"] is False
    assert sent.json()["referral"]["status"] == "queued"
    confirmed = client.post(
        f"/api/v1/lab/support-referrals/{referral_id}/confirm-dispatch",
        headers=headers, json={"external_reference": "EXT-ORDER-123"},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "sent"
    assert confirmed.json()["sent_at"] is not None
    listed = client.get(f"/api/v1/lab/orders/{order.json()['id']}/support-referrals", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    received = client.post(f"/api/v1/lab/support-referrals/{referral_id}/result",
                           headers=headers, json={"result_reference": "RESULT-123"})
    assert received.status_code == 200, received.text
    assert received.json()["status"] == "result_received"


def test_lab_integration_config_and_specimen_policy_are_tenant_scoped():
    headers = tenant("Lab Config Tenant")
    config = client.put("/api/v1/lab/integrations/config", headers=headers, json={
        "integration_type": "support_lab", "adapter_key": "hl7-fhir",
        "enabled": False, "secret_reference": "vault://gc/test/lab",
        "settings_json": {"environment": "sandbox"},
    })
    assert config.status_code == 200, config.text
    assert config.json()["secret_reference"] == "vault://gc/test/lab"
    policy = client.put("/api/v1/lab/specimen-policies/sangue", headers=headers, json={
        "retention_hours": 48, "disposal_requires_manager": True,
    })
    assert policy.status_code == 200, policy.text
    assert policy.json()["retention_hours"] == 48
    listed = client.get("/api/v1/lab/specimen-policies", headers=headers)
    assert listed.status_code == 200
    assert any(item["specimen_type"] == "sangue" for item in listed.json())


def test_lab_integration_tables_are_registered_with_tenant_keys():
    expected = {
        "lab_exam_versions", "lab_support_referrals", "lab_authorization_checks",
        "lab_specimen_policies", "lab_disposal_approvals", "lab_integration_configs",
    }
    assert expected.issubset(Base.metadata.tables)
    for table_name in expected:
        assert "hospital_id" in Base.metadata.tables[table_name].columns


def test_exam_reference_changes_create_immutable_version_history():
    headers = tenant("Lab Exam Versioning")
    created = client.post("/api/v1/lab/exams", headers=headers, json={
        "code": "GLU-01", "name": "Glicemia", "area": "Bioquímica",
        "specimen_type": "sangue", "reference_ranges": [{"adult": "70-99"}],
        "preparation": "Jejum de 8 horas",
    })
    assert created.status_code == 201, created.text
    exam_id = created.json()["id"]
    changed = client.patch(f"/api/v1/lab/exams/{exam_id}", headers=headers, json={
        "reference_ranges": [{"adult": "70-100"}],
        "preparation": "Jejum de 8 a 10 horas",
    })
    assert changed.status_code == 200, changed.text
    history = client.get(f"/api/v1/lab/exams/{exam_id}/versions", headers=headers)
    assert history.status_code == 200, history.text
    assert history.json()["current_version"] == 2
    assert len(history.json()["history"]) == 1
    assert history.json()["history"][0]["snapshot_json"]["preparation"] == "Jejum de 8 horas"


def test_unimplemented_external_adapter_cannot_be_enabled():
    headers = tenant("Lab Adapter Guard")
    response = client.put("/api/v1/lab/integrations/config", headers=headers, json={
        "integration_type": "insurer", "adapter_key": "tiss",
        "enabled": True, "settings_json": {},
    })
    assert response.status_code == 501
    assert response.json()["code"] == "ADAPTER_NOT_CONFIGURED"


def test_lab_integration_rejects_plaintext_credentials():
    headers = tenant("Lab Secret Guard")
    response = client.put("/api/v1/lab/integrations/config", headers=headers, json={
        "integration_type": "support_lab", "adapter_key": "hl7",
        "enabled": False, "settings_json": {"api_key": "do-not-store-here"},
    })
    assert response.status_code == 422
    assert response.json()["code"] == "SECRET_REFERENCE_REQUIRED"


def test_specimen_disposal_requires_controlled_policy_flow():
    headers = tenant("Lab Controlled Disposal")
    patient = client.post("/api/v1/patients", headers=headers, json={"name": "Patient Disposal"}).json()
    professional = client.post("/api/v1/professionals", headers=headers, json={
        "name": "Doctor Disposal", "kind": "medico",
    }).json()
    exam = client.post("/api/v1/lab/exams", headers=headers, json={
        "code": "DISP-01", "name": "Exame descarte", "area": "Laboratório",
        "specimen_type": "sangue",
    }).json()
    order = client.post("/api/v1/lab/orders", headers=headers, json={
        "patient_id": patient["id"], "requester_professional_id": professional["id"],
        "exam_ids": [exam["id"]],
    }).json()
    policy = client.put("/api/v1/lab/specimen-policies/sangue", headers=headers, json={
        "retention_hours": 0, "disposal_requires_manager": True,
    })
    assert policy.status_code == 200, policy.text
    specimen = client.post(f"/api/v1/lab/orders/{order['id']}/specimens", headers=headers, json={
        "specimen_type": "sangue",
    })
    assert specimen.status_code == 201, specimen.text
    disposed = client.post(
        f"/api/v1/lab/specimens/{specimen.json()['id']}/controlled-disposal",
        headers=headers, json={"reason": "Descarte após validação"},
    )
    assert disposed.status_code == 200, disposed.text
    assert disposed.json()["status"] == "disposed"
    legacy = client.post(
        f"/api/v1/lab/specimens/{specimen.json()['id']}/dispose",
        headers=headers, json={"reason": "Tentativa pelo endpoint legado"},
    )
    assert legacy.status_code == 409
    assert legacy.json()["code"] == "CONTROLLED_DISPOSAL_REQUIRED"


def test_payer_panel_price_is_used_when_creating_exam_order():
    headers = tenant("Lab Panel Pricing")
    patient = client.post("/api/v1/patients", headers=headers, json={"name": "Patient Panel"}).json()
    professional = client.post("/api/v1/professionals", headers=headers, json={
        "name": "Doctor Panel", "kind": "medico",
    }).json()
    exam_ids = []
    for code, name in (("PANEL-A", "Exame A"), ("PANEL-B", "Exame B")):
        exam = client.post("/api/v1/lab/exams", headers=headers, json={
            "code": code, "name": name, "area": "Bioquímica", "specimen_type": "sangue",
        })
        assert exam.status_code == 201, exam.text
        exam_ids.append(exam.json()["id"])
    panel = client.post("/api/v1/lab/panels", headers=headers, json={
        "code": "PANEL-01", "name": "Perfil metabólico", "exam_ids": exam_ids,
    })
    assert panel.status_code == 201, panel.text
    payer = client.post("/api/v1/lab/payers", headers=headers, json={"name": "Convênio Teste"})
    assert payer.status_code == 201, payer.text
    panel_price = client.post("/api/v1/lab/panel-prices", headers=headers, json={
        "payer_id": payer.json()["id"], "panel_id": panel.json()["id"],
        "price": 35.50, "valid_from": "2020-01-01",
    })
    assert panel_price.status_code == 201, panel_price.text
    order = client.post("/api/v1/lab/orders", headers=headers, json={
        "patient_id": patient["id"], "requester_professional_id": professional["id"],
        "exam_ids": [panel.json()["id"]], "payer_id": payer.json()["id"],
    })
    assert order.status_code == 201, order.text
    assert order.json()["panel_ids"] == [panel.json()["id"]]
    assert float(order.json()["total_price"]) == 35.50


def test_lab_order_cannot_have_two_active_collection_appointments():
    headers = tenant("Lab Appointment Conflict")
    patient = client.post("/api/v1/patients", headers=headers, json={"name": "Patient Schedule"}).json()
    professional = client.post("/api/v1/professionals", headers=headers, json={
        "name": "Doctor Schedule", "kind": "medico",
    }).json()
    exam = client.post("/api/v1/lab/exams", headers=headers, json={
        "code": "SCHED-01", "name": "Exame agendado", "area": "Laboratório",
        "specimen_type": "sangue",
    }).json()
    order = client.post("/api/v1/lab/orders", headers=headers, json={
        "patient_id": patient["id"], "requester_professional_id": professional["id"],
        "exam_ids": [exam["id"]],
    }).json()
    first = client.post(f"/api/v1/lab/orders/{order['id']}/appointments", headers=headers, json={
        "scheduled_at": "2026-12-15T09:00:00",
    })
    assert first.status_code == 201, first.text
    second = client.post(f"/api/v1/lab/orders/{order['id']}/appointments", headers=headers, json={
        "scheduled_at": "2026-12-16T09:00:00",
    })
    assert second.status_code == 409
    assert second.json()["code"] == "COLLECTION_ALREADY_SCHEDULED"
    appointment_id = first.json()["id"]
    moved = client.patch(f"/api/v1/lab/appointments/{appointment_id}", headers=headers, json={
        "scheduled_at": "2026-12-17T10:30:00", "reason": "Paciente solicitou remarcação",
    })
    assert moved.status_code == 200, moved.text
    cancelled = client.request("DELETE", f"/api/v1/lab/appointments/{appointment_id}",
                               headers=headers, json={"reason": "Paciente cancelou"})
    assert cancelled.status_code == 200, cancelled.text
    history = client.get(f"/api/v1/lab/appointments/{appointment_id}/history", headers=headers)
    assert history.status_code == 200, history.text
    assert [event["event_type"] for event in history.json()] == ["scheduled", "rescheduled", "cancelled"]
    assert history.json()[1]["reason"] == "Paciente solicitou remarcação"
    assert history.json()[1]["previous_scheduled_at"].startswith("2026-12-15")
    assert history.json()[2]["reason"] == "Paciente cancelou"


def test_payer_order_requires_authorization_before_collection():
    headers = tenant("Lab Authorization Gate")
    patient = client.post("/api/v1/patients", headers=headers, json={"name": "Patient Auth"}).json()
    professional = client.post("/api/v1/professionals", headers=headers, json={
        "name": "Doctor Auth", "kind": "medico",
    }).json()
    exam = client.post("/api/v1/lab/exams", headers=headers, json={
        "code": "AUTH-01", "name": "Exame autorização", "area": "Laboratório",
        "specimen_type": "sangue",
    }).json()
    payer = client.post("/api/v1/lab/payers", headers=headers, json={"name": "Convênio Autorização"}).json()
    price = client.post("/api/v1/lab/prices", headers=headers, json={
        "payer_id": payer["id"], "exam_id": exam["id"], "price": 20,
        "valid_from": "2020-01-01",
    })
    assert price.status_code == 201, price.text
    order = client.post("/api/v1/lab/orders", headers=headers, json={
        "patient_id": patient["id"], "requester_professional_id": professional["id"],
        "exam_ids": [exam["id"]], "payer_id": payer["id"],
    })
    assert order.status_code == 201, order.text
    assert order.json()["authorization_status"] == "pending"
    blocked = client.post(f"/api/v1/lab/orders/{order.json()['id']}/appointments",
                          headers=headers, json={"scheduled_at": "2026-12-20T09:00:00"})
    assert blocked.status_code == 409
    unavailable = client.post(
        f"/api/v1/lab/orders/{order.json()['id']}/authorization-checks",
        headers=headers, json={"status": "pending", "provider_key": "tiss", "simulated": False},
    )
    assert unavailable.status_code == 501
    checks = client.get(f"/api/v1/lab/orders/{order.json()['id']}/authorization-checks", headers=headers)
    assert checks.status_code == 200
    assert checks.json()[0]["status"] == "integration_unavailable"
    assert checks.json()[0]["simulated"] is False
    checked = client.post(
        f"/api/v1/lab/orders/{order.json()['id']}/authorization-checks",
        headers=headers, json={"status": "authorized", "provider_key": "mock", "simulated": True},
    )
    assert checked.status_code == 201, checked.text
    scheduled = client.post(
        f"/api/v1/lab/orders/{order.json()['id']}/appointments",
        headers=headers, json={"scheduled_at": "2026-12-20T09:00:00"},
    )
    assert scheduled.status_code == 201, scheduled.text
