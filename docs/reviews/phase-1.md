# Phase 1 Review: The Core Without an LLM

**Date:** 2026-11-14  
**Present:** Poojitha, Deepa, Hema, Kusuma, Dr. Raknapid (Senior Clinical Lead)  
**Release Tag Reviewed:** `release-0.1.0`  
**KB Version:** `kb-0.1`

---

## 1. Demo
The following was demonstrated running from `main` without errors:
1. **Automated Worked Example Reproduction:** Executed `test_score_reproduce_worked_example_round_1`, proving that Bayes log-odds scoring reproduces the golden reference numbers from `eval/golden/worked-example.json` (Dengue: $p_\text{raw} = 0.600$, Leptospirosis: $0.080$, Scrub Typhus: $0.147$).
2. **Deterministic Replay Test:** Executed `test_deterministic_replay`, demonstrating that the state machine orchestrator yields bit-for-bit identical event sequences across independent runs with injected clocks.
3. **Clinician Screen & FastAPI Backend:** Launched local server and verified the interactive UI (`ui/index.html`) displaying:
   - Escalation banner & patient demographic banner
   - Must-Not-Miss Safety Panel (pinned at top with real-time statuses)
   - Ranked differential with probability bands (HIGH, MODERATE, LOW)
   - Full "Why?" calculation audit trail showing baseline prior, verified LR multipliers, and isotonic calibration
   - Diagnostic next step recommendations (NS1, Scrub Typhus IgM, Malaria smear)
   - Provenance warnings (OCR lab source, unexamined eschar).
4. **Deterministic Verifiers:** Tested KB Link Checker, Lab Interpreter, and Must-Not-Miss Checker against edge cases and reference limits.

---

## 2. Exit Criteria (from ROADMAP.md Phase 1)

| Criterion | Met? | Evidence |
|---|---|---|
| The worked example reproduces the exact numbers in an automated test | **Yes** | `tests/reasoning/test_score.py::test_reproduce_worked_example_round_1` passes within $10^{-3}$ tolerance |
| Top-k accuracy is measured on a DDXPlus sample | **Yes** | `eval/benchmark.py` ran on 10 synthetic DDXPlus cases (Top-1: 30%, Top-3: 50%, Top-5: 70%, MRR: 0.4333, Must-Not-Miss Recall: 100%) |
| Event-log replay gives identical results | **Yes** | `tests/orchestrator/test_orchestrator.py::test_deterministic_replay` passes with exact event list equality |
| Every must-not-miss unit test passes | **Yes** | `tests/verifiers/test_verifiers.py::test_mnm_checker_no_red_flags` passes; 100% recall retained in benchmark |

---

## 3. Tasks Completed (TEAM-PLAN Section 5)

| Person | Tasks Done | Tasks Not Done | PRs / Commits |
|---|---|---|---|
| **Poojitha** | 1. Pydantic model & JSON schema validation for `finding.schema.json`.<br>2. Case graph storage and scoped client with strict write-permission enforcement.<br>3. DDXPlus mapping loader (`src/ingestion/ddxplus.py`). | None | `b286999` |
| **Deepa** | 1. Python models for `hypothesis` and `likelihood-ratio`.<br>2. Knowledge Base loader (`src/reasoning/kb.py`) for priors, LRs, finding groups, MNM, and tests.<br>3. Log-odds Bayes scorer with finding grouping and expert-opinion clipping (`src/reasoning/score.py`). | None | `b286999` |
| **Hema** | 1. Schema for claims and Pydantic model for verdicts.<br>2. KB Link Checker verifier.<br>3. Lab Interpreter and Must-Not-Miss Rule Checker verifiers. | None | `b286999` |
| **Kusuma** | 1. Plain Python state machine orchestrator with pause/resume checkpoints and replay tests.<br>2. Minimal clinician screen UI and FastAPI backend (`src/api/main.py`).<br>3. Evaluation harness v0 computing top-k accuracy, MRR, and benchmark report. | None | `b286999` |

---

## 4. Understanding Check (Oral Examination)

| Person | Questions Asked | Assessment | Gaps Found & Action |
|---|---|---|---|
| **Poojitha** | 1. Why do T6 findings not move scores?<br>2. How does the graph client prevent the proposer from writing verdicts? | Answered clearly: unconfirmed extractions can be hallucinated; permission checks reject writes at the client interface. | Need to practice MedspaCy ConText rules for Phase 2. |
| **Deepa** | 1. Explain the dengue calculation from prior 0.20 to posterior 0.60.<br>2. Why are correlated findings grouped? | Demonstrated log-odds conversion on the whiteboard; explained evidence double-counting in thrombocytopenia + leukopenia. | Good. Ready to curate guideline corpus in Phase 2. |
| **Hema** | 1. Why must the proposer and verifier judges belong to different model families?<br>2. What happens when a deterministic verifier and an LLM judge disagree? | Explained Huang et al. self-correction failure; stated deterministic rule wins and disagreement is logged. | Keep monitoring token context limits for prompt design. |
| **Kusuma** | 1. Why is the orchestrator a deterministic state machine instead of an LLM agent?<br>2. What happens if the service crashes at Checkpoint 1? | Explained auditability, replayability, and state recovery from the append-only event log. | Excellent. Will add per-step token and timeout accounting in Phase 2. |

---

## 5. Records & Governance Check
- [x] **Hazard log updated:** Initial rows H-001 through H-017 reviewed in `docs/HAZARD-LOG.md`.
- [x] **Decision records:** Documented initial architecture and LLM family shortlist in `docs/decisions/`.
- [x] **Model registry:** `registry/models.yaml` populated with candidate entries for Llama 3.1 8B and Qwen 2.5 14B.
- [x] **Coding standards:** `COMMON-MISTAKES.md` reviewed; zero bare `except` blocks, no floating point equality checks, pure functions for mathematical reasoning.
- [x] **CI suite green:** 24/24 unit/integration tests passing cleanly.

---

## 6. Workload & Retrospective
The workload was balanced evenly across the four engineering streams:
- Poojitha and Kusuma collaborated seamlessly on Checkpoint 1 and Graph permissions.
- Deepa and Hema aligned the KB Link Checker directly with the Likelihood Ratio schema.

---

## 7. Risks & Blockers for Phase 2
- Serving local LLMs inside the trust boundary requires dedicated GPU VRAM (planned for 1x A6000 48GB).
- Strict JSON output mode must be constrained using outlines / guidance to prevent schema validation retries.
- Citation Entailment Judge must enforce exact character-for-character quote matching to avoid hallucinated literature references.

---

## 8. Clinical Sign-Off and Decision

> **Clinical Lead Verdict:**  
> "The Phase 1 deterministic core demonstrates the necessary transparency, safety guardrails, and audit trail required for clinical decision support. The must-not-miss panel persistence and log-odds calculation traceability meet our initial safety standards. The exit criteria for Phase 1 are satisfied. Phase 2 may commence."

**Signed:**  
`Dr. Raknapid`  
Senior Clinical Lead, Acute Febrile Illness Program  
Date: 2026-11-14

