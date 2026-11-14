# Worked example: one fever patient, start to finish

This follows one made-up patient through every stage of the system.

> **ILLUSTRATIVE ONLY.** The patient is fictional. All priors, likelihood ratios and test characteristics are **placeholders to show the method**, not clinical values. Do not use them for care.

---

## The patient

A 32-year-old man comes to the OPD of a district hospital in South India in late monsoon with **fever for 4 days**.

---

## Stage 1: Collect

| Source | What arrives |
|--------|-------------|
| Conversation audio (consented) | About 6 minutes of Kannada-English conversation |
| Vitals form (nurse) | Temp 39.1 °C, pulse 104, BP 112/74, RR 18, SpO2 98% |
| Exam form (doctor) | No rash, no neck stiffness, no jaundice, no lymph nodes. Eschar search: **not done**. |
| Lab report | A PDF photo from an outside lab: CBC from today |
| Medicines | Paracetamol 500 mg as needed for 3 days. No allergies. |
| Past records | None |

## Stage 2: Ingest

Transcript excerpt after ASR and diarization:

```
[DOCTOR 01:52] Any pain behind the eyes?
[PATIENT 01:55] Yes, behind the eyes, and whole body pain.
[DOCTOR 02:10] Vomiting? Bleeding from gums?
[PATIENT 02:12] No vomiting. No bleeding.
[PATIENT 02:30] I work in the paddy fields.
```

Extracted facts (simplified):

| id | Finding | Assertion | Source | Tier before confirmation |
|----|---------|-----------|--------|--------------------------|
| f-01 | Fever, 4 days | present | vitals + transcript | T1 (vitals), T6 (transcript) |
| f-02 | Retro-orbital pain | present | transcript 01:55 "behind the eyes" | T6 |
| f-03 | Myalgia | present | transcript 01:55 "whole body pain" | T6 |
| f-04 | Vomiting | **absent** | transcript 02:12 "No vomiting" | T6 |
| f-05 | Gum bleeding | **absent** | transcript 02:12 "No bleeding" | T6 |
| f-06 | Occupation: paddy field work | present | transcript 02:30 | T6 |
| f-07 | Platelets 85 x10^3/µL | low | lab PDF, OCR | T6 |
| f-08 | WBC 3.2 x10^3/µL | low | lab PDF, OCR | T6 |
| f-09 | Haematocrit 44% | normal | lab PDF, OCR | T6 |
| f-10 | Rash, neck stiffness, jaundice | absent | exam form | T1 |
| f-11 | Eschar | **unknown** (not examined) | exam form | n/a |

Checks that ran:
- **Span check:** every quote was found in the transcript or PDF text. One LLM extraction, "headache", had no matching quote and was **rejected**.
- **Speaker check:** "Vomiting? Bleeding from gums?" was spoken by the doctor, so it was not recorded as a symptom.
- **Plausibility:** platelets 85 is within possible limits and has the right unit.

## Stage 3: Human checkpoint 1

The confirmation screen shows 8 items (all T6). The doctor accepts them all in about 40 seconds. After confirmation:
- the transcript facts become **T1**
- the OCR lab values become **T4**

## Stage 4: Case graph

Nodes are created: `PatientContext` (32 M, South India, monsoon, farmer), `Encounter` (OPD, acute fever), findings f-01 to f-10, and `Medication` (paracetamol). Each write is an event in the log.

## Stage 5: Imaging

There are no images, so this stage is skipped.

## Stage 6: Generate (round 1)

| Origin | Candidates |
|--------|-----------|
| KB (top priors for adult monsoon fever) | Dengue, Enteric fever, Malaria, Scrub typhus, Leptospirosis, Non-specific viral fever, UTI |
| Must-not-miss list | Severe dengue, Sepsis, Severe malaria, Bacterial meningitis, Leptospirosis with organ involvement, Complicated scrub typhus |
| LLM proposer | Chikungunya (rationale: fever, myalgia; asks about joint pain). **No KB prior**, so it goes to "Also consider (no KB data)". |

The proposer's claims include:
- c-01: thrombocytopenia + leukopenia **supports** dengue
- c-02: retro-orbital pain **supports** dengue
- c-03: paddy field work **supports** leptospirosis
- c-04: paddy field work **supports** scrub typhus

## Stage 7: Verify

| Claim | Verifier | Result | Why |
|-------|----------|--------|-----|
| c-01 | KB Link Checker (deterministic) | SUPPORT | KB group `cbc_dengue_pattern`, combined LR entry found |
| c-02 | KB Link Checker | SUPPORT | KB LR entry found |
| c-03 | KB Link Checker | SUPPORT | KB entry: occupational exposure, leptospirosis |
| c-04 | KB Link Checker | SUPPORT | KB entry: rural / agricultural exposure, scrub typhus |
| Lab f-07, f-08 | Lab Interpreter (deterministic) | Low (not critical) | Local lab ranges |
| Drug cause? | Medication and ADR Checker | No match | Paracetamol at this dose is not a usual cause of low platelets in the drug data |
| MNM status | Must-not-miss Rule Checker | No red flags present yet | Vomiting and bleeding are absent; BP normal; alert |

