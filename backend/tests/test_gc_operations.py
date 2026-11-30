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
    headers = _manager(hospital, "ops@operations.test")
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
    ha = _manager(a, "a@operations.test")
    hb = _manager(b, "b@operations.test")
    created = client.post("/api/v1/equipment", headers=ha, json={
        "asset_tag": "A-01", "name": "Autoclave", "category": "esterilização",
    })
    assert created.status_code == 201
    equipment_id = created.json()["id"]
    assert client.get(f"/api/v1/equipment/{equipment_id}", headers=hb).status_code == 404
    assert client.get("/api/v1/equipment", headers=hb).json()["items"] == []
