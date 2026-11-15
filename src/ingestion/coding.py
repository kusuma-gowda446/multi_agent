"""Medical ontology coding, concept mapping, and physiological plausibility checks.

Owner: Deepa (Knowledge and numbers).
Docs: docs/02-ingestion.md section 1 Step 4 & docs/team/deepa.md Phase 3 task 1.
"""

import hashlib
import re
from typing import Any, Literal

from pydantic import BaseModel

from src.common.models import Concept, ReferenceRange

# Common Clinical Concept Dictionary (SNOMED-CT for findings/disorders, LOINC for labs)
CONCEPT_MAP: dict[str, Concept] = {
    # Symptoms & Signs
    "fever": Concept(system="SNOMED-CT", code="386661006", display="Fever"),
    "acute fever": Concept(system="SNOMED-CT", code="386661006", display="Fever"),
    "retro-orbital pain": Concept(
        system="SNOMED-CT", code="426000000", display="Retro-orbital pain"
    ),
    "headache": Concept(system="SNOMED-CT", code="25064002", display="Headache"),
    "myalgia": Concept(system="SNOMED-CT", code="68962001", display="Myalgia"),
    "body ache": Concept(system="SNOMED-CT", code="68962001", display="Myalgia"),
    "skin rash": Concept(system="SNOMED-CT", code="271807003", display="Skin rash"),
    "rash": Concept(system="SNOMED-CT", code="271807003", display="Skin rash"),
    "petechiae": Concept(system="SNOMED-CT", code="271813007", display="Petechiae"),
    "eschar": Concept(system="SNOMED-CT", code="271809000", display="Eschar"),
    "jaundice": Concept(system="SNOMED-CT", code="18165001", display="Jaundice"),
    "altered sensorium": Concept(system="SNOMED-CT", code="419284004", display="Altered sensorium"),
    "confusion": Concept(system="SNOMED-CT", code="419284004", display="Altered sensorium"),
    "cough": Concept(system="SNOMED-CT", code="49727002", display="Cough"),
    "dysuria": Concept(system="SNOMED-CT", code="49650001", display="Dysuria"),
    "flank pain": Concept(system="SNOMED-CT", code="247355005", display="Flank pain"),
    "neck stiffness": Concept(system="SNOMED-CT", code="16187002", display="Neck stiffness"),
    "vomiting": Concept(system="SNOMED-CT", code="422400008", display="Vomiting"),
    "nausea": Concept(system="SNOMED-CT", code="422587007", display="Nausea"),
    "chills": Concept(system="SNOMED-CT", code="43724002", display="Chill"),
    "rigors": Concept(system="SNOMED-CT", code="43724002", display="Chill"),
    "paddy field work": Concept(system="SNOMED-CT", code="224363007", display="Paddy field work"),
    "agricultural work": Concept(system="SNOMED-CT", code="224363007", display="Paddy field work"),
    # 40468003 is the code for Leptospirosis itself, so it cannot code the exposure.
    "flood water exposure": Concept(
        system="LOCAL", code="loc-flood-water-exposure", display="Flood water exposure"
    ),
    # Vitals
    "temperature": Concept(system="LOINC", code="8310-5", display="Body temperature"),
    "pulse": Concept(system="LOINC", code="8867-4", display="Heart rate"),
    "heart rate": Concept(system="LOINC", code="8867-4", display="Heart rate"),
    "blood pressure systolic": Concept(
        system="LOINC", code="8480-6", display="Systolic blood pressure"
    ),
    "blood pressure diastolic": Concept(
        system="LOINC", code="8462-4", display="Diastolic blood pressure"
    ),
    "respiratory rate": Concept(system="LOINC", code="9279-1", display="Respiratory rate"),
    "spo2": Concept(system="LOINC", code="59408-5", display="Oxygen saturation in Arterial blood"),
    # Labs
    "platelets": Concept(system="LOINC", code="777-3", display="Platelets"),
    "platelet count": Concept(system="LOINC", code="777-3", display="Platelets"),
    "thrombocytopenia": Concept(system="LOINC", code="777-3", display="Platelets"),
    "leukocytes": Concept(system="LOINC", code="6690-2", display="Leukocytes"),
    "wbc": Concept(system="LOINC", code="6690-2", display="Leukocytes"),
    "wbc count": Concept(system="LOINC", code="6690-2", display="Leukocytes"),
    "leukocyte count": Concept(system="LOINC", code="6690-2", display="Leukocytes"),
    "total leukocyte count": Concept(system="LOINC", code="6690-2", display="Leukocytes"),
    "tlc": Concept(system="LOINC", code="6690-2", display="Leukocytes"),
    "abdominal pain": Concept(system="SNOMED-CT", code="21522001", display="Abdominal pain"),
    "conjunctival suffusion": Concept(
        system="SNOMED-CT", code="271795006", display="Conjunctival suffusion"
    ),
    "breathlessness": Concept(system="LOCAL", code="loc-breathlessness", display="Breathlessness"),
    "leukopenia": Concept(system="LOINC", code="6690-2", display="Leukocytes"),
    "hemoglobin": Concept(system="LOINC", code="718-7", display="Hemoglobin"),
    "hematocrit": Concept(system="LOINC", code="4544-3", display="Hematocrit"),
    "total bilirubin": Concept(system="LOINC", code="1975-2", display="Bilirubin.total"),
    "bilirubin": Concept(system="LOINC", code="1975-2", display="Bilirubin.total"),
    "creatinine": Concept(system="LOINC", code="2160-0", display="Creatinine"),
    "alanine aminotransferase": Concept(system="LOINC", code="1742-6", display="ALT"),
    "alt": Concept(system="LOINC", code="1742-6", display="ALT"),
    "aspartate aminotransferase": Concept(system="LOINC", code="1920-8", display="AST"),
    "ast": Concept(system="LOINC", code="1920-8", display="AST"),
    "dengue ns1": Concept(system="LOCAL", code="loc-dengue-ns1", display="Dengue NS1 positive"),
    "malaria blood smear": Concept(system="LOINC", code="32585-2", display="Malaria blood smear"),
}