## Stage 8: Score (round 1)

> Illustrative numbers.

**Dengue**

```
prior 0.20                       → odds 0.25
x CBC pattern (combined LR 4.0)  → odds 1.00
x retro-orbital pain (LR 1.5)    → odds 1.50
p_raw = 1.50 / 2.50 = 0.60
```

**Leptospirosis**

```
prior 0.04                       → odds 0.0417
x paddy field work (LR 2.0)      → odds 0.0833
x myalgia (LR 1.3)               → odds 0.1083
x jaundice absent (LR- 0.8)      → odds 0.0867
p_raw = 0.0867 / 1.0867 = 0.080
```

**Scrub typhus**

```
prior 0.06                       → odds 0.0638
x agricultural work (LR 1.8)     → odds 0.1149
x thrombocytopenia (LR 1.5)      → odds 0.1723
eschar: UNKNOWN                  → no change (LR 1)
p_raw = 0.1723 / 1.1723 = 0.147
```

**Enteric fever:** p_raw = 0.12 (calculation not shown).

After calibration (an illustrative calibration map that pulls extreme values in a little):

| Hypothesis | p_raw | p_calibrated | Band |
|------------|-------|--------------|------|
| Dengue | 0.60 | 0.55 | High |
| Scrub typhus | 0.147 | 0.15 | Moderate (at the cut-off) |
| Enteric fever | 0.12 | 0.12 | Low |
| Leptospirosis | 0.080 | 0.08 | Low |

## Loop check (round 1)

- **Unexplained findings:** none. Every abnormal finding has a verified link to a top-5 hypothesis.
- **Stability:** this is only round 1, so another round runs.
- **Round 2 (devil's advocate):** the proposer is asked what else could explain the findings. It suggests "acute HIV seroconversion", which has no KB entry and goes to "Also consider". No other change.
- The top 5 are unchanged in round 2, and the stop rule is met after round 2.

## Stage 9: Plan next steps

**Tests** (illustrative sensitivity and specificity from the KB, all available here):

| Rank | Test | Why it is suggested |
|------|------|---------------------|
| 1 | Dengue NS1 antigen | Best separation of dengue from the others on illness day 4 |
| 2 | Scrub typhus IgM | Separates scrub typhus from dengue |
| 3 | Malaria antigen / smear | Rules out severe malaria (must-not-miss), quick and cheap |
| 4 | Repeat CBC + haematocrit tomorrow | Severe dengue warning signs (must-not-miss) |

**Questions / exam:**
1. "Please search for an eschar (groin, axilla, under the belt line)." This is the highest information gain, at almost zero cost.
2. "Any joint pain or swelling?" (for the chikungunya suggestion)
3. "Any abdominal pain?" (severe dengue warning sign)

## Stage 10: Present

The screen shows:
- **Must-not-miss panel:** severe dengue (check warning signs), severe malaria (test not done), sepsis (no red flags), and the others with their status
- **Differential:** Dengue HIGH, Scrub typhus MODERATE, Enteric fever LOW, Leptospirosis LOW
- **Also consider (no KB data):** Chikungunya, acute HIV
- **Next steps:** the 4 tests and 3 questions above
- **Data warnings:** eschar not examined; lab values from an outside lab PDF (OCR, confirmed)

## Stage 11: Clinician decides

The doctor:
- examines for an eschar (**none found**)
- orders NS1 and a malaria antigen test
- accepts the list with the reason `clinical_judgement`

## Outer loop: round 2 (new data)

- **New data:**
  - eschar absent after careful exam (confirmed, T1)
  - NS1 **positive** (LIS, T2)
  - malaria antigen **negative** (LIS, T2)
- **Dengue:** odds 1.50 x NS1+ (illustrative LR 20) = 30 → p_raw = 0.968
- **Scrub typhus:** the eschar is now *known absent* (illustrative LR- 0.6): odds 0.1723 x 0.6 = 0.1034 → p_raw = 0.094 (Low)
- **Severe malaria:** the antigen is negative, so its posterior falls below the rule-out threshold and a rule-out test is done. It is marked **ruled out**.
- **Severe dengue: stays** in the must-not-miss panel. Dengue is now very likely, so the warning signs matter more. The planner recommends serial haematocrit and platelets and lists the warning signs to watch.

The doctor decides on outpatient management with daily review (a clinical decision, outside the system's scope). On day 7 the discharge summary records the **final diagnosis: dengue without warning signs**. This outcome is linked to the encounter and used in the next evaluation and calibration cycle.

---

## What this example shows

1. **Unconfirmed facts did not change scores** until the doctor confirmed them.
2. **The rejected "headache"** had no quote in the source, so it never entered the case.
3. **The KB guaranteed coverage** (scrub typhus and leptospirosis were considered even before the LLM mentioned them).
4. **Correlated labs were grouped**, so there was no double counting.
5. **Unknown findings became questions** (the eschar), not silent gaps.
6. **Must-not-miss items stayed visible** until the evidence ruled them out, and severe dengue stayed even when dengue was confirmed.
7. **Every number can be traced:** prior → LRs → calibration, with KB and model versions.
