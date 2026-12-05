"""PostgreSQL RLS integration test using a non-owner, non-superuser role."""
import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError


@pytest.mark.skipif(
    not os.getenv("GC_RLS_TEST_DATABASE_URL"),
    reason="requires disposable PostgreSQL database (GC_RLS_TEST_DATABASE_URL)",
)
def test_postgres_rls_blocks_cross_tenant_reads_and_writes():
    engine = create_engine(os.environ["GC_RLS_TEST_DATABASE_URL"])
    suffix = uuid.uuid4().hex
    table = f"gc_rls_test_{suffix}"
    role = f"gc_rls_role_{suffix}"

    try:
        with engine.connect() as conn:
            conn.execute(text(f'CREATE ROLE "{role}" NOLOGIN'))
            conn.execute(text(
                f'CREATE TABLE "{table}" (id integer PRIMARY KEY, hospital_id integer NOT NULL, value text NOT NULL)'
            ))
            conn.execute(text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
            conn.execute(text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
            conn.execute(text(
                f"""CREATE POLICY tenant_isolation ON "{table}"
                USING (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
                WITH CHECK (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)"""
            ))
            conn.execute(text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON "{table}" TO "{role}"'))
            conn.commit()

            conn.execute(text(f'SET ROLE "{role}"'))
            conn.execute(text("SELECT set_config('app.current_hospital_id', '101', false)"))
            conn.execute(text(f'INSERT INTO "{table}" VALUES (1, 101, \'tenant A\')'))
            conn.commit()

            conn.execute(text("SELECT set_config('app.current_hospital_id', '202', false)"))
            conn.execute(text(f'INSERT INTO "{table}" VALUES (2, 202, \'tenant B\')'))
            conn.commit()

            conn.execute(text("SELECT set_config('app.current_hospital_id', '101', false)"))
            visible = conn.execute(text(f'SELECT hospital_id, value FROM "{table}"')).all()
            assert visible == [(101, "tenant A")]

            with pytest.raises(DBAPIError):
                conn.execute(text(f'INSERT INTO "{table}" VALUES (3, 202, \'forbidden\')'))
            conn.rollback()
            conn.execute(text("SELECT set_config('app.current_hospital_id', '', false)"))
            assert conn.execute(text(f'SELECT id FROM "{table}"')).all() == []
            conn.commit()
            conn.execute(text("RESET ROLE"))
            conn.commit()
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP TABLE IF EXISTS "{table}"'))
            conn.execute(text(f'DROP ROLE IF EXISTS "{role}"'))
        engine.dispose()


TENANT_TABLES = {
    "users", "refresh_tokens", "password_reset_tokens",
    "patients", "professionals", "laudo_files",
    "user_preferences", "alert_states", "workforce_records",
    "role_permission_grants", "finance_transactions", "audit_events",
    "report_jobs", "webhook_endpoints", "integration_events",
    "equipment", "preventive_maintenance", "operational_alerts",
    "specialties", "professional_specialties", "professional_links", "rooms",
    "appointments", "encounters", "clinical_notes", "patient_allergies",
    "medication_interaction_rules", "prescriptions", "prescription_templates",
    "medication_safety_alerts", "exam_orders", "prescription_deliveries",
    "communication_consents",
}


@pytest.mark.skipif(
    not os.getenv("GC_RLS_TEST_DATABASE_URL"),
    reason="requires PostgreSQL after Alembic migrations",
)
def test_all_tenant_tables_have_forced_rls_and_expected_policies():
    engine = create_engine(os.environ["GC_RLS_TEST_DATABASE_URL"])
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = current_schema()
                  AND c.relname = ANY(:tables)
            """), {"tables": list(TENANT_TABLES)}).all()
            actual = {name for name, enabled, forced in rows if enabled and forced}
            assert actual == TENANT_TABLES

            policies = conn.execute(text("""
                SELECT tablename, policyname
                FROM pg_policies
                WHERE schemaname = current_schema()
            """)).all()
            policy_set = {(table, policy) for table, policy in policies}
            for table in TENANT_TABLES:
                assert (table, "tenant_isolation") in policy_set
            assert ("exam_orders", "exam_orders_insert_source") in policy_set
            assert ("exam_orders", "exam_orders_update_source") in policy_set
            assert ("exam_orders", "exam_orders_update_destination") in policy_set
            for table in ("users", "refresh_tokens", "password_reset_tokens"):
                assert (table, "auth_lookup") in policy_set
    finally:
        engine.dispose()


@pytest.mark.skipif(
    not os.getenv("GC_RLS_TEST_DATABASE_URL"),
    reason="requires PostgreSQL after role bootstrap and Alembic migrations",
)
def test_runtime_role_is_non_privileged_and_has_required_grants():
    engine = create_engine(os.environ["GC_RLS_TEST_DATABASE_URL"])
    try:
        with engine.connect() as conn:
            role = conn.execute(text("""
                SELECT rolsuper, rolbypassrls
                FROM pg_roles WHERE rolname = 'gc_app'
            """)).one()
            assert role.rolsuper is False
            assert role.rolbypassrls is False
            for table in TENANT_TABLES:
                can_select = conn.execute(
                    text("SELECT has_table_privilege('gc_app', :table_name, 'SELECT')"),
                    {"table_name": table},
                ).scalar_one()
                assert can_select is True
    finally:
        engine.dispose()
