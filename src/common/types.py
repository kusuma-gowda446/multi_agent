"""Common enums and type constants for MedAgents.

Docs: docs/INTERFACES.md section 1 & docs/04-case-graph.md.
"""

from enum import Enum


class TrustTier(str, Enum):
    """Trust tier of evidence facts in the case graph (docs/04-case-graph.md section 3)."""

    T1 = "T1"  # Clinician-confirmed history/exam
    T2 = "T2"  # LIS electronic lab result
    T3 = "T3"  # Radiologist report
    T4 = "T4"  # OCR value after clinician confirmation
    T5 = "T5"  # Validated imaging model output
    T6 = "T6"  # Unconfirmed LLM / OCR / ASR extraction (does NOT move scores)


class Assertion(str, Enum):
    """Assertion state of a clinical finding."""

    PRESENT = "present"
    ABSENT = "absent"
    POSSIBLE = "possible"
    UNKNOWN = "unknown"


class VerdictResult(str, Enum):
    """Result of a verification check on a claim."""

    SUPPORT = "SUPPORT"
    REFUTE = "REFUTE"
    UNVERIFIABLE = "UNVERIFIABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class ClaimType(str, Enum):
    """Claim categories dispatched to verifiers (docs/08-verification.md section 3)."""

    FINDING_DISEASE_LINK = "FINDING_DISEASE_LINK"
    LAB_INTERPRETATION = "LAB_INTERPRETATION"
    DRUG_CAUSE = "DRUG_CAUSE"
    TEST_SAFETY = "TEST_SAFETY"
    FACT_CONSISTENCY = "FACT_CONSISTENCY"
    IMAGING_FINDING = "IMAGING_FINDING"
    MNM_STATUS = "MNM_STATUS"


class Band(str, Enum):
    """Probability display bands (docs/07-reasoning-and-scoring.md B6)."""

    HIGH = "HIGH"
    MODERATE = "MODERATE"
    LOW = "LOW"
    VERY_LOW = "VERY_LOW"
    UNSCORED = "UNSCORED"


class State(str, Enum):
    """Orchestrator states (docs/09-orchestrator.md section 1)."""

    INTAKE = "INTAKE"
    EXTRACT = "EXTRACT"
    CONFIRM = "CONFIRM"
    UPDATE_GRAPH = "UPDATE_GRAPH"
    IMAGING = "IMAGING"
    GENERATE = "GENERATE"
    VERIFY = "VERIFY"
    SCORE = "SCORE"
    ESCALATE = "ESCALATE"
    LOOP_CHECK = "LOOP_CHECK"
    PLAN = "PLAN"
    PRESENT = "PRESENT"
    WAIT_FOR_CLINICIAN = "WAIT_FOR_CLINICIAN"
    CLOSED = "CLOSED"
