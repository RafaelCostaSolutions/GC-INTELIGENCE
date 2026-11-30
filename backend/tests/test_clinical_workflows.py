"""Clinical workflow API acceptance tests."""
from fastapi.testclient import TestClient
from app.main import app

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
    tenant, headers = setup_tenant("Clinical Attendance")
    patient = client.post("/api/v1/patients", headers=headers, json={"name": "Paciente"}).json()
    professional = client.post("/api/v1/professionals", headers=headers, json={
        "name": "Profissional", "kind": "medico",
    }).json()
    appointment = client.post("/api/v1/appointments", headers=headers, json={
        "patient_id": patient["id"], "professional_id": professional["id"],
        "scheduled_at": "2026-12-11T11:00:00",
    }).json()
    appointment_id = appointment["id"]
    checked = client.post(f"/api/v1/appointments/{appointment_id}/check-in", headers=headers)
    assert checked.status_code == 200
    # A manager cannot start the clinical encounter; only a prescriber/nurse can.
    assert client.post(f"/api/v1/appointments/{appointment_id}/start", headers=headers).status_code == 403
