# 01. Data collection

"Data collection" means two different things in this project. Keep them separate.

| | A. Runtime data | B. Development data |
|---|---|---|
| What | Information about the patient in front of the doctor | Datasets used to build, tune and test the system |
| When | Every encounter | Before and during development |
| Who approves | Patient consent and hospital policy | Institutional Ethics Committee + data agreements |

---

## A. Runtime data (per patient)

### A1. Sources, best format first

| Source | Best format | Fallback | Main risks | Notes |
|--------|-------------|----------|------------|-------|
| Vitals | Structured form or device feed | Typed in notes | Wrong units, old values | Temperature, pulse, BP, respiratory rate, SpO2, weight. |
| Physical exam | Structured checklist form | Free text note | Missing pertinent negatives | The form should ask for key negatives (neck stiffness, rash, eschar, jaundice). |
| History | Structured intake form + conversation | Free text | Negation errors, wrong speaker | Onset, duration, pattern, associated symptoms, exposures, travel, occupation. |
| Doctor-patient conversation | Audio with consent, transcribed in-house | Doctor's own notes | ASR errors, mixed languages, speaker mix-up | Treated as **unconfirmed** until reviewed. |
| Past records | FHIR / HL7 feed from the EHR | Scanned PDF | Outdated data, OCR errors | Comorbidities, past diagnoses, surgeries. |
| Lab results | LIS electronic feed (HL7 / FHIR) | PDF or photo via OCR | Decimal and unit errors | Always keep the lab's own reference range with each value. |
| Medicines and allergies | Pharmacy / prescription system | Patient report | Brand vs generic names | Needed for drug-induced causes and test safety. |
| Images | DICOM from PACS | JPEG or phone photo (skin, fundus) | Wrong body part, burned-in names | Skin and fundus images are usually **not** DICOM, so the intake must accept JPEG with metadata. |

### A2. Minimum dataset for the fever scope

The intake form must capture these fields. Missing ones become history questions.

**Patient context**
- Age, sex, pregnancy status (if applicable)
- District / region and month (for seasonal priors)
- Occupation (e.g. farm work, sewage work)
- Comorbidities (diabetes, HIV, chronic kidney or liver disease, immunosuppression)

**Fever history**
- Onset date, duration in days, pattern (continuous, intermittent), highest recorded temperature
- Associated symptoms: headache, retro-orbital pain, myalgia, arthralgia, rash, cough, breathlessness, abdominal pain, vomiting, diarrhoea, dysuria, jaundice, bleeding, altered sensorium, seizures
- Exposures: mosquito-prone area, flood or stagnant water, rodents, animal contact, recent travel, sick contacts, TB contact

**Examination**
- Vitals (all five plus SpO2)
- Rash type, eschar search, lymph nodes, jaundice, pallor, liver and spleen size, neck stiffness, conscious level, bleeding signs, chest and abdominal findings

**Labs (when available)**
- CBC with platelet count and white cell differential, haematocrit
- Liver function, creatinine, electrolytes, urinalysis
- Rapid tests if done (dengue NS1 / IgM, malaria antigen or smear, scrub typhus IgM, typhoid tests)

**Medicines**
- Current drugs, recent antibiotics, antipyretics taken, allergies

The final field list must be signed off by the clinical lead.

### A3. Conversation audio

- **Consent first:** tell the patient what is recorded, why, and how long it is kept. Allow them to refuse without any effect on their care. Record the consent.
- **ASR inside the boundary:** AI4Bharat IndicConformer (covers the 22 scheduled Indian languages, MIT licence) or Whisper, run on hospital servers.
- **Diarization:** label who spoke. "Any chest pain?" (doctor) followed by "No" (patient) is a pertinent negative, not a symptom.
- **Code-mixing:** patients often mix languages. Test ASR on real recordings from our own clinics before trusting it.
- **Status:** everything from audio is trust tier T6 (unconfirmed) until the clinician confirms it.

---

## B. Development data (to build and test the system)

### B1. Starter datasets (no real patients; use these first)

| Dataset | What it is | Good for | Limits |
|---------|-----------|----------|--------|
| **DDXPlus** | About 1.3 million synthetic patients with symptoms, antecedents, a ground-truth pathology and a ranked differential (CC-BY, NeurIPS 2022) | Learning the pipeline, testing scoring and ranking code | Synthetic. Disease list is not India-specific. No free text. |
| **Synthea** | Synthetic patient records in FHIR format | Testing FHIR ingestion and storage | Not clinically realistic enough for accuracy testing |
| **MIMIC-IV** (PhysioNet) | Real de-identified US hospital data | Testing extraction on real clinical text | Needs credentialed access and training. US population. |

### B2. Local retrospective cases (needed for real evaluation)

This is the most important dataset. It must come from our own setting.

**Before collecting anything:**
1. Write a protocol: purpose, case definition, data fields, de-identification method, storage, retention, who can access.
2. Get approval from the **Institutional Ethics Committee**, following the ICMR National Ethical Guidelines (2017) and the ICMR AI Ethics Guidelines (2023).
3. Agree data handling with the hospital (data protection, access controls). Follow the DPDP Act and Rules ([03-privacy-security.md](03-privacy-security.md)).

**Case selection (fever scope):**
- Adults with fever as the main complaint, seen in OPD or emergency
- Over a period covering all seasons (monsoon matters for dengue, leptospirosis and scrub typhus)
- Includes cases with a **confirmed** final diagnosis *and* cases that stayed undiagnosed (the system must cope with both)
- Includes enough of each must-not-miss condition to measure recall. If the count is too low, add more cases of those conditions on purpose and report that you did so.

**Ground truth definition:**
- Final diagnosis = confirmed by a definitive test (e.g. NS1/IgM, smear, culture) or by the discharge summary,
- reviewed independently by **two clinicians**, with a **third** breaking ties.
- Record the confidence of the ground truth (definitive test / clinical consensus / uncertain).

**Freeze each case at decision time.** For every case, save only the information available at the first encounter. Later lab results are kept separately to test the outer loop. Otherwise the system "sees the future".

**Splits:**
- Development set: free to look at, used for prompt and rule design
- Tuning set: for calibration and thresholds
- **Locked test set:** never looked at until a formal evaluation, ideally from a *later time period* than the other sets (temporal split)

**Size:** start with a few hundred cases to find problems. The final evaluation size depends on the must-not-miss recall you need to show. Ask a biostatistician to calculate it.

### B3. Data we should not rely on

- **Published case reports (e.g. NEJM case records):** LLMs have probably seen them during training, so scores on them are inflated (data contamination). Use them only for qualitative testing.
- **Multiple-choice exam questions (MedQA style):** they test knowledge, not sequential diagnosis on real records.

### B4. Labelling guide (short)

For each case, labellers record:
- Final diagnosis (SNOMED CT code + ICD-10 code), ground-truth confidence
- Must-not-miss conditions that were present (yes / no for each one on the list)
- Key findings at presentation, with source location (for extraction tests)
- Tests actually ordered and their results (for the test recommender)

Track disagreements between labellers and report agreement (Cohen's kappa).

### B5. Data quality checklist (run before every evaluation)

- [ ] No identifiers in the evaluation copy (automated scan plus manual spot check)
- [ ] Units are consistent and converted
- [ ] Every lab value has a reference range
- [ ] Dates converted to "day relative to presentation"
- [ ] Ground truth present and adjudicated
- [ ] The locked test set has not been modified since it was frozen (check its file hash)
