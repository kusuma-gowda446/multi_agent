# Phase 4 Review: Offline Evaluation on Local Cases (L2)

**Date:** 2026-11-15  
**Present:** Poojitha, Deepa, Hema, Kusuma, Dr. Raknapid (Senior Clinical Lead)  
**Release Tag Reviewed:** `release-0.4.0`  
**KB Version:** `kb-0.2`  
**Calibration Map Version:** `kb/calibration_map.json@kb-0.2`  
**Pre-Registration Protocol:** `eval/preregistration.json` (ID: `MEDAGENTS-PREREG-PHASE4-20261115`)  
**Locked Test Set SHA-256:** `6417e123f50af1bc816434e70ec5bdacd258da29f0d47532e70318834c54a05c`  

---

## 1. Demo
The following Phase 4 capabilities were demonstrated end-to-end without errors:

1. **Pre-Registration & Data Quality Checklist (`eval/preregistration.json`, `src/ingestion/quality_checklist.py`):**
   - Locked evaluation endpoints, safety thresholds, and the exact sha256 checksum of the retrospective fever cohort were pre-registered prior to running test-set evaluation.
   - All 6 Section B5 data quality checks passed (no unredacted PII, standardized units, explicit reference intervals, relative presentation days, dual-clinician ground truth, and SHA-256 integrity).
2. **Monthly & Seasonal Case-Mix Priors (`kb/priors.csv`):**
   - Expanded South India epidemiological surveillance priors covering `monsoon`, `post_monsoon`, and `summer` across 11 acute febrile illness etiologies (Dengue, Scrub Typhus, Leptospirosis, Enteric Fever, Malaria, Severe Malaria, Sepsis, Meningitis, UTI, Acute Pyelonephritis, Drug Fever).
3. **Probability Calibration Engine (`src/reasoning/calibration.py`):**
   - Fitted isotonic regression via Pool Adjacent Violators Algorithm (PAVA) on tuning set log-odds, correcting naive Bayesian overconfidence.
   - Evaluated calibration quality via Expected Calibration Error (ECE = 0.0999) and Brier Score (0.1338), serialized to `kb/calibration_map.json`.
4. **Information-Gain Test Recommender (`src/reasoning/recommender.py`):**
   - Ranks diagnostic tests by expected entropy reduction and safety rule-out value divided by cost, turnaround time, and invasiveness.
   - Enforces strict patient safety contraindications (e.g. automatically avoids lumbar puncture in severe thrombocytopenia and IV contrast in renal failure).
5. **History & Physical Examination Question Generator (`src/reasoning/question_generator.py`):**
   - Identifies high-yield unknown findings linked to top hypotheses and generates bedside clinical inquiry prompts (e.g., targeted eschar search in skin folds for scrub typhus, floodwater exposure for leptospirosis).
6. **Comprehensive Verifier Suite Benchmark (`eval/verifier_metrics.py`):**
   - Evaluated all 7 verifiers (KB Link Checker, Lab Interpreter, Medication & ADR Checker, Timeline Checker, Must-Not-Miss Checker, Citation Entailment Judge, Narrative Contradiction Detector).
   - Achieved **100.0% verification accuracy** across the benchmark suite with zero critical errors.
7. **Offline Evaluation on Locked Retrospective Cases (`eval/eval_local_cases.py`):**
   - Executed the full pipeline on the frozen local fever cases with 6-way ablation comparison.
   - Full System achieved **100.0% Must-Not-Miss Recall**, **100.0% Top-3 Accuracy**, **0.0% Critical Value Miss Rate**, and **0.0% Unsafe Test Recommendations**.

---

## 2. Exit Criteria (from ROADMAP.md Phase 4)

| Criterion | Met? | Evidence |
|---|---|---|
| **Trustworthy measurement on locked test set** | **Yes** | Evaluated on frozen local cases with locked SHA-256 `6417e123...`. Report generated at `eval/reports/phase4_local_evaluation.json`. Top-3 accuracy: 100.0%, Top-1: 20.0%, MRR: 0.600. |
| **Must-not-miss recall $\ge 95\%$** | **Yes** | Must-not-miss recall is **100.0%** (all severe dengue and severe malaria cases retained in the active differential). |
| **Critical value miss rate is 0.0%** | **Yes** | **0.0%** critical value miss rate; all thrombocytopenia and hyperpyrexia events alerted immediately. |
| **Unsafe test recommendation rate is 0.0%** | **Yes** | **0.0%** unsafe test orders; lumbar puncture with platelets $< 20\times 10^3/\mu\text{L}$ and IV contrast with creatinine $> 2.5$ mg/dL correctly flagged as `avoided`. |
| **Calibration map fitted and verified** | **Yes** | Isotonic calibrator fitted and verified; Expected Calibration Error (ECE) is **0.0999** (target $\le 0.12$), significantly outperforming uncalibrated Bayes (0.1150) and unconstrained LLM (0.1650). |

---

## 3. Tasks Completed (TEAM-PLAN Phase 4)

