"""Structured vitals form -> findings (direct field mapping, no LLM).

Owner: Poojitha (Data path, privacy and security).
Docs: docs/02-ingestion.md step 1 (structured forms are the most reliable path).
"""

from pydantic import BaseModel

from src.common.clock import IdFactory
from src.common.errors import ImplausibleValue
from src.common.models import Confirmation, Finding, Provenance
from src.common.types import TrustTier
from src.ingestion.coding import CONCEPT_MAP, check_and_normalize_measurement


class VitalsForm(BaseModel):
    """Nurse vitals form. Every field is optional."""

    temperature_c: float | None = None
    heart_rate: float | None = None
    systolic_bp: float | None = None
    diastolic_bp: float | None = None
    respiratory_rate: float | None = None
    spo2: float | None = None


_FIELDS = {
    "temperature_c": ("temperature", "Cel"),
    "heart_rate": ("heart rate", "/min"),
    "systolic_bp": ("blood pressure systolic", "mm[Hg]"),
    "diastolic_bp": ("blood pressure diastolic", "mm[Hg]"),
    "respiratory_rate": ("respiratory rate", "/min"),
    "spo2": ("spo2", "%"),
}


def findings_from_vitals(
    form: VitalsForm, encounter_id: str, source_id: str, id_factory: IdFactory
) -> list[Finding]:
    """Map each filled vitals field to a T1 finding. Raises ImplausibleValue for impossible values."""
    out: list[Finding] = []
    for field, (concept_key, unit) in _FIELDS.items():
        value = getattr(form, field)
        if value is None:
            continue
        concept = CONCEPT_MAP[concept_key]
        plaus = check_and_normalize_measurement(concept.code, value, unit)
        if not plaus.is_plausible:
            raise ImplausibleValue(plaus.warning or f"Implausible {field}: {value}")
        out.append(
            Finding(
                id=id_factory.new_id("f-vital"),
                encounter_id=encounter_id,
                kind="vital",
                code=concept,
                original_text=f"{field}={value}",
                value=plaus.normalized_value,
                unit=plaus.normalized_unit,
                reference_range=plaus.reference_range,
                interpretation=plaus.interpretation,
                assertion="present",
                onset_day=0,
                trend="single_value",
                provenance=Provenance(
                    source_id=source_id,
                    source_type="vitals_form",
                    extractor="vitals-form@0.1.0",
                    method="field_mapping",
                ),
                confidence=1.0,
                trust_tier=TrustTier.T1,
                confirmation=Confirmation(status="not_required"),
            )
        )
    return out
