"""Equipment, preventive maintenance and operational alert persistence."""
from sqlalchemy import (
    CheckConstraint, Column, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, Numeric,
    String, Text, UniqueConstraint, func,
)

from app.db.base import Base


class Equipment(Base):
    __tablename__ = "equipment"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'maintenance', 'inactive', 'disposed')",
            name="ck_equipment_status",
        ),
        CheckConstraint(
            "criticality IN ('low', 'medium', 'high', 'critical')",
            name="ck_equipment_criticality",
        ),
        Index("ix_equipment_tenant_status", "hospital_id", "status"),
        UniqueConstraint("hospital_id", "asset_tag", name="uq_equipment_tenant_asset_tag"),
        UniqueConstraint("hospital_id", "id", name="uq_equipment_tenant_id"),
    )

    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    asset_tag = Column(String(80), nullable=False)
    name = Column(String(160), nullable=False)
    category = Column(String(80), nullable=False)
    manufacturer = Column(String(120), nullable=True)
    model = Column(String(120), nullable=True)
    serial_number = Column(String(120), nullable=True)
    location = Column(String(160), nullable=True)
    status = Column(String(16), nullable=False, server_default="active")
    criticality = Column(String(16), nullable=False, server_default="medium")
    acquired_on = Column(Date, nullable=True)
    warranty_until = Column(Date, nullable=True)
    active = Column(Integer, nullable=False, server_default="1")
    notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class PreventiveMaintenance(Base):
    __tablename__ = "preventive_maintenance"
    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'in_progress', 'completed', 'cancelled')",
            name="ck_maintenance_status",
        ),
        CheckConstraint(
            "maintenance_type IN ('preventive', 'corrective')",
            name="ck_maintenance_type",
        ),
        Index("ix_maintenance_tenant_due", "hospital_id", "scheduled_for", "status"),
        ForeignKeyConstraint(
            ["hospital_id", "equipment_id"],
            ["equipment.hospital_id", "equipment.id"],
            name="fk_maintenance_equipment_same_tenant",
            ondelete="CASCADE",
        ),
    )

    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    equipment_id = Column(Integer, nullable=False, index=True)
    maintenance_type = Column(String(16), nullable=False, server_default="preventive")
    title = Column(String(160), nullable=False)
    description = Column(Text, nullable=True)
    scheduled_for = Column(Date, nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(16), nullable=False, server_default="scheduled")
    provider = Column(String(160), nullable=True)
    cost = Column(Numeric(12, 2), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class OperationalAlert(Base):
    __tablename__ = "operational_alerts"
    __table_args__ = (
        CheckConstraint("severity IN ('info', 'warning', 'critical')", name="ck_alert_severity"),
        CheckConstraint("status IN ('open', 'acknowledged', 'resolved')", name="ck_alert_status"),
        Index("ix_alert_tenant_status_created", "hospital_id", "status", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String(80), nullable=False)
    severity = Column(String(12), nullable=False, server_default="warning")
    title = Column(String(180), nullable=False)
    message = Column(Text, nullable=False)
    source = Column(String(120), nullable=True)
    status = Column(String(16), nullable=False, server_default="open")
    acknowledged_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
