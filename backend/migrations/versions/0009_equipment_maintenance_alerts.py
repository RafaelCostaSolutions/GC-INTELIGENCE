"""GC-05/08/09 equipment, maintenance and operational alerts.

Revision ID: 0009
Revises: 0008
"""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "equipment",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("asset_tag", sa.String(80), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("manufacturer", sa.String(120)),
        sa.Column("model", sa.String(120)),
        sa.Column("serial_number", sa.String(120)),
        sa.Column("location", sa.String(160)),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("criticality", sa.String(16), nullable=False, server_default="medium"),
        sa.Column("acquired_on", sa.Date()),
        sa.Column("warranty_until", sa.Date()),
        sa.Column("active", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("notes", sa.Text()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('active', 'maintenance', 'inactive', 'disposed')", name="ck_equipment_status"),
        sa.CheckConstraint("criticality IN ('low', 'medium', 'high', 'critical')", name="ck_equipment_criticality"),
        sa.UniqueConstraint("hospital_id", "asset_tag", name="uq_equipment_tenant_asset_tag"),
        sa.UniqueConstraint("hospital_id", "id", name="uq_equipment_tenant_id"),
    )
    op.create_index("ix_equipment_hospital_id", "equipment", ["hospital_id"])
    op.create_index("ix_equipment_tenant_status", "equipment", ["hospital_id", "status"])
    op.create_table(
        "preventive_maintenance",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("equipment_id", sa.Integer(), nullable=False),
        sa.Column("maintenance_type", sa.String(16), nullable=False, server_default="preventive"),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("scheduled_for", sa.Date(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(16), nullable=False, server_default="scheduled"),
        sa.Column("provider", sa.String(160)),
        sa.Column("cost", sa.Numeric(12, 2)),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["hospital_id", "equipment_id"],
            ["equipment.hospital_id", "equipment.id"],
            name="fk_maintenance_equipment_same_tenant",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("status IN ('scheduled', 'in_progress', 'completed', 'cancelled')", name="ck_maintenance_status"),
        sa.CheckConstraint("maintenance_type IN ('preventive', 'corrective')", name="ck_maintenance_type"),
    )
    op.create_index("ix_preventive_maintenance_hospital_id", "preventive_maintenance", ["hospital_id"])
    op.create_index("ix_preventive_maintenance_equipment_id", "preventive_maintenance", ["equipment_id"])
    op.create_index("ix_maintenance_tenant_due", "preventive_maintenance", ["hospital_id", "scheduled_for", "status"])
    op.create_table(
        "operational_alerts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("severity", sa.String(12), nullable=False, server_default="warning"),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("source", sa.String(120)),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("acknowledged_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("severity IN ('info', 'warning', 'critical')", name="ck_alert_severity"),
        sa.CheckConstraint("status IN ('open', 'acknowledged', 'resolved')", name="ck_alert_status"),
    )
    op.create_index("ix_operational_alerts_hospital_id", "operational_alerts", ["hospital_id"])
    op.create_index("ix_alert_tenant_status_created", "operational_alerts", ["hospital_id", "status", "created_at"])
    if op.get_bind().dialect.name == "postgresql":
        for table in ("equipment", "preventive_maintenance", "operational_alerts"):
            op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
            op.execute(sa.text(f"""CREATE POLICY tenant_isolation ON "{table}" FOR ALL
                USING (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
                WITH CHECK (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)""" ))


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        for table in ("operational_alerts", "preventive_maintenance", "equipment"):
            op.execute(sa.text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
            op.execute(sa.text(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))
    op.drop_table("operational_alerts")
    op.drop_table("preventive_maintenance")
    op.drop_table("equipment")
