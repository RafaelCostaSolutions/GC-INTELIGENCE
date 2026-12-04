# mypy: disable-error-code="no-untyped-def, var-annotated, arg-type, assignment, attr-defined, union-attr, call-overload"
"""Tenant-scoped intelligence, operational analytics and management reporting (BE-61..BE-67).

Clinical assistance is deliberately source-grounded and non-autonomous. Forecasts in
this module are transparent baselines, not validated ML predictions.
"""
from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.legacy.auth.deps import current_hospital
from app.legacy.auth.rbac import Role, require_roles
from app.legacy.errors import ApiError, not_found
from app.legacy.infra.sqlalchemy.models.models import Patient, User
from app.modules.audit import record_audit
from app.modules.clinical_models import Appointment, ClinicalNote, Encounter, PatientAllergy
from app.modules.clinic_lab_extensions_models import (
    ClinicReceivable, InventoryItem, LabFinanceEntry, LabResultRecord, QualityControlRun,
)
from app.modules.lab_models import LabOrder
from app.modules.models import FinanceTransaction
from app.modules.operations_models import Equipment, OperationalAlert, PreventiveMaintenance

router = APIRouter(tags=["intelligence-reporting"])
MANAGERS = (Role.ADMIN.value, Role.GESTOR.value)
CLINICAL = MANAGERS + (Role.MEDICO.value, Role.ENFERMEIRO.value)
LAB_ROLES = MANAGERS + (Role.TECNICO_LAB.value,)


def _audit(db: Session, tenant: int, user: User, request: Request, action: str, resource: str, rid: str | int, data: dict) -> None:
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action=action,
                 resource_type=resource, resource_id=rid, after_data=data, request=request)


def _bounds(start: date, end: date) -> tuple[datetime, datetime]:
    if end < start:
        raise ApiError(422, "INVALID_PERIOD", "Período inválido")
    return (
        datetime.combine(start, datetime.min.time(), tzinfo=UTC),
        datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=UTC),
    )


def _score(components: dict[str, float | None]) -> dict[str, object]:
    weights = {"appointment_attendance": 0.35, "lab_completion": 0.30,
               "equipment_availability": 0.20, "financial_margin": 0.15}
    available = [(weights[key], value) for key, value in components.items() if value is not None]
    if not available:
        return {"score": None, "coverage": 0, "components": components, "weights": weights}
    total_weight = sum(weight for weight, _ in available)
    score = round(sum(weight * float(value) for weight, value in available) / total_weight)
    return {"score": max(0, min(100, score)), "coverage": round(total_weight * 100),
            "components": components, "weights": weights,
            "formula": "média ponderada dos componentes disponíveis; pesos renormalizados quando não há dados"}


def _scenario(monthly_volume: int, avg_ticket: Decimal, variable_cost_rate: Decimal,
              professional_cost: Decimal, equipment_cost: Decimal, volume_delta_pct: Decimal,
              hours_delta_pct: Decimal) -> dict[str, float]:
    volume = Decimal(monthly_volume) * (Decimal("1") + volume_delta_pct / Decimal("100"))
    revenue = volume * avg_ticket
    variable_cost = revenue * variable_cost_rate / Decimal("100")
    fixed_cost = professional_cost * (Decimal("1") + hours_delta_pct / Decimal("100")) + equipment_cost
    total_cost = variable_cost + fixed_cost
    margin = revenue - total_cost
    return {"monthly_volume": float(volume), "revenue": float(revenue),
            "variable_cost": float(variable_cost), "fixed_cost": float(fixed_cost),
            "total_cost": float(total_cost), "margin": float(margin),
            "margin_rate_pct": float((margin / revenue * 100) if revenue else Decimal("0"))}


class ScenarioInput(BaseModel):
    monthly_volume: int = Field(ge=0, le=10_000_000)
    average_ticket: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    variable_cost_rate_pct: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    professional_monthly_cost: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    equipment_monthly_cost: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    volume_change_pct: Decimal = Field(default=Decimal("0"), ge=-100, le=500, max_digits=6, decimal_places=2)
    hours_change_pct: Decimal = Field(default=Decimal("0"), ge=-100, le=500, max_digits=6, decimal_places=2)
    label: str = Field(default="Cenário", min_length=1, max_length=80)


