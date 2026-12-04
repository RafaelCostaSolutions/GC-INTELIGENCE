"""Acceptance tests for BE-32..BE-60 clinic and laboratory extensions."""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def tenant_user(name: str):
    hospital = client.post("/api/v1/hospitals", json={"name": name}).json()["id"]
    registered = client.post("/api/v1/auth/register", json={
        "hospital_id": hospital,
        "name": "Gestor de Teste",
        "email": f"{name.lower().replace(' ', '')}@example.com",
        "password": "senha12345",
        "role": "gestor",
    })
    assert registered.status_code == 201, registered.text
    return hospital, {"Authorization": f"Bearer {registered.json()['access_token']}"}


def test_therapeutic_goal_and_vaccination_are_tenant_scoped():
    _, headers = tenant_user("Extension Clinic Goals")
    patient = client.post("/api/v1/patients", headers=headers, json={"name": "Paciente Meta"}).json()

    goal = client.post("/api/v1/clinic/therapeutic-goals", headers=headers, json={
        "patient_id": patient["id"], "title": "Controle pressórico",
        "metric": "mmHg", "target_value": "120", "current_value": "145",
    })
    assert goal.status_code == 201, goal.text
    assert goal.json()["patient_id"] == patient["id"]

    vaccination = client.post("/api/v1/clinic/vaccinations", headers=headers, json={
        "patient_id": patient["id"], "vaccine": "Influenza", "dose": "anual",
        "administered_at": "2026-12-01",
    })
    assert vaccination.status_code == 201, vaccination.text
    listed = client.get(f"/api/v1/clinic/vaccinations?patient_id={patient['id']}", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1


def test_failed_quality_control_blocks_inventory_lot():
    _, headers = tenant_user("Extension Clinic Inventory")
    item = client.post("/api/v1/inventory/items", headers=headers, json={
        "sku": "REAG-01", "name": "Reagente de teste", "category": "lab_reagent",
        "unit": "mL", "lot": "LOTE-QC-01", "opening_quantity": "20",
        "minimum_quantity": "2", "unit_cost": "1.50",
    })
    assert item.status_code == 201, item.text

    qc = client.post("/api/v1/lab/quality-controls", headers=headers, json={
        "reagent_lot": "LOTE-QC-01", "control_name": "Controle nível 1",
        "measured_value": "15", "lower_limit": "0", "upper_limit": "10",
    })
    assert qc.status_code == 201, qc.text
    assert qc.json()["blocked"] is True

    movement = client.post("/api/v1/inventory/movements", headers=headers, json={
        "item_id": item.json()["id"], "movement_type": "out", "quantity": "1",
        "reference_type": "manual",
    })
    assert movement.status_code == 409
    assert movement.json()["code"] == "LOT_BLOCKED"


def test_ai_clinic_mode_is_explainable_and_never_executes_actions():
    _, headers = tenant_user("Extension Clinic AI")
    response = client.post("/api/v1/ai/clinica/suggest", headers=headers)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["mode"] == "rule_based_assistance"
    assert payload["automatic_actions_executed"] is False
    assert "uncertainty" in payload
