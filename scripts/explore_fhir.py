"""
Explore and read FHIR resources from local HAPI FHIR server or bundle files.
Owner: Poojitha (Data path, privacy and security)
Docs: docs/01-data-collection.md, docs/SETUP.md section 7
"""

import argparse
import json
import logging
import os
import sys

import httpx

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("fhir_explorer")

FHIR_BASE_URL = os.environ.get("FHIR_BASE_URL", "http://localhost:8080/fhir")


def parse_patient_bundle(bundle_data: dict) -> dict:
    """Parse a FHIR Patient bundle and extract patient demographic, observations, and conditions."""
    entries = bundle_data.get("entry", [])
    patient_info = {}
    observations = []
    conditions = []

    for entry in entries:
        resource = entry.get("resource", {})
        resource_type = resource.get("resourceType")

        if resource_type == "Patient":
            patient_info = {
                "id": resource.get("id"),
                "gender": resource.get("gender"),
                "birthDate": resource.get("birthDate"),
            }
        elif resource_type == "Observation":
            code_coding = resource.get("code", {}).get("coding", [{}])[0]
            val_quantity = resource.get("valueQuantity", {})
            val_string = resource.get("valueString") or resource.get(
                "valueCodeableConcept", {}
            ).get("text")

            value = val_quantity.get("value") if "value" in val_quantity else val_string
            unit = val_quantity.get("unit") or val_quantity.get("code")

            observations.append(
                {
                    "id": resource.get("id"),
                    "code": code_coding.get("code"),
                    "display": code_coding.get("display") or resource.get("code", {}).get("text"),
                    "value": value,
                    "unit": unit,
                    "effectiveDateTime": resource.get("effectiveDateTime"),
                }
            )
        elif resource_type == "Condition":
            coding = resource.get("code", {}).get("coding", [{}])[0]
            conditions.append(
                {
                    "id": resource.get("id"),
                    "code": coding.get("code"),
                    "display": coding.get("display") or resource.get("code", {}).get("text"),
                    "clinicalStatus": resource.get("clinicalStatus", {})
                    .get("coding", [{}])[0]
                    .get("code"),
                    "recordedDate": resource.get("recordedDate"),
                }
            )

    return {
        "patient": patient_info,
        "observations_count": len(observations),
        "observations": observations,
        "conditions_count": len(conditions),
        "conditions": conditions,
    }


def fetch_from_hapi(patient_id: str) -> dict:
    """Fetch patient observations and conditions from active HAPI FHIR server."""
    logger.info("Connecting to FHIR server at %s for patient %s", FHIR_BASE_URL, patient_id)
    with httpx.Client(base_url=FHIR_BASE_URL, timeout=10.0) as client:
        # Fetch Patient
        p_res = client.get(f"/Patient/{patient_id}")
        p_res.raise_for_status()
        patient = p_res.json()

        # Fetch Observations
        obs_res = client.get("/Observation", params={"patient": patient_id})
        obs_res.raise_for_status()
        obs_bundle = obs_res.json()

        # Fetch Conditions
        cond_res = client.get("/Condition", params={"patient": patient_id})
        cond_res.raise_for_status()
        cond_bundle = cond_res.json()

    bundle = {
        "resourceType": "Bundle",
        "entry": [{"resource": patient}]
        + obs_bundle.get("entry", [])
        + cond_bundle.get("entry", []),
    }
    return parse_patient_bundle(bundle)


def main():
    parser = argparse.ArgumentParser(description="Read Synthea/HAPI FHIR Patient records")
    parser.add_argument("--file", help="Path to local FHIR JSON bundle file")
    parser.add_argument("--patient-id", help="FHIR Patient ID to fetch from server")
    args = parser.parse_args()

    if args.file:
        logger.info("Reading local bundle file: %s", args.file)
        with open(args.file) as f:
            data = json.load(f)
        summary = parse_patient_bundle(data)
    elif args.patient_id:
        try:
            summary = fetch_from_hapi(args.patient_id)
        except Exception as e:
            logger.error("Failed to fetch from HAPI server: %s", e)
            sys.exit(1)
    else:
        # Default self-test mock bundle
        mock_bundle = {
            "resourceType": "Bundle",
            "entry": [
                {
                    "resource": {
                        "resourceType": "Patient",
                        "id": "synthea-01",
                        "gender": "male",
                        "birthDate": "1994-05-12",
                    }
                },
                {
                    "resource": {
                        "resourceType": "Observation",
                        "id": "obs-01",
                        "code": {
                            "coding": [
                                {
                                    "system": "http://loinc.org",
                                    "code": "8310-5",
                                    "display": "Body temperature",
                                }
                            ]
                        },
                        "valueQuantity": {"value": 39.1, "unit": "Cel", "code": "Cel"},
                        "effectiveDateTime": "2026-11-14T09:30:00Z",
                    }
                },
                {
                    "resource": {
                        "resourceType": "Condition",
                        "id": "cond-01",
                        "code": {
                            "coding": [
                                {
                                    "system": "http://snomed.info/sct",
                                    "code": "386661006",
                                    "display": "Fever",
                                }
                            ]
                        },
                        "clinicalStatus": {"coding": [{"code": "active"}]},
                        "recordedDate": "2026-11-14",
                    }
                },
            ],
        }
        logger.info("Running built-in FHIR bundle parser validation test")
        summary = parse_patient_bundle(mock_bundle)

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
