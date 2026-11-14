# DDXPlus Dataset Exploration & Fever Scope Mapping

Prepared by: Poojitha (Data Path, Privacy and Security)
Reviewed by: Deepa, Hema, Kusuma

## 1. Overview of DDXPlus
DDXPlus (Mila / Université de Montréal) is a synthetic dataset designed for differential diagnosis benchmarks:
- **Pathologies:** 49 synthetic pathologies
- **Evidence Types:** 223 distinct evidence features (binary symptoms, antecedents, categorical choices)
- **Data Shape:** Synthetic encounters with ground-truth pathology and differential rankings.

## 2. Assessment against Indian Fever Scope

| Aspect | DDXPlus | Our Scope (Adult Acute Undifferentiated Fever) | Gap & Adaptation |
|---|---|---|---|
| Diseases | North American / European focus (e.g. influenza, bronchitis, GERD) | Tropical fever causes (Dengue, Scrub Typhus, Leptospirosis, Enteric Fever, Malaria) | DDXPlus lacks scrub typhus, leptospirosis, and dengue warning signs. It serves for algorithmic pipeline validation only. |
| Clinical Text | Structured symptom codes only | Conversational Kannada/English audio, clinician forms, unstructured notes | We need NLP/LLM extraction with exact-quote span grounding. |
| Lab & Biomarkers | Coarse or absent numerical labs | Quantitative CBC (platelets, WBC, hematocrit), serology (NS1, IgM), LFT/RFT | We require LOINC-coded quantitative labs with reference ranges. |
| Temporal Trajectory | Single static snapshot | Illness day tracking (e.g. day 4 vs day 7 dynamics) | Graph events track temporal deltas and test validity windows. |

## 3. Mapping DDXPlus to MedAgents `Finding` Model
Each DDXPlus evidence entry can be converted into our Pydantic `Finding` structure:
```python
Finding(
    id=f"f-ddx-{idx}",
    encounter_id=encounter_id,
    kind="symptom" if ev_type == "symptom" else "history",
    code={"system": "LOCAL", "code": evidence_code, "display": evidence_text},
    assertion="present" if ev_value else "absent",
    provenance={
        "source_id": "ddxplus-synthetic",
        "source_type": "form",
        "extracted_by": "ddxplus-loader@0.1.0",
        "extracted_at": "2026-11-14T00:00:00Z",
    },
    trust_tier="T1",  # Synthetic ground-truth is confirmed
    confirmation={"status": "confirmed", "confirmed_by": "synthetic-oracle"},
)
```
This enables running the evaluation harness v0 on DDXPlus subsets to benchmark top-k ranking and MRR.

