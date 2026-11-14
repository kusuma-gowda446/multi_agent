"""Unit tests for shared models, JSON schema conformance, and basic validations.

Owner: Kusuma (Repository and Shared Setup), Poojitha (Finding), Deepa (LR), Hema (Verdict).
Docs: docs/INTERFACES.md section 1, docs/02-ingestion.md, docs/05-knowledge-base.md, docs/08-verification.md.
"""

import json
from pathlib import Path

import jsonschema

from src.common.models import (
    Claim,
    Finding,
    Hypothesis,
    LREntry,
    Verdict,
)
from src.common.types import Band, ClaimType, TrustTier, VerdictResult

SCHEMAS_DIR = Path(__file__).resolve().parents[2] / "schemas"


def load_schema(name: str) -> dict:
    with open(SCHEMAS_DIR / f"{name}.schema.json") as f:
        return json.load(f)


def test_finding_schema_and_model_conformance():
    """Poojitha Task: Validate example finding in 02-ingestion.md against JSON schema and Pydantic."""
    schema = load_schema("finding")
    example_finding_dict = {
        "id": "f-0007",
        "encounter_id": "enc-881",
        "kind": "lab",
        "code": {
            "system": "LOINC",
            "code": "777-3",
            "display": "Platelets [#/volume] in Blood by Automated count",
        },
        "value": 85,
        "unit": "10*3/uL",
        "reference_range": {"low": 150, "high": 410, "source": "local-lab"},
        "interpretation": "low",
        "assertion": "present",
        "onset_day": 0,
        "trend": "falling",
        "provenance": {
            "source_id": "doc-lab-2026-11-14-01",
            "source_type": "lab_pdf",
            "char_start": 412,
            "char_end": 431,
            "quote": "Platelet count 85",
            "extractor": "lab-pdf-parser@0.3.1",
            "method": "ocr",
        },
        "confidence": 0.93,
        "trust_tier": "T4",
        "confirmation": {
            "status": "confirmed",
            "by": "user-112",
            "at": "2026-11-14T10:22:05+05:30",
        },
    }

    # Validate against JSON Schema
    jsonschema.validate(instance=example_finding_dict, schema=schema)

    # Validate loading into Pydantic model
    finding = Finding.model_validate(example_finding_dict)
    assert finding.id == "f-0007"
    assert finding.trust_tier == TrustTier.T4
    assert finding.value == 85


def test_likelihood_ratio_schema_and_model_conformance():
    """Deepa Task: Validate lr-0042 against likelihood-ratio schema and Pydantic model."""
    schema = load_schema("likelihood-ratio")
    example_lr_dict = {
        "id": "lr-0042",
        "disease": {"system": "SNOMED-CT", "code": "38362002", "display": "Dengue"},
        "finding": {"system": "SNOMED-CT", "code": "267036007", "display": "Thrombocytopenia"},
        "finding_group": "cbc_dengue_pattern",
        "is_group_combined": False,
        "lr_positive": 3.0,
        "lr_negative": 0.5,
        "population": "adults with acute fever, endemic area, outpatient",
        "source": {"type": "study", "citation": "Simmons et al. NEJM 2012"},
        "quality": "moderate",
        "reviewed_by": ["clin-lead-01", "clin-02"],
        "version": "kb-0.1",
    }

    # Validate against JSON schema
    jsonschema.validate(instance=example_lr_dict, schema=schema)

    # Validate loading into Pydantic model
    lr_entry = LREntry.model_validate(example_lr_dict)
    assert lr_entry.id == "lr-0042"
    assert lr_entry.lr_positive == 3.0
    assert lr_entry.lr_negative == 0.5


def test_verdict_schema_and_model_conformance():
    """Hema Task: Validate example verdict from 08-verification.md."""
    schema = load_schema("verdict")
    example_verdict_dict = {
        "verdict_id": "v-0012",
        "claim_id": "c-0031",
        "claim_type": "FINDING_DISEASE_LINK",
        "result": "SUPPORT",
        "kb_entry": "lr-0042",
        "citation": {
            "source": "guideline-corpus@2026-10",
            "chunk_id": "who-dengue-s3-p12",
            "quote": "Thrombocytopenia is a prominent feature of acute dengue.",
        },
        "deterministic": True,
        "verifier": "kb-link-checker@0.2.0",
        "reason": "KB entry lr-0042 links thrombocytopenia to dengue in adults with acute fever",
        "latency_ms": 4,
    }

    # Validate against JSON schema
    jsonschema.validate(instance=example_verdict_dict, schema=schema)

    # Validate loading into Pydantic model
    verdict = Verdict.model_validate(example_verdict_dict)
    assert verdict.result == VerdictResult.SUPPORT
    assert verdict.deterministic is True


def test_claim_schema_and_model_conformance():
    """Hema Task: Validate claim against claim.schema.json and Pydantic model."""
    schema = load_schema("claim")
    example_claim_dict = {
        "claim_id": "c-0031",
        "encounter_id": "enc-881",
        "type": "FINDING_DISEASE_LINK",
        "finding_id": "f-0007",
        "hypothesis_id": "h-dengue",
        "proposed_relation": "supports",
        "proposed_by": "proposer@llm-A:prompt-v3",
        "round": 1,
    }

    jsonschema.validate(instance=example_claim_dict, schema=schema)
    claim = Claim.model_validate(example_claim_dict)
    assert claim.claim_id == "c-0031"
    assert claim.type == ClaimType.FINDING_DISEASE_LINK


def test_hypothesis_model_and_bands():
    """Kusuma Task: Hypothesis model handles bands and audit trail correctly."""
    hyp = Hypothesis(
        id="h-dengue",
        encounter_id="enc-881",
        name="Dengue",
        origin=["KB", "LLM"],
        must_not_miss=True,
        prior=0.20,
        p_raw=0.60,
        p_calibrated=0.55,
        band=Band.HIGH,
        status="active",
        round=1,
    )
    assert hyp.name == "Dengue"
    assert hyp.band == Band.HIGH
    assert hyp.must_not_miss is True
