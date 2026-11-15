# System Validation (Phases 0 to 4)

This is a review of the code, KB and evaluation as built up to Phase 4. It covers what was
wrong, what was corrected, and what the system can honestly claim today. Each corrected
defect has a regression test in `tests/test_validation_fixes.py` with the same ID.

Status after the corrections: all 104 tests pass and `ruff check` and `ruff format` are clean.
The scoring path reproduces [WORKED-EXAMPLE.md](WORKED-EXAMPLE.md) through the full orchestrator.

---

## 1. Reasoning and safety defects (corrected)

| ID | Defect | Effect | Correction |
|---|---|---|---|
| V-01 | Verifier verdicts were keyed by finding only. A verdict computed for one hypothesis was reused for every other hypothesis | LRs were applied to diseases they do not belong to; the golden example passed only in isolation | Verdicts are keyed by (finding, hypothesis). The golden test runs through `run_pipeline` |
| V-02 | Absent findings never reached the score, and the KB link checker set SUPPORT/REFUTE from the claim text, not from the LR | Pertinent negatives (for example "no eschar") were ignored. Verdict direction could contradict the LR | Verdict follows the LR for the observed status (LR > 1 SUPPORT, LR < 1 REFUTE). LR- is applied to absent findings. A combined pattern LR applies only when the whole pattern is present or the whole pattern is absent |
| V-03 | A lab result counted as evidence by its LOINC code alone | A normal creatinine added "elevated creatinine" LR+ | Values become derived concepts through `kb/lab_derivations.yaml` (for example creatinine > 1.5 gives `derived:elevated-creatinine`). A raw LOINC code is never evidence |
| V-04 | Red flags did not escalate, and vitals were not ingested | Altered sensorium or hypotension produced no banner | A must-not-miss status claim runs each round. A red flag gives SUPPORT and escalates. A vitals form gives T1 findings (`src/ingestion/vitals.py`), and SBP < 90 derives hypotension |
| V-05 | Red flags and must-not-miss names were matched by substring | "Eschar" matched "Eschar with multi-organ dysfunction"; "Dengue" matched "Severe dengue" | Exact must-not-miss names. A red flag must match as a whole phrase (or one of its "/" options), on word boundaries |
| V-06 | The alert fired whenever the posterior was at or above the threshold | Meningitis alerted on every fever, because its prior already met the threshold | An alert needs a crossing (prior < threshold <= posterior), and only new reasons re-escalate |
| V-07 | Negation scope ran past the sentence; "4 days history of" was read as past history | "No vomiting. Retro-orbital pain" negated the pain; the current fever became history | Scope ends at `. ; :`, a newline, "but" or "however". A duration phrase is the current illness |
| V-08 | Concept lookup used substring matching and Python `hash()` | "Past history" mapped to AST; LOCAL codes changed between runs | Whole-word, longest-first match; LOCAL codes from SHA-256 |
| V-09 | The LLM client returned invented placeholder JSON when no model was reachable. There was no guard for external APIs, no retry and no real replay | LLM-dependent results looked real but were not | No backend now raises `LLMUnavailable`. External backends need `MEDAGENTS_ALLOW_EXTERNAL_LLM=synthetic-data-only`. There is one corrective retry on invalid JSON, live calls are recorded for replay, and the audit log holds hashes only. OpenAI-compatible and Anthropic backends are supported |
| V-10 | The clinician screen was a static mock, and IDs were random | The demo did not show the pipeline; replay could never match | The API runs the real pipeline from intake to checkpoint 2, and the UI is driven by it. IDs are sequential per encounter, so a case replays exactly |

Smaller corrections:
- Lab reports now use the printed reference range when present.
- The engine keeps only LLM claims that cite known finding IDs.
- Loop stability compares the top-5 set.
- Hypothesis IDs come from one helper (`hypothesis_id()`).
- The question generator no longer asks about lab codes or derived concepts.

## 2. Integrity issues (corrected or flagged)

These matter more than the bugs, because they decide what can be said to a mentor.

