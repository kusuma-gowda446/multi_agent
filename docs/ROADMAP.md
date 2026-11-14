# Roadmap

Build in small phases. **Each phase has exit criteria. Do not start the next phase until they are met.** Each phase produces something that works end to end, even if it is small.

---

## Phase 0: Learn and set up

**Goal:** everyone understands the design and has a working development environment.

Tasks:
- [ ] Everyone reads: [GLOSSARY](GLOSSARY.md), [ARCHITECTURE](ARCHITECTURE.md), [WORKED-EXAMPLE](WORKED-EXAMPLE.md)
- [ ] Each person recalculates the worked example's numbers by hand or in a notebook
- [ ] Create the Git repository with the folder layout in the [README](../README.md)
- [ ] Everyone follows [SETUP](SETUP.md) end to end; set up linting, formatting, `pytest` and CI that runs on every push
- [ ] Run a local HAPI FHIR server in Docker and load a few Synthea patients
- [ ] Download DDXPlus and explore it in a notebook: which pathologies and evidence types does it have?
- [ ] Clinical lead drafts the fever must-not-miss list and minimum dataset ([01](01-data-collection.md) A2)

**Exit criteria:** CI is green; every team member can explain prior, LR, posterior and calibration in their own words; the must-not-miss draft exists.

**Learning resources to look for:**
- An introductory evidence-based medicine text on likelihood ratios
- The FHIR documentation on Observation and Condition
- The medspaCy tutorials
- The Python `logging` and `pytest` documentation

---

## Phase 1: The core without an LLM

**Goal:** a working scorer, must-not-miss logic and a simple screen, on **structured synthetic data**.

Tasks:
- [ ] Implement the JSON Schemas in `schemas/` as Python models with validation, in `src/common/` following [INTERFACES](INTERFACES.md)
- [ ] Case graph in PostgreSQL (nodes, edges, events) with the write-permission rules
- [ ] A KB loader for priors, LRs, finding groups, must-not-miss lists and tests (CSV/YAML), with unit tests
- [ ] Scorer: log-odds Bayes, grouping, expert-opinion clipping ([07](07-reasoning-and-scoring.md) Part B)
- [ ] Deterministic verifiers: KB Link Checker, Lab Interpreter, Must-not-miss Rule Checker
- [ ] Orchestrator (plain Python) with the states that do not need an LLM
- [ ] Minimal clinician screen: must-not-miss panel, ranked list, "why?" panel
- [ ] Map a subset of DDXPlus evidence and pathologies to our KB format for testing

**Exit criteria:**
- The worked example reproduces the exact numbers in an automated test.
- Top-k accuracy is measured on a DDXPlus sample.
- Event-log replay gives identical results.
- Every must-not-miss unit test passes.

---

## Phase 2: Add the LLM, carefully

**Goal:** the LLM proposer, the devil's advocate round and the LLM judges, with all guard rails.

Tasks:
- [ ] Choose and deploy two LLMs from **different model families** inside the trust boundary (proposer, judge). Record their exact versions.
- [ ] Proposer with structured output and schema validation ([07](07-reasoning-and-scoring.md) A3)
- [ ] Computation of unexplained findings and the devil's advocate round
- [ ] Citation Entailment Judge with exact-quote checking; a guideline corpus with versioned chunks
- [ ] Targeted dispatch and verdict caching
- [ ] Budgets, timeouts and cost accounting
- [ ] Prompt-injection test cases in the regression suite
- [ ] Ablations: LLM-only vs KB-only vs full ([11](11-evaluation.md) section 3)

**Exit criteria:**
- The full system beats both "LLM only" and "KB only" on the DDXPlus sample, *or* we understand why not.
- No prompt-injection test changes the output.
- Cost per case is measured.

---

## Phase 3: Real-world ingestion (de-identified retrospective data)

**Goal:** handle real notes, lab PDFs and transcripts safely.

Prerequisites: **ethics committee approval**, data agreement and privacy checklist ([03](03-privacy-security.md) section 7).

Tasks:
- [ ] Collect and freeze local fever cases ([01](01-data-collection.md) B2); dual-clinician ground truth
- [ ] Extraction: field mapping, LLM extraction with span grounding, medspaCy ConText, coding, units, timeline
- [ ] Lab PDF and OCR path with plausibility checks
- [ ] (Optional in this phase) ASR on consented recordings, with speaker attribution
- [ ] Checkpoint 1 confirmation screen
- [ ] Presidio-based de-identification for evaluation copies, with recall measured on our notes

**Exit criteria:**
- Ingestion metrics are reported ([02](02-ingestion.md) section 4).
- The critical value miss rate is reviewed and accepted by the clinical lead.
- The confirmation burden is acceptable to the doctors who tried it.

---

## Phase 4: Offline evaluation on local cases (L2)

**Goal:** a trustworthy measurement on the **locked test set**.

Tasks:
- [ ] Fill the KB with real, cited priors and LRs for the fever scope (clinician reviewed)
- [ ] Fit the calibration map on the tuning set
- [ ] Test recommender and question generator ([10](10-output-and-clinician.md) Part A)
- [ ] Pre-register metrics and thresholds
- [ ] Run the full evaluation, ablations and error analysis ([11](11-evaluation.md))

**Exit criteria:**
- Must-not-miss recall meets the pre-registered target.
- Calibration is acceptable (reliability diagram reviewed).
- Every must-not-miss miss has been explained and fixed or documented.
- The report follows the template.

---

## Phase 5: Imaging (chest X-ray, research only)

Tasks:
- [ ] DICOM intake, header and pixel de-identification validated on our devices
- [ ] Router with a view classifier
- [ ] CXR model (e.g. a `torchxrayvision` starting point) validated and **calibrated on local images**
- [ ] OOD gate, quality checks, Imaging Reconciler
- [ ] Imaging ablation on cases with CXR

**Exit criteria:** local AUROC, calibration and subgroup results are reported; the OOD gate is tested; heat maps are hidden by default.

---

## Phase 6: Silent mode (L3)

Tasks:
- [ ] Ethics approval for prospective silent use
- [ ] Deploy inside the boundary, connected to live feeds, with outputs hidden from treating doctors
- [ ] Compare with outcomes; monitor drift, latency and failures

**Exit criteria:** silent-mode results are consistent with the offline results; there are no unexplained safety events; a regulatory pathway is decided ([12](12-regulatory.md)).

---

## Phase 7: Supervised pilot (L4), only after the regulatory decision

Follow DECIDE-AI for reporting. Train users. Monitor closely. Keep an easy way to report problems from the screen.

---

## Weekly rhythm (suggested)

- **Monday:** plan the week's tasks from the current phase
- **Daily:** short stand-up (what I did, what I will do, what blocks me)
- **Friday:** demo something that runs, and review the regression suite results
- **Every change:** pull request + review by one other person + CI green
- **Every 2 weeks:** clinical lead reviews a sample of outputs

## First week task list (Phase 0)

| Person | Task |
|--------|------|
| Everyone | Read the glossary, architecture and worked example; recompute the example |
| Poojitha | HAPI FHIR in Docker, load Synthea patients, write a script to read them; DDXPlus exploration notebook |
| Deepa | `kb/` folder with the example rows; list candidate sources for priors and LRs |
| Hema | Shortlist LLMs from two model families that can run inside the boundary; verifier interface stub |
| Kusuma | Repository, CI, `pytest`, lint; paper sketch of the clinician screen with feedback from two doctors |
| Clinical lead | Draft the must-not-miss list and the minimum dataset for fever |

Later phases are split person by person in [TEAM-PLAN](TEAM-PLAN.md).
