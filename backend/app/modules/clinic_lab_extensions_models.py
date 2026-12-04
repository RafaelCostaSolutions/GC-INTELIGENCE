"""Persistent tenant-scoped models for clinic and laboratory extensions BE-32..BE-60."""
from sqlalchemy import (
    Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Index,
    Integer, JSON, Numeric, String, Text, UniqueConstraint, func, true,
)
from app.db.base import Base


class TherapeuticGoal(Base):
    __tablename__ = "therapeutic_goals"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    title = Column(String(180), nullable=False)
    metric = Column(String(80), nullable=False)
    target_value = Column(Numeric(12, 3), nullable=False)
    current_value = Column(Numeric(12, 3))
    due_date = Column(Date)
    status = Column(String(20), nullable=False, server_default="active")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class VaccinationRecord(Base):
    __tablename__ = "vaccination_records"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    vaccine = Column(String(160), nullable=False)
    dose = Column(String(60), nullable=False)
    administered_at = Column(Date, nullable=False)
    next_due_at = Column(Date)
    batch = Column(String(100))
    recorded_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class OutpatientProcedure(Base):
    __tablename__ = "outpatient_procedures"
    __table_args__ = (CheckConstraint("status IN ('scheduled','in_progress','completed','cancelled')", name="ck_outpatient_procedure_status"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    professional_id = Column(Integer, ForeignKey("professionals.id"), nullable=False)
    room_id = Column(Integer, ForeignKey("rooms.id"), nullable=False)
    equipment_id = Column(Integer, ForeignKey("equipment.id"))
    title = Column(String(180), nullable=False)
    starts_at = Column(DateTime(timezone=True), nullable=False)
    ends_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String(20), nullable=False, server_default="scheduled")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SterilizationBatch(Base):
    __tablename__ = "sterilization_batches"
    __table_args__ = (UniqueConstraint("hospital_id", "batch_code", name="uq_sterilization_batch"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_code = Column(String(100), nullable=False)
    cycle_reference = Column(String(100), nullable=False)
    processed_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String(20), nullable=False, server_default="pending")
    validated_by = Column(Integer, ForeignKey("users.id"))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CleaningRecord(Base):
    __tablename__ = "cleaning_records"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    room_id = Column(Integer, ForeignKey("rooms.id"), nullable=False)
    cleaned_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String(20), nullable=False)
    checklist = Column(JSON, nullable=False, server_default="{}")
    performed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ProfessionalShift(Base):
    __tablename__ = "professional_shifts"
    __table_args__ = (CheckConstraint("ends_at > starts_at", name="ck_professional_shift_period"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    professional_id = Column(Integer, ForeignKey("professionals.id"), nullable=False, index=True)
    starts_at = Column(DateTime(timezone=True), nullable=False)
    ends_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String(20), nullable=False, server_default="scheduled")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ProfessionalPayout(Base):
    __tablename__ = "professional_payouts"
    __table_args__ = (CheckConstraint("contract_model IN ('fixed','percentage','per_visit')", name="ck_professional_payout_model"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    professional_id = Column(Integer, ForeignKey("professionals.id"), nullable=False, index=True)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    contract_model = Column(String(20), nullable=False)
    fixed_amount = Column(Numeric(14, 2), nullable=False, server_default="0")
    percentage = Column(Numeric(7, 4), nullable=False, server_default="0")
    visit_count = Column(Integer, nullable=False, server_default="0")
    per_visit_amount = Column(Numeric(12, 2), nullable=False, server_default="0")
    gross_revenue = Column(Numeric(14, 2), nullable=False, server_default="0")
    calculated_amount = Column(Numeric(14, 2), nullable=False)
    status = Column(String(20), nullable=False, server_default="calculated")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabResultRecord(Base):
    __tablename__ = "lab_result_records"
    __table_args__ = (Index("ix_lab_result_patient_date", "hospital_id", "patient_id", "released_at"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = Column(Integer, ForeignKey("lab_orders.id"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    exam_id = Column(Integer, ForeignKey("lab_exams.id"), nullable=False)
    analyte = Column(String(160), nullable=False)
    value = Column(String(180), nullable=False)
    unit = Column(String(40))
    reference_range = Column(String(120))
    critical = Column(Boolean, nullable=False, server_default="false")
    status = Column(String(20), nullable=False, server_default="draft")
    validated_by = Column(Integer, ForeignKey("users.id"))
    validated_at = Column(DateTime(timezone=True))
    released_at = Column(DateTime(timezone=True))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class InpatientResultLink(Base):
    __tablename__ = "inpatient_result_links"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    result_id = Column(Integer, ForeignKey("lab_result_records.id", ondelete="CASCADE"), nullable=False, unique=True)
    bed = Column(String(40), nullable=False)
    unit = Column(String(120), nullable=False)
    linked_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    linked_by = Column(Integer, ForeignKey("users.id"), nullable=False)


class LabReportVersion(Base):
    __tablename__ = "lab_report_versions"
    __table_args__ = (UniqueConstraint("hospital_id", "result_id", "version", name="uq_lab_report_version"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    result_id = Column(Integer, ForeignKey("lab_result_records.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    content_sha256 = Column(String(64), nullable=False)
    signature_hash = Column(String(64), nullable=False)
    is_second_copy = Column(Boolean, nullable=False, server_default="false")
    requested_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabResultDelivery(Base):
    __tablename__ = "lab_result_deliveries"
    __table_args__ = (CheckConstraint("channel IN ('portal','whatsapp','email','print')", name="ck_lab_result_delivery_channel"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    result_id = Column(Integer, ForeignKey("lab_result_records.id", ondelete="CASCADE"), nullable=False, index=True)
    channel = Column(String(20), nullable=False)
    destination_masked = Column(String(180))
    status = Column(String(20), nullable=False, server_default="queued")
    consent_verified = Column(Boolean, nullable=False, server_default="false")
    delivered_at = Column(DateTime(timezone=True))
    provider_reference = Column(String(180))
    requested_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class QualityControlRun(Base):
    __tablename__ = "quality_control_runs"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    reagent_lot = Column(String(100), nullable=False)
    control_name = Column(String(160), nullable=False)
    measured_value = Column(Numeric(14, 4), nullable=False)
    lower_limit = Column(Numeric(14, 4), nullable=False)
    upper_limit = Column(Numeric(14, 4), nullable=False)
    outcome = Column(String(20), nullable=False)
    blocked = Column(Boolean, nullable=False, server_default="false")
    performed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    reviewed_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class InventoryItem(Base):
    __tablename__ = "inventory_items"
    __table_args__ = (UniqueConstraint("hospital_id", "sku", "lot", name="uq_inventory_sku_lot"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    sku = Column(String(80), nullable=False)
    name = Column(String(180), nullable=False)
    category = Column(String(80), nullable=False)
    unit = Column(String(30), nullable=False)
    lot = Column(String(100), nullable=False)
    expires_at = Column(Date)
    quantity = Column(Numeric(14, 3), nullable=False, server_default="0")
    minimum_quantity = Column(Numeric(14, 3), nullable=False, server_default="0")
    unit_cost = Column(Numeric(14, 4), nullable=False, server_default="0")
    recalled = Column(Boolean, nullable=False, server_default="false")
    qc_blocked = Column(Boolean, nullable=False, server_default="false")
    active = Column(Boolean, nullable=False, server_default=true())
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    item_id = Column(Integer, ForeignKey("inventory_items.id"), nullable=False, index=True)
    movement_type = Column(String(20), nullable=False)
    quantity = Column(Numeric(14, 3), nullable=False)
    reference_type = Column(String(40))
    reference_id = Column(Integer)
    notes = Column(String(500))
    performed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class InventoryRecipe(Base):
    __tablename__ = "inventory_recipes"
    __table_args__ = (UniqueConstraint("hospital_id", "exam_id", "item_id", name="uq_inventory_recipe"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    exam_id = Column(Integer, ForeignKey("lab_exams.id"), nullable=False)
    item_id = Column(Integer, ForeignKey("inventory_items.id"), nullable=False)
    expected_quantity = Column(Numeric(14, 3), nullable=False)


class ConsumptionDiscrepancy(Base):
    __tablename__ = "consumption_discrepancies"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    item_id = Column(Integer, ForeignKey("inventory_items.id"), nullable=False)
    exam_id = Column(Integer, ForeignKey("lab_exams.id"), nullable=False)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    expected_quantity = Column(Numeric(14, 3), nullable=False)
    recorded_quantity = Column(Numeric(14, 3), nullable=False)
    difference = Column(Numeric(14, 3), nullable=False)
    status = Column(String(20), nullable=False, server_default="review")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabFinanceEntry(Base):
    __tablename__ = "lab_finance_entries"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = Column(Integer, ForeignKey("lab_orders.id"), nullable=False)
    exam_id = Column(Integer, ForeignKey("lab_exams.id"), nullable=False)
    revenue = Column(Numeric(14, 2), nullable=False)
    direct_cost = Column(Numeric(14, 2), nullable=False)
    performed_on = Column(Date, nullable=False)
    source_reference = Column(String(120))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ClinicClaim(Base):
    __tablename__ = "clinic_claims"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    payer_name = Column(String(180), nullable=False)
    reference = Column(String(120), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    status = Column(String(20), nullable=False, server_default="submitted")
    denial_reason = Column(String(500))
    appeal_status = Column(String(20), nullable=False, server_default="not_applicable")
    submitted_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    resolved_at = Column(DateTime(timezone=True))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)


class ClinicReceivable(Base):
    __tablename__ = "clinic_receivables"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    payer_name = Column(String(180), nullable=False)
    patient_id = Column(Integer, ForeignKey("patients.id"))
    reference = Column(String(120), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    due_date = Column(Date, nullable=False)
    status = Column(String(20), nullable=False, server_default="pending")
    received_at = Column(DateTime(timezone=True))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)


class ClinicResourceSuggestion(Base):
    __tablename__ = "clinic_resource_suggestions"
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String(80), nullable=False)
    evidence = Column(JSON, nullable=False)
    suggestion = Column(Text, nullable=False)
    confidence = Column(String(20), nullable=False)
    horizon = Column(String(80), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
