# Architecture

This document explains the whole system: what each part does, how data moves from collection to the doctor's screen, and the rules that keep it safe. The picture is in [`../architecture.svg`](../architecture.svg). Words you do not know are in [GLOSSARY.md](GLOSSARY.md).

---

## 1. Purpose and scope

**Goal:** help a clinician produce a better differential diagnosis, faster, with every claim traceable to evidence.

**The system does:**
- collect and organise patient information
- suggest a ranked differential diagnosis with probabilities and evidence
- highlight dangerous diagnoses that must be ruled out
- recommend the most useful next tests and history questions
- explain every suggestion with sources

**The system does not:**
- make a final diagnosis
- order tests, prescribe drugs or recommend treatment
- act without a clinician reviewing the output
- (in version 1) handle children, pregnancy-specific conditions or non-fever complaints. These are added later through the knowledge base.

**First scope:** adults with acute undifferentiated fever, outpatient or emergency, in an Indian hospital.

---

## 2. Design principles

| # | Principle | Why |
|---|-----------|-----|
| P1 | Keep patient data inside the trust boundary | Redacting data before sending it out removes clinically important details (age, dates, location, exposures). Keeping models inside avoids that loss and reduces legal risk. |
| P2 | Every fact has provenance (source + span + extractor version) | Lets anyone audit where a fact came from, and lets us reject invented facts. |
| P3 | Only confirmed facts move scores | Ingestion is the most error-prone stage. A wrong platelet count must not silently change a diagnosis. |
| P4 | Probabilities come from math, not from LLM text | LLM-stated probabilities are poorly calibrated (Gao et al., 2025). Bayes' rule with likelihood ratios is transparent and can be calibrated. |
| P5 | Must-not-miss diagnoses stay visible until ruled out | Clinical ranking uses danger as well as probability. |
| P6 | Coverage check against premature closure | Verifiers only check what the proposer suggested. A separate knowledge-base lookup makes sure common and dangerous causes are always considered. |
| P7 | Verifiers are labelled honestly and kept independent | LLMs are poor at correcting themselves without external feedback (Huang et al., ICLR 2024). LLM judges use a different model from the proposer. |
| P8 | Deterministic control | A state machine controls the steps, so runs are predictable, testable and replayable. |
| P9 | Clinician in the loop twice | Once to confirm extracted facts, once to accept or reject the output. |
| P10 | Learn only from confirmed outcomes | A clinician override is not ground truth. Only the final confirmed diagnosis is. |

---

## 3. Components at a glance

| # | Component | Job | Uses an LLM? | Reads | Writes |
|---|-----------|-----|--------------|-------|--------|
| 1 | Data collection | Capture conversation, vitals, exam, notes, labs, meds, images | No (ASR model for audio) | Hospital systems, devices | Raw store |
| 2 | Ingestion and normalisation | Extract, ground, assert, code, timeline | Yes, with strict schema and span check | Raw store | Candidate facts |
| 3 | Human checkpoint 1 | Clinician confirms uncertain and critical facts | No | Candidate facts | Confirmed facts |
| 4 | Case graph | Shared memory of facts, hypotheses, evidence links, verdicts | No | Everything | Everything (through rules) |
| 5 | Imaging | Route images to specialist models, gate unsafe outputs | No (CNN / ViT) | Image studies | Imaging findings (model tier) |
| 6 | Generate | Build the candidate list: KB lookup + LLM proposer + must-not-miss list | Yes (proposer) | Case graph, KB | Hypotheses, proposed links |
| 7 | Verify | Check each proposed evidence link and claim | Some (labelled) | Case graph, KB, tools | Verdicts |
| 8 | Score | Bayes' rule using priors and likelihood ratios, then calibration | No | Case graph, KB | Posterior probabilities |
| K | Knowledge base | Priors, LRs, must-not-miss lists, test facts, guidelines, terminology, drug data | No (RAG search uses embeddings) | Curated sources | Read-only at runtime |
| 9 | Plan next steps | Rank tests by information gain vs cost and risk, generate history questions | Questions: yes (worded by LLM); test ranking: no | Case graph, KB | Recommendations |
| 10 | Present | Clinician screen | No | Case graph | Nothing |
| 11 | Human checkpoint 2 | Accept, modify or reject; record reasons | No | Screen | Decisions, outcome log |
| O | Orchestrator | Runs the steps, enforces stop and escalation rules | No | Case graph state | State transitions, audit log |
| X | Cross-cutting | Audit log, registry, security, evaluation, learning, regulatory | No | All | Logs, reports |

Detailed documents: [01](01-data-collection.md) to [12](12-regulatory.md).