# Standard Lab Reference Ranges and Critical Limits
# These are TEXTBOOK DEFAULTS (source="kb-default"), not our laboratory's ranges. Replace
# them with the local lab's reference and critical ranges before any real-data use (docs/02).
# Plausibility: [min_physiologic, max_physiologic]
# Reference range: [normal_low, normal_high]
# Critical limits: (crit_low, crit_high)
LAB_SPECIFICATIONS: dict[str, dict[str, Any]] = {
    "777-3": {  # Platelets
        "name": "Platelets",
        "standard_unit": "10*3/uL",
        "physiologic_range": (0.0, 2500.0),
        "normal_range": ReferenceRange(low=150.0, high=450.0, source="kb-default"),
        "critical_low": 20.0,
        "critical_high": 1000.0,
    },
    "6690-2": {  # Leukocytes (WBC)
        "name": "Leukocytes",
        "standard_unit": "10*3/uL",
        "physiologic_range": (0.1, 150.0),
        "normal_range": ReferenceRange(low=4.0, high=11.0, source="kb-default"),
        "critical_low": 1.5,
        "critical_high": 30.0,
    },
    "718-7": {  # Hemoglobin
        "name": "Hemoglobin",
        "standard_unit": "g/dL",
        "physiologic_range": (1.0, 25.0),
        "normal_range": ReferenceRange(low=12.0, high=16.0, source="kb-default"),
        "critical_low": 6.0,
        "critical_high": 20.0,
    },
    "1975-2": {  # Total Bilirubin
        "name": "Total Bilirubin",
        "standard_unit": "mg/dL",
        "physiologic_range": (0.1, 60.0),
        "normal_range": ReferenceRange(low=0.2, high=1.2, source="kb-default"),
        "critical_low": None,
        "critical_high": 15.0,
    },
    "2160-0": {  # Creatinine
        "name": "Creatinine",
        "standard_unit": "mg/dL",
        "physiologic_range": (0.1, 30.0),
        "normal_range": ReferenceRange(low=0.6, high=1.2, source="kb-default"),
        "critical_low": None,
        "critical_high": 4.0,
    },
    "4544-3": {  # Hematocrit
        "name": "Hematocrit",
        "standard_unit": "%",
        "physiologic_range": (5.0, 80.0),
        "normal_range": ReferenceRange(low=36.0, high=50.0, source="kb-default"),
        "critical_low": 20.0,
        "critical_high": 60.0,
    },
    "1742-6": {  # ALT
        "name": "ALT",
        "standard_unit": "U/L",
        "physiologic_range": (1.0, 20000.0),
        "normal_range": ReferenceRange(low=7.0, high=56.0, source="kb-default"),
        "critical_low": None,
        "critical_high": None,
    },
    "1920-8": {  # AST
        "name": "AST",
        "standard_unit": "U/L",
        "physiologic_range": (1.0, 20000.0),
        "normal_range": ReferenceRange(low=8.0, high=48.0, source="kb-default"),
        "critical_low": None,
        "critical_high": None,
    },
    "8480-6": {  # Systolic blood pressure
        "name": "Systolic blood pressure",
        "standard_unit": "mm[Hg]",
        "physiologic_range": (30.0, 300.0),
        "normal_range": ReferenceRange(low=90.0, high=140.0, source="kb-default"),
        "critical_low": 80.0,
        "critical_high": 200.0,
    },
    "8867-4": {  # Heart rate
        "name": "Heart rate",
        "standard_unit": "/min",
        "physiologic_range": (20.0, 250.0),
        "normal_range": ReferenceRange(low=60.0, high=100.0, source="kb-default"),
        "critical_low": 40.0,
        "critical_high": 140.0,
    },
    "9279-1": {  # Respiratory rate
        "name": "Respiratory rate",
        "standard_unit": "/min",
        "physiologic_range": (4.0, 80.0),
        "normal_range": ReferenceRange(low=12.0, high=20.0, source="kb-default"),
        "critical_low": 8.0,
        "critical_high": 30.0,
    },
    "59408-5": {  # SpO2
        "name": "Oxygen saturation",
        "standard_unit": "%",
        "physiologic_range": (40.0, 100.0),
        "normal_range": ReferenceRange(low=94.0, high=100.0, source="kb-default"),
        "critical_low": 90.0,
        "critical_high": None,
    },
    "8310-5": {  # Temperature
        "name": "Body Temperature",
        "standard_unit": "Cel",
        "physiologic_range": (30.0, 45.0),
        "normal_range": ReferenceRange(low=36.5, high=37.5, source="kb-default"),
        "critical_low": 35.0,
        "critical_high": 40.5,
    },
}