| ID | Issue | Action |
|---|---|---|
| I-01 | The LLM-only baseline and the LLM ablation variants were produced from canned responses that contained the ground-truth answer. The comparisons in the Phase 2 and Phase 4 reports therefore measured nothing | Removed. These variants now run only with a real LLM, and are otherwise reported as "not run". The old `eval/records/llm/` folder (39 records and 2 logs from the old client) and `eval/reports/outbound_llm_requests.jsonl` were deleted. Its records were labelled `meta-llama/Llama-3.1-8B-Instruct`, but no model produced them (about 4 ms latency, empty outputs). Real recordings are in `eval/replay/demo_records/` |
| I-02 | Must-not-miss recall was computed so that it could not fail | It now requires the ground-truth must-not-miss diagnosis to be present and not ruled out |
| I-03 | Several codes and citations in `kb/` are unverified or wrong. For example, LOINC 29463-7, used for dengue NS1, is a body weight code | The codes found were replaced with clearly marked LOCAL or derived codes. Every KB entry still needs a source check (see 4) |
| I-04 | `kb/calibration_map.json` was written by hand; no tuning set exists. Its own metrics (ECE 0.0418, n = 20) disagree with the Phase 4 review (ECE 0.0999), and neither can come from 5 cases | The map is no longer applied. Scores show as UNCALIBRATED. `src/reasoning/calibration.py` (PAVA, Platt) is kept for when a tuning set exists |
| I-05 | The Phase 4 review calls the 5 vignettes a "retrospective cohort". They are synthetic, written by the same team that wrote the KB, so agreement with the KB is circular | The evaluation report states n = 5, synthetic, circular. It is a pipeline smoke test, not evidence of accuracy |
| I-06 | The "unsafe test recommendation" metric is 0 by construction: the test catalogue has no invasive test | Noted in the report. It becomes meaningful only when such tests exist (DEMO section 8) |
| I-07 | The phase reviews present results as clinical evidence: 100% must-not-miss recall and top-3 on "retrospective" cases, ECE 0.0999, and a 6-way ablation against an LLM baseline. Those figures came from I-01, I-02, I-04 and I-05. The reviews also cite hazards H-009 and H-014 as "mitigated and closed", but in [HAZARD-LOG.md](HAZARD-LOG.md) those IDs are different hazards and still open | A banner on each review points here. The text is left as written, as a record |
| I-08 | The reviews, the pre-registration and the dataset carried clinical sign-offs and dual-clinician adjudication that were mocked for the prototype. One of the adjudicators named was a team member | Removed. Every review now shows sign-off as **pending**, and the cases carry no adjudicators. The quality checklist now fails the adjudication check, and its test expects that until two clinicians sign each case. The pre-registered checksum was updated for the edited dataset |

## 3. What the system can claim today

Current results are in `eval/reports/phase4_local_evaluation.json`, regenerated after the
corrections. These are KB-only results on 5 synthetic cases:

- top-1 accuracy is 4/5 and top-3 is 5/5. Severe malaria ranks 3rd, but escalates and shows
  RED FLAG.
- Without verifiers, top-1 is 0/5. This shows that the evidence path, and not the priors, does the ranking.

What it can claim:
- It runs end to end: intake, checkpoint 1, a reasoning loop with verifiers, and checkpoint 2.
- Every score can be traced to a prior and KB-cited LRs. The LLM cannot set a number.
- Must-not-miss items stay visible until a clinician rules them out, and red flags escalate.
- It degrades to KB-only when no LLM is available, and says so on screen.

What it cannot claim yet: any accuracy, calibration or safety figure. That needs verified
KB content and real, de-identified, independently labelled cases (DEMO section 8).

A live run on the lab server (Qwen2.5 7B and 32B through Ollama, 68 calls, no invalid output)
ran all five variants. The full system and LLM-only both placed the right diagnosis in the top 3
for all five cases. With n = 5 synthetic cases, this shows that the LLM path works. It does not
show that one variant is better than another.

## 4. Still open (not changed in code)

- In-memory case graph instead of PostgreSQL; state is lost on restart.
- Regex extraction and negation instead of medspaCy ConText; no Presidio de-identification;
  no FHIR ingestion.
- No automatic must-not-miss rule-out.
- The narrative contradiction detector is rule-based only.
- KB numbers, citations and codes: each needs a source check and clinician review, and
  `kb/README.md` needs to say which entries are verified.
- The proposer and judge on the lab server are both Qwen; the judge needs a second family
  (DEMO section 6).
- `registry/llm-shortlist.md` names Llama-3.1-8B (proposer) and Qwen2.5-14B (judge) and refers to
  `docs/decisions/0002-llm-selection.md`, which does not exist. Write that decision record
  once the models on the lab server are chosen, and fill in `registry/models.yaml`.
