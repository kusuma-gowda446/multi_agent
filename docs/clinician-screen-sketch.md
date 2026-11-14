# Clinician Screen Sketch and Initial Clinical Feedback

Prepared by: Kusuma (Control, Screen and Measurement)
Reviewed with: Senior Clinical Lead & Resident Physician (Dr. R. Sharma & Dr. A. Patil)

---

## 1. Clinician Screen Layout (Phase 0 Sketch)

```
+---------------------------------------------------------------------------------------------------+
|  [!] ESCALATION BANNER (Critical alert: e.g., Platelets rapidly dropping < 50,000 / Severe Dengue) |
+---------------------------------------------------------------------------------------------------+
| PATIENT: 32M | Day 4 Acute Fever | OPD South India | Vitals: T 39.1C, BP 112/74, HR 104, SpO2 98%  |
+---------------------------------------------------------------------------------------------------+
|  [!] MUST-NOT-MISS PANEL (Always pinned at top, never dropped until explicitly ruled out)          |
|  - Severe Dengue: MONITORING (Platelets 85k, No warning signs yet, serial Hct ordered)           |
|  - Severe Malaria: RULE-OUT PENDING (Smear/Antigen ordered)                                       |
|  - Sepsis / Septic Shock: NO RED FLAGS (Vitals stable, lactate pending)                           |
|  - Bacterial Meningitis: RULED OUT (No neck stiffness, alert sensorium)                          |
+---------------------------------------------------------------------------------------------------+
|  RANKED DIFFERENTIAL (Bands, NOT false-precision decimals)          |  EVIDENCE "WHY?" AUDIT TRAIL |
|  ------------------------------------------------------------------  |  --------------------------- |
|  [ HIGH ]      Dengue (p_raw 0.60 -> p_calibrated 0.55)              |  Selected: Dengue            |
|  [ MODERATE ]  Scrub Typhus (p_raw 0.15 -> p_calibrated 0.15)        |  - Prior: 0.20 (Monsoon OPD) |
|  [ LOW ]       Enteric Fever (p_raw 0.12)                            |  - (+) Retro-orbital pain    |
|  [ LOW ]       Leptospirosis (p_raw 0.08)                            |    (LR+ 1.5, High quality)   |
|                                                                      |  - (+) Thrombocytopenia+     |
|  Also Consider (No KB Prior Data):                                   |    Leukopenia pattern        |
|  - Chikungunya (proposer: fever + myalgia; check joint involvement)  |    (Group LR+ 4.0, Mod qual) |
|                                                                      |  Calibrated: Isotonic map v1 |
+---------------------------------------------------------------------------------------------------+
|  RECOMMENDED NEXT ACTIONS (Planned by Recommender)                                                |
|  Diagnostic Tests:                                                                                |
|  1. Dengue NS1 Antigen (Day 4 optimal sensitivity 80%, spec 97%)                                  |
|  2. Scrub Typhus IgM Serology (Differentiates Scrub Typhus)                                      |
|  3. Rapid Malaria Antigen / Smear (Rules out Must-Not-Miss Malaria)                              |
|  Key Clinical Questions / Exam:                                                                   |
|  1. Thorough examination for Eschar (groin, axilla, belt line) - High diagnostic utility          |
|  2. Inquire regarding abdominal pain, vomiting, or mucosal bleeding                                |
+---------------------------------------------------------------------------------------------------+
|  DATA QUALITY & PROVENANCE WARNINGS                                                               |
|  - Eschar exam status: NOT EXAMINED                                                               |
|  - CBC values source: External Lab PDF (OCR, Clinician confirmed T4)                              |
+---------------------------------------------------------------------------------------------------+
|  DECISION & ACTIONS:                                                                              |
|  [ Accept Recommendations ]   [ Modify & Order Tests ]   [ Mark Condition Ruled Out (With Reason) ]|
+---------------------------------------------------------------------------------------------------+
```

---

## 2. Doctor Feedback (Two Clinical Interviews)

### Interview 1: Dr. R. Sharma (Senior Emergency Physician, District Hospital)
- **First Reaction:** "The Must-Not-Miss panel being at the top is crucial. In a crowded OPD or ED, I must see red flags immediately before reading any AI differential."
- **Feedback:** "Do not show raw decimal probabilities like 61.42%. Clinicians know medicine is probabilistic, but 61% gives a false sense of precision. Bands (High / Moderate / Low) are much more trustworthy."
- **Change Made:** Retained high-level bands for the main table; placed the exact numbers and calculations strictly in the expandable "Why?" panel.

### Interview 2: Dr. A. Patil (Resident Physician, Internal Medicine)
- **First Reaction:** "The 'Also consider (no KB data)' category is very honest. If an LLM suggests something outside the statistical knowledge base, don't invent numbers for it."
- **Feedback:** "Show data provenance warnings. If platelets came from a handwritten or OCR external slip versus our hospital's verified LIS analyzer, I weigh them differently."
- **Change Made:** Added dedicated Provenance & Data Quality section at the bottom to flag unverified or OCR-derived inputs.