class PlausibilityResult(BaseModel):
    is_plausible: bool
    normalized_value: float | str | None
    normalized_unit: str | None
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
    reference_range: ReferenceRange | None = None
    warning: str | None = None


def normalize_concept(term: str) -> Concept:
    """Map plain text finding name to standard SNOMED-CT or LOINC Concept."""
    clean = " ".join(term.strip().lower().split())
    if clean in CONCEPT_MAP:
        return CONCEPT_MAP[clean]

    # Whole-word match, longest key first. Plain substring matching mapped "past" to AST
    # and "altered" to ALT.
    for key in sorted(CONCEPT_MAP, key=len, reverse=True):
        if len(key) >= 4 and re.search(rf"\b{re.escape(key)}\b", clean):
            return CONCEPT_MAP[key]

    # Fallback to LOCAL concept. hashlib, not hash(): Python's hash() changes between
    # processes, which broke replay and verdict caching.
    digest = hashlib.sha256(clean.encode("utf-8")).hexdigest()[:8]
    return Concept(
        system="LOCAL",
        code=f"loc-{digest}",
        display=term.strip().capitalize(),
    )


def check_and_normalize_measurement(
    loinc_code: str,
    raw_value: float | str | None,
    raw_unit: str | None,
) -> PlausibilityResult:
    """Validate physiological limits, convert UCUM units, and interpret lab deltas."""
    if raw_value is None:
        return PlausibilityResult(
            is_plausible=True,
            normalized_value=None,
            normalized_unit=raw_unit,
            interpretation=None,
        )

    spec = LAB_SPECIFICATIONS.get(loinc_code)
    if not spec:
        return PlausibilityResult(
            is_plausible=True,
            normalized_value=raw_value,
            normalized_unit=raw_unit,
            interpretation="not_applicable",
        )

    try:
        val = float(raw_value)
    except (ValueError, TypeError):
        return PlausibilityResult(
            is_plausible=False,
            normalized_value=raw_value,
            normalized_unit=raw_unit,
            warning=f"Value '{raw_value}' is not numeric for numeric lab {spec['name']}",
        )

    norm_val = val
    norm_unit = raw_unit or spec["standard_unit"]

    # Unit Conversion Logic (e.g. Platelets in /uL converted to 10*3/uL)
    if loinc_code == "777-3":  # Platelets
        if norm_unit in ("/uL", "/mcL", "cells/uL", "cells/mcL", "/mm3"):
            if norm_val > 1000:
                norm_val = norm_val / 1000.0
                norm_unit = "10*3/uL"
        elif norm_val > 5000:  # Unit omitted but raw count given in /uL
            norm_val = norm_val / 1000.0
            norm_unit = "10*3/uL"
    elif loinc_code == "8310-5":  # Temperature in Fahrenheit converted to Celsius
        if norm_unit in ("[degF]", "degF", "F", "fahrenheit") or norm_val > 50.0:
            norm_val = (norm_val - 32.0) * 5.0 / 9.0
            norm_unit = "Cel"

    norm_val = round(norm_val, 2)

    # 1. Physiologic plausibility check
    min_phys, max_phys = spec["physiologic_range"]
    if norm_val < min_phys or norm_val > max_phys:
        return PlausibilityResult(
            is_plausible=False,
            normalized_value=norm_val,
            normalized_unit=norm_unit,
            warning=(
                f"Physiologically implausible value {norm_val} {norm_unit} for {spec['name']} "
                f"(expected range: {min_phys} - {max_phys})"
            ),
        )

    # 2. Critical limit check
    crit_low = spec.get("critical_low")
    crit_high = spec.get("critical_high")
    if crit_low is not None and norm_val < crit_low:
        return PlausibilityResult(
            is_plausible=True,
            normalized_value=norm_val,
            normalized_unit=norm_unit,
            interpretation="critical_low",
            reference_range=spec["normal_range"],
            warning=f"CRITICAL VALUE ALERT: {spec['name']} {norm_val} {norm_unit} is dangerously low",
        )
    if crit_high is not None and norm_val > crit_high:
        return PlausibilityResult(
            is_plausible=True,
            normalized_value=norm_val,
            normalized_unit=norm_unit,
            interpretation="critical_high",
            reference_range=spec["normal_range"],
            warning=f"CRITICAL VALUE ALERT: {spec['name']} {norm_val} {norm_unit} is dangerously high",
        )

    # 3. Reference range comparison
    ref = spec["normal_range"]
    interpretation: Literal["low", "normal", "high"] = "normal"
    if ref.low is not None and norm_val < ref.low:
        interpretation = "low"
    elif ref.high is not None and norm_val > ref.high:
        interpretation = "high"

    return PlausibilityResult(
        is_plausible=True,
        normalized_value=norm_val,
        normalized_unit=norm_unit,
        interpretation=interpretation,
        reference_range=ref,
    )
