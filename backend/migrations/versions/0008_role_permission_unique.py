"""Add uniqueness for tenant-scoped role permissions.
Revision ID: 0008
Revises: 0007
"""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

def upgrade():
    op.create_unique_constraint("uq_role_permission_tenant_role_permission", "role_permission_grants", ["hospital_id", "role", "permission"])

def downgrade():
    op.drop_constraint("uq_role_permission_tenant_role_permission", "role_permission_grants", type_="unique")
