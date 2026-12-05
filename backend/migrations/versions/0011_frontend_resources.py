"""Add tenant-scoped frontend resources and patient clinical extension.

Revision ID: 0011
Revises: 0010
"""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "patients",
        sa.Column("clinical_data", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )

    op.create_table(
        "user_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("key", sa.String(80), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "key", name="uq_user_preference_key"),
    )
    op.create_index("ix_user_preferences_hospital_id", "user_preferences", ["hospital_id"])
    op.create_index("ix_user_preferences_user_id", "user_preferences", ["user_id"])

    op.create_table(
        "alert_states",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("alert_id", sa.String(100), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "alert_id", name="uq_alert_state_user_alert"),
        sa.CheckConstraint(
            "status IN ('read', 'snoozed', 'open', 'ignored', 'resolved', 'done')",
            name="ck_alert_state_status",
        ),
    )
    op.create_index("ix_alert_states_hospital_id", "alert_states", ["hospital_id"])
    op.create_index("ix_alert_states_user_id", "alert_states", ["user_id"])

    op.create_table(
        "workforce_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("external_id", sa.String(100), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("hospital_id", "kind", "external_id", name="uq_workforce_record_external"),
        sa.CheckConstraint("kind IN ('profissional', 'escala', 'meta', 'repasse', 'escala_publicada')", name="ck_workforce_record_kind"),
    )
    op.create_index("ix_workforce_records_hospital_id", "workforce_records", ["hospital_id"])

    if op.get_bind().dialect.name == "postgresql":
        for table in ("user_preferences", "alert_states", "workforce_records"):
            op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
            op.execute(sa.text(f"""
                CREATE POLICY tenant_isolation ON "{table}" FOR ALL
                USING (
                    hospital_id = NULLIF(
                        current_setting('app.current_hospital_id', true), ''
                    )::integer
                )
                WITH CHECK (
                    hospital_id = NULLIF(
                        current_setting('app.current_hospital_id', true), ''
                    )::integer
                )
            """))


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        for table in ("workforce_records", "alert_states", "user_preferences"):
            op.execute(sa.text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
            op.execute(sa.text(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))

    op.drop_index("ix_workforce_records_hospital_id", table_name="workforce_records")
    op.drop_table("workforce_records")
    op.drop_index("ix_alert_states_user_id", table_name="alert_states")
    op.drop_index("ix_alert_states_hospital_id", table_name="alert_states")
    op.drop_table("alert_states")
    op.drop_index("ix_user_preferences_user_id", table_name="user_preferences")
    op.drop_index("ix_user_preferences_hospital_id", table_name="user_preferences")
    op.drop_table("user_preferences")
    op.drop_column("patients", "clinical_data")
