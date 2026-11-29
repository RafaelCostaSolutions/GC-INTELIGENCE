"""Make audit trail append-only at PostgreSQL level.
Revision ID: 0007
Revises: 0006
"""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute(sa.text("CREATE OR REPLACE FUNCTION gc_audit_events_immutable() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION 'audit_events_are_append_only'; END; $$ LANGUAGE plpgsql"))
        op.execute(sa.text("CREATE TRIGGER trg_audit_events_immutable BEFORE UPDATE OR DELETE ON audit_events FOR EACH ROW EXECUTE FUNCTION gc_audit_events_immutable()"))

def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute(sa.text("DROP TRIGGER IF EXISTS trg_audit_events_immutable ON audit_events"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS gc_audit_events_immutable()"))
