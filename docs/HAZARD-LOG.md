# Hazard log

A living list of the ways this system could harm a patient, a clinician or the hospital, and what controls each risk. It is the start of the risk management file described in [12](12-regulatory.md) section 2, following the approach of ISO 14971.

> Not a finished risk analysis. Ratings must be agreed with the clinical lead, and the process should be checked by someone with regulatory experience before any clinical use.

---

## How to use this log

- **Everyone** adds rows for their own components ([TEAM-PLAN](TEAM-PLAN.md) section 2). Add or update a row in the same pull request that adds or changes the component.
- Every **control** links to the design section that describes it, and every **verification** names the test or report that shows the control works. A control without a test is not yet a control.
- Rate each hazard twice: **before** controls and **after** controls (residual risk).
- Review the whole log at every [PHASE-REVIEW](PHASE-REVIEW.md). Rows are never deleted. A hazard that no longer applies is marked `closed` with the reason.

### Rating scales (starting suggestion, agree them with the clinical lead)

| Severity | Meaning |
|----------|---------|
| S1 Negligible | Inconvenience, no effect on care |
| S2 Minor | Small delay or extra test, no lasting harm |
| S3 Serious | Wrong or delayed treatment with temporary harm |
| S4 Critical | Lasting harm |
| S5 Catastrophic | Death |

| Probability | Meaning |
|-------------|---------|
| P1 Improbable | Not expected to happen during the system's life |
| P2 Remote | Could happen, but unlikely |
| P3 Occasional | Expected to happen sometimes |
| P4 Probable | Expected to happen often |
| P5 Frequent | Expected to happen in normal use |

**Risk level:** the team and the clinical lead agree a table that marks each severity and probability pair as *acceptable*, *reduce as far as possible* or *unacceptable*. Record it here once agreed. Until then, treat anything rated S4 or S5 as needing controls whatever its probability.

Probability is usually **unknown** before testing. Write `TBD`, and fill it in from evaluation results (Phases 4 to 6).

---

## Log

