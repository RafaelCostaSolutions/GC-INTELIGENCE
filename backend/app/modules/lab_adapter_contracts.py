"""Typed extension contracts for real laboratory integrations.

No concrete network adapter is shipped here. Implementations must be registered
and validated before an integration can be enabled for a tenant.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class EligibilityRequest:
    tenant_id: int
    payer_id: int
    patient_reference: str
    exam_codes: list[str]
    service_date: str


@dataclass(frozen=True)
class EligibilityResponse:
    status: Literal["authorized", "denied", "pending", "not_required"]
    external_reference: str | None
    message: str | None
    raw_response_reference: str | None


@dataclass(frozen=True)
class SupportLabOrder:
    tenant_id: int
    internal_order_id: int
    external_patient_reference: str
    exam_codes: list[str]
    specimen_barcodes: list[str]


@dataclass(frozen=True)
class SupportLabDispatch:
    accepted: bool
    external_order_reference: str | None
    message: str | None


@dataclass(frozen=True)
class SupportLabResult:
    external_order_reference: str
    result_reference: str
    completed_at: str
    document_reference: str | None


@dataclass(frozen=True)
class LabelPrintJob:
    tenant_id: int
    barcode: str
    printer_key: str
    language: Literal["ZPL", "EPL", "PDF"]
    payload: str
    copies: int = 1


@dataclass(frozen=True)
class LabelPrintResult:
    accepted: bool
    job_reference: str | None
    message: str | None


class InsurerEligibilityAdapter(Protocol):
    async def check_eligibility(self, request: EligibilityRequest) -> EligibilityResponse:
        """Translate the internal request to the insurer's eligibility protocol."""


class SupportLaboratoryAdapter(Protocol):
    async def submit_order(self, order: SupportLabOrder) -> SupportLabDispatch:
        """Submit an order using the destination laboratory's supported protocol."""

    async def fetch_result(self, external_order_reference: str) -> SupportLabResult:
        """Retrieve or normalize a result from the destination laboratory."""


class LabelPrinterAdapter(Protocol):
    async def print_label(self, job: LabelPrintJob) -> LabelPrintResult:
        """Send a print job to a tenant-authorized physical printer."""
