"""Payer-specific panel pricing and order panel references.

Revision ID: 0013
Revises: 0012
"""
from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    op.add_column(
        "lab_orders",
        sa.Column("panel_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )
    from app.db.base import Base
    from app.modules import lab_models  # noqa: F401
    from app.modules import lab_integration_models  # noqa: F401
    Base.metadata.create_all(bind=bind, tables=[Base.metadata.tables["lab_panel_prices"]], checkfirst=True)
    if bind.dialect.name == "postgresql":
        op.execute(sa.text('ALTER TABLE "lab_panel_prices" ENABLE ROW LEVEL SECURITY'))
        op.execute(sa.text('ALTER TABLE "lab_panel_prices" FORCE ROW LEVEL SECURITY'))
        op.execute(sa.text("""
            CREATE POLICY tenant_isolation ON "lab_panel_prices"
            USING (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
            WITH CHECK (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
        """))


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text('DROP POLICY IF EXISTS tenant_isolation ON "lab_panel_prices"'))
        op.execute(sa.text('ALTER TABLE "lab_panel_prices" NO FORCE ROW LEVEL SECURITY'))
        op.execute(sa.text('ALTER TABLE "lab_panel_prices" DISABLE ROW LEVEL SECURITY'))
    from app.db.base import Base
    from app.modules import lab_models  # noqa: F401
    from app.modules import lab_integration_models  # noqa: F401
    Base.metadata.drop_all(bind=bind, tables=[Base.metadata.tables["lab_panel_prices"]], checkfirst=True)
    op.drop_column("lab_orders", "panel_ids")
