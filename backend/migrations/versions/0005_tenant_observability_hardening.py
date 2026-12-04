"""Complete tenant coverage and institution classification.

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "hospitals",
        sa.Column("institution_type", sa.String(32), nullable=False, server_default="hospital"),
    )
    op.create_check_constraint(
        "ck_hospitals_institution_type",
        "hospitals",
        "institution_type IN ('hospital', 'clinic', 'diagnostic_lab', 'veterinary_lab')",
    )
    for table in ("refresh_tokens", "password_reset_tokens"):
        op.add_column(table, sa.Column("hospital_id", sa.Integer(), nullable=True))
        op.execute(sa.text(
            f"UPDATE {table} AS t SET hospital_id = u.hospital_id FROM users AS u WHERE u.id = t.user_id"
        ))
        op.alter_column(table, "hospital_id", nullable=False)
        op.create_foreign_key(f"fk_{table}_hospital_id_hospitals", table, "hospitals", ["hospital_id"], ["id"])
        op.create_index(f"ix_{table}_hospital_id", table, ["hospital_id"])

    op.add_column("laudo_files", sa.Column("signature_algorithm", sa.String(32), nullable=True))
    op.add_column("laudo_files", sa.Column("signature_key_id", sa.String(64), nullable=True))

    if op.get_bind().dialect.name != "postgresql":
        return

    for table in ("users", "refresh_tokens", "password_reset_tokens"):
        op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
        op.execute(sa.text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
        op.execute(sa.text(f"""
            CREATE POLICY tenant_isolation ON "{table}" FOR ALL
            USING (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
            WITH CHECK (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
        """))
        op.execute(sa.text(f"""
            CREATE POLICY auth_lookup ON "{table}" FOR SELECT
            USING (COALESCE(current_setting('app.auth_lookup', true), '') = 'on')
        """))


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        for table in ("password_reset_tokens", "refresh_tokens", "users"):
            op.execute(sa.text(f'DROP POLICY IF EXISTS auth_lookup ON "{table}"'))
            op.execute(sa.text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
            op.execute(sa.text(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))
    op.drop_column("laudo_files", "signature_key_id")
    op.drop_column("laudo_files", "signature_algorithm")
    for table in ("password_reset_tokens", "refresh_tokens"):
        op.drop_index(f"ix_{table}_hospital_id", table_name=table)
        op.drop_constraint(f"fk_{table}_hospital_id_hospitals", table, type_="foreignkey")
        op.drop_column(table, "hospital_id")
    op.drop_constraint("ck_hospitals_institution_type", "hospitals", type_="check")
    op.drop_column("hospitals", "institution_type")
