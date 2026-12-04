from decimal import Decimal

from app.modules.intelligence_reporting import _scenario, _score


def test_scenario_simulation_does_not_mutate_operational_data() -> None:
    result = _scenario(
        100, Decimal("150"), Decimal("40"), Decimal("5000"), Decimal("2000"),
        Decimal("10"), Decimal("5"),
    )
    assert result["monthly_volume"] == 110
    assert result["revenue"] == 16500
    assert result["variable_cost"] == 6600
    assert result["fixed_cost"] == 7250
    assert result["margin"] == 2650


def test_efficiency_score_renormalizes_available_components() -> None:
    result = _score({
        "appointment_attendance": 80.0,
        "lab_completion": 100.0,
        "equipment_availability": None,
        "financial_margin": None,
    })
    assert result["score"] == 89
    assert result["coverage"] == 65


def test_efficiency_score_is_unknown_when_no_source_data_exists() -> None:
    result = _score({
        "appointment_attendance": None,
        "lab_completion": None,
        "equipment_availability": None,
        "financial_margin": None,
    })
    assert result["score"] is None
    assert result["coverage"] == 0
