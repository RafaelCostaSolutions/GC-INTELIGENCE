"""Contract, workflow and tenant-isolation tests for GC operational modules."""
from fastapi.testclient import TestClient

from app.main import app
from app.modules.operations_models import Equipment, OperationalAlert, PreventiveMaintenance

client = TestClient(app)


def _institution(name: str) -> int:
    return client.post("/api/v1/hospitals", json={"name": name}).json()["id"]


def _manager(hospital_id: int, email: str) -> dict:
    response = client.post("/api/v1/auth/register", json={
        "hospital_id": hospital_id, "name": "Gestor", "email": email,
        "password": "senha12345", "role": "gestor",
    })
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_operations_models_are_tenant_scoped():
    for model in (Equipment, PreventiveMaintenance, OperationalAlert):
        assert "hospital_id" in model.__table__.columns
        assert model.__table__.columns["hospital_id"].nullable is False


def test_equipment_maintenance_alerts_and_indicators_flow():
    hospital = _institution("GC Operations")
    headers = _manager(hospital, "ops@example.com")
    equipment = client.post("/api/v1/equipment", headers=headers, json={
        "asset_tag": "PAT-001", "name": "Monitor multiparamétrico",
        "category": "monitor", "criticality": "high",
    })
    assert equipment.status_code == 201, equipment.text
    equipment_id = equipment.json()["id"]

    maintenance = client.post("/api/v1/maintenance", headers=headers, json={
        "equipment_id": equipment_id, "title": "Revisão semestral",
        "scheduled_for": "2026-12-15",
    })
    assert maintenance.status_code == 201, maintenance.text

    alert = client.post("/api/v1/alerts", headers=headers, json={
        "category": "equipment", "severity": "critical",
        "title": "Equipamento indisponível", "message": "Monitor em falha",
    })
    assert alert.status_code == 201, alert.text
    alert_id = alert.json()["id"]

    acknowledged = client.post(f"/api/v1/alerts/{alert_id}/acknowledge", headers=headers)
    assert acknowledged.status_code == 200
    assert acknowledged.json()["status"] == "acknowledged"

    indicators = client.get("/api/v1/indicators/summary", headers=headers)
    assert indicators.status_code == 200, indicators.text
    assert indicators.json()["equipment"]["active_total"] == 1
    assert indicators.json()["alerts"]["open"] == 0


def test_operations_are_isolated_by_tenant():
    a, b = _institution("Operations A"), _institution("Operations B")
    ha = _manager(a, "a@example.com")
    hb = _manager(b, "b@example.com")
    created = client.post("/api/v1/equipment", headers=ha, json={
        "asset_tag": "A-01", "name": "Autoclave", "category": "esterilização",
    })
    assert created.status_code == 201
    equipment_id = created.json()["id"]
    assert client.get(f"/api/v1/equipment/{equipment_id}", headers=hb).status_code == 404
    assert client.get("/api/v1/equipment", headers=hb).json()["items"] == []


def test_maintenance_completion_timestamp_tracks_terminal_state():
    hospital = _institution("Maintenance lifecycle")
    headers = _manager(hospital, "maintenance-lifecycle@example.com")
    equipment = client.post("/api/v1/equipment", headers=headers, json={
        "asset_tag": "ML-01", "name": "Bomba de infusão", "category": "infusion",
    })
    assert equipment.status_code == 201, equipment.text

    created = client.post("/api/v1/maintenance", headers=headers, json={
        "equipment_id": equipment.json()["id"],
        "title": "Calibração", "scheduled_for": "2026-12-20",
    })
    assert created.status_code == 201, created.text
    maintenance_id = created.json()["id"]

    completed = client.patch(f"/api/v1/maintenance/{maintenance_id}", headers=headers,
                             json={"status": "completed"})
    assert completed.status_code == 200, completed.text
    assert completed.json()["completed_at"] is not None

    reopened = client.patch(f"/api/v1/maintenance/{maintenance_id}", headers=headers,
                            json={"status": "in_progress"})
    assert reopened.status_code == 409

    # Repetir a conclusão não altera o timestamp original.
    completed_again = client.patch(f"/api/v1/maintenance/{maintenance_id}", headers=headers,
                                   json={"status": "completed"})
    assert completed_again.status_code == 200
    assert completed_again.json()["completed_at"] == completed.json()["completed_at"]


def test_alert_lifecycle_rejects_duplicate_acknowledgement_and_resolution():
    hospital = _institution("Alert lifecycle")
    headers = _manager(hospital, "alert-lifecycle@example.com")
    created = client.post("/api/v1/alerts", headers=headers, json={
        "category": "equipment", "severity": "warning",
        "title": "Inspeção necessária", "message": "Verificar equipamento",
    })
    assert created.status_code == 201, created.text
    alert_id = created.json()["id"]

    acknowledged = client.post(f"/api/v1/alerts/{alert_id}/acknowledge", headers=headers)
    assert acknowledged.status_code == 200, acknowledged.text
    repeated_ack = client.post(f"/api/v1/alerts/{alert_id}/acknowledge", headers=headers)
    assert repeated_ack.status_code == 409

    resolved = client.post(f"/api/v1/alerts/{alert_id}/resolve", headers=headers)
    assert resolved.status_code == 200, resolved.text
    repeated_resolve = client.post(f"/api/v1/alerts/{alert_id}/resolve", headers=headers)
    assert repeated_resolve.status_code == 409


def test_maintenance_cannot_reference_equipment_from_another_tenant():
    hospital_a, hospital_b = _institution("Maintenance tenant A"), _institution("Maintenance tenant B")
    headers_a = _manager(hospital_a, "maintenance-a@example.com")
    headers_b = _manager(hospital_b, "maintenance-b@example.com")
    equipment = client.post("/api/v1/equipment", headers=headers_a, json={
        "asset_tag": "TENANT-A-01", "name": "Autoclave", "category": "sterilization",
    })
    assert equipment.status_code == 201, equipment.text

    response = client.post("/api/v1/maintenance", headers=headers_b, json={
        "equipment_id": equipment.json()["id"],
        "title": "Manutenção indevida", "scheduled_for": "2026-12-20",
    })
    assert response.status_code == 404
