"""Tables for consent terms, signed consents and encounter incidents (GC-144).

Every table has hospital_id, so the PostgreSQL RLS policy keeps each
institution's data separate. Nothing here is hard-deleted: terms and
incidents are deactivated and consents are revoked.
"""
from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer,
    String, Text, UniqueConstraint, func, true,
)

from app.db.base import Base


class ConsentTerm(Base):
    """A consent form model, for example "Termo de consentimento para sedação", v2."""

    __tablename__ = "consent_terms"
    __table_args__ = (
        UniqueConstraint("hospital_id", "title", "version", name="uq_consent_term_version"),
    )

    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    version = Column(String(20), nullable=False)
    content = Column(Text, nullable=False)
    active = Column(Boolean, nullable=False, server_default=true())
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class PatientConsent(Base):
    """A term signed for one patient, optionally during an encounter."""

    __tablename__ = "patient_consents"
    __table_args__ = (
        CheckConstraint("status IN ('signed', 'revoked')", name="ck_patient_consent_status"),
        Index("ix_patient_consent_tenant_patient", "hospital_id", "patient_id"),
    )

    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    term_id = Column(Integer, ForeignKey("consent_terms.id"), nullable=False)
    encounter_id = Column(Integer, ForeignKey("encounters.id"), nullable=True)
    # Copied from the term when it is signed, so the record keeps the exact version.
    term_version = Column(String(20), nullable=False)
    status = Column(String(10), nullable=False, server_default="signed")
    signed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    recorded_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    revoked_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    revocation_reason = Column(String(500), nullable=True)


class ConsentSignatory(Base):
    """Someone who signed a consent: the patient, a guardian, a professional or a witness."""

    __tablename__ = "consent_signatories"
    __table_args__ = (
        CheckConstraint(
            "role IN ('patient', 'guardian', 'professional', 'witness')",
            name="ck_consent_signatory_role",
        ),
    )

    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    consent_id = Column(Integer, ForeignKey("patient_consents.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(150), nullable=False)
    role = Column(String(20), nullable=False)
    document = Column(String(20), nullable=True)  # CPF or council registry
    signed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class EncounterIncident(Base):
    """Something that went wrong during an encounter or procedure."""

    __tablename__ = "encounter_incidents"
    __table_args__ = (
        CheckConstraint("severity IN ('low', 'moderate', 'severe')", name="ck_encounter_incident_severity"),
    )

    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    encounter_id = Column(Integer, ForeignKey("encounters.id"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    description = Column(Text, nullable=False)
    severity = Column(String(10), nullable=False)
    actions_taken = Column(Text, nullable=True)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    reported_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    active = Column(Boolean, nullable=False, server_default=true())
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
