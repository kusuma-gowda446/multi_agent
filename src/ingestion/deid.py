"""De-identification pipeline with Indian healthcare identifier recognizers.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/03-privacy-security.md sections 1-3 & docs/team/poojitha.md Phase 3 task 2.
"""

import re
from typing import Any

from pydantic import BaseModel, Field


class DeidEntity(BaseModel):
    entity_type: str
    start: int
    end: int
    text: str
    replacement: str


class DeidResult(BaseModel):
    clean_text: str
    entities_found: list[DeidEntity] = Field(default_factory=list)
    entity_counts: dict[str, int] = Field(default_factory=dict)


# Specialized Regex Recognizers for Indian Healthcare Identifiers
RECOGNIZERS: dict[str, tuple[re.Pattern, str]] = {
    # 1. Aadhaar Number: 12 digits formatted as XXXX XXXX XXXX or continuous 12 digits
    "AADHAAR": (
        re.compile(r"\b[2-9]\d{3}\s\d{4}\s\d{4}\b|\b[2-9]\d{11}\b"),
        "<REDACTED_AADHAAR>",
    ),
    # 2. ABHA ID (Ayushman Bharat Health Account): 14 digits e.g. 12-3456-7890-1234
    "ABHA_ID": (
        re.compile(r"\b\d{2}-\d{4}-\d{4}-\d{4}\b|\b\d{14}\b"),
        "<REDACTED_ABHA>",
    ),
    # 3. Hospital MRN / UHID / IPD / OPD numbers
    "MRN_UHID": (
        re.compile(r"\b(MRN|UHID|IPD|OPD|REG|CR\s*NO)[\s:/-]*[A-Z0-9-]{4,15}\b", re.IGNORECASE),
        "<REDACTED_MRN>",
    ),
    # 4. Indian Phone Numbers (+91 or starting with 6-9)
    "PHONE_NUMBER": (
        re.compile(
            r"(\+91[\-\s]?)?[6-9]\d{4}[\-\s]?\d{5}\b|\b0[6-9]\d{9}\b",
            re.IGNORECASE,
        ),
        "<REDACTED_PHONE>",
    ),
    # 5. Email Addresses
    "EMAIL": (
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b"),
        "<REDACTED_EMAIL>",
    ),
    # 6. Clinician & Patient Personal Names (Dr. X, Patient Name, S/o, D/o, W/o)
    "PERSON_NAME": (
        re.compile(
            r"\b(Dr\.|Doctor|Dr|Prof\.|Mr\.|Mrs\.|Ms\.|Shri|Smt\.)\s+[A-Z][a-z]+(\s+[A-Z][a-z]+)*\b"
            r"|\b(Patient|Pt|Name)[\s:]+([A-Z][a-z]+(\s+[A-Z][a-z]+)*)\b"
            r"|\b(S/o|D/o|W/o)[\s:]+([A-Z][a-z]+(\s+[A-Z][a-z]+)*)\b"
        ),
        "<REDACTED_NAME>",
    ),
}


def deidentify_clinical_text(text: str) -> DeidResult:
    """Scan and redact identifiers from clinical text for evaluation copies (03 section 3)."""
    entities: list[DeidEntity] = []
    entity_counts: dict[str, int] = {}

    for etype, (pattern, repl) in RECOGNIZERS.items():
        for m in pattern.finditer(text):
            entities.append(
                DeidEntity(
                    entity_type=etype,
                    start=m.start(),
                    end=m.end(),
                    text=m.group(0),
                    replacement=repl,
                )
            )
            entity_counts[etype] = entity_counts.get(etype, 0) + 1

    # Sort entities in reverse order of start position to replace without shifting offsets
    entities.sort(key=lambda x: x.start, reverse=True)

    # Filter overlapping matches (keep earlier/longer match)
    filtered_entities: list[DeidEntity] = []
    last_start = float("inf")
    for ent in entities:
        if ent.end <= last_start:
            filtered_entities.append(ent)
            last_start = ent.start

    # Build redacted text
    clean_chars = list(text)
    for ent in filtered_entities:
        clean_chars[ent.start : ent.end] = list(ent.replacement)

    clean_text = "".join(clean_chars)
    filtered_entities.reverse()  # Restore natural reading order

    return DeidResult(
        clean_text=clean_text,
        entities_found=filtered_entities,
        entity_counts=entity_counts,
    )


def evaluate_deid_recall(labeled_samples: list[dict[str, Any]]) -> dict[str, float]:
    """Calculate entity-level Precision, Recall, and F1 on a labeled evaluation dataset."""
    true_positives = 0
    false_positives = 0
    false_negatives = 0

    for sample in labeled_samples:
        text = sample["text"]
        expected_spans = sample.get("expected_entities", [])  # list of {"type": str, "text": str}
        result = deidentify_clinical_text(text)

        predicted_texts = {e.text.strip().lower() for e in result.entities_found}
        gold_texts = {e["text"].strip().lower() for e in expected_spans}

        tp = len(predicted_texts & gold_texts)
        fp = len(predicted_texts - gold_texts)
        fn = len(gold_texts - predicted_texts)

        true_positives += tp
        false_positives += fp
        false_negatives += fn

    precision = true_positives / max(1, true_positives + false_positives)
    recall = true_positives / max(1, true_positives + false_negatives)
    f1 = 2 * precision * recall / max(1e-6, precision + recall)

    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
    }
