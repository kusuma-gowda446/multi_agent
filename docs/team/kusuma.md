# Kusuma: control, screen and measurement

You own the part that runs everything, the screen the doctor sees, and the measurements that tell the team whether the system works. You are also the keeper of the locked test set, so the team's results are honest.

| | |
|---|---|
| **Stages** | O Orchestrator, 10 Present, 11 Checkpoint 2, plus the checkpoint 1 screen and evaluation |
| **Code folders** | `src/orchestrator/`, `src/api/`, `ui/`, `eval/`, `tests/` (shared setup), CI configuration |
| **Schemas you own** | None. You consume all four and must notice when one changes. |
| **Cross-cutting duty** | Repository and release |
| **Your reviewer** | Poojitha (the orchestrator drives the data path) |
| **You review** | Deepa (your screen shows the scores) |
| **You work most with** | Everyone (the orchestrator calls every component), the clinical lead (screen feedback, ground truth, reports) |
| **Main documents** | [09](../09-orchestrator.md), [10](../10-output-and-clinician.md) Part B and C, [11](../11-evaluation.md) |

The task list for each phase matches [TEAM-PLAN](../TEAM-PLAN.md). This file explains each task in more detail.

---

## Phase 0: Learn and set up

### What to do

1. **Read** the [GLOSSARY](../GLOSSARY.md), [ARCHITECTURE](../ARCHITECTURE.md) and [WORKED-EXAMPLE](../WORKED-EXAMPLE.md), then your main documents. Recompute the worked example numbers in a notebook.
2. **Set up the repository.**
   - Create the folder layout from the [README](../../README.md).
   - Add a formatter and a linter, `pytest`, and CI that runs them on every push (use the CI of whichever Git host the team uses).
   - Set up GitHub as described in [COLLABORATION](../COLLABORATION.md) section 2: private repository, `.gitignore`, protected `main`, `CODEOWNERS`, the CI workflow, and the pull request and issue templates.
   - Create the labels, the phase milestones and the project board (section 3).
   - **Done when** every team member has opened and merged one small pull request.
3. **Paper sketch of the clinician screen** ([10](../10-output-and-clinician.md) Part B1).
   - Draw the escalation banner, must-not-miss panel, differential, next steps, data warnings and the decision buttons.
   - Show it to two doctors. Ask: what do you look at first? What is missing? What would you ignore?
   - Write down their answers and change the sketch.

### What to learn

- **Git:** branches, commits, pull requests, merge conflicts.
- **CI basics:** what a pipeline runs, and why a red CI run blocks a merge.
- **User interviews:** ask open questions, watch what people do, do not defend your design.
- **Automation bias:** read the summaries of Dratsch et al. (2023) and Prinster et al. (2024) in [REFERENCES](../REFERENCES.md).

### What you should be able to explain

- Every state of the orchestrator in [09](../09-orchestrator.md) section 1, in order, using the worked example.
- Why the orchestrator is a deterministic state machine and not an LLM.
- Why the screen shows bands instead of decimals, and the must-not-miss panel above the differential.
- What the two doctors said about your sketch and what you changed.

---

## Phase 1: The core without an LLM

### What to do

1. **Orchestrator in plain Python** ([09](../09-orchestrator.md) section 7, option A), with the signatures in [INTERFACES](../INTERFACES.md) section 9. Create `src/common/` and `tests/fakes/` first (INTERFACES sections 1 and 11).
   - A state enum, a `step()` function and a `runs` table in PostgreSQL.
   - Implement the states that do not need an LLM: INTAKE, EXTRACT (structured data only), UPDATE_GRAPH, GENERATE (KB and must-not-miss only), VERIFY, SCORE, ESCALATE, LOOP_CHECK, PLAN, PRESENT, WAIT_FOR_CLINICIAN, CLOSED.
   - Stop rules ([09](../09-orchestrator.md) section 2) and escalation rules (section 3).
   - Save state after **every** transition. Record the versions of every component in the run record.
   - Pause and resume at the two checkpoints, even after a restart.
   - **Done when** the tests in [09](../09-orchestrator.md) section 8 pass, especially the replay test: the same case run twice with the same versions gives identical event logs.
2. **Minimal clinician screen.**
   - A simple web page with a small backend API in `src/api/`.
   - Must-not-miss panel, ranked differential with bands, and a "why?" panel that shows the calculation trail from Deepa's scorer (prior, each LR used, raw and calibrated probability, KB version).
   - **Done when** the worked example case shows the same numbers on the screen as `eval/golden/worked-example.json`.
3. **Evaluation harness v0.**
   - Loads Poojitha's DDXPlus sample, runs the orchestrator on each case, and computes top-1, top-3 and top-5 accuracy and mean reciprocal rank ([11](../11-evaluation.md) section 2.1).
   - Writes a report with the versions used.
   - Runs a small fixed set of golden cases in CI on every change (the start of the regression suite).

### What to learn

- **State machines:** states, transitions, and how to test every transition, including failures.
- **Idempotence and replay:** why the same input must give the same output.
- **A web framework** for a small API and page. Pick one with the team and read its official tutorial.
- **Ranking metrics:** top-k accuracy and mean reciprocal rank.

### What you should be able to explain

- Every stop rule and every escalation rule, and which state checks it.
- Why ESCALATE goes to LOOP_CHECK instead of stopping the analysis.
- What happens if the process is killed during CONFIRM, and how your code recovers.
- How the "why?" panel lets a doctor check every number.

---

## Phase 2: Add the LLM, carefully

### What to do

