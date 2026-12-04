"""BE-32..BE-60 clinic and laboratory extension tables with tenant RLS.

Revision ID: 0016
Revises: 0015
"""
from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

TABLES = (
    "therapeutic_goals", "vaccination_records", "outpatient_procedures",
    "sterilization_batches", "cleaning_records", "professional_shifts",
    "professional_payouts", "lab_result_records", "inpatient_result_links",
    "lab_report_versions", "lab_result_deliveries", "quality_control_runs",
    "inventory_items", "inventory_movements", "inventory_recipes",
    "consumption_discrepancies", "lab_finance_entries", "clinic_claims",
    "clinic_receivables", "clinic_resource_suggestions",
)


def upgrade():
    bind = op.get_bind()
    from app.db.base import Base
    from app.modules import clinical_models, lab_models, operations_models  # noqa: F401
    from app.modules import clinic_lab_extensions_models  # noqa: F401

    Base.metadata.create_all(
        bind=bind,
        tables=[Base.metadata.tables[name] for name in TABLES],
        checkfirst=True,
    )
    if bind.dialect.name == "postgresql":
        for table in TABLES:
            op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
            op.execute(sa.text(f"""
                CREATE POLICY tenant_isolation ON "{table}"
                USING (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
                WITH CHECK (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
            """))


def downgrade():
    bind = op.get_bind()
    for table in reversed(TABLES):
        if bind.dialect.name == "postgresql":
            op.execute(sa.text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
        op.drop_table(table)