---

## 4. End-to-end data flow

Follow one encounter from the first word spoken to the doctor's final decision. The [worked example](WORKED-EXAMPLE.md) does the same with real-looking numbers.

### Step 1: Collect
- **In:** the doctor-patient conversation (audio, with consent), a vitals and exam form, past EHR notes, lab results (preferably from the LIS, otherwise PDF), the medication list, allergies and images.
- **Out:** raw items in the raw store, each with an ID, a timestamp and its source system.
- **Key rule:** structured sources (vitals form, LIS feed) are preferred over unstructured ones (PDF, audio) because they are more accurate.

### Step 2: Ingest and normalise
- **Extract:** rules for structured fields, plus an LLM with a strict JSON schema for free text.
- **Ground:** every extracted fact must quote the exact source text. If the quote is not found word for word in the source, the fact is rejected.
- **Assert:** mark each finding *present*, *absent*, *possible*, *historical* or *family history* (e.g. medspaCy ConText).
- **Code:** map to SNOMED CT (findings, disorders), LOINC (labs) and UCUM (units). Convert units. Check values against the **local lab's** reference ranges.
- **Timeline:** record onset, duration and trend (e.g. "platelets falling over 2 days").
- **Out:** candidate facts, each with source, span, confidence and extractor version.

### Step 3: Human checkpoint 1 (confirm facts)
- The clinician sees a short review list containing only:
  - low-confidence extractions
  - every OCR-read number
  - every critical value
  - any conflict, e.g. the conversation says "no fever" but the vitals show 39.2 °C
- The clinician accepts, edits or rejects each one.
- **Out:** confirmed facts. Only these can change a probability.

### Step 4: Case graph
- Confirmed facts become nodes in the graph. Unconfirmed facts are stored too, but are flagged and have no effect on scores.
- Every write is an event in an append-only log, so we can replay how any score was reached.

### Step 5: Imaging (runs in parallel)
- The router checks the DICOM tags *and* runs a small classifier that recognises the view and body part.
- The right specialist model runs (chest X-ray first; skin and fundus later).
- An OOD check and a calibration step run before anything is posted. Outputs that fail are marked "unusable" instead of being posted as findings.
- Imaging findings enter the graph at the **model** trust tier, below a radiologist's report.

### Step 6: Generate candidates
Three sources are combined:
1. **KB lookup.** For the confirmed findings, which diseases in the knowledge base fit? This guarantees coverage of common causes.
2. **Must-not-miss list.** The fixed dangerous list for this presenting complaint is always added.
3. **LLM proposer.** It suggests extra candidates, including rare ones, and proposes evidence links (e.g. "thrombocytopenia supports dengue"). The proposer writes *claims*, never probabilities.

### Step 7: Verify
- Each proposed claim is sent only to the verifiers relevant to it (targeted dispatch).
- **Deterministic verifiers:** Lab Interpreter, Medication and ADR Checker, Timeline and Consistency Checker, KB Link Checker.
- **LLM-judged verifiers:** Citation Entailment Judge, Narrative Contradiction Detector, Imaging Reconciler. These run on a different model family from the proposer.
- Each returns `SUPPORT`, `REFUTE`, `UNVERIFIABLE` or `NOT_APPLICABLE`, with a citation, the quoted passage and a deterministic flag.
- **Effect:** SUPPORT or REFUTE with a KB likelihood ratio lets that LR into the score. UNVERIFIABLE means LR = 1 (no change) and the item is listed as an open question.

### Step 8: Score
- **Prior:** from the KB, matched to the patient's age, sex, season and region.
- **Update:** posterior odds = prior odds x product of LRs for each *confirmed* finding whose link to this disease has been *verified*.
- **Grouping:** correlated findings (e.g. low platelets + low white cells) are grouped and use one combined LR, so they are not double counted.
- **Calibration:** a calibration map, learned on development data, corrects the overconfidence of naive Bayes.
- **Out:** a posterior probability per hypothesis, shown in bands (High, Moderate, Low, Very low).

### The reasoning loop (steps 6 to 8 repeat)
After verifying and scoring, the orchestrator checks the stop rules (see [09-orchestrator.md](09-orchestrator.md)):
- **Stop** when the top 5 are unchanged for 2 rounds, or 3 rounds are done, or the time or token budget is used up.
- **Otherwise** run a "devil's advocate" pass: ask the proposer *"what else could explain these findings that is not on the list?"*, then verify and score again.
- **Escalate immediately** (alert the clinician, do not wait for the loop) when a must-not-miss diagnosis crosses its alert threshold, a critical value is present, or verifiers strongly disagree.

