"""Unit tests for Presidio de-identification pipeline with Indian healthcare entities.

Owner: Poojitha (Data path, privacy and security).
"""

from src.ingestion.deid import deidentify_clinical_text, evaluate_deid_recall


def test_deidentify_indian_identifiers():
    sample_text = (
        "Patient Ramesh Kumar, S/o Suresh Kumar, visited Dr. Anjali Sharma at Apollo Hospital. "
        "Aadhaar: 2345 6789 0123. ABHA: 12-3456-7890-1234. Contact: +91-9876543210. "
        "Email: ramesh.k@example.com. MRN-458921. Complains of fever."
    )

    result = deidentify_clinical_text(sample_text)

    # Identifiers must be redacted
    assert "<REDACTED_AADHAAR>" in result.clean_text
    assert "2345 6789 0123" not in result.clean_text

    assert "<REDACTED_ABHA>" in result.clean_text
    assert "12-3456-7890-1234" not in result.clean_text

    assert "<REDACTED_PHONE>" in result.clean_text
    assert "+91-9876543210" not in result.clean_text

    assert "<REDACTED_EMAIL>" in result.clean_text
    assert "ramesh.k@example.com" not in result.clean_text

    assert "<REDACTED_MRN>" in result.clean_text
    assert "MRN-458921" not in result.clean_text

    # Clinical findings must be preserved
    assert "Complains of fever" in result.clean_text


def test_evaluate_deid_recall():
    labeled_samples = [
        {
            "text": "Pt contact: 9876543210. Aadhaar: 9876 5432 1098.",
            "expected_entities": [
                {"type": "PHONE_NUMBER", "text": "9876543210"},
                {"type": "AADHAAR", "text": "9876 5432 1098"},
            ],
        }
    ]

    metrics = evaluate_deid_recall(labeled_samples)
    assert metrics["recall"] == 1.0
    assert metrics["precision"] == 1.0
    assert metrics["f1"] == 1.0
