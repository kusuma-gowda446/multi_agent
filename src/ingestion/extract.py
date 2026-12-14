"""Clinical fact extraction pipeline with exact span grounding, ConText negation, and routing.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/02-ingestion.md section 1 & docs/team/poojitha.md Phase 3 task 1.
"""

import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.common.clock import IdFactory, SequentialIdFactory
from src.common.errors import LLMInvalidOutput, LLMUnavailable
from src.common.llm import LLMClient
from src.common.models import (
    Confirmation,
    Finding,
    Provenance,
)
from src.common.span import span_check
from src.common.types import TrustTier
from src.ingestion.coding import check_and_normalize_measurement, normalize_concept

logger = logging.getLogger("medagents.ingestion")

EXTRACTION_OUTPUT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "ClinicalExtractionOutput",
    "type": "object",
    "required": ["extracted_items"],
    "additionalProperties": False,
    "properties": {
        "extracted_items": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "quote", "kind", "assertion"],
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string"},
                    "quote": {"type": "string"},
                    "kind": {
                        "type": "string",
                        "enum": [
                            "symptom",
                            "sign",
                            "vital",
                            "lab",
                            "exposure",
                            "history",
                            "medication_effect",
                        ],
                    },
                    "assertion": {
                        "type": "string",
                        "enum": [
                            "present",
                            "absent",
                            "possible",
                            "historical",
                            "family",
                            "unknown",
                        ],
                    },
                    "value": {"type": ["number", "string", "boolean", "null"]},
                    "unit": {"type": ["string", "null"]},
                    "onset_day": {"type": ["integer", "null"]},
                    "duration_days": {"type": ["number", "null"]},
                    "speaker": {
                        "type": ["string", "null"],
                        "enum": ["patient", "doctor", "nurse", "attendant", "unknown", None],
                    },
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        }
    },
}


class ExtractionResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    rejected_facts: list[dict[str, Any]] = Field(default_factory=list)
    needs_checkpoint_1: bool = False
    critical_values: list[str] = Field(default_factory=list)


# Clinical ConText Regex Patterns (Step 3: Negation & Context)
NEGATION_PATTERNS = [
    r"\bno\b",
    r"\bdenies\b",
    r"\bnegative\s+for\b",
    r"\bwithout\b",
    r"\brules?\s+out\b",
    r"\bnot\s+experiencing\b",
    r"\babsent\b",
    r"\bafebrile\b",
    r"\bno\s+complaints?\s+of\b",
]

POSSIBILITY_PATTERNS = [
    r"\?",
    r"\bsuspected\b",
    r"\bpossible\b",
    r"\bquery\b",
    r"\beval(uate)?\s+for\b",
    r"\brule\s+out\b",
]

HISTORICAL_PATTERNS = [
    r"\bpast\s+history\b",
    r"\bh/o\b",
    r"\bhistory\s+of\b",
    r"\bhad\b.*?\bin\s+\d{4}\b",
    r"\bprevious\s+episode\b",
]

FAMILY_PATTERNS = [
    r"\bfamily\s+history\b",
    r"\bf/h/o\b",
    r"\bmother\s+has\b",
    r"\bfather\s+has\b",
    r"\bsibling\s+has\b",
]


def _refine_assertion_with_context(
    source_text: str,
    char_start: int,
    initial_assertion: str,
) -> str:
    """Use Clinical ConText rules on the preceding text window to confirm or correct assertion."""
    window_start = max(0, char_start - 60)
    preceding_window = source_text[window_start:char_start].lower()
    # A trigger only applies within its own clause: "No vomiting. Retro-orbital pain"
    # must not negate the pain (ConText scope ends at punctuation and "but").
    preceding_window = re.split(r"[.;:\n]|\bbut\b|\bhowever\b", preceding_window)[-1]
    # "4 days history of fever" describes the current illness, not past history.
    if re.search(r"\d+\s*(days?|weeks?)\s+(of\s+)?history\s+of\b", preceding_window):
        preceding_window = re.sub(
            r"\d+\s*(days?|weeks?)\s+(of\s+)?history\s+of\b", " ", preceding_window
        )

    for pat in FAMILY_PATTERNS:
        if re.search(pat, preceding_window):
            return "family"

    for pat in HISTORICAL_PATTERNS:
        if re.search(pat, preceding_window):
            return "historical"

    for pat in NEGATION_PATTERNS:
        if re.search(pat, preceding_window):
            return "absent"

    for pat in POSSIBILITY_PATTERNS:
        if re.search(pat, preceding_window):
            return "possible"

    return initial_assertion