### Step 9: Plan next steps
- **Test recommender:** for each available test, estimate how much it would separate the top hypotheses and rule out must-not-miss items, using the test's sensitivity and specificity from the KB. Weight this by cost, invasiveness, turnaround time and **local availability**.
- **History questions:** findings with high discriminating value that are still *unknown* become questions, e.g. "any exposure to flood water in the last 2 weeks?"

### Step 10: Present
The clinician screen shows, from top to bottom:
1. Must-not-miss panel
2. Ranked differential with probability bands
3. Evidence trail (supporting and refuting findings, citations, verdicts)
4. Recommended tests and questions
5. Data warnings (unconfirmed facts, UNVERIFIABLE items, imaging marked unusable)

### Step 11: Human checkpoint 2 (clinician decides)
- Accept, modify or reject, with a reason code.
- When new results or answers arrive, the **outer loop** starts again at step 1 with the new data. Diagnosis is sequential.
- The final confirmed diagnosis is recorded later (from the discharge summary or a definitive test). Only these outcome-confirmed cases are used to recalibrate the system, and only after re-evaluation.

---

## 5. Two loops

| Loop | Runs | Purpose | Ends when |
|------|------|---------|-----------|
| **Inner (reasoning) loop** | Steps 6, 7, 8, many times per visit, in seconds | Build and check the differential from the data we have | Stop rule or escalation |
| **Outer (clinical) loop** | Steps 1 to 11, each time new data arrives | Gather more evidence with tests and questions | Clinician closes the case |

---

## 6. Trust tiers (how much each kind of fact is believed)

| Tier | Source | Can move scores? |
|------|--------|------------------|
| T1 | Confirmed by clinician (history, exam) | Yes |
| T2 | Lab result from the LIS (electronic) | Yes |
| T3 | Radiologist's report | Yes |
| T4 | OCR lab value **after** clinician confirmation | Yes |
| T5 | Imaging model output that passed the OOD gate | Yes, with the model's validated LR, and always shown as model-derived |
| T6 | Unconfirmed LLM extraction, OCR or ASR | **No**. Shown with a warning. |

When sources disagree, the higher tier wins and the conflict is shown to the clinician.

---

## 7. Deployment view

```
+------------------------- Hospital trust boundary --------------------------+
|                                                                            |
|  Hospital systems (EHR, LIS, PACS)  --->  Ingestion services               |
|                                               |                            |
|  HAPI FHIR store  <------------------------  +                             |
|        |                                                                   |
|  Case graph (PostgreSQL)  <--->  Orchestrator  <--->  Agents (LLM, verifiers)
|        |                              |                                    |
|  Imaging models (GPU)                 +--->  Clinician screen (web)        |
|                                                                            |
|  LLM inference server (on-premise or private cloud under contract)         |
|  Audit log, model registry, KB store                                       |
+----------------------------------------------------------------------------+
         Only pseudonymised, minimised data may cross this line,
         and only under a signed agreement and consent.
```

If an outside LLM API is ever used, see [03-privacy-security.md](03-privacy-security.md) for what may be sent.

---

## 8. Failure handling

| Failure | Behaviour |
|---------|-----------|
| A verifier tool is down | Claim marked UNVERIFIABLE (reason: tool unavailable). No score change. Shown as a warning. |
| LLM returns invalid JSON | Retry once with the validation error. If it fails again, skip that proposal and log it. |
| LLM quote not found in source | The fact is rejected. Counted in ingestion quality metrics. |
| Imaging fails the OOD gate | Marked "unusable for this patient". Not posted as a finding. |
| Budget exceeded | Loop stops. The output shows "partial analysis" with the reason. |
| Case graph write conflict | The event log rejects the stale write. The agent re-reads and retries. |
| Whole system down | The clinician works normally. The system is support only, so nothing depends on it. |

---

## 9. Non-functional targets (set these with the clinical lead)

These are starting suggestions to discuss, not requirements.

| Item | Suggested starting target |
|------|---------------------------|
| Time to first differential after facts are confirmed | Under 60 seconds |
| Must-not-miss escalation | Within the same step that detects it |
| Cost per case | Measured and reported every evaluation run; budget set after Phase 2 |
| Audit | 100% of score changes traceable to an event and a verdict |
| Availability | Best effort in research phases |

---

## 10. Data contracts

JSON Schemas in [`../schemas/`](../schemas/):
- `finding.schema.json`: one fact about the patient
- `hypothesis.schema.json`: one candidate diagnosis with its scores
- `verdict.schema.json`: one verifier result
- `likelihood-ratio.schema.json`: one knowledge-base entry linking a finding to a disease
