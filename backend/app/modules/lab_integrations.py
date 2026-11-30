# mypy: disable-error-code="no-untyped-def,arg-type,assignment,union-attr,attr-defined"
# SQLAlchemy 1.x Column declarations in these legacy-compatible models are not Mapped-typed.
"""Tenant-scoped integration contracts for insurers and support laboratories.

External network calls are intentionally represented by persisted adapter workflows.
The default adapter is simulated/manual; no real insurer or laboratory is contacted.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.legacy.auth.deps import current_hospital
from app.legacy.auth.rbac import Role, require_roles
from app.legacy.errors import ApiError, not_found
from app.legacy.infra.sqlalchemy.models.models import User
from app.modules.audit import record_audit
from app.modules.lab_models import LabExam, LabOrder, LabPanel, LabPayer, LabSpecimen, LabSpecimenEvent, LabSupport
from app.modules.lab_integration_models import (
    LabAuthorizationCheck, LabDisposalApproval, LabExamVersion,
    LabIntegrationConfig, LabPanelPrice, LabSpecimenPolicy, LabSupportReferral,
)

router = APIRouter()
LAB_ROLES = tuple(role.value for role in Role)
MANAGERS = (Role.ADMIN.value, Role.GESTOR.value)


def audit(db: Session, tenant: int, user: User, request: Request, action: str, kind: str, rid: int, data: dict | None = None):
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action=action,
                 resource_type=kind, resource_id=rid, after_data=data, request=request)


class EligibilityCheck(BaseModel):
    status: Literal["pending", "authorized", "denied", "not_required"]
    provider_key: str = Field(default="manual", min_length=2, max_length=80)
    external_reference: str | None = Field(default=None, max_length=180)
    simulated: bool = True
    response_metadata: dict = Field(default_factory=dict)


class PanelPriceInput(BaseModel):
    payer_id: int
    panel_id: int
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    valid_from: date
    valid_until: date | None = None


class ReferralCreate(BaseModel):
    support_lab_id: int
    adapter_key: str = Field(default="manual", min_length=2, max_length=80)
    request_metadata: dict = Field(default_factory=dict)


class ReferralDispatch(BaseModel):
    external_reference: str | None = Field(default=None, max_length=180)


class ReferralResult(BaseModel):
    result_reference: str = Field(min_length=1, max_length=180)
    result_metadata: dict = Field(default_factory=dict)


class SpecimenPolicyInput(BaseModel):
    retention_hours: int = Field(ge=0, le=87600)
    disposal_requires_manager: bool = True


class DisposalApprovalInput(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def _contains_secret_key(value: object) -> bool:
    if isinstance(value, dict):
        for key, nested in value.items():
            normalized = str(key).lower().replace("-", "_")
            if any(term in normalized for term in ("password", "token", "secret", "api_key", "apikey", "private_key", "client_secret")):
                return True
            if _contains_secret_key(nested):
                return True
    elif isinstance(value, list):
        return any(_contains_secret_key(item) for item in value)
    return False


class IntegrationConfigInput(BaseModel):
    integration_type: Literal["insurer", "support_lab", "label_printer"]
    adapter_key: str = Field(min_length=2, max_length=80)
    enabled: bool = False
    secret_reference: str | None = Field(default=None, max_length=180)
    settings_json: dict = Field(default_factory=dict)


@router.post("/lab/panel-prices", status_code=201)
def create_panel_price(body: PanelPriceInput, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    valid_from = body.valid_from
    valid_until = body.valid_until
    if valid_until and valid_until < valid_from:
        raise ApiError(422, "VALIDATION_ERROR", "Vigência final anterior à inicial")
    payer = db.query(LabPayer).filter_by(id=body.payer_id, hospital_id=tenant, active=True).first()
    panel = db.query(LabPanel).filter_by(id=body.panel_id, hospital_id=tenant, active=True).first()
    if payer is None:
        raise not_found("Convênio")
    if panel is None:
        raise not_found("Pacote de exames")
    overlap = db.query(LabPanelPrice).filter(
        LabPanelPrice.hospital_id == tenant,
        LabPanelPrice.payer_id == body.payer_id,
        LabPanelPrice.panel_id == body.panel_id,
        LabPanelPrice.active.is_(True),
        LabPanelPrice.valid_from <= (valid_until or date.max),
        (LabPanelPrice.valid_until.is_(None)) | (LabPanelPrice.valid_until >= valid_from),
    ).first()
    if overlap:
        raise ApiError(409, "CONFLICT", "Já existe preço para este pacote com vigência sobreposta")
    row = LabPanelPrice(hospital_id=tenant, payer_id=body.payer_id, panel_id=body.panel_id,
                        price=body.price, valid_from=valid_from, valid_until=valid_until,
                        created_by=user.id)
    db.add(row)
    db.flush()
    audit(db, tenant, user, request, "lab.panel_price.created", "lab_panel_price", row.id,
          {"payer_id": body.payer_id, "panel_id": body.panel_id, "price": str(body.price)})
    db.commit()
    db.refresh(row)
    return row


@router.get("/lab/exams/{exam_id}/versions")
def exam_versions(exam_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    exam = db.query(LabExam).filter_by(id=exam_id, hospital_id=tenant).first()
    if exam is None:
        raise not_found("Exame")
    rows = db.query(LabExamVersion).filter_by(hospital_id=tenant, exam_id=exam_id).order_by(LabExamVersion.version.asc()).all()
    return {"current_version": exam.version, "history": rows}


@router.post("/lab/orders/{order_id}/authorization-checks", status_code=201)
def create_authorization_check(order_id: int, body: EligibilityCheck, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    order = db.query(LabOrder).filter_by(id=order_id, hospital_id=tenant).first()
    if order is None:
        raise not_found("Pedido de exame")
    if order.payer_id is None:
        raise ApiError(409, "PAYER_REQUIRED", "Pedido não possui convênio associado")
    if not body.simulated:
        failed = LabAuthorizationCheck(
            hospital_id=tenant, order_id=order.id, payer_id=order.payer_id,
            provider_key=body.provider_key, status="integration_unavailable",
            external_reference=body.external_reference, simulated=False,
            request_metadata={"order_id": order.id, "payer_id": order.payer_id},
            response_metadata={"error_code": "ADAPTER_NOT_CONFIGURED"},
            checked_by=user.id,
        )
        db.add(failed)
        db.flush()
        audit(db, tenant, user, request, "lab.authorization.integration_failed",
              "lab_authorization_check", failed.id,
              {"provider_key": body.provider_key, "error_code": "ADAPTER_NOT_CONFIGURED"})
        db.commit()
        raise ApiError(501, "ADAPTER_NOT_CONFIGURED", "Integração real com operadora ainda não está configurada")
    row = LabAuthorizationCheck(
        hospital_id=tenant, order_id=order.id, payer_id=order.payer_id,
        provider_key=body.provider_key, status=body.status,
        external_reference=body.external_reference, simulated=body.simulated,
        request_metadata={"order_id": order.id, "payer_id": order.payer_id},
        response_metadata=body.response_metadata, checked_by=user.id,
    )
    order.authorization_status = body.status
    order.authorization_reference = body.external_reference
    if body.status == "denied":
        order.status = "cancelled"
    db.add(row)
    db.flush()
    audit(db, tenant, user, request, "lab.authorization.checked", "lab_authorization_check", row.id,
          {"provider_key": body.provider_key, "simulated": body.simulated, "status": body.status})
    db.commit()
    db.refresh(row)
    return row


@router.get("/lab/orders/{order_id}/authorization-checks")
def list_authorization_checks(order_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    if db.query(LabOrder).filter_by(id=order_id, hospital_id=tenant).first() is None:
        raise not_found("Pedido de exame")
    return db.query(LabAuthorizationCheck).filter_by(hospital_id=tenant, order_id=order_id).order_by(LabAuthorizationCheck.checked_at.desc()).all()


@router.post("/lab/orders/{order_id}/support-referrals", status_code=201)
def create_support_referral(order_id: int, body: ReferralCreate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    order = db.query(LabOrder).filter_by(id=order_id, hospital_id=tenant).first()
    support = db.query(LabSupport).filter_by(id=body.support_lab_id, hospital_id=tenant, active=True).first()
    if order is None:
        raise not_found("Pedido de exame")
    if support is None:
        raise not_found("Laboratório de apoio")
    if order.status in ("completed", "cancelled"):
        raise ApiError(409, "INVALID_ORDER_STATE", "Pedido encerrado não pode ser enviado")
    row = LabSupportReferral(
        hospital_id=tenant, order_id=order.id, support_lab_id=support.id,
        adapter_key=body.adapter_key, request_metadata=body.request_metadata,
        created_by=user.id,
    )
    db.add(row)
    db.flush()
    audit(db, tenant, user, request, "lab.support_referral.created", "lab_support_referral", row.id,
          {"support_lab_id": support.id, "adapter_key": body.adapter_key})
    db.commit()
    db.refresh(row)
    return row


@router.post("/lab/support-referrals/{referral_id}/dispatch")
def dispatch_support_referral(referral_id: int, body: ReferralDispatch, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    row = db.query(LabSupportReferral).filter_by(id=referral_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Encaminhamento ao laboratório de apoio")
    if row.status != "prepared":
        raise ApiError(409, "INVALID_REFERRAL_STATE", "Encaminhamento já enviado ou encerrado")
    # Queue only: no external network call is performed by the built-in adapter.
    row.status = "queued"
    row.external_reference = body.external_reference
    order = db.query(LabOrder).filter_by(id=row.order_id, hospital_id=tenant).first()
    if order:
        order.status = "processing"
    audit(db, tenant, user, request, "lab.support_referral.dispatched", "lab_support_referral", row.id,
          {"adapter_key": row.adapter_key, "external_reference": body.external_reference})
    db.commit()
    db.refresh(row)
    return {"referral": row, "transmission": "queued_for_adapter", "external_call_performed": False}


@router.post("/lab/support-referrals/{referral_id}/confirm-dispatch")
def confirm_support_referral_dispatch(referral_id: int, body: ReferralDispatch, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    row = db.query(LabSupportReferral).filter_by(id=referral_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Encaminhamento ao laboratório de apoio")
    if row.status != "queued":
        raise ApiError(409, "INVALID_REFERRAL_STATE", "Encaminhamento não está na fila de envio")
    row.status = "sent"
    row.sent_at = datetime.now(UTC)
    row.external_reference = body.external_reference or row.external_reference
    audit(db, tenant, user, request, "lab.support_referral.sent", "lab_support_referral", row.id,
          {"adapter_key": row.adapter_key, "external_reference": row.external_reference})
    db.commit()
    db.refresh(row)
    return row


@router.get("/lab/orders/{order_id}/support-referrals")
def list_support_referrals(order_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    if db.query(LabOrder).filter_by(id=order_id, hospital_id=tenant).first() is None:
        raise not_found("Pedido de exame")
    return db.query(LabSupportReferral).filter_by(
        hospital_id=tenant, order_id=order_id
    ).order_by(LabSupportReferral.created_at.asc()).all()


@router.post("/lab/support-referrals/{referral_id}/result")
def receive_support_referral_result(referral_id: int, body: ReferralResult, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    row = db.query(LabSupportReferral).filter_by(id=referral_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Encaminhamento ao laboratório de apoio")
    if row.status != "sent":
        raise ApiError(409, "INVALID_REFERRAL_STATE", "Resultado só pode ser vinculado após confirmação do envio")
    row.status = "result_received"
    row.result_reference = body.result_reference
    row.result_metadata = body.result_metadata
    row.returned_at = datetime.now(UTC)
    order = db.query(LabOrder).filter_by(id=row.order_id, hospital_id=tenant).first()
    if order:
        order.status = "completed"
    audit(db, tenant, user, request, "lab.support_referral.result_received", "lab_support_referral", row.id,
          {"result_reference": body.result_reference})
    db.commit()
    db.refresh(row)
    return row


@router.put("/lab/specimen-policies/{specimen_type}")
def upsert_specimen_policy(specimen_type: str, body: SpecimenPolicyInput, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    row = db.query(LabSpecimenPolicy).filter_by(hospital_id=tenant, specimen_type=specimen_type).first()
    if row is None:
        row = LabSpecimenPolicy(hospital_id=tenant, specimen_type=specimen_type, updated_by=user.id)
        db.add(row)
    row.retention_hours = body.retention_hours
    row.disposal_requires_manager = body.disposal_requires_manager
    row.active = True
    row.updated_by = user.id
    db.flush()
    audit(db, tenant, user, request, "lab.specimen_policy.updated", "lab_specimen_policy", row.id,
          {"specimen_type": specimen_type, "retention_hours": body.retention_hours,
           "disposal_requires_manager": body.disposal_requires_manager})
    db.commit()
    db.refresh(row)
    return row


@router.get("/lab/specimen-policies")
def list_specimen_policies(tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    return db.query(LabSpecimenPolicy).filter_by(hospital_id=tenant, active=True).order_by(LabSpecimenPolicy.specimen_type).all()


@router.post("/lab/specimens/{specimen_id}/disposal-approval", status_code=201)
def approve_specimen_disposal(specimen_id: int, body: DisposalApprovalInput, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    specimen = db.query(LabSpecimen).filter_by(id=specimen_id, hospital_id=tenant).first()
    if specimen is None:
        raise not_found("Amostra")
    if specimen.status == "disposed":
        raise ApiError(409, "ALREADY_DISPOSED", "Amostra já descartada")
    existing = db.query(LabDisposalApproval).filter_by(hospital_id=tenant, specimen_id=specimen.id).first()
    if existing:
        raise ApiError(409, "DISPOSAL_ALREADY_APPROVED", "Descarte já autorizado")
    approval = LabDisposalApproval(hospital_id=tenant, specimen_id=specimen.id,
                                   authorized_by=user.id, reason=body.reason)
    db.add(approval)
    db.flush()
    audit(db, tenant, user, request, "lab.specimen.disposal_approved", "lab_disposal_approval",
          approval.id, {"specimen_id": specimen.id, "reason": body.reason})
    db.commit()
    db.refresh(approval)
    return approval


@router.post("/lab/specimens/{specimen_id}/controlled-disposal")
def controlled_disposal(specimen_id: int, body: DisposalApprovalInput, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    specimen = db.query(LabSpecimen).filter_by(id=specimen_id, hospital_id=tenant).first()
    if specimen is None:
        raise not_found("Amostra")
    if specimen.status == "disposed":
        raise ApiError(409, "ALREADY_DISPOSED", "Amostra já descartada")
    policy = db.query(LabSpecimenPolicy).filter_by(hospital_id=tenant, specimen_type=specimen.specimen_type, active=True).first()
    retention_hours = policy.retention_hours if policy else 24
    retained_from = specimen.received_at or specimen.collected_at
    if retained_from.tzinfo is None:
        retained_from = retained_from.replace(tzinfo=UTC)
    earliest = retained_from + timedelta(hours=retention_hours)
    now = datetime.now(UTC)
    if now < earliest:
        raise ApiError(409, "RETENTION_PERIOD_ACTIVE", f"Retenção mínima de {retention_hours} horas ainda não cumprida")
    if policy is None or policy.disposal_requires_manager:
        approval = db.query(LabDisposalApproval).filter_by(hospital_id=tenant, specimen_id=specimen.id).first()
        if approval is None:
            approval = LabDisposalApproval(hospital_id=tenant, specimen_id=specimen.id,
                                           authorized_by=user.id, reason=body.reason)
            db.add(approval)
            db.flush()
    specimen.status = "disposed"
    specimen.disposed_at = now
    event = LabSpecimenEvent(hospital_id=tenant, specimen_id=specimen.id,
                             event_type="disposed", from_location=specimen.location,
                             to_location=specimen.location, reason=body.reason,
                             metadata_json={"retention_hours": retention_hours},
                             actor_user_id=user.id)
    db.add(event)
    audit(db, tenant, user, request, "lab.specimen.controlled_disposal", "lab_specimen", specimen.id,
          {"retention_hours": retention_hours, "approval_id": getattr(locals().get("approval"), "id", None)})
    db.commit()
    db.refresh(specimen)
    return specimen


@router.put("/lab/integrations/config")
def configure_lab_integration(body: IntegrationConfigInput, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    if _contains_secret_key(body.settings_json):
        raise ApiError(422, "SECRET_REFERENCE_REQUIRED", "Credenciais devem ser armazenadas em cofre e referenciadas por secret_reference")
    if body.enabled:
        raise ApiError(501, "ADAPTER_NOT_CONFIGURED", "O adaptador ainda não executa comunicação externa; mantenha a integração desabilitada")
    row = db.query(LabIntegrationConfig).filter_by(hospital_id=tenant, integration_type=body.integration_type).first()
    if row is None:
        row = LabIntegrationConfig(hospital_id=tenant, integration_type=body.integration_type,
                                   adapter_key=body.adapter_key, created_by=user.id)
        db.add(row)
    row.adapter_key = body.adapter_key
    row.enabled = body.enabled
    row.secret_reference = body.secret_reference
    row.settings_json = body.settings_json
    audit(db, tenant, user, request, "lab.integration.configured", "lab_integration_config", row.id or 0,
          {"integration_type": body.integration_type, "adapter_key": body.adapter_key,
           "enabled": body.enabled, "has_secret_reference": bool(body.secret_reference)})
    db.commit()
    db.refresh(row)
    return row


@router.get("/lab/specimens/{specimen_id}/label")
def specimen_label(specimen_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    specimen = db.query(LabSpecimen).filter_by(id=specimen_id, hospital_id=tenant).first()
    if specimen is None:
        raise not_found("Amostra")
    # ZPL is returned as a print-ready payload; the frontend/device performs physical printing.
    safe_barcode = "".join(char for char in specimen.barcode if char.isalnum() or char in "-_")[:80]
    safe_type = "".join(char if char.isalnum() or char in " -_/" else " " for char in specimen.specimen_type)[:80]
    zpl = f"^XA^FO30,30^A0N,32,32^FDGC Intelligence^FS^FO30,80^BY2^BCN,90,Y,N,N^FD{safe_barcode}^FS^FO30,190^A0N,24,24^FD{safe_type}^FS^XZ"
    return {"barcode": safe_barcode, "format": "ZPL", "payload": zpl, "physical_print_performed": False}
