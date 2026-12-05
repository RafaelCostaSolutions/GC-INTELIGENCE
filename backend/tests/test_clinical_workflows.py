"""Clinical workflow API acceptance tests."""
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.modules.models import IntegrationEvent

client = TestClient(app)


def setup_tenant(name: str, role: str = "gestor"):
    hospital = client.post("/api/v1/hospitals", json={"name": name}).json()["id"]
    token = client.post("/api/v1/auth/register", json={
        "hospital_id": hospital, "name": "Teste", "email": f"{name.replace(' ', '').lower()}@example.com",
        "password": "senha12345", "role": role,
    })
    assert token.status_code == 201, token.text
    return hospital, {"Authorization": f"Bearer {token.json()['access_token']}"}


def test_patient_search_and_global_search():
    tenant, headers = setup_tenant("Clinical Search")
    created = client.post("/api/v1/patients", headers=headers, json={
        "name": "Maria de Souza", "cpf": "529.982.247-25",
    })
    assert created.status_code == 201, created.text
    patient_id = created.json()["id"]
    assert any(p["id"] == patient_id for p in client.get(
        "/api/v1/patients?cpf=52998224725", headers=headers
    ).json())
    results = client.get("/api/v1/search?q=Maria", headers=headers).json()["results"]
    assert any(p["id"] == patient_id for p in results["patients"])


def test_specialty_association_and_appointment_conflict():
    tenant, headers = setup_tenant("Clinical Scheduling")
    patient = client.post("/api/v1/patients", headers=headers, json={"name": "Paciente"}).json()
    professional = client.post("/api/v1/professionals", headers=headers, json={
        "name": "Profissional", "kind": "medico", "council": "CRM",
        "registry_number": "100", "registry_state": "DF",
    }).json()
    specialty = client.post("/api/v1/specialties", headers=headers, json={"name": "Cardiologia"})
    assert specialty.status_code == 201, specialty.text
    association = client.post(
        f"/api/v1/professionals/{professional['id']}/specialties",
        headers=headers, json={"specialty_id": specialty.json()["id"], "is_primary": True},
    )
    assert association.status_code == 201, association.text
    room = client.post("/api/v1/rooms", headers=headers, json={"name": "Sala 1"}).json()
    payload = {
        "patient_id": patient["id"], "professional_id": professional["id"],
        "room_id": room["id"], "scheduled_at": "2026-12-10T10:00:00",
        "duration_minutes": 30,
    }
    first = client.post("/api/v1/appointments", headers=headers, json=payload)
    assert first.status_code == 201, first.text
    payload["scheduled_at"] = "2026-12-10T10:15:00"
    conflict = client.post("/api/v1/appointments", headers=headers, json=payload)
    assert conflict.status_code == 409


def test_checkin_creates_encounter_and_notes_are_append_only():
    tenant, manager = setup_tenant("Clinical Attendance")
    doctor = register_doctor(tenant, "attendance.doctor@example.com")
    doctor_id = client.get("/api/v1/auth/me", headers=doctor).json()["id"]
    patient = client.post("/api/v1/patients", headers=manager, json={"name": "Paciente"}).json()
    professional = client.post("/api/v1/professionals", headers=manager, json={
        "user_id": doctor_id, "name": "Profissional", "kind": "medico",
    }).json()
    appointment = client.post("/api/v1/appointments", headers=manager, json={
        "patient_id": patient["id"], "professional_id": professional["id"],
        "scheduled_at": "2026-12-11T11:00:00",
    }).json()
    appointment_id = appointment["id"]
    checked = client.post(f"/api/v1/appointments/{appointment_id}/check-in", headers=manager)
    assert checked.status_code == 200
    started = client.post(f"/api/v1/appointments/{appointment_id}/start", headers=doctor)
    assert started.status_code == 200, started.text
    encounter_id = started.json()["encounter"]["id"]
    note = client.post(f"/api/v1/encounters/{encounter_id}/notes", headers=doctor, json={
        "note_type": "anamnesis", "content": "Relato clínico inicial",
    })
    assert note.status_code == 201, note.text
    history = client.get(f"/api/v1/patients/{patient['id']}/clinical-history", headers=doctor)
    assert history.status_code == 200
    assert history.json()["encounters"][0]["notes"][0]["content"] == "Relato clínico inicial"
    assert client.patch(
        f"/api/v1/encounters/{encounter_id}/notes", headers=doctor,
        json={"content": "alteração indevida"},
    ).status_code == 405