class AssistanceFeedback(BaseModel):
    action: Literal["accepted", "ignored"]
    suggestion_code: str = Field(min_length=1, max_length=80)


@router.post("/ai/laboratorio/suggest")
def laboratory_ai_suggestions(
    request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS, *LAB_ROLES)),
):
    low_stock = db.query(InventoryItem).filter(
        InventoryItem.hospital_id == tenant, InventoryItem.active.is_(True),
        InventoryItem.quantity <= InventoryItem.minimum_quantity,
    ).count()
    overdue_maintenance = db.query(PreventiveMaintenance).filter(
        PreventiveMaintenance.hospital_id == tenant,
        PreventiveMaintenance.status.in_(("scheduled", "in_progress")),
        PreventiveMaintenance.scheduled_for < date.today(),
    ).count()
    pending_orders = db.query(LabOrder).filter(
        LabOrder.hospital_id == tenant,
        LabOrder.status.in_(("requested", "scheduled", "collected", "received", "processing")),
    ).count()
    blocked_qc = db.query(QualityControlRun).filter_by(hospital_id=tenant, blocked=True).count()
    suggestions = []
    if low_stock:
        suggestions.append({"code": "LOW_STOCK", "category": "insumos",
            "evidence": {"items_below_minimum": low_stock}, "horizon": "imediato",
            "confidence": "high", "suggestion": "Revisar reposição de insumos e reagentes abaixo do mínimo."})
    if overdue_maintenance:
        suggestions.append({"code": "OVERDUE_MAINTENANCE", "category": "manutenção",
            "evidence": {"overdue_work_orders": overdue_maintenance}, "horizon": "imediato",
            "confidence": "high", "suggestion": "Reavaliar disponibilidade dos equipamentos com manutenção vencida."})
    if pending_orders:
        suggestions.append({"code": "LAB_BACKLOG", "category": "fila",
            "evidence": {"pending_orders": pending_orders}, "horizon": "24 horas",
            "confidence": "medium", "suggestion": "Revisar a distribuição da fila e a capacidade de processamento."})
    if blocked_qc:
        suggestions.append({"code": "QC_BLOCKED", "category": "qualidade",
            "evidence": {"blocked_quality_controls": blocked_qc}, "horizon": "imediato",
            "confidence": "high", "suggestion": "Manter lotes bloqueados até controle aprovado e revisão técnica."})
    _audit(db, tenant, user, request, "ai.lab.suggestions.generated", "ai_suggestion", "laboratorio",
           {"suggestion_count": len(suggestions)})
    db.commit()
    return {"mode": "explainable_rules", "generated_at": datetime.now(UTC),
            "suggestions": suggestions, "automatic_actions_executed": False,
            "limitations": "Regras operacionais; não são previsões de modelo treinado."}