def _extract_timeline_from_phrase(phrase: str) -> tuple[int | None, float | None]:
    """Parse relative timeline offsets (e.g. 'for 4 days' -> onset_day=-4, duration=4)."""
    match = re.search(r"(\d+)\s*(days?|d)\s*(ago|prior|duration|history)?", phrase.lower())
    if match:
        days = int(match.group(1))
        return -days, float(days)
    return None, None


def extract_findings_from_text(
    document_text: str,
    document_id: str,
    encounter_id: str,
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
    ] = "clinical_note",
    llm: LLMClient | None = None,
    id_factory: IdFactory | None = None,
) -> ExtractionResult:
    """Execute full 6-step ingestion pipeline on clinical text input (docs/02 section 1)."""
    id_factory = id_factory or SequentialIdFactory()
    findings: list[Finding] = []
    rejected_facts: list[dict[str, Any]] = []
    critical_values: list[str] = []

    # Step 1: Extract items (LLM-first when configured; rule-based fallback only if LLM is off/unavailable)
    raw_items: list[dict[str, Any]] = []
    used_llm = False

    if llm is not None:
        inputs = {
            "document_text": document_text,
            "document_type": source_type,
        }
        try:
            res = llm.complete_json(
                role="proposer",
                prompt_id="extraction",
                prompt_version="v1",
                inputs=inputs,
                output_schema=EXTRACTION_OUTPUT_SCHEMA,
                max_retries=1,
            )
            raw_items = res.output.get("extracted_items", [])
            used_llm = True
        except (LLMUnavailable, LLMInvalidOutput) as exc:
            logger.warning("LLM extraction failed: %s. Using rule-based fallback.", exc)
            raw_items = []

    if not used_llm:
        # Rule-based fallback extractor for common clinical terms in fever scope
        rule_targets = [
            ("Fever", "symptom", "present"),
            ("Retro-orbital pain", "symptom", "present"),
            ("Skin rash", "sign", "present"),
            ("Petechiae", "sign", "present"),
            ("Myalgia", "symptom", "present"),
            ("Headache", "symptom", "present"),
            ("Jaundice", "sign", "present"),
            ("Eschar", "sign", "present"),
            ("Cough", "symptom", "present"),
            ("Dysuria", "symptom", "present"),
            ("Flank pain", "symptom", "present"),
            ("Neck stiffness", "sign", "present"),
            ("Vomiting", "symptom", "present"),
            ("Altered sensorium", "sign", "present"),
            ("Paddy field work", "exposure", "present"),
        ]
        synonyms = {
            "Retro-orbital pain": [
                "retro-orbital pain",
                "retro-orbital headache",
                "retroorbital pain",
                "pain behind the eyes",
            ],
            "Petechiae": ["petechiae", "petechial"],
            "Myalgia": ["myalgia", "body ache", "body pain"],
            "Skin rash": ["skin rash", "rash"],
            "Altered sensorium": ["altered sensorium", "confusion", "drowsy"],
            "Abdominal pain": ["severe abdominal pain", "abdominal pain"],
            "Conjunctival suffusion": ["conjunctival suffusion"],
            "Breathlessness": ["breathlessness", "shortness of breath"],
        }
        rule_targets += [
            ("Abdominal pain", "symptom", "present"),
            ("Conjunctival suffusion", "sign", "present"),
            ("Breathlessness", "symptom", "present"),
        ]
        for term, kind, default_assert in rule_targets:
            # Look for exact or negated occurrence of the term or a synonym
            surface = "|".join(
                re.escape(x)
                for x in sorted(synonyms.get(term, [term.lower()]), key=len, reverse=True)
            )
            pattern = rf"(\b(no|denies|without|negative for)\s+)?\b(?:{surface})\b"
            m = re.search(pattern, document_text.lower())
            if m:
                # Find original casing in document_text
                start, end = m.span()
                orig_quote = document_text[start:end]
                assertion = "absent" if m.group(1) else default_assert
                raw_items.append(
                    {
                        "name": term,
                        "quote": orig_quote,
                        "kind": kind,
                        "assertion": assertion,
                        "confidence": 0.95,
                    }
                )

        # Look for vitals & lab counts (e.g. Platelets: 85,000 /uL, Temp: 39.2 C)
        plt_m = re.search(
            r"platelets?\s*[:=]?\s*(\d+[\d,]*)\s*([a-zA-Z0-9*/]+)?", document_text, re.IGNORECASE
        )
        if plt_m:
            quote = plt_m.group(0)
            val_str = plt_m.group(1).replace(",", "")
            unit = plt_m.group(2) or "/uL"
            raw_items.append(
                {
                    "name": "Platelets",
                    "quote": quote,
                    "kind": "lab",
                    "assertion": "present",
                    "value": float(val_str),
                    "unit": unit,
                    "confidence": 0.98,
                }
            )

        temp_m = re.search(
            r"(temp(erature)?|fever)\s*[:=]?\s*(\d{2,3}(\.\d+)?)\s*([CFcf])?",
            document_text,
            re.IGNORECASE,
        )
        if temp_m:
            quote = temp_m.group(0)
            val = float(temp_m.group(3))
            unit = (
                "Cel"
                if (temp_m.group(5) and temp_m.group(5).upper() == "C") or val < 50.0
                else "degF"
            )
            raw_items.append(
                {
                    "name": "Temperature",
                    "quote": quote,
                    "kind": "vital",
                    "assertion": "present",
                    "value": val,
                    "unit": unit,
                    "confidence": 0.98,
                }
            )

    # Process each extracted item through Steps 2-6
    for item in raw_items:
        quote = item.get("quote", "").strip()
        name = item.get("name", "").strip()

        # Step 2: Grounding (Strict Character-for-Character Span Check)
        span = span_check(document_text, quote)
        if not span:
            # Hallmark hallucination rejection (02 section 1 Step 2)
            rejected_facts.append(
                {
                    "item": item,
                    "reason": "Span check failed: quote not found verbatim in source document",
                }
            )
            continue

        char_start, char_end = span.char_start, span.char_end

        # Step 3: Assertion (MedspaCy ConText rules)
        raw_assertion = item.get("assertion", "present")
        refined_assertion = _refine_assertion_with_context(document_text, char_start, raw_assertion)

        # Speaker check for transcripts
        speaker = item.get("speaker")
        if speaker == "doctor" and (
            "?" in quote or "any" in quote.lower() or "do you have" in quote.lower()
        ):
            refined_assertion = "unknown"

        # Step 4: Code & Normalise
        concept = normalize_concept(name)

        # Measurement & plausibility check
        raw_val = item.get("value")
        raw_unit = item.get("unit")
        plaus = check_and_normalize_measurement(concept.code, raw_val, raw_unit)
        if not plaus.is_plausible:
            rejected_facts.append(
                {
                    "item": item,
                    "reason": plaus.warning or "Physiologically implausible value",
                }
            )
            continue

        # Step 5: Timeline
        onset_day = item.get("onset_day")
        dur_days = item.get("duration_days")
        if onset_day is None:
            # Attempt to parse timeline from surrounding sentence
            sentence_start = max(0, document_text.rfind(".", 0, char_start) + 1)
            sentence_end = document_text.find(".", char_end)
            if sentence_end == -1:
                sentence_end = len(document_text)
            sentence = document_text[sentence_start:sentence_end]
            o_day, d_days = _extract_timeline_from_phrase(sentence)
            onset_day = o_day
            dur_days = d_days

        # Step 6: Route (Trust Tier and Checkpoint 1 assignment)
        is_critical = plaus.interpretation in ("critical_low", "critical_high")
        confidence = float(item.get("confidence", 0.90))

        if is_critical:
            critical_values.append(
                f"{concept.display} ({plaus.normalized_value} {plaus.normalized_unit})"
            )

        # Free text extractions start as T6 pending confirmation unless from vitals form / LIS
        if source_type in ("vitals_form", "lab_lis"):
            trust_tier = TrustTier.T1 if source_type == "vitals_form" else TrustTier.T2
            confirmation = Confirmation(status="not_required")
        else:
            trust_tier = TrustTier.T6
            confirmation = Confirmation(status="pending")

        finding_id = id_factory.new_id("f")
        finding = Finding(
            id=finding_id,
            encounter_id=encounter_id,
            kind=item.get("kind", "symptom"),
            code=concept,
            original_text=quote,
            value=plaus.normalized_value,
            unit=plaus.normalized_unit,
            reference_range=plaus.reference_range,
            interpretation=plaus.interpretation,
            assertion=refined_assertion,
            onset_day=onset_day,
            duration_days=dur_days,
            trend="single_value",
            provenance=Provenance(
                source_id=document_id,
                source_type=source_type,
                char_start=char_start,
                char_end=char_end,
                quote=quote,
                speaker=speaker,
                extractor="extractor@0.3.0",
                method="llm" if llm is not None else "rules",
            ),
            confidence=confidence,
            trust_tier=trust_tier,
            confirmation=confirmation,
        )
        findings.append(finding)

    needs_cp1 = any(f.trust_tier == TrustTier.T6 for f in findings) or len(critical_values) > 0

    return ExtractionResult(
        findings=findings,
        rejected_facts=rejected_facts,
        needs_checkpoint_1=needs_cp1,
        critical_values=critical_values,
    )
