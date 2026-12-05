"""BE-10..26 clinical workflow tables and tenant RLS.

Revision ID: 0010
Revises: 0009
"""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "specialties",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("code", sa.String(30)),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("hospital_id", "name", name="uq_specialty_tenant_name"),
    )
    op.create_index("ix_specialties_hospital_id", "specialties", ["hospital_id"])

    op.create_table(
        "professional_specialties",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("professional_id", sa.Integer(), sa.ForeignKey("professionals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("specialty_id", sa.Integer(), sa.ForeignKey("specialties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("hospital_id", "professional_id", "specialty_id", name="uq_professional_specialty"),
    )
    op.create_index("ix_professional_specialties_hospital_id", "professional_specialties", ["hospital_id"])

    op.create_table(
        "professional_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("professional_id", sa.Integer(), sa.ForeignKey("professionals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("link_type", sa.String(40), nullable=False),
        sa.Column("description", sa.String(180)),
        sa.Column("starts_on", sa.Date()),
        sa.Column("ends_on", sa.Date()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_professional_links_hospital_id", "professional_links", ["hospital_id"])

    op.create_table(
        "rooms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("room_type", sa.String(40), nullable=False, server_default="consultorio"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("hospital_id", "name", name="uq_room_tenant_name"),
    )
    op.create_index("ix_rooms_hospital_id", "rooms", ["hospital_id"])

    op.create_table(
        "appointments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("professional_id", sa.Integer(), sa.ForeignKey("professionals.id"), nullable=False),
        sa.Column("room_id", sa.Integer(), sa.ForeignKey("rooms.id")),
        sa.Column("return_for_id", sa.Integer(), sa.ForeignKey("appointments.id")),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("status", sa.String(20), nullable=False, server_default="scheduled"),
        sa.Column("reason", sa.String(500)),
        sa.Column("checked_in_at", sa.DateTime(timezone=True)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('scheduled','checked_in','in_progress','completed','cancelled','no_show')", name="ck_appointment_status"),
    )
    op.create_index("ix_appointments_hospital_id", "appointments", ["hospital_id"])
    op.create_index("ix_appointment_tenant_start", "appointments", ["hospital_id", "scheduled_at"])
    op.create_index("ix_appointments_patient_id", "appointments", ["patient_id"])
    op.create_index("ix_appointments_professional_id", "appointments", ["professional_id"])

    op.create_table(
        "encounters",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("professional_id", sa.Integer(), sa.ForeignKey("professionals.id"), nullable=False),
        sa.Column("appointment_id", sa.Integer(), sa.ForeignKey("appointments.id")),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("hospital_id", "appointment_id", name="uq_encounter_appointment"),
    )
    op.create_index("ix_encounters_hospital_id", "encounters", ["hospital_id"])
    op.create_index("ix_encounters_patient_id", "encounters", ["patient_id"])

    op.create_table(
        "clinical_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("encounter_id", sa.Integer(), sa.ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("note_type", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("note_type IN ('anamnesis','evolution')", name="ck_clinical_note_type"),
    )
    op.create_index("ix_clinical_notes_hospital_id", "clinical_notes", ["hospital_id"])
    op.create_index("ix_clinical_notes_encounter_id", "clinical_notes", ["encounter_id"])

    op.create_table(
        "patient_allergies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("substance", sa.String(160), nullable=False),
        sa.Column("reaction", sa.String(300)),
        sa.Column("severity", sa.String(16), nullable=False, server_default="unknown"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("recorded_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("hospital_id", "patient_id", "substance", name="uq_patient_allergy"),
    )
    op.create_index("ix_patient_allergies_hospital_id", "patient_allergies", ["hospital_id"])
    op.create_index("ix_patient_allergies_patient_id", "patient_allergies", ["patient_id"])

    op.create_table(
        "medication_interaction_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ingredient_a", sa.String(160), nullable=False),
        sa.Column("ingredient_b", sa.String(160), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False, server_default="warning"),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("source_reference", sa.String(300)),
        sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("hospital_id", "ingredient_a", "ingredient_b", name="uq_med_interaction_rule"),
    )
    op.create_index("ix_medication_interaction_rules_hospital_id", "medication_interaction_rules", ["hospital_id"])

    op.create_table(
        "prescriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("professional_id", sa.Integer(), sa.ForeignKey("professionals.id"), nullable=False),
        sa.Column("encounter_id", sa.Integer(), sa.ForeignKey("encounters.id")),
        sa.Column("prescription_type", sa.String(24), nullable=False, server_default="standard"),
        sa.Column("control_number", sa.String(48), unique=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("instructions", sa.Text()),
        sa.Column("signed_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("signed_at", sa.DateTime(timezone=True)),
        sa.Column("signature_hash", sa.String(64)),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('draft','signed','cancelled')", name="ck_prescription_status"),
    )
    op.create_index("ix_prescriptions_hospital_id", "prescriptions", ["hospital_id"])
    op.create_index("ix_prescription_tenant_patient", "prescriptions", ["hospital_id", "patient_id", "created_at"])
    op.create_index("ix_prescriptions_patient_id", "prescriptions", ["patient_id"])

    op.create_table(
        "prescription_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("instructions", sa.Text()),
        sa.Column("favorite", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_prescription_templates_hospital_id", "prescription_templates", ["hospital_id"])

    op.create_table(
        "medication_safety_alerts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("prescription_id", sa.Integer(), sa.ForeignKey("prescriptions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("alert_type", sa.String(20), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("acknowledged", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_medication_safety_alerts_hospital_id", "medication_safety_alerts", ["hospital_id"])
    op.create_index("ix_medication_safety_alerts_patient_id", "medication_safety_alerts", ["patient_id"])

    op.create_table(
        "exam_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("requesting_professional_id", sa.Integer(), sa.ForeignKey("professionals.id"), nullable=False),
        sa.Column("destination_hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id")),
        sa.Column("encounter_id", sa.Integer(), sa.ForeignKey("encounters.id")),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("patient_context", sa.JSON()),
        sa.Column("clinical_justification", sa.Text()),
        sa.Column("priority", sa.String(16), nullable=False, server_default="routine"),
        sa.Column("status", sa.String(16), nullable=False, server_default="requested"),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('requested','accepted','collected','completed','cancelled')", name="ck_exam_order_status"),
    )
    op.create_index("ix_exam_orders_hospital_id", "exam_orders", ["hospital_id"])
    op.create_index("ix_exam_orders_patient_id", "exam_orders", ["patient_id"])

    op.create_table(
        "prescription_deliveries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("prescription_id", sa.Integer(), sa.ForeignKey("prescriptions.id")),
        sa.Column("exam_order_id", sa.Integer(), sa.ForeignKey("exam_orders.id")),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False, server_default="whatsapp"),
        sa.Column("destination_masked", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("provider_message_id", sa.String(120)),
        sa.Column("error_code", sa.String(80)),
        sa.Column("requested_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_prescription_deliveries_hospital_id", "prescription_deliveries", ["hospital_id"])

    op.create_table(
        "communication_consents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("recorded_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("hospital_id", "patient_id", "channel", name="uq_communication_consent"),
    )
    op.create_index("ix_communication_consents_hospital_id", "communication_consents", ["hospital_id"])

    if op.get_bind().dialect.name == "postgresql":
        tenant_tables = (
            "specialties", "professional_specialties", "professional_links", "rooms",
            "appointments", "encounters", "clinical_notes", "patient_allergies",
            "medication_interaction_rules", "prescriptions", "prescription_templates",
            "medication_safety_alerts", "exam_orders", "prescription_deliveries",
            "communication_consents",
        )
        for table in tenant_tables:
            op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
            if table == "exam_orders":
                op.execute(sa.text("""CREATE POLICY tenant_isolation ON exam_orders FOR SELECT
                    USING (
                        hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer
                        OR destination_hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer
                    )"""))
            else:
                op.execute(sa.text(f"""CREATE POLICY tenant_isolation ON "{table}" FOR ALL
                    USING (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
                    WITH CHECK (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)"""))
        op.execute(sa.text("""CREATE POLICY exam_orders_insert_source ON exam_orders FOR INSERT
            WITH CHECK (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)"""))
        op.execute(sa.text("""CREATE POLICY exam_orders_update_source ON exam_orders FOR UPDATE
            USING (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
            WITH CHECK (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)"""))
        op.execute(sa.text("""CREATE POLICY exam_orders_update_destination ON exam_orders FOR UPDATE
            USING (destination_hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)
            WITH CHECK (destination_hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::integer)"""))
        op.execute(sa.text(
            "CREATE FUNCTION gc_prevent_clinical_note_mutation() RETURNS trigger "
            "LANGUAGE plpgsql AS 'BEGIN RAISE EXCEPTION ''clinical_note_append_only''; END;'"
        ))
        op.execute(sa.text(
            "CREATE TRIGGER trg_clinical_note_append_only "
            "BEFORE UPDATE OR DELETE ON clinical_notes "
            "FOR EACH ROW EXECUTE FUNCTION gc_prevent_clinical_note_mutation()"
        ))
        op.execute(sa.text(
            "CREATE FUNCTION gc_restrict_destination_exam_order_update() RETURNS trigger "
            "LANGUAGE plpgsql AS 'DECLARE tenant_id integer; BEGIN "
            "tenant_id := NULLIF(current_setting(''app.current_hospital_id'', true), '''')::integer; "
            "IF OLD.hospital_id <> tenant_id AND OLD.destination_hospital_id = tenant_id "
            "AND (to_jsonb(NEW) - ''status'') IS DISTINCT FROM (to_jsonb(OLD) - ''status'') "
            "THEN RAISE EXCEPTION ''destination_may_only_update_exam_order_status''; END IF; "
            "RETURN NEW; END;'"
        ))
        op.execute(sa.text(
            "CREATE TRIGGER trg_restrict_destination_exam_order_update "
            "BEFORE UPDATE ON exam_orders FOR EACH ROW "
            "EXECUTE FUNCTION gc_restrict_destination_exam_order_update()"
        ))
        op.execute(sa.text(
            "CREATE FUNCTION gc_prevent_signed_prescription_mutation() RETURNS trigger "
            "LANGUAGE plpgsql AS 'BEGIN "
            "IF OLD.status = ''signed'' THEN RAISE EXCEPTION ''signed_prescription_immutable''; END IF; "
            "IF TG_OP = ''DELETE'' THEN RETURN OLD; END IF; "
            "RETURN NEW; END;'"
        ))
        op.execute(sa.text(
            "CREATE TRIGGER trg_signed_prescription_immutable "
            "BEFORE UPDATE OR DELETE ON prescriptions "
            "FOR EACH ROW EXECUTE FUNCTION gc_prevent_signed_prescription_mutation()"
        ))


def downgrade():
    tenant_tables = (
        "communication_consents", "prescription_deliveries", "exam_orders",
        "medication_safety_alerts", "prescription_templates", "prescriptions",
        "medication_interaction_rules", "patient_allergies", "clinical_notes",
        "encounters", "appointments", "rooms", "professional_links",
        "professional_specialties", "specialties",
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(sa.text("DROP POLICY IF EXISTS exam_orders_insert_source ON exam_orders"))
        op.execute(sa.text("DROP POLICY IF EXISTS exam_orders_update_source ON exam_orders"))
        op.execute(sa.text("DROP POLICY IF EXISTS exam_orders_update_destination ON exam_orders"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS trg_restrict_destination_exam_order_update ON exam_orders"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS gc_restrict_destination_exam_order_update()"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS trg_clinical_note_append_only ON clinical_notes"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS gc_prevent_clinical_note_mutation()"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS trg_signed_prescription_immutable ON prescriptions"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS gc_prevent_signed_prescription_mutation()"))
        for table in tenant_tables:
            op.execute(sa.text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
            op.execute(sa.text(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY'))
            op.execute(sa.text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))
    for table in tenant_tables:
        op.drop_table(table)