@router.get("/ai/pre-consulta/{patient_id}")
def preconsultation_summary(
    patient_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL)),
):
    person = db.query(Patient).filter_by(id=patient_id, hospital_id=tenant, active=True).first()
    if person is None:
        raise not_found("Paciente")
    notes = db.query(ClinicalNote).filter_by(hospital_id=tenant).join(
        __import__("app.modules.clinical_models", fromlist=["Encounter"]).Encounter,
        ClinicalNote.encounter_id == __import__("app.modules.clinical_models", fromlist=["Encounter"]).Encounter.id,
    ).filter(
        __import__("app.modules.clinical_models", fromlist=["Encounter"]).Encounter.patient_id == patient_id,
    ).order_by(ClinicalNote.created_at.desc()).limit(5).all()
    allergies = db.query(PatientAllergy).filter_by(
        hospital_id=tenant, patient_id=patient_id, active=True,
    ).all()
    results = db.query(LabResultRecord).filter_by(
        hospital_id=tenant, patient_id=patient_id,
    ).order_by(LabResultRecord.released_at.desc()).limit(10).all()
    _audit(db, tenant, user, request, "ai.preconsultation.viewed", "patient", patient_id,
           {"clinical_note_count": len(notes), "allergy_count": len(allergies), "lab_result_count": len(results)})
    db.commit()
    sources = []
    if notes:
        sources.append({"type": "clinical_notes", "count": len(notes),
                        "latest_at": notes[0].created_at.isoformat() if notes[0].created_at else None})
    if allergies:
        sources.append({"type": "active_allergies", "count": len(allergies)})
    if results:
        sources.append({"type": "laboratory_results", "count": len(results),
                        "latest_at": results[0].released_at.isoformat() if results[0].released_at else None})
    return {
        "patient_id": patient_id, "generated_at": datetime.now(UTC),
        "summary": {
            "recent_clinical_notes": [{"type": n.note_type, "date": n.created_at, "content": n.content[:1500]} for n in notes],
            "active_allergies": [{"substance": a.substance, "reaction": a.reaction, "severity": a.severity} for a in allergies],
            "recent_lab_results": [{"analyte": r.analyte, "value": r.value, "unit": r.unit,
                                    "reference_range": r.reference_range, "critical": r.critical,
                                    "released_at": r.released_at} for r in results],
        },
        "sources": sources,
        "clinical_notice": "Resumo estruturado de dados existentes. Não é diagnóstico nem recomendação autônoma; valide no prontuário.",
        "professional_action_required": True,
    }


@router.post("/ai/pre-consulta/{patient_id}/feedback")
def preconsultation_feedback(
    patient_id: int, body: AssistanceFeedback, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL)),
):
    person = db.query(Patient).filter_by(id=patient_id, hospital_id=tenant, active=True).first()
    if person is None:
        raise not_found("Paciente")
    _audit(db, tenant, user, request, "ai.preconsultation.feedback", "patient", patient_id,
           {"action": body.action, "suggestion_code": body.suggestion_code})
    db.commit()
    return {"recorded": True, "action": body.action, "patient_id": patient_id}