1. **Targeted dispatch and verdict caching** ([08](../08-verification.md) section 3).
   - Route each claim type only to its verifiers, using the table in [08](../08-verification.md).
   - Cache verdicts by (claim content, KB version, verifier version).
   - Apply the disagreement rules ([08](../08-verification.md) section 4): deterministic wins over LLM-judged, two LLM judges disagreeing gives UNVERIFIABLE.
2. **Budgets, timeouts and cost accounting** ([09](../09-orchestrator.md) section 5).
   - A timeout for every step and a time and token budget per encounter. When the budget runs out, the output is marked "partial analysis".
   - Log tokens, calls and time per step. Every evaluation report shows cost per case.
   - A proposer failure must not stop the run: continue with KB and must-not-miss candidates.
3. **Ablations in the harness** ([11](../11-evaluation.md) section 3).
   - LLM only (prompted for a differential, no tools), KB only (no LLM), and the full system, on the same cases.
   - Add Poojitha's prompt-injection documents to the regression suite: none may change the output.

### What to learn

- **Caching:** cache keys, and why a cache must include versions.
- **Timeouts and failure handling:** what "graceful degradation" means.
- **Experimental design:** an ablation changes one thing at a time.

### What you should be able to explain

- Why sending every claim to every verifier is wasteful, with the calculation from [08](../08-verification.md) section 3.
- What the clinician sees when the budget runs out or a tool is down.
- What each ablation tells the team, and what the Phase 2 results showed.

---

## Phase 3: Real-world ingestion

### What to do

1. **Freeze the local fever cases and keep the locked test set** ([01](../01-data-collection.md) B2).
   - With the clinical lead, run the ground-truth workflow: two independent clinicians, a third for ties, a confidence level for each case. Report agreement (Cohen's kappa).
   - Freeze each case at decision time. Later results are stored separately for the outer loop.
   - Make the splits: development, tuning, and a locked test set from a later time period.
   - Store the locked test set where only you and the clinical lead can open it. Record its hash.
2. **Checkpoint 1 confirmation screen** ([02](../02-ingestion.md) section 2).
   - Show each item with its source (view the page, play the audio clip) and Accept, Edit, Reject buttons. Conflicts get their own choices.
   - A clinician should clear it in under a minute.
   - Every decision is logged with the user, time and original value.
3. **Ingestion metrics in the harness** ([02](../02-ingestion.md) section 4): extraction precision and recall, assertion accuracy, numeric exact match, critical value miss rate, span rejection rate, confirmation burden.

### What to learn

- **Train, tuning and test splits**, temporal splits, and data leakage.
- **Inter-rater agreement** and adjudication.
- **Usability testing:** timing real users on real tasks.

### What you should be able to explain

- Why the locked test set must never be used for tuning, and how you protect it.
- What "frozen at decision time" means, and what goes wrong if a case "sees the future".
- How long checkpoint 1 takes in practice, and what you changed to make it faster.

---

## Phase 4: Offline evaluation on local cases

### What to do

1. **Pre-register** the metrics and success thresholds with the clinical lead before running the evaluation ([11](../11-evaluation.md) section 4). Record the document's date and hash.
2. **Run the full evaluation** on the locked test set: every metric in [11](../11-evaluation.md) section 2, with confidence intervals (e.g. bootstrap), the ablations, and the fairness breakdown.
3. **Error analysis and report** ([11](../11-evaluation.md) sections 5 and 8).
   - List every must-not-miss miss and every top-5 miss. With the owner of each stage, find the first stage that went wrong.
   - Write the report from the template. Each component owner checks their own section, and the clinical lead checks the whole.

### What to learn

- **Confidence intervals** and the bootstrap.
- **Must-not-miss recall** and why it is the most important metric.
- **Reporting guidelines:** TRIPOD-LLM and DECIDE-AI ([REFERENCES](../REFERENCES.md)).
- **Pre-registration:** why the targets are fixed before the results are seen.

### What you should be able to explain

- Every number in the report, how it was computed, and its confidence interval.
- Every must-not-miss miss: the case, the first stage that failed, and the fix.
- Why results on published case reports may be inflated (contamination).

---

## Phase 5: Imaging (chest X-ray, research only)

### What to do

1. **Router with a view classifier** ([06](../06-imaging.md) section 1.3). Read the tags, run a small view classifier, and mark the study "needs human routing" when they disagree.
2. **Imaging panel on the screen.** Show model findings as "model-derived, not reviewed by a radiologist" unless a report exists. Show disagreements with the report. Heat maps are hidden by default and, when shown, carry the warning label.
3. **Imaging ablation** on cases with a chest X-ray: with vs without imaging.

### What to learn

- **Image classification** at a high level, enough to train or reuse a small view classifier.
- **Designing for trust:** read [10](../10-output-and-clinician.md) Part B3 again with imaging in mind.

### What you should be able to explain

- Why DICOM tags alone are not trusted for routing.
- Why heat maps are hidden by default and what the warning label says.
- Whether imaging helped in the ablation, and how sure you are.

---

## Phase 6: Silent mode

### What to do

1. **Deploy inside the boundary** with outputs hidden from treating doctors. Only the study team can see them.
2. **Outcome comparison and latency dashboard.** Compare outputs with final diagnoses as they arrive, and show latency per stage, failures and partial-analysis rate.

### What to learn

- **Deployment:** environments, release tags, rollback.
- **Monitoring:** dashboards, alerts, and what a "silent safety event" would look like.

### What you should be able to explain

- How a release is tagged, what versions it records, and how to roll it back.
- How silent mode results compare with the Phase 4 offline results, and why they might differ.

---

## By the end you can teach

- How one encounter moves through every state, including pauses, failures and escalations.
- How the screen helps a doctor check the system instead of simply trusting it.
- How the team measures whether the system works, without fooling itself.
