"""Unit tests for medical coding, concept mapping, and physiological plausibility.

Owner: Deepa (Knowledge and numbers).
"""

from src.ingestion.coding import (
    check_and_normalize_measurement,
    normalize_concept,
)


def test_concept_normalization():
    # Symptoms & signs
    c_fever = normalize_concept("fever")
    assert c_fever.system == "SNOMED-CT"
    assert c_fever.code == "386661006"

    c_retro = normalize_concept("retro-orbital pain")
    assert c_retro.system == "SNOMED-CT"
    assert c_retro.code == "426000000"

    c_eschar = normalize_concept("eschar")
    assert c_eschar.system == "SNOMED-CT"
    assert c_eschar.code == "271809000"

    # Labs
    c_plt = normalize_concept("Platelet count")
    assert c_plt.system == "LOINC"
    assert c_plt.code == "777-3"

    # Fallback to local
    c_unknown = normalize_concept("Unusual tropical manifestation")
    assert c_unknown.system == "LOCAL"


def test_unit_conversion_and_plausibility():
    # Platelets in /uL converted to 10*3/uL
    res = check_and_normalize_measurement("777-3", 85000, "/uL")
    assert res.is_plausible is True
    assert res.normalized_value == 85.0
    assert res.normalized_unit == "10*3/uL"
    assert res.interpretation == "low"

    # Temperature in Fahrenheit converted to Celsius
    res_temp = check_and_normalize_measurement("8310-5", 102.5, "degF")
    assert res_temp.is_plausible is True
    assert round(res_temp.normalized_value, 1) == 39.2
    assert res_temp.normalized_unit == "Cel"
    assert res_temp.interpretation == "high"


def test_critical_value_alert():
    # Critical low platelet count (< 20 x10^3/uL)
    res = check_and_normalize_measurement("777-3", 15000, "/uL")
    assert res.is_plausible is True
    assert res.normalized_value == 15.0
    assert res.interpretation == "critical_low"
    assert "CRITICAL VALUE ALERT" in (res.warning or "")


def test_physiologically_implausible_value():
    # Implausible platelet count (3500 x10^3/uL exceeds 2500 max limit)
    res = check_and_normalize_measurement("777-3", 3500, "10*3/uL")
    assert res.is_plausible is False
    assert "Physiologically implausible" in (res.warning or "")
