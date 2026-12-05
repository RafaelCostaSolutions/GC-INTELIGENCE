"""Persistent models for finance, audit, reports, RBAC overrides and integrations."""
from sqlalchemy import Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, func, true
from app.db.base import Base


class RolePermissionGrant(Base):
    __tablename__ = "role_permission_grants"
    __table_args__ = (Index("ix_role_permission_tenant_role", "hospital_id", "role"), UniqueConstraint("hospital_id", "role", "permission", name="uq_role_permission_tenant_role_permission"))
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    role = Column(String(30), nullable=False)
    permission = Column(String(80), nullable=False)
    granted = Column(Boolean, nullable=False, server_default=true())
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class FinanceTransaction(Base):
    __tablename__ = "finance_transactions"
    __table_args__ = (
        CheckConstraint("kind IN ('income', 'expense')", name="ck_finance_kind"),
        CheckConstraint("status IN ('pending', 'paid', 'cancelled', 'overdue')", name="ck_finance_status"),
        CheckConstraint("amount > 0", name="ck_finance_amount_positive"),
        Index("ix_finance_tenant_due", "hospital_id", "due_date"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(12), nullable=False)
    description = Column(String(240), nullable=False)
    category = Column(String(80), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    due_date = Column(Date, nullable=False)
    paid_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(12), nullable=False, server_default="pending")
    reference = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_tenant_created", "hospital_id", "created_at"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action = Column(String(80), nullable=False)
    resource_type = Column(String(80), nullable=False)
    resource_id = Column(String(100), nullable=True)
    before_data = Column(JSON, nullable=True)
    after_data = Column(JSON, nullable=True)
    request_id = Column(String(100), nullable=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(300), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ReportJob(Base):
    __tablename__ = "report_jobs"
    __table_args__ = (CheckConstraint("status IN ('queued', 'running', 'completed', 'failed')", name="ck_report_job_status"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    report_type = Column(String(80), nullable=False)
    filters = Column(JSON, nullable=False, server_default="{}")
    format = Column(String(8), nullable=False, server_default="csv")
    status = Column(String(12), nullable=False, server_default="queued")
    requested_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    result_path = Column(String(500), nullable=True)
    error_code = Column(String(80), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)


class WebhookEndpoint(Base):
    __tablename__ = "webhook_endpoints"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    url = Column(String(1000), nullable=False)
    secret_hash = Column(String(64), nullable=False)
    secret_encrypted = Column(Text, nullable=False)
    events = Column(JSON, nullable=False)
    active = Column(Boolean, nullable=False, server_default=true())
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class IntegrationEvent(Base):
    __tablename__ = "integration_events"
    __table_args__ = (Index("ix_integration_outbox_status", "hospital_id", "status", "created_at"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(120), nullable=False)
    payload = Column(JSON, nullable=False)
    status = Column(String(12), nullable=False, server_default="queued")
    attempts = Column(Integer, nullable=False, server_default="0")
    next_attempt_at = Column(DateTime(timezone=True), nullable=True)
    last_error_code = Column(String(80), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
