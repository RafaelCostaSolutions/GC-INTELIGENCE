"""Persistent adapters and integration workflow records for the laboratory domain."""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, Index, func, true
from app.db.base import Base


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
