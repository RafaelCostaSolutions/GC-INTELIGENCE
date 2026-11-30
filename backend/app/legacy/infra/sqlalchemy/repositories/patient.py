import re

from sqlalchemy.orm import Session

from app.legacy.errors import ApiError

from app.legacy.infra.sqlalchemy.models import models
from app.legacy.schema import schemas

FIELDS = ["name", "cpf", "birth_date", "sex", "phone", "email", "address",
          "insurance", "insurance_card", "guardian_name", "guardian_phone"]


class PatientRepository():
    """CRUD for patients. EVERY query filters by hospital_id,
    so a hospital never sees another hospital's patients (GC-5)."""

    def __init__(self, db: Session, hospital_id: int):
        self.db = db
        self.hospital_id = hospital_id

    def _normalized_cpf(self, value):
        if not value:
            return None
        digits = re.sub(r"\D", "", value)
        # Preserve compatibility with historical records imported before CPF validation.
        # New clients should submit the complete 11-digit CPF; oversized values are rejected.
        if len(digits) > 11:
            raise ApiError(422, "INVALID_CPF", "CPF não pode conter mais de 11 dígitos")
        return digits

    def create(self, patient: schemas.Patient):
        cpf = self._normalized_cpf(patient.cpf)
        if cpf and self.db.query(models.Patient).filter_by(
            hospital_id=self.hospital_id, cpf=cpf
        ).first():
            raise ApiError(409, "PATIENT_CPF_EXISTS", "Já existe paciente com este CPF nesta instituição")
        db_patient = models.Patient(hospital_id=self.hospital_id)
        for field in FIELDS:
            setattr(db_patient, field, cpf if field == "cpf" else getattr(patient, field))
        self.db.add(db_patient)
        self.db.commit()
        self.db.refresh(db_patient)
        return db_patient

    def list_all(self):
        return (self.db.query(models.Patient)
                .filter(models.Patient.hospital_id == self.hospital_id, models.Patient.active.is_(True))
                .all())

    def get(self, id: int):
        return (self.db.query(models.Patient)
                .filter(models.Patient.id == id, models.Patient.hospital_id == self.hospital_id)
                .first())

    def update(self, id: int, patient: schemas.Patient):
        db_patient = self.get(id)
        if db_patient:
            cpf = self._normalized_cpf(patient.cpf)
            duplicate = self.db.query(models.Patient).filter(
                models.Patient.hospital_id == self.hospital_id,
                models.Patient.cpf == cpf,
                models.Patient.id != id,
            ).first() if cpf else None
            if duplicate:
                raise ApiError(409, "PATIENT_CPF_EXISTS", "Já existe paciente com este CPF nesta instituição")
            for field in FIELDS:
                setattr(db_patient, field, cpf if field == "cpf" else getattr(patient, field))
            self.db.commit()
            self.db.refresh(db_patient)
        return db_patient

    def deactivate(self, id: int):
        # Health records are never really deleted: they are only marked inactive.
        db_patient = self.get(id)
        if db_patient:
            db_patient.active = False
            self.db.commit()
        return db_patient