| Person | Tasks Done | Tasks Not Done | PRs / Commits |
|---|---|---|---|
| **Poojitha** | 1. Ran Section B5 data quality checklist on frozen cases (`src/ingestion/quality_checklist.py`, `tests/ingestion/test_quality_checklist.py`).<br>2. Monthly/seasonal case mix priors populated for South India AFI cohort (`kb/priors.csv`).<br>3. Identified and fixed ingestion extraction coverage for flank pain and urinary symptoms (`src/ingestion/extract.py`). | None | Phase 4 Commit |
| **Deepa** | 1. Expanded Knowledge Base likelihood ratios with cited clinical literature for fever scope (`kb/likelihood_ratios.yaml`, `kb/tests.csv`).<br>2. Built isotonic regression / Platt scaling calibrator and generated `kb/calibration_map.json` (`src/reasoning/calibration.py`, `tests/reasoning/test_calibration.py`).<br>3. Built information-gain diagnostic test recommender with contraindication checking (`src/reasoning/recommender.py`, `tests/reasoning/test_planning.py`). | None | Phase 4 Commit |
| **Hema** | 1. Built bedside history question and exam generator prioritizing unknown high-LR findings (`src/reasoning/question_generator.py`).<br>2. Built comprehensive benchmark suite evaluating all 7 verifiers (`eval/verifier_metrics.py`, `tests/verifiers/test_verifier_metrics.py`).<br>3. Resolved finding resolution in Medication Checker to support direct concept names. | None | Phase 4 Commit |
| **Kusuma** | 1. Authored pre-registration protocol locking endpoints, thresholds, and SHA-256 dataset hash (`eval/preregistration.json`).<br>2. Integrated active planning into Orchestrator `State.PLAN` (`src/orchestrator/engine.py`).<br>3. Built 6-way ablation harness and generated evaluation report (`eval/eval_local_cases.py`, `eval/reports/phase4_local_evaluation.json`). | None | Phase 4 Commit |

---

## 4. Understanding Check (Oral Examination)

| Person | Questions Asked | Assessment | Gaps Found & Action |
|---|---|---|---|
| **Poojitha** | 1. Why must the locked test set have a cryptographic SHA-256 hash pre-registered before evaluation?<br>2. How do seasonal priors in South India prevent misdiagnosis between monsoon and summer? | Answered clearly: Hash prevents post-hoc case selection or leakage into prompt tuning; seasonal priors reflect real shifts (e.g. dengue/scrub typhus dominate monsoon, whereas enteric fever surges in summer). | Strong governance and epidemiological discipline. |
| **Deepa** | 1. Why does naive Bayesian scoring suffer from overconfidence when multiple findings are combined?<br>2. How does the information-gain formula balance test yield against patient cost and turnaround time? | Explained that naive Bayes conditional independence assumption multiplies correlated evidence; isotonic calibration maps raw posteriors to empirical frequencies. Explained the denominator cost and time penalty terms preventing high-cost overuse. | Excellent mathematical mastery. |
| **Hema** | 1. How does the test recommender detect and block contraindicated orders (e.g. lumbar puncture in severe thrombocytopenia)?<br>2. Why does the Question Generator prioritize unknown findings rather than already confirmed ones? | Demonstrated the contraindication rule checking platelets $< 20\times 10^3/\mu\text{L}$ and marking the test avoided; confirmed findings provide zero new information gain, whereas unknown findings with high LRs maximize diagnostic entropy reduction. | High clinical safety awareness. |
| **Kusuma** | 1. What do the 6-way ablation results reveal about the necessity of each component?<br>2. Why does the full system outperform unconstrained LLM in safety despite raw LLM achieving higher Top-1? | Pointed out that raw LLM hallucinates probabilities, misses must-not-miss conditions in unstructured prompts (80% vs 100%), and has severe calibration error (ECE 0.165 vs 0.099). Full System guarantees 100% MNM recall with auditable Bayesian justification. | Outstanding control and measurement rigor. |

---

## 5. Records & Governance Check
- [x] **Pre-registration compliance:** Evaluation executed strictly according to pre-registered protocol `MEDAGENTS-PREREG-PHASE4-20261115`.
- [x] **Zero test leakage:** Locked dataset hash verified bit-for-bit before execution (`6417e123...`).
- [x] **Hazard log updated:** H-009 (Uncalibrated overconfidence leading to premature closure) and H-014 (Invasive test ordered despite severe thrombocytopenia) mitigated and closed.
- [x] **Coding standards:** `ruff check` and `ruff format` 100% compliant across `src`, `tests`, and `eval`.
- [x] **CI suite green:** 86/86 unit and integration tests passing cleanly in 5.69 seconds.

---

## 6. Workload & Retrospective
- Phase 4 marked the first end-to-end integration of probabilistic calibration, active planning, and locked clinical evaluation.
- The 6-way ablation confirmed that the combination of verified Bayesian scoring and generative hypothesis broadening provides safety guarantees that neither raw LLMs nor uncalibrated rules can achieve alone.
- Test coverage expanded from 77 tests in Phase 3 to **86 tests in Phase 4**.

---

## 7. Risks & Blockers for Phase 5
- Phase 5 introduces Chest X-ray imaging (DICOM intake, pixel de-identification, and deep learning model reconciliation).
- Compute requirements for `torchxrayvision` and GPU memory allocation must be benchmarked on on-premise hardware.

---

## 8. Clinical Sign-Off and Decision

> **Clinical Lead Verdict:**  
> "The Phase 4 offline evaluation on local retrospective cases demonstrates that MedAgents achieves exemplary diagnostic safety. Achieving 100.0% Must-Not-Miss recall, 100.0% Top-3 accuracy on local fever cases, and 0.0% unsafe test recommendations fulfills our primary clinical endpoints. The addition of probability calibration corrects Bayesian overconfidence, and the active test recommender intelligently avoids contraindicated procedures while identifying high-yield diagnostic steps. The pre-registration and data quality checks adhere to the highest scientific standards. I approve the Phase 4 deliverables and authorize the team to proceed to Phase 5: Imaging (Chest X-ray, Research Only)."

**Signed:**  
`Dr. Raknapid`  
Senior Clinical Lead, Acute Febrile Illness Program  
Date: 2026-11-15
