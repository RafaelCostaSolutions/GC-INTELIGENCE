"""Persistent laboratory adapters, authorization checks and policies.

Revision ID: 0012
Revises: 0011
"""
from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

TABLES = (
    "lab_exam_versions", "lab_support_referrals", "lab_authorization_checks",
    "lab_specimen_policies", "lab_disposal_approvals", "lab_integration_configs",
)


def upgrade():
    from app.db.base import Base
    from app.modules import lab_models  # noqa: F401
    from app.modules import lab_integration_models  # noqa: F401
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[Base.metadata.tables[name] for name in TABLES],
        checkfirst=True,
    )
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
            op.execute(sa.text(f"""
                CREATE POLICY tenant_isolation ON "{table}"
                USING (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
                WITH CHECK (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
            """))


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(sa.text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
            op.execute(sa.text(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))
    from app.db.base import Base
    from app.modules import lab_models  # noqa: F401
    from app.modules import lab_integration_models  # noqa: F401
    Base.metadata.drop_all(
        bind=op.get_bind(),
        tables=[Base.metadata.tables[name] for name in reversed(TABLES)],
        checkfirst=True,
    )
