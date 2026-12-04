"""BE-68..70 privacy, patient messaging and maintenance impact tables.

Revision ID: 0017
Revises: 0016
"""
from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

TABLES = (
    "data_processing_activities",
    "data_processing_consents",
    "data_subject_requests",
    "data_processing_events",
    "lab_patient_journey_messages",
    "maintenance_impacts",
)


def upgrade():
    bind = op.get_bind()
    from app.db.base import Base
    from app.modules import clinical_models, lab_models, operations_models  # noqa: F401
    from app.modules import privacy_messaging_models  # noqa: F401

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
