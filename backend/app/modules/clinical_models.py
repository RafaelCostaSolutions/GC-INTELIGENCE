"""Tenant-scoped clinical workflow models for appointments, records and prescriptions."""
from sqlalchemy import (
    Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer,
    JSON, String, Text, UniqueConstraint, false, func, true,
)
from app.db.base import Base


class Specialty(Base):
    __tablename__ = "specialties"
    __table_args__ = (UniqueConstraint("hospital_id", "name", name="uq_specialty_tenant_name"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    code = Column(String(30))
    active = Column(Boolean, nullable=False, server_default=true())
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ProfessionalSpecialty(Base):
    __tablename__ = "professional_specialties"
    __table_args__ = (UniqueConstraint("hospital_id", "professional_id", "specialty_id", name="uq_professional_specialty"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    professional_id = Column(Integer, ForeignKey("professionals.id", ondelete="CASCADE"), nullable=False)
    specialty_id = Column(Integer, ForeignKey("specialties.id", ondelete="CASCADE"), nullable=False)
    is_primary = Column(Boolean, nullable=False, server_default="false")


class ProfessionalLink(Base):
    __tablename__ = "professional_links"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    professional_id = Column(Integer, ForeignKey("professionals.id", ondelete="CASCADE"), nullable=False)
    link_type = Column(String(40), nullable=False)
    description = Column(String(180))
    starts_on = Column(Date)
    ends_on = Column(Date)
    active = Column(Boolean, nullable=False, server_default=true())


class Room(Base):
    __tablename__ = "rooms"
    __table_args__ = (UniqueConstraint("hospital_id", "name", name="uq_room_tenant_name"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    room_type = Column(String(40), nullable=False, server_default="consultorio")
    active = Column(Boolean, nullable=False, server_default=true())


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint("status IN ('scheduled','checked_in','in_progress','completed','cancelled','no_show')", name="ck_appointment_status"),
        Index("ix_appointment_tenant_start", "hospital_id", "scheduled_at"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    professional_id = Column(Integer, ForeignKey("professionals.id"), nullable=False, index=True)
    room_id = Column(Integer, ForeignKey("rooms.id"), nullable=True)
    return_for_id = Column(Integer, ForeignKey("appointments.id"), nullable=True)
    scheduled_at = Column(DateTime(timezone=True), nullable=False)
    duration_minutes = Column(Integer, nullable=False, server_default="30")
    status = Column(String(20), nullable=False, server_default="scheduled")
    reason = Column(String(500))
    checked_in_at = Column(DateTime(timezone=True))
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Encounter(Base):
    __tablename__ = "encounters"
    __table_args__ = (UniqueConstraint("hospital_id", "appointment_id", name="uq_encounter_appointment"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    professional_id = Column(Integer, ForeignKey("professionals.id"), nullable=False)
    appointment_id = Column(Integer, ForeignKey("appointments.id"), nullable=True)
    status = Column(String(16), nullable=False, server_default="open")
    started_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    closed_at = Column(DateTime(timezone=True))


class ClinicalNote(Base):
    __tablename__ = "clinical_notes"
    __table_args__ = (CheckConstraint("note_type IN ('anamnesis','evolution')", name="ck_clinical_note_type"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    encounter_id = Column(Integer, ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False, index=True)
    note_type = Column(String(16), nullable=False)
    content = Column(Text, nullable=False)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class PatientAllergy(Base):
    __tablename__ = "patient_allergies"
    __table_args__ = (UniqueConstraint("hospital_id", "patient_id", "substance", name="uq_patient_allergy"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    substance = Column(String(160), nullable=False)
    reaction = Column(String(300))
    severity = Column(String(16), nullable=False, server_default="unknown")
    active = Column(Boolean, nullable=False, server_default=true())
    recorded_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class MedicationInteractionRule(Base):
    __tablename__ = "medication_interaction_rules"
    __table_args__ = (UniqueConstraint("hospital_id", "ingredient_a", "ingredient_b", name="uq_med_interaction_rule"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    ingredient_a = Column(String(160), nullable=False)
    ingredient_b = Column(String(160), nullable=False)
    severity = Column(String(16), nullable=False, server_default="warning")
    description = Column(String(500), nullable=False)
    enabled = Column(Boolean, nullable=False, server_default=true())
    source_reference = Column(String(300))
    reviewed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Prescription(Base):
    __tablename__ = "prescriptions"
    __table_args__ = (
        CheckConstraint("status IN ('draft','signed','cancelled')", name="ck_prescription_status"),
        Index("ix_prescription_tenant_patient", "hospital_id", "patient_id", "created_at"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    professional_id = Column(Integer, ForeignKey("professionals.id"), nullable=False)
    encounter_id = Column(Integer, ForeignKey("encounters.id"), nullable=True)
    prescription_type = Column(String(24), nullable=False, server_default="standard")
    control_number = Column(String(48), unique=True)
    status = Column(String(16), nullable=False, server_default="draft")
    items = Column(JSON, nullable=False)
    instructions = Column(Text)
    signed_by = Column(Integer, ForeignKey("users.id"))
    signed_at = Column(DateTime(timezone=True))
    signature_hash = Column(String(64))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class PrescriptionTemplate(Base):
    __tablename__ = "prescription_templates"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String(120), nullable=False)
    items = Column(JSON, nullable=False)
    instructions = Column(Text)
    favorite = Column(Boolean, nullable=False, server_default="false")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class MedicationSafetyAlert(Base):
    __tablename__ = "medication_safety_alerts"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    prescription_id = Column(Integer, ForeignKey("prescriptions.id", ondelete="CASCADE"), nullable=False)
    alert_type = Column(String(20), nullable=False)
    severity = Column(String(16), nullable=False)
    message = Column(String(500), nullable=False)
    acknowledged = Column(Boolean, nullable=False, server_default=false())
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ExamOrder(Base):
    __tablename__ = "exam_orders"
    __table_args__ = (CheckConstraint("status IN ('requested','accepted','collected','completed','cancelled')", name="ck_exam_order_status"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    requesting_professional_id = Column(Integer, ForeignKey("professionals.id"), nullable=False)
    destination_hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=True)
    encounter_id = Column(Integer, ForeignKey("encounters.id"), nullable=True)
    items = Column(JSON, nullable=False)
    patient_context = Column(JSON, nullable=True)
    clinical_justification = Column(Text)
    priority = Column(String(16), nullable=False, server_default="routine")
    status = Column(String(16), nullable=False, server_default="requested")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class PrescriptionDelivery(Base):
    __tablename__ = "prescription_deliveries"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"), nullable=True)
    exam_order_id = Column(Integer, ForeignKey("exam_orders.id"), nullable=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    channel = Column(String(20), nullable=False, server_default="whatsapp")
    destination_masked = Column(String(32), nullable=False)
    status = Column(String(16), nullable=False, server_default="queued")
    provider_message_id = Column(String(120))
    error_code = Column(String(80))
    requested_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CommunicationConsent(Base):
    __tablename__ = "communication_consents"
    __table_args__ = (UniqueConstraint("hospital_id", "patient_id", "channel", name="uq_communication_consent"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    channel = Column(String(20), nullable=False)
    granted = Column(Boolean, nullable=False, server_default="false")
    recorded_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