@router.get("/ai/predictions")
def operational_predictions(
    request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    today = date.today()
    since = datetime.combine(today - timedelta(days=90), datetime.min.time(), tzinfo=UTC)
    appointments = db.query(Appointment).filter(
        Appointment.hospital_id == tenant, Appointment.scheduled_at >= since,
        Appointment.scheduled_at < datetime.now(UTC),
    ).all()
    completed_or_attended = sum(1 for a in appointments if a.status in ("completed", "checked_in", "in_progress"))
    no_shows = sum(1 for a in appointments if a.status == "no_show")
    eligible = completed_or_attended + no_shows
    no_show_rate = no_shows / eligible if eligible else None
    recent_start = datetime.combine(today - timedelta(days=30), datetime.min.time(), tzinfo=UTC)
    prior_start = recent_start - timedelta(days=30)
    recent_demand = db.query(LabOrder).filter(
        LabOrder.hospital_id == tenant, LabOrder.created_at >= recent_start,
        LabOrder.created_at < datetime.now(UTC),
    ).count()
    prior_demand = db.query(LabOrder).filter(
        LabOrder.hospital_id == tenant, LabOrder.created_at >= prior_start,
        LabOrder.created_at < recent_start,
    ).count()
    trend_pct = ((recent_demand - prior_demand) / prior_demand * 100) if prior_demand else None
    predictions = []
    if no_show_rate is not None:
        predictions.append({"type": "appointment_no_show_baseline", "probability": round(no_show_rate, 4),
            "horizon_days": 30, "sample_size": eligible,
            "factors": ["taxa histórica institucional de não comparecimento nos últimos 90 dias"],
            "method": "historical_rate_baseline"})
    if trend_pct is not None:
        predictions.append({"type": "laboratory_demand_trend", "change_pct": round(trend_pct, 2),
            "horizon_days": 30, "sample_size": recent_demand + prior_demand,
            "factors": ["comparação do volume de pedidos dos últimos 30 dias com os 30 dias anteriores"],
            "method": "period_over_period"})
    predictions.append({"type": "clinical_worsening", "status": "unavailable",
        "reason": "Não há modelo clínico validado nem desfecho longitudinal homologado para estimar agravamento."})
    _audit(db, tenant, user, request, "ai.operational_predictions.viewed", "prediction", "tenant",
           {"prediction_count": len(predictions), "appointment_sample_size": eligible})
    db.commit()
    return {"generated_at": datetime.now(UTC), "predictions": predictions,
            "model_quality": {"status": "baseline_only", "calibration": "not_measured",
                              "note": "Não existe modelo treinado; monitoramento de acurácia exige rótulos e validação histórica."}}


@router.post("/ai/scenarios/simulate")
def simulate_scenario(
    body: ScenarioInput, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    baseline = _scenario(body.monthly_volume, body.average_ticket, body.variable_cost_rate_pct,
                         body.professional_monthly_cost, body.equipment_monthly_cost,
                         Decimal("0"), Decimal("0"))
    proposed = _scenario(body.monthly_volume, body.average_ticket, body.variable_cost_rate_pct,
                         body.professional_monthly_cost, body.equipment_monthly_cost,
                         body.volume_change_pct, body.hours_change_pct)
    _audit(db, tenant, user, request, "ai.scenario.simulated", "financial_scenario", body.label,
           {"monthly_volume": body.monthly_volume, "volume_change_pct": str(body.volume_change_pct),
            "hours_change_pct": str(body.hours_change_pct)})
    db.commit()
    return {"label": body.label, "generated_at": datetime.now(UTC),
            "assumptions": body.model_dump(mode="json"),
            "baseline": baseline, "scenario": proposed,
            "delta": {key: round(proposed[key] - baseline[key], 2) for key in ("revenue", "total_cost", "margin")},
            "persisted_to_operational_ledger": False,
            "notice": "Simulação determinística com premissas informadas; não altera dados reais nem prevê resultados garantidos."}


@router.get("/management/efficiency")
def management_efficiency(
    date_from: date = Query(default_factory=lambda: date.today().replace(day=1)),
    date_to: date = Query(default_factory=date.today),
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    start, end = _bounds(date_from, date_to)
    appts = db.query(Appointment).filter(
        Appointment.hospital_id == tenant, Appointment.scheduled_at >= start,
        Appointment.scheduled_at < end,
    ).all()
    appointment_rate = (sum(a.status == "completed" for a in appts) / len(appts) * 100) if appts else None
    orders = db.query(LabOrder).filter(
        LabOrder.hospital_id == tenant, LabOrder.created_at >= start, LabOrder.created_at < end,
    ).all()
    lab_rate = (sum(o.status == "completed" for o in orders) / len(orders) * 100) if orders else None
    equipment = db.query(Equipment).filter_by(hospital_id=tenant, active=1).all()
    availability = (sum(e.status == "active" for e in equipment) / len(equipment) * 100) if equipment else None
    entries = db.query(LabFinanceEntry).filter(
        LabFinanceEntry.hospital_id == tenant, LabFinanceEntry.performed_on >= date_from,
        LabFinanceEntry.performed_on <= date_to,
    ).all()
    revenue = sum((Decimal(str(e.revenue)) for e in entries), Decimal("0"))
    cost = sum((Decimal(str(e.direct_cost)) for e in entries), Decimal("0"))
    margin_score = max(0.0, min(100.0, float((revenue - cost) / revenue * 100))) if revenue else None
    return {"period": {"from": date_from, "to": date_to},
            **_score({"appointment_attendance": appointment_rate, "lab_completion": lab_rate,
                      "equipment_availability": availability, "financial_margin": margin_score}),
            "sample_sizes": {"appointments": len(appts), "lab_orders": len(orders),
                             "equipment": len(equipment), "lab_finance_entries": len(entries)}}


@router.get("/management/monthly-summary")
def monthly_summary(
    year: int = Query(ge=2000, le=2200), month: int = Query(ge=1, le=12),
    request: Request = None, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    start_date = date(year, month, 1)
    end_date = date(year + (month == 12), 1 if month == 12 else month + 1, 1) - timedelta(days=1)
    start, end = _bounds(start_date, end_date)
    appointment_count = db.query(Appointment).filter(
        Appointment.hospital_id == tenant, Appointment.scheduled_at >= start,
        Appointment.scheduled_at < end,
    ).count()
    lab_orders = db.query(LabOrder).filter(
        LabOrder.hospital_id == tenant, LabOrder.created_at >= start, LabOrder.created_at < end,
    ).count()
    alerts = db.query(OperationalAlert).filter(
        OperationalAlert.hospital_id == tenant, OperationalAlert.created_at >= start,
        OperationalAlert.created_at < end,
    ).count()
    receivables = db.query(ClinicReceivable).filter(
        ClinicReceivable.hospital_id == tenant, ClinicReceivable.due_date >= start_date,
        ClinicReceivable.due_date <= end_date,
    ).all()
    overdue = sum((Decimal(str(r.amount)) for r in receivables if r.status == "pending" and r.due_date < date.today()), Decimal("0"))
    if request is not None:
        _audit(db, tenant, user, request, "management.monthly_summary.generated", "management_report",
               f"{year}-{month:02d}", {"appointment_count": appointment_count, "lab_orders": lab_orders})
        db.commit()
    return {"period": {"year": year, "month": month, "from": start_date, "to": end_date},
            "generated_at": datetime.now(UTC),
            "indicators": {"appointments": appointment_count, "lab_orders": lab_orders,
                           "operational_alerts": alerts, "overdue_receivables_amount": float(overdue)},
            "sources": ["appointments", "lab_orders", "operational_alerts", "clinic_receivables"]}


@router.get("/dashboards/sector")
def sector_dashboard(
    sector: Literal["clinic", "laboratory"], date_from: date, date_to: date,
    export: Literal["json", "csv", "xlsx", "pdf"] = "json",
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    start, end = _bounds(date_from, date_to)
    daily: dict[str, int] = {}
    heatmap: dict[str, int] = {}
    if sector == "clinic":
        rows = db.query(Appointment).filter(
            Appointment.hospital_id == tenant, Appointment.scheduled_at >= start,
            Appointment.scheduled_at < end,
        ).all()
        for row in rows:
            day = row.scheduled_at.date().isoformat()
            key = f"{row.scheduled_at.weekday()}-{row.scheduled_at.hour}"
            daily[day] = daily.get(day, 0) + 1
            heatmap[key] = heatmap.get(key, 0) + 1
        total = len(rows)
        statuses: dict[str, int] = {}
        for row in rows:
            statuses[row.status] = statuses.get(row.status, 0) + 1
    else:
        rows = db.query(LabOrder).filter(
            LabOrder.hospital_id == tenant, LabOrder.created_at >= start,
            LabOrder.created_at < end,
        ).all()
        for row in rows:
            day = row.created_at.date().isoformat()
            key = f"{row.created_at.weekday()}-{row.created_at.hour}"
            daily[day] = daily.get(day, 0) + 1
            heatmap[key] = heatmap.get(key, 0) + 1
        total = len(rows)
        statuses = {}
        for row in rows:
            statuses[row.status] = statuses.get(row.status, 0) + 1
    result = {"sector": sector, "period": {"from": date_from, "to": date_to},
              "total": total, "daily_trend": [{"date": k, "count": v} for k, v in sorted(daily.items())],
              "heatmap": [{"weekday": int(k.split("-")[0]), "hour": int(k.split("-")[1]), "count": v}
                          for k, v in sorted(heatmap.items())],
              "status_distribution": statuses, "aggregation": "counts_only_no_patient_identifiers"}
    if export == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["sector", "date", "count"])
        for row in result["daily_trend"]:
            writer.writerow([sector, row["date"], row["count"]])
        return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{sector}-dashboard.csv"'})
    if export == "xlsx":
        from openpyxl import Workbook
        workbook = Workbook()
        daily_sheet = workbook.active
        daily_sheet.title = "Tendência diária"
        daily_sheet.append(["Data", "Quantidade"])
        for row in result["daily_trend"]:
            daily_sheet.append([row["date"], row["count"]])
        heat_sheet = workbook.create_sheet("Mapa de calor")
        heat_sheet.append(["Dia da semana", "Hora", "Quantidade"])
        for row in result["heatmap"]:
            heat_sheet.append([row["weekday"], row["hour"], row["count"]])
        buffer = io.BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        return Response(buffer.getvalue(),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{sector}-dashboard.xlsx"'})
    if export == "pdf":
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=A4)
        pdf.drawString(48, 800, f"Dashboard setorial — {sector} — {date_from} a {date_to}")
        y = 770
        for row in result["daily_trend"]:
            pdf.drawString(55, y, f'{row["date"]}: {row["count"]}')
            y -= 16
            if y < 55:
                pdf.showPage()
                y = 800
        pdf.save()
        buffer.seek(0)
        return Response(buffer.getvalue(), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{sector}-dashboard.pdf"'})
    return result


@router.get("/reports/annual")
def annual_management_report(
    year: int = Query(ge=2000, le=2200), export: Literal["json", "csv", "pdf"] = "json",
    request: Request = None, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    first = date(year, 1, 1)
    last = date(year, 12, 31)
    start, end = _bounds(first, last)
    appointments = db.query(Appointment).filter(
        Appointment.hospital_id == tenant, Appointment.scheduled_at >= start,
        Appointment.scheduled_at < end,
    ).all()
    orders = db.query(LabOrder).filter(
        LabOrder.hospital_id == tenant, LabOrder.created_at >= start, LabOrder.created_at < end,
    ).all()
    finance = db.query(LabFinanceEntry).filter(
        LabFinanceEntry.hospital_id == tenant, LabFinanceEntry.performed_on >= first,
        LabFinanceEntry.performed_on <= last,
    ).all()
    alerts = db.query(OperationalAlert).filter(
        OperationalAlert.hospital_id == tenant, OperationalAlert.created_at >= start,
        OperationalAlert.created_at < end,
    ).count()
    revenue = sum((Decimal(str(x.revenue)) for x in finance), Decimal("0"))
    cost = sum((Decimal(str(x.direct_cost)) for x in finance), Decimal("0"))
    report = {"year": year, "generated_at": datetime.now(UTC),
        "period": {"from": first, "to": last},
        "clinic": {"appointments": len(appointments),
                   "completed": sum(x.status == "completed" for x in appointments),
                   "no_shows": sum(x.status == "no_show" for x in appointments)},
        "laboratory": {"orders": len(orders), "completed": sum(x.status == "completed" for x in orders)},
        "financial": {"lab_revenue": float(revenue), "lab_direct_cost": float(cost),
                      "lab_margin": float(revenue - cost)},
        "operations": {"alerts": alerts},
        "sources": ["appointments", "lab_orders", "lab_finance_entries", "operational_alerts"],
        "limitations": ["Dados refletem apenas registros cadastrados no GC Intelligence.",
                        "Não substitui demonstrações contábeis nem relatório regulatório."]}
    if request is not None:
        _audit(db, tenant, user, request, "management.annual_report.generated", "management_report",
               str(year), {"export": export})
        db.commit()
    if export == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["section", "indicator", "value"])
        for section, values in report.items():
            if isinstance(values, dict):
                for key, value in values.items():
                    writer.writerow([section, key, value])
        return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="gestao-{year}.csv"'})
    if export == "pdf":
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=A4)
        pdf.setTitle(f"Relatório Anual de Gestão {year}")
        pdf.drawString(48, 800, f"GC Intelligence — Relatório Anual de Gestão {year}")
        y = 770
        for section, values in report.items():
            if isinstance(values, dict):
                pdf.drawString(48, y, section.upper())
                y -= 18
                for key, value in values.items():
                    pdf.drawString(60, y, f"{key}: {value}")
                    y -= 15
                    if y < 60:
                        pdf.showPage()
                        y = 800
        pdf.save()
        buffer.seek(0)
        return Response(buffer.getvalue(), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="gestao-{year}.pdf"'})
    return report
