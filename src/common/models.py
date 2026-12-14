"""Pydantic models for Finding, Hypothesis, Verdict, LREntry, and Claim.

Docs: docs/INTERFACES.md sections 1-3 and schemas/*.schema.json.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

from src.common.types import Band, ClaimType, TrustTier, VerdictResult


class Concept(BaseModel):
    """Clinical concept identifier (SNOMED-CT, LOINC, or LOCAL)."""

    system: Literal["SNOMED-CT", "LOINC", "LOCAL"]
    code: str
    display: str


class ReferenceRange(BaseModel):
    """Lab test reference range."""

    low: float | None = None
    high: float | None = None
    source: Literal["local-lab", "kb-default"] = "local-lab"


class Provenance(BaseModel):
    """Provenance tracking for each clinical finding."""

    source_id: str
    source_type: Literal[
        "vitals_form",
        "exam_form",
        "intake_form",
        "transcript",
        "clinical_note",
        "lab_lis",
        "lab_pdf",
        "lab_photo",
        "ehr_feed",
        "pharmacy",
        "imaging_model",
        "radiology_report",
    ]
    fhir_resource: str | None = None
    char_start: int | None = None
    char_end: int | None = None
    quote: str | None = None
    speaker: Literal["patient", "doctor", "nurse", "attendant", "unknown"] | None = None
    timestamp_in_source: str | None = None
    extractor: str
    method: Literal["field_mapping", "rules", "llm", "ocr", "asr", "model"]


class Confirmation(BaseModel):
    """Human confirmation state for a finding (Checkpoint 1)."""

    status: Literal["not_required", "pending", "confirmed", "edited", "rejected"]
    by: str | None = None
    at: str | None = None
    original_value: Any = None


class Finding(BaseModel):
    """One clinical finding about the patient (schemas/finding.schema.json)."""

    id: str
    encounter_id: str
    kind: Literal[
        "symptom",
        "sign",
        "vital",
        "lab",
        "exposure",
        "history",
        "medication_effect",
        "imaging",
    ]
    code: Concept
    original_text: str | None = None
    value: float | str | bool | None = None
    unit: str | None = None
    reference_range: ReferenceRange | None = None
    interpretation: (
        Literal[
            "low",
            "normal",
            "high",
            "critical_low",
            "critical_high",
            "abnormal",
            "not_applicable",
        ]
        | None
    ) = None
    assertion: Literal["present", "absent", "possible", "historical", "family", "unknown"]
    onset_day: int | None = None
    duration_days: float | None = None
    trend: Literal["rising", "falling", "stable", "single_value", "unknown"] | None = None
    finding_group: str | None = None
    provenance: Provenance
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    trust_tier: TrustTier
    confirmation: Confirmation


class LRUsed(BaseModel):
    """Record of an LR applied to a hypothesis score trail."""

    finding_or_group: str
    lr: float = Field(gt=0.0)
    kb_entry: str
    verdict_id: str


class Hypothesis(BaseModel):
    """One candidate diagnosis and its scores (schemas/hypothesis.schema.json)."""

    id: str
    encounter_id: str
    name: str
    code: Concept | None = None
    icd10: str | None = None
    origin: list[Literal["KB", "MNM", "LLM", "DRUG_CHECKER", "CLINICIAN"]]
    must_not_miss: bool
    rationale: str | None = None
    prior: float | None = Field(default=None, ge=0.0, le=1.0)
    p_raw: float | None = Field(default=None, ge=0.0, le=1.0)
    p_calibrated: float | None = Field(default=None, ge=0.0, le=1.0)
    band: Band = Band.UNSCORED
    lr_trail: list[LRUsed] = Field(default_factory=list)
    status: Literal["active", "ruled_out", "confirmed_by_clinician", "rejected_by_clinician"] = (
        "active"
    )
    ruled_out_by: str | None = None
    kb_version: str | None = None
    calibration_version: str | None = None
    round: int = Field(default=0, ge=0)


def hypothesis_id(name: str) -> str:
    """Stable hypothesis id from a diagnosis name, shared by every component."""
    return "h-" + "-".join(name.lower().replace("/", " ").split())


class Claim(BaseModel):
    """One claim submitted to verifiers (schemas/claim.schema.json)."""

    claim_id: str
    encounter_id: str
    type: ClaimType
    finding_id: str | None = None
    hypothesis_id: str | None = None
    test_code: str | None = None
    proposed_relation: Literal["supports", "refutes"] | None = None
    proposed_by: str
    round: int = Field(default=0, ge=0)


class Citation(BaseModel):
    """Exact quotation citation for a verdict, optionally grounded in PubMed."""

    source: str
    chunk_id: str
    quote: str
    pmid: str | None = None
    doi: str | None = None
    url: str | None = None
    title: str | None = None
    authors: str | None = None
    journal: str | None = None
    year: str | None = None
    grounded: bool = True


class Verdict(BaseModel):
    """One verifier outcome for a claim (schemas/verdict.schema.json)."""

    verdict_id: str
    claim_id: str
    claim_type: ClaimType | None = None
    result: VerdictResult
    kb_entry: str | None = None
    rule_id: str | None = None
    citation: Citation | None = None
    deterministic: bool
    verifier: str
    model: str | None = None
    reason: str
    unverifiable_reason: (
        Literal[
            "no_source_found",
            "tool_unavailable",
            "conflicting_sources",
            "judges_disagree",
            "out_of_scope",
        ]
        | None
    ) = None
    latency_ms: int = Field(default=0, ge=0)


class LRSource(BaseModel):
    """Source reference for a likelihood ratio."""

    type: Literal[
        "systematic_review",
        "study",
        "rational_clinical_exam",
        "local_data",
        "model_validation",
        "expert_opinion",
    ]
    citation: str
    doi: str | None = None
    pmid: str | None = None
    pubmed_url: str | None = None
    title: str | None = None
    abstract_quote: str | None = None


class ValidDays(BaseModel):
    """Time window when an LR/test is valid."""

    from_: int = Field(alias="from")
    to: int


class LREntry(BaseModel):
    """One likelihood ratio entry in the KB (schemas/likelihood-ratio.schema.json)."""

    id: str
    disease: Concept
    finding: Concept
    finding_group: str | None = None
    is_group_combined: bool = False
    lr_positive: float | None = Field(default=None, gt=0.0)
    lr_negative: float | None = Field(default=None, gt=0.0)
    sensitivity: float | None = Field(default=None, ge=0.0, le=1.0)
    specificity: float | None = Field(default=None, ge=0.0, le=1.0)
    valid_illness_days: ValidDays | None = None
    population: str
    source: LRSource
    quality: Literal["high", "moderate", "low", "expert-opinion"]
    reviewed_by: list[str] = Field(min_length=2)
    version: str
    notes: str | None = None


class PatientContext(BaseModel):
    """Patient demographic and clinical presentation context."""

    age: int
    sex: str
    region: str
    season: str
    setting: str
    presenting_complaint: str
    illness_day: int
    occupation: str | None = None
