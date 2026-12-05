from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def create_tenant(name: str) -> int:
    response = client.post("/api/v1/hospitals", json={"name": f"{name}-{uuid4().hex[:8]}"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def create_user(hospital_id: int, role: str = "gestor") -> dict:
    suffix = uuid4().hex
    response = client.post(
        "/api/v1/auth/register",
        json={
            "hospital_id": hospital_id,
            "name": f"User {suffix[:6]}",
            "email": f"{suffix}@gc-test.local",
            "password": "senha12345",
            "role": role,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return {
        "headers": {"Authorization": f"Bearer {body['access_token']}"},
        "user": body["user"],
    }


def test_preferences_and_alert_states_are_user_and_tenant_scoped():
    tenant_a = create_tenant("Workspace A")
    tenant_b = create_tenant("Workspace B")
    user_a1 = create_user(tenant_a)
    user_a2 = create_user(tenant_a)
    user_b = create_user(tenant_b)

    response = client.put(
        "/api/v1/me/preferences/profile",
        headers=user_a1["headers"],
        json={"value": {"historySaving": False}},
    )
    assert response.status_code == 200
    assert response.json()["value"] == {"historySaving": False}
    assert client.get("/api/v1/me/preferences/profile", headers=user_a2["headers"]).json()["value"] == {}
    assert client.get("/api/v1/me/preferences/profile", headers=user_b["headers"]).json()["value"] == {}

    response = client.put(
        "/api/v1/alerts/states/alert-1",
        headers=user_a1["headers"],
        json={"status": "read"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "read"
    assert client.get("/api/v1/alerts/states", headers=user_a2["headers"]).json() == []
    assert client.get("/api/v1/alerts/states", headers=user_b["headers"]).json() == []


def test_workforce_records_are_idempotent_and_tenant_scoped():
    tenant_a = create_tenant("Workforce A")
    tenant_b = create_tenant("Workforce B")
    user_a = create_user(tenant_a)
    user_b = create_user(tenant_b)
    payload = {"data": {"id": "staff-1", "name": "Profissional A"}}

    first = client.post(
        "/api/v1/workforce/records",
        headers=user_a["headers"],
        json={"kind": "profissional", "external_id": "staff-1", "payload": payload},
    )
    assert first.status_code == 200, first.text
    record_id = first.json()["id"]

    second_payload = {"data": {"id": "staff-1", "name": "Profissional A atualizado"}}
    second = client.post(
        "/api/v1/workforce/records",
        headers=user_a["headers"],
        json={"kind": "profissional", "external_id": "staff-1", "payload": second_payload},
    )
    assert second.status_code == 200
    assert second.json()["id"] == record_id
    assert second.json()["payload"] == second_payload

    listed_a = client.get("/api/v1/workforce/records", headers=user_a["headers"])
    listed_b = client.get("/api/v1/workforce/records", headers=user_b["headers"])
    assert listed_a.status_code == 200 and len(listed_a.json()) == 1
    assert listed_b.status_code == 200 and listed_b.json() == []


def test_workforce_requires_management_permission():
    tenant = create_tenant("Workforce RBAC")
    physician = create_user(tenant, role="medico")
    response = client.get("/api/v1/workforce/records", headers=physician["headers"])
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_patient_clinical_extension_is_persisted_and_tenant_scoped():
    tenant_a = create_tenant("Patient A")
    tenant_b = create_tenant("Patient B")
    user_a = create_user(tenant_a)
    user_b = create_user(tenant_b)
    clinical_data = {
        "complexity": "Alta",
        "allergies": ["penicilina"],
        "meds": ["medicação de exemplo"],
        "history": [{"date": "2026-12-01", "type": "consulta"}],
    }

    created = client.post(
        "/api/v1/patients",
        headers=user_a["headers"],
        json={
            "name": "Paciente de teste",
            "birth_date": "1990-01-01",
            "clinical_data": clinical_data,
        },
    )
    assert created.status_code == 201, created.text
    patient = created.json()
    assert patient["clinical_data"] == clinical_data

    fetched = client.get(f"/api/v1/patients/{patient['id']}", headers=user_a["headers"])
    assert fetched.status_code == 200
    assert fetched.json()["clinical_data"] == clinical_data
    assert client.get(f"/api/v1/patients/{patient['id']}", headers=user_b["headers"]).status_code == 404