def test_prescription_alert_signing_and_immutability():
    tenant, manager = setup_tenant("Prescription Clinic")
    doctor = register_doctor(tenant, "prescription.doctor@example.com")
    patient = client.post("/api/v1/patients", headers=manager, json={"name": "Patient Rx"}).json()
    doctor_id = client.get("/api/v1/auth/me", headers=doctor).json()["id"]
    professional = client.post("/api/v1/professionals", headers=manager, json={
        "user_id": doctor_id, "name": "Prescriber", "kind": "medico",
    }).json()
    allergy = client.post(f"/api/v1/patients/{patient['id']}/allergies", headers=doctor, json={
        "substance": "substance-x", "severity": "severe",
    })
    assert allergy.status_code == 201, allergy.text
    created = client.post("/api/v1/prescriptions", headers=doctor, json={
        "patient_id": patient["id"], "professional_id": professional["id"],
        "prescription_type": "special",
        "items": [{
            "medication": "Product test", "active_ingredient": "substance-x",
            "dosage": "1 unit", "route": "oral", "frequency": "daily",
        }],
    })
    assert created.status_code == 201, created.text
    prescription_id = created.json()["prescription"]["id"]
    alert = created.json()["safety_alerts"][0]
    assert alert["type"] == "allergy"
    assert alert["severity"] == "critical"
    persisted = client.get(f"/api/v1/prescriptions/{prescription_id}", headers=doctor)
    assert persisted.status_code == 200, persisted.text
    assert persisted.json()["safety_alerts"][0]["acknowledged"] is False
    blocked_sign = client.post(
        f"/api/v1/prescriptions/{prescription_id}/sign", headers=doctor
    )
    assert blocked_sign.status_code == 409, blocked_sign.text
    assert client.post(
        f"/api/v1/prescriptions/{prescription_id}/safety-alerts/{alert['id']}/acknowledge",
        headers=doctor,
    ).status_code == 200
    signed = client.post(f"/api/v1/prescriptions/{prescription_id}/sign", headers=doctor)
    assert signed.status_code == 200, signed.text
    assert client.get(
        f"/api/v1/prescriptions/{prescription_id}/verify", headers=doctor
    ).json()["valid"] is True
    assert client.patch(
        f"/api/v1/prescriptions/{prescription_id}", headers=doctor,
        json={"instructions": "cannot edit"},
    ).status_code == 409
    assert client.post(
        f"/api/v1/prescriptions/{prescription_id}/send-whatsapp", headers=doctor
    ).status_code == 403


def register_user(tenant: int, email: str, role: str) -> dict:
    token = client.post("/api/v1/auth/register", json={
        "hospital_id": tenant, "name": "Test User", "email": email,
        "password": "senha12345", "role": role,
    })
    assert token.status_code == 201, token.text
    return {"Authorization": f"Bearer {token.json()['access_token']}"}


def register_doctor(tenant: int, email: str) -> dict:
    return register_user(tenant, email, "medico")


def test_lab_referral_is_visible_to_destination_tenant():
    clinic, manager = setup_tenant("Referring Unit")
    lab, lab_user = setup_tenant("Referral Laboratory", "tecnico_lab")
    doctor = register_doctor(clinic, "referral.doctor@example.com")
    patient = client.post("/api/v1/patients", headers=manager, json={"name": "Patient Referral"}).json()
    doctor_id = client.get("/api/v1/auth/me", headers=doctor).json()["id"]
    professional = client.post("/api/v1/professionals", headers=manager, json={
        "user_id": doctor_id, "name": "Referring Doctor", "kind": "medico",
    }).json()
    order = client.post("/api/v1/exam-orders", headers=doctor, json={
        "patient_id": patient["id"], "requesting_professional_id": professional["id"],
        "destination_hospital_id": lab, "items": ["Test exam"], "priority": "urgent",
    })
    assert order.status_code == 201, order.text
    received = client.get("/api/v1/exam-orders", headers=lab_user).json()["items"]
    referral = next(item for item in received if item["id"] == order.json()["id"])
    assert referral["patient_context"]["name"] == "Patient Referral"
    assert "clinical_justification" not in referral
    skipped = client.patch(
        f"/api/v1/exam-orders/{order.json()['id']}/status?status=completed", headers=lab_user
    )
    assert skipped.status_code == 409
    accepted = client.patch(
        f"/api/v1/exam-orders/{order.json()['id']}/status?status=accepted", headers=lab_user
    )
    assert accepted.status_code == 200, accepted.text
    collected = client.patch(
        f"/api/v1/exam-orders/{order.json()['id']}/status?status=collected", headers=lab_user
    )
    assert collected.status_code == 200, collected.text
    completed = client.patch(
        f"/api/v1/exam-orders/{order.json()['id']}/status?status=completed", headers=lab_user
    )
    assert completed.status_code == 200, completed.text



