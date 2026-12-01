"""Request and response contracts for GC-144."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SignatoryRole = Literal["patient", "guardian", "professional", "witness"]
Severity = Literal["low", "moderate", "severe"]


class ConsentTermCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    version: str = Field(min_length=1, max_length=20)
    content: str = Field(min_length=10)


class ConsentTermOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    version: str
    content: str
    active: bool
    created_by: int
    created_at: datetime


class SignatoryIn(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    role: SignatoryRole
    document: str | None = Field(default=None, max_length=20)


class SignatoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    role: str
    document: str | None
    signed_at: datetime


class PatientConsentCreate(BaseModel):
    term_id: int = Field(gt=0)
    encounter_id: int | None = Field(default=None, gt=0)
    signatories: list[SignatoryIn] = Field(min_length=1)


class ConsentRevoke(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class PatientConsentOut(BaseModel):
    id: int
    patient_id: int
    term_id: int
    term_title: str
    term_version: str
    encounter_id: int | None
    status: str
    signed_at: datetime
    recorded_by: int
    revoked_at: datetime | None
    revocation_reason: str | None
    signatories: list[SignatoryOut]


class IncidentCreate(BaseModel):
    description: str = Field(min_length=5)
    severity: Severity
    actions_taken: str | None = None
    occurred_at: datetime


class IncidentUpdate(BaseModel):
    description: str | None = Field(default=None, min_length=5)
    severity: Severity | None = None
    actions_taken: str | None = None


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    encounter_id: int
    patient_id: int
    description: str
    severity: str
    actions_taken: str | None
    occurred_at: datetime
    reported_by: int
    created_at: datetime