| ID | Hazard | Cause | Possible harm | Sev. | Prob. before | Controls (design) | Verification (test or report) | Prob. after | Owner | Status |
|----|--------|-------|---------------|------|--------------|-------------------|-------------------------------|-------------|-------|--------|
| H-001 | Must-not-miss diagnosis not shown | Missing from the list; wrongly ruled out; scored away | Delayed treatment, death | S5 | TBD | MNM list always added ([07](07-reasoning-and-scoring.md) A2); rule-out needs a test or a clinician reason (A5); recall metric ([11](11-evaluation.md) 2.2) | MNM unit tests; must-not-miss recall in every evaluation report | TBD | Hema | open |
| H-002 | Red flag not escalated in time | Escalation checked too late; alert not delivered | Delayed urgent care, death | S5 | TBD | Escalation after every VERIFY and SCORE ([09](09-orchestrator.md) 3); acknowledgement required | Orchestrator escalation tests; escalation sensitivity metric | TBD | Kusuma | open |
| H-003 | Wrong extracted value (OCR, ASR, LLM) | Decimal error, misread digit, invented fact | Wrong ranking, wrong test | S4 | TBD | Span check ([02](02-ingestion.md) step 2); plausibility checks (step 4); checkpoint 1; only confirmed facts score | Span-check tests; numeric exact-match rate; critical value miss rate | TBD | Poojitha | open |
| H-004 | Negation or speaker error | "No X" stored as X; doctor's question stored as a symptom | Wrong ranking | S3 | TBD | ConText assertion ([02](02-ingestion.md) step 3); speaker check; checkpoint 1 | Assertion accuracy for negations; speaker attribution accuracy | TBD | Poojitha | open |
| H-005 | Critical lab value missed | Not extracted; wrong unit; wrong range | Delayed urgent care | S5 | TBD | Lab Interpreter with local ranges ([08](08-verification.md) 2); routing to checkpoint 1 | Lab Interpreter boundary tests; critical value miss rate | TBD | Hema | open |
| H-006 | Unit conversion error | Wrong UCUM mapping | Wrong interpretation of a lab | S4 | TBD | UCUM normalisation and impossible-unit rejection ([02](02-ingestion.md) step 4) | Coding module unit tests | TBD | Deepa | open |
| H-007 | Overconfident probability | Naive Bayes overconfidence; no calibration; correlated findings | Premature closure by the clinician | S4 | TBD | Grouping ([07](07-reasoning-and-scoring.md) B3); calibration (B5); bands (B6); alternatives always shown | Golden rule-03 test; ECE and reliability diagram | TBD | Deepa | open |
| H-008 | Wrong or outdated KB number | Transcription error; wrong population; old guideline | Wrong ranking or test | S4 | TBD | Curation with two reviewers ([05](05-knowledge-base.md) 6); versioning; review schedule | KB schema validation in CI; review records | TBD | Deepa | open |
| H-009 | LLM number reaches the score | Code path lets LLM output set a probability | Untraceable, uncalibrated advice | S4 | TBD | LLM may not write probabilities ([07](07-reasoning-and-scoring.md) D); KB-only LRs | Test that proposer output fields cannot reach the scorer | TBD | Hema | open |
| H-010 | Unsafe test suggested | Contraindication not checked | Contrast nephropathy, radiation in pregnancy | S4 | TBD | Medication and ADR Checker test safety ([08](08-verification.md) 2); "avoided because" ([10](10-output-and-clinician.md) A1) | Unsafe test recommendation rate (target 0) | TBD | Hema | open |
| H-011 | Prompt injection changes the output | Instructions hidden in a document or image | Manipulated differential | S4 | TBD | Documents as data; schema-validated output; no authority from content ([03](03-privacy-security.md) 6.1) | Prompt-injection regression cases | TBD | Poojitha | open |
| H-012 | Imaging model wrong on unfamiliar images | New machine, unusual patient, poor image | Wrong evidence | S3 | TBD | OOD and quality gate; local calibration; radiologist report wins ([06](06-imaging.md) 1.5, 1.6) | OOD gate evaluation; local AUROC by subgroup | TBD | Hema | open |
| H-013 | Automation bias | Clinician follows a wrong suggestion | Wrong diagnosis | S4 | TBD | Evidence-first screen; bands; reasons required; training ([10](10-output-and-clinician.md) B3) | Usability study; override analysis in silent mode and pilot | TBD | Kusuma | open |
| H-014 | Data from the wrong patient | Encounter IDs mixed up | Wrong diagnosis for both patients | S5 | TBD | `encounter_id` required on every finding (schema); scoped graph clients ([INTERFACES](INTERFACES.md) 3) | Graph client tests for cross-encounter writes | TBD | Poojitha | open |
| H-015 | Case seen with future information during evaluation | Snapshot not frozen at decision time | Overstated performance, unsafe deployment | S3 | TBD | Freeze at decision time ([01](01-data-collection.md) B2) | Data quality checklist; snapshot date checks | TBD | Kusuma | open |
| H-016 | Calibration drift in use | Seasonal change, outbreak, new case mix | Probabilities too high or too low | S3 | TBD | Drift monitoring; refit through release process ([10](10-output-and-clinician.md) C3) | Monthly reliability diagram in silent mode | TBD | Deepa | open |
| H-017 | Privacy breach | Data leaves the boundary; logs with patient text; access too wide | Harm to patients, legal penalties | S4 | TBD | Models inside the boundary; access control; encryption; audit ([03](03-privacy-security.md)) | Privacy checklist; de-identification recall; log scans | TBD | Poojitha | open |
| H-018 | System unavailable or partial | Model server down; budget exceeded | Workflow disruption | S2 | TBD | Support only; "partial analysis" label; fallbacks ([ARCHITECTURE](ARCHITECTURE.md) 8) | Failure-mode tests in the regression suite | TBD | Kusuma | open |


### Validation notes (Phases 0 to 4)

These defects were found and corrected in [VALIDATION.md](VALIDATION.md). Each has a test in
`tests/test_validation_fixes.py`. All hazards stay **open**: a passing test is evidence for a
control, not closure.

| Hazard | Defect that weakened its control | Test |
|---|---|---|
| H-001 | Must-not-miss names matched by substring; recall metric could not fail | V-05, I-02 |
| H-002 | Red flags and hypotension did not escalate; alert fired on the prior alone | V-04, V-06 |
| H-004 | Negation scope ran past the sentence | V-07 |
| H-005 | A normal lab counted as abnormal | V-03 |
| H-007 | Hand-written calibration map applied as if fitted | I-04 (scores now shown UNCALIBRATED) |
| H-008 | Wrong or unverified codes and citations in the KB | I-03 (source check still pending) |
| H-010 | Unsafe test rate is 0 by construction (no invasive tests in the catalogue) | I-06 |
| H-017 | No guard against external LLM backends | V-09 |
| H-018 | LLM failure was hidden behind invented placeholder output | V-09 |

---

## Adding a row

Copy this line into the table and fill it in:

```
| H-0NN | <hazard> | <cause> | <possible harm> | S? | TBD | <controls, with links> | <test or report> | TBD | <owner> | open |
```
