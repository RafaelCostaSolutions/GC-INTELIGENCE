"""Tenant-scoped laboratory domain: catalog, payer pricing, orders and specimen chain of custody."""
from sqlalchemy import (
    Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer,
    JSON, Numeric, String, Text, UniqueConstraint, func, true,
)
from app.db.base import Base


class LabExam(Base):
    __tablename__ = "lab_exams"
    __table_args__ = (
        UniqueConstraint("hospital_id", "code", name="uq_lab_exam_tenant_code"),
        Index("ix_lab_exam_search", "hospital_id", "active", "name"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(40), nullable=False)
    name = Column(String(180), nullable=False)
    area = Column(String(100), nullable=False)
    specimen_type = Column(String(80), nullable=False)
    active = Column(Boolean, nullable=False, server_default=true())
    reference_ranges = Column(JSON, nullable=False, server_default="[]")
    preparation = Column(Text)
    version = Column(Integer, nullable=False, server_default="1")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class LabPayer(Base):
    __tablename__ = "lab_payers"
    __table_args__ = (UniqueConstraint("hospital_id", "name", name="uq_lab_payer_name"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    active = Column(Boolean, nullable=False, server_default=true())
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabPrice(Base):
    __tablename__ = "lab_prices"
    __table_args__ = (Index("ix_lab_price_lookup", "hospital_id", "payer_id", "exam_id", "valid_from", "valid_until"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    payer_id = Column(Integer, ForeignKey("lab_payers.id"), nullable=False)
    exam_id = Column(Integer, ForeignKey("lab_exams.id"), nullable=False)
    price = Column(Numeric(12, 2), nullable=False)
    valid_from = Column(Date, nullable=False)
    valid_until = Column(Date)
    active = Column(Boolean, nullable=False, server_default=true())
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabPanel(Base):
    __tablename__ = "lab_panels"
    __table_args__ = (UniqueConstraint("hospital_id", "code", name="uq_lab_panel_code"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(40), nullable=False)
    name = Column(String(160), nullable=False)
    exam_ids = Column(JSON, nullable=False)
    active = Column(Boolean, nullable=False, server_default=true())
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabSupport(Base):
    __tablename__ = "lab_supports"
    __table_args__ = (UniqueConstraint("hospital_id", "name", name="uq_lab_support_name"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(180), nullable=False)
    contact = Column(String(180))
    active = Column(Boolean, nullable=False, server_default=true())
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabOrder(Base):
    __tablename__ = "lab_orders"
    __table_args__ = (
        CheckConstraint("priority IN ('normal','urgent','emergency')", name="ck_lab_order_priority"),
        CheckConstraint("status IN ('requested','scheduled','collected','received','processing','completed','cancelled')", name="ck_lab_order_status"),
        Index("ix_lab_order_queue", "hospital_id", "status", "priority", "created_at"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    requester_professional_id = Column(Integer, ForeignKey("professionals.id"), nullable=False)
    payer_id = Column(Integer, ForeignKey("lab_payers.id"))
    authorization_status = Column(String(20), nullable=False, server_default="not_required")
    authorization_reference = Column(String(120))
    priority = Column(String(12), nullable=False, server_default="normal")
    status = Column(String(20), nullable=False, server_default="requested")
    exam_ids = Column(JSON, nullable=False)
    panel_ids = Column(JSON, nullable=False, server_default="[]")
    total_price = Column(Numeric(12, 2))
    requested_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class LabCollectionAppointment(Base):
    __tablename__ = "lab_collection_appointments"
    __table_args__ = (CheckConstraint("status IN ('scheduled','cancelled','completed')", name="ck_lab_collection_status"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = Column(Integer, ForeignKey("lab_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    scheduled_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String(16), nullable=False, server_default="scheduled")
    change_reason = Column(String(500))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabSpecimen(Base):
    __tablename__ = "lab_specimens"
    __table_args__ = (
        UniqueConstraint("hospital_id", "barcode", name="uq_lab_specimen_barcode"),
        CheckConstraint("status IN ('collected','in_transit','received','recollect_required','processing','disposed','rejected')", name="ck_lab_specimen_status"),
        Index("ix_lab_specimen_order", "hospital_id", "order_id"),
    )
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = Column(Integer, ForeignKey("lab_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    barcode = Column(String(80), nullable=False)
    specimen_type = Column(String(80), nullable=False)
    status = Column(String(24), nullable=False, server_default="collected")
    location = Column(String(160))
    collected_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    collected_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    received_at = Column(DateTime(timezone=True))
    disposed_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LabSpecimenEvent(Base):
    __tablename__ = "lab_specimen_events"
    __table_args__ = (Index("ix_lab_specimen_event_timeline", "hospital_id", "specimen_id", "created_at"),)
    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    specimen_id = Column(Integer, ForeignKey("lab_specimens.id", ondelete="CASCADE"), nullable=False)
    event_type = Column(String(40), nullable=False)
    from_location = Column(String(160))
    to_location = Column(String(160))
    reason = Column(String(500))
    metadata_json = Column(JSON, nullable=False, server_default="{}")
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
