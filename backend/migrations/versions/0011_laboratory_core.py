"""BE-40..47 laboratory core tables with tenant RLS.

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
    from app.db.base import Base
    from app.modules import lab_models  # noqa: F401
    tables = [
        Base.metadata.tables[name] for name in (
            "lab_exams", "lab_payers", "lab_prices", "lab_panels",
            "lab_supports", "lab_orders", "lab_collection_appointments",
            "lab_specimens", "lab_specimen_events",
        )
    ]
    Base.metadata.create_all(bind=op.get_bind(), tables=tables, checkfirst=True)
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in (
            "lab_exams", "lab_payers", "lab_prices", "lab_panels",
            "lab_supports", "lab_orders", "lab_collection_appointments",
            "lab_specimens", "lab_specimen_events",
        ):
            op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
            op.execute(sa.text(f"""
                CREATE POLICY tenant_isolation ON "{table}"
                USING (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
                WITH CHECK (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
            """))


def downgrade():
    bind = op.get_bind()
    names = (
        "lab_specimen_events", "lab_specimens", "lab_collection_appointments",
        "lab_orders", "lab_supports", "lab_panels", "lab_prices", "lab_payers", "lab_exams",
    )
    if bind.dialect.name == "postgresql":
        for table in names:
            op.execute(sa.text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
            op.execute(sa.text(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))
    from app.db.base import Base
    from app.modules import lab_models  # noqa: F401
    Base.metadata.drop_all(bind=bind, tables=[Base.metadata.tables[name] for name in names], checkfirst=True)
