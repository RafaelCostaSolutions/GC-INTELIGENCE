# mypy: disable-error-code="no-untyped-def"
"""Persistent adapters and integration workflow records for the laboratory domain."""
from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String, UniqueConstraint, Index, func, true, event, inspect
from sqlalchemy.orm import object_session

from app.db.base import Base
from app.modules.lab_models import LabExam


class LabExamVersion(Base):
    __tablename__ = "lab_exam_versions"
    __table_args__ = (UniqueConstraint("hospital_id", "exam_id", "version", name="uq_lab_exam_version"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    exam_id = Column(Integer, ForeignKey("lab_exams.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    snapshot_json = Column(JSON, nullable=False)
    change_reason = Column(String(500))
    changed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabSupportReferral(Base):
    __tablename__ = "lab_support_referrals"
    __table_args__ = (Index("ix_lab_support_referral_order", "hospital_id", "order_id", "status"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = Column(Integer, ForeignKey("lab_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    support_lab_id = Column(Integer, ForeignKey("lab_supports.id"), nullable=False)
    status = Column(String(24), nullable=False, server_default="prepared")
    adapter_key = Column(String(80), nullable=False, server_default="manual")
    external_reference = Column(String(180))
    result_reference = Column(String(180))
    sent_at = Column(DateTime(timezone=True))
    returned_at = Column(DateTime(timezone=True))
    request_metadata = Column(JSON, nullable=False, server_default="{}")
    result_metadata = Column(JSON, nullable=False, server_default="{}")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabAuthorizationCheck(Base):
    __tablename__ = "lab_authorization_checks"
    __table_args__ = (Index("ix_lab_authorization_order", "hospital_id", "order_id", "checked_at"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = Column(Integer, ForeignKey("lab_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    payer_id = Column(Integer, ForeignKey("lab_payers.id"), nullable=False)
    provider_key = Column(String(80), nullable=False, server_default="manual")
    status = Column(String(24), nullable=False)
    external_reference = Column(String(180))
    simulated = Column(Boolean, nullable=False, server_default=true())
    request_metadata = Column(JSON, nullable=False, server_default="{}")
    response_metadata = Column(JSON, nullable=False, server_default="{}")
    checked_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    checked_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabSpecimenPolicy(Base):
    __tablename__ = "lab_specimen_policies"
    __table_args__ = (UniqueConstraint("hospital_id", "specimen_type", name="uq_lab_specimen_policy"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    specimen_type = Column(String(80), nullable=False)
    retention_hours = Column(Integer, nullable=False, server_default="24")
    disposal_requires_manager = Column(Boolean, nullable=False, server_default=true())
    active = Column(Boolean, nullable=False, server_default=true())
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class LabDisposalApproval(Base):
    __tablename__ = "lab_disposal_approvals"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    specimen_id = Column(Integer, ForeignKey("lab_specimens.id", ondelete="CASCADE"), nullable=False, unique=True)
    authorized_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    reason = Column(String(500), nullable=False)
    approved_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabIntegrationConfig(Base):
    __tablename__ = "lab_integration_configs"
    __table_args__ = (UniqueConstraint("hospital_id", "integration_type", name="uq_lab_integration_tenant_type"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    integration_type = Column(String(40), nullable=False)
    adapter_key = Column(String(80), nullable=False)
    enabled = Column(Boolean, nullable=False, server_default="false")
    secret_reference = Column(String(180))
    settings_json = Column(JSON, nullable=False, server_default="{}")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


# Preserve the previous clinically relevant definition automatically whenever a
# reference-range or preparation change is flushed by SQLAlchemy.

@event.listens_for(LabExam, "before_update")
def _snapshot_exam_definition(mapper, connection, target):
    state = inspect(target)
    changed = {"reference_ranges", "preparation"} & {
        key for key in ("reference_ranges", "preparation")
        if state.attrs[key].history.has_changes()
    }
    if not changed:
        return
    session = object_session(target)
    actor_id = session.info.get("actor_user_id") if session is not None else None
    if actor_id is None:
        # Do not fabricate an actor for clinical definition changes.
        raise ValueError("actor_user_id ausente para versionamento de exame")
    snapshot = {}
    for key in ("code", "name", "area", "specimen_type", "reference_ranges", "preparation"):
        history = state.attrs[key].history
        snapshot[key] = (history.deleted[0] if history.deleted else getattr(target, key))
    connection.execute(
        LabExamVersion.__table__.insert().values(
            hospital_id=target.hospital_id,
            exam_id=target.id,
            version=max(1, target.version - 1),
            snapshot_json=snapshot,
            change_reason="Atualização de referências ou preparo",
            changed_by=actor_id,
        )
    )


class LabPanelPrice(Base):
    __tablename__ = "lab_panel_prices"
    __table_args__ = (
        Index("ix_lab_panel_price_lookup", "hospital_id", "payer_id", "panel_id", "valid_from", "valid_until"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    payer_id = Column(Integer, ForeignKey("lab_payers.id"), nullable=False)
    panel_id = Column(Integer, ForeignKey("lab_panels.id"), nullable=False)
    price = Column(Numeric(12, 2), nullable=False)
    valid_from = Column(Date, nullable=False)
    valid_until = Column(Date)
    active = Column(Boolean, nullable=False, server_default=true())
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabCollectionHistory(Base):
    __tablename__ = "lab_collection_history"
    __table_args__ = (
        Index("ix_lab_collection_history_timeline", "hospital_id", "appointment_id", "created_at"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    appointment_id = Column(Integer, ForeignKey("lab_collection_appointments.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(24), nullable=False)
    previous_scheduled_at = Column(DateTime(timezone=True))
    new_scheduled_at = Column(DateTime(timezone=True))
    reason = Column(String(500))
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
