"""Tenant-scoped privacy governance, patient messaging and maintenance impact models."""
from sqlalchemy import (
    Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer,
    JSON, String, Text, UniqueConstraint, func, true,
)
from app.db.base import Base


class ProcessingActivity(Base):
    __tablename__ = "data_processing_activities"
    __table_args__ = (UniqueConstraint("hospital_id", "purpose_code", name="uq_processing_activity_purpose"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    purpose_code = Column(String(80), nullable=False)
    purpose = Column(String(240), nullable=False)
    legal_basis = Column(String(40), nullable=False)
    data_categories = Column(JSON, nullable=False, server_default="[]")
    retention_days = Column(Integer)
    owner_department = Column(String(120))
    active = Column(Boolean, nullable=False, server_default=true())
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class ProcessingConsent(Base):
    __tablename__ = "data_processing_consents"
    __table_args__ = (
        CheckConstraint("status IN ('granted', 'revoked', 'denied')", name="ck_processing_consent_status"),
        Index("ix_processing_consent_patient", "hospital_id", "patient_id", "purpose_code"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    purpose_code = Column(String(80), nullable=False)
    legal_basis = Column(String(40), nullable=False)
    consent_version = Column(String(40), nullable=False)
    status = Column(String(12), nullable=False, server_default="granted")
    source = Column(String(40), nullable=False, server_default="institutional")
    recorded_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    revoked_at = Column(DateTime(timezone=True))
    revoked_by = Column(Integer, ForeignKey("users.id"))
    revocation_reason = Column(String(500))


class DataSubjectRequest(Base):
    __tablename__ = "data_subject_requests"
    __table_args__ = (
        CheckConstraint("request_type IN ('access', 'correction', 'deletion', 'portability', 'objection', 'information')", name="ck_data_subject_request_type"),
        CheckConstraint("status IN ('received', 'identity_verification', 'in_progress', 'legal_review', 'completed', 'rejected')", name="ck_data_subject_request_status"),
        Index("ix_data_subject_request_status", "hospital_id", "status", "requested_at"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True, index=True)
    request_type = Column(String(20), nullable=False)
    status = Column(String(24), nullable=False, server_default="received")
    request_summary = Column(String(500), nullable=False)
    requested_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    due_at = Column(DateTime(timezone=True), nullable=False)
    assigned_to = Column(Integer, ForeignKey("users.id"))
    completed_at = Column(DateTime(timezone=True))
    resolution_summary = Column(String(1000))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class ProcessingActivityEvent(Base):
    __tablename__ = "data_processing_events"
    __table_args__ = (Index("ix_processing_event_patient_time", "hospital_id", "patient_id", "occurred_at"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True, index=True)
    purpose_code = Column(String(80), nullable=False)
    legal_basis = Column(String(40), nullable=False)
    action = Column(String(60), nullable=False)
    resource_type = Column(String(80), nullable=False)
    resource_id = Column(String(100))
    actor_user_id = Column(Integer, ForeignKey("users.id"))
    metadata_json = Column(JSON, nullable=False, server_default="{}")
    occurred_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabPatientJourneyMessage(Base):
    __tablename__ = "lab_patient_journey_messages"
    __table_args__ = (
        CheckConstraint("event_type IN ('booking_received', 'appointment_reminder', 'appointment_confirmation', 'queue_update', 'result_available', 'recollection_required', 'satisfaction_request')", name="ck_lab_journey_event_type"),
        CheckConstraint("status IN ('queued', 'sent', 'failed', 'human_handoff', 'opted_out')", name="ck_lab_journey_status"),
        Index("ix_lab_journey_patient_created", "hospital_id", "patient_id", "created_at"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    order_id = Column(Integer, ForeignKey("lab_orders.id"))
    collection_appointment_id = Column(Integer, ForeignKey("lab_collection_appointments.id"))
    event_type = Column(String(40), nullable=False)
    channel = Column(String(20), nullable=False, server_default="whatsapp")
    status = Column(String(20), nullable=False, server_default="queued")
    destination_masked = Column(String(32), nullable=False)
    message_template = Column(String(80), nullable=False)
    provider_message_id = Column(String(120))
    error_code = Column(String(80))
    context_json = Column(JSON, nullable=False, server_default="{}")
    requested_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class MaintenanceImpact(Base):
    __tablename__ = "maintenance_impacts"
    __table_args__ = (
        CheckConstraint("sector IN ('clinic', 'laboratory')", name="ck_maintenance_impact_sector"),
        CheckConstraint("status IN ('open', 'mitigated', 'closed')", name="ck_maintenance_impact_status"),
        Index("ix_maintenance_impact_sector_status", "hospital_id", "sector", "status"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    maintenance_id = Column(Integer, ForeignKey("preventive_maintenance.id", ondelete="CASCADE"), nullable=False)
    sector = Column(String(20), nullable=False)
    affected_service = Column(String(180), nullable=False)
    expected_delay_minutes = Column(Integer, nullable=False, server_default="0")
    order_id = Column(Integer, ForeignKey("lab_orders.id"))
    appointment_id = Column(Integer, ForeignKey("appointments.id"))
    status = Column(String(20), nullable=False, server_default="open")
    impact_note = Column(String(500))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