def test_admin_cannot_create_or_sign_prescription():
    tenant, manager = setup_tenant("No Admin Prescribing")
    admin = register_user(tenant, "clinical.admin@example.com", "admin")
    admin_id = client.get("/api/v1/auth/me", headers=admin).json()["id"]
    patient = client.post("/api/v1/patients", headers=manager, json={"name": "Patient"}).json()
    professional = client.post("/api/v1/professionals", headers=manager, json={
        "user_id": admin_id, "name": "Admin as clinician", "kind": "medico",
    }).json()
    response = client.post("/api/v1/prescriptions", headers=admin, json={
        "patient_id": patient["id"], "professional_id": professional["id"],
        "items": [{"medication": "Medication", "dosage": "1", "route": "oral", "frequency": "daily"}],
    })
    assert response.status_code == 403


def test_allergy_records_are_not_visible_to_manager():
    tenant, manager = setup_tenant("Restricted Allergy Access")
    doctor = register_doctor(tenant, "allergy.doctor@example.com")
    patient = client.post("/api/v1/patients", headers=manager, json={"name": "Patient Allergy"}).json()
    created = client.post(f"/api/v1/patients/{patient['id']}/allergies", headers=doctor, json={
        "substance": "substance-y", "severity": "moderate",
    })
    assert created.status_code == 201, created.text
    assert client.get(f"/api/v1/patients/{patient['id']}/allergies", headers=manager).status_code == 403
    assert client.get(f"/api/v1/patients/{patient['id']}/allergies", headers=doctor).status_code == 200


def test_whatsapp_notification_is_enqueued_durably_without_phone_in_event(monkeypatch):
    tenant, manager = setup_tenant("Durable WhatsApp")
    doctor = register_doctor(tenant, "whatsapp.doctor@example.com")
    doctor_id = client.get("/api/v1/auth/me", headers=doctor).json()["id"]
    patient = client.post("/api/v1/patients", headers=manager, json={
        "name": "Patient WhatsApp", "phone": "+5511999999999",
    }).json()
    professional = client.post("/api/v1/professionals", headers=manager, json={
        "user_id": doctor_id, "name": "Prescriber", "kind": "medico",
    }).json()
    prescription = client.post("/api/v1/prescriptions", headers=doctor, json={
        "patient_id": patient["id"], "professional_id": professional["id"],
        "items": [{"medication": "Medication", "dosage": "1", "route": "oral", "frequency": "daily"}],
    })
    assert prescription.status_code == 201, prescription.text
    prescription_id = prescription.json()["prescription"]["id"]
    signed = client.post(f"/api/v1/prescriptions/{prescription_id}/sign", headers=doctor)
    assert signed.status_code == 200, signed.text
    consent = client.put(
        f"/api/v1/patients/{patient['id']}/communication-consent/whatsapp",
        headers=manager, json={"granted": True},
    )
    assert consent.status_code == 200, consent.text
    monkeypatch.setattr(settings, "whatsapp_access_token", SecretStr("test-token"))
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "123456789")
    queued = client.post(f"/api/v1/prescriptions/{prescription_id}/send-whatsapp", headers=doctor)
    assert queued.status_code == 202, queued.text
    with SessionLocal() as db:
        event = db.query(IntegrationEvent).filter_by(
            hospital_id=tenant, event_type="clinical.whatsapp.notification"
        ).order_by(IntegrationEvent.id.desc()).first()
        assert event is not None
        assert set(event.payload) == {"delivery_id"}


def test_cpf_validation_rejects_invalid_values():
    _tenant, headers = setup_tenant("CPF Validation")
    for cpf in ("12345", "529.982.247-24"):
        response = client.post("/api/v1/patients", headers=headers, json={"name": "CPF Test", "cpf": cpf})
        assert response.status_code == 422
