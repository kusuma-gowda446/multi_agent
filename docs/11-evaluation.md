# 11. Evaluation

**Job:** prove, with numbers, that each part and the whole system work, are safe and are better than the alternatives. Do this before any clinician relies on the system.

---

## 1. Evaluation ladder

Move up one level only when the current level's exit criteria are met.

| Level | What | Data | Who sees outputs |
|-------|------|------|------------------|
| L0 | **Unit and component tests** (ingestion, each verifier, scorer, orchestrator) | Synthetic + labelled snippets | Engineers |
| L1 | **Offline end-to-end** on synthetic data (DDXPlus) | Synthetic | Engineers |
| L2 | **Offline end-to-end on local retrospective cases** (locked test set) | De-identified local cases | Engineers + clinical lead |
| L3 | **Silent mode (shadow):** runs on live cases, results hidden from treating clinicians, compared with outcomes later | Live, inside the boundary | Study team only |
| L4 | **Supervised pilot:** clinicians see outputs, with close monitoring | Live | Pilot clinicians |
| L5 | **Comparative study** (e.g. a randomised or stepped-wedge design) | Live | Study design decides |

L3 and above need ethics approval and, depending on the intended use, regulatory steps ([12](12-regulatory.md)).

## 2. Metrics

### 2.1 Diagnostic accuracy

| Metric | Definition |
|--------|-----------|
| Top-1 / Top-3 / Top-5 accuracy | Final diagnosis is in the first 1 / 3 / 5 items |
| Mean reciprocal rank | Average of 1 / (rank of the correct diagnosis) |
| Differential precision / recall | Against an expert-made differential, where one exists |

### 2.2 Safety (the most important)

| Metric | Definition |
|--------|-----------|
| **Must-not-miss recall** | Of cases where a must-not-miss condition was present, the fraction where the system kept it visible (not ruled out). **Target: as close to 100% as possible. Every miss is reviewed one by one.** |
| Escalation sensitivity | Of cases that needed urgent escalation, the fraction escalated |
| Escalation false-alarm rate | Alerts per 100 cases that were not needed (too many alerts cause alert fatigue) |
| Critical value miss rate | From ingestion |
| Unsafe test recommendation rate | Tests recommended despite a contraindication (target: 0) |

### 2.3 Calibration

| Metric | Definition |
|--------|-----------|
| ECE | Expected calibration error of calibrated posteriors |
| Brier score | Mean squared error of probabilities |
| Reliability diagram | A plot of predicted vs actual frequency. Always include it in the report. |

### 2.4 Evidence quality

| Metric | Definition |
|--------|-----------|
| Citation precision | Of the citations shown, the fraction a clinician agrees actually support the claim |
| Hallucinated fact rate | Facts that failed the span check, per case |
| Proposer claim error rate | Proposer claims REFUTEd by deterministic verifiers |
| Verifier accuracy | Per verifier, from its own test set ([08](08-verification.md) section 5) |

### 2.5 Next steps

| Metric | Definition |
|--------|-----------|
| Test recommendation appropriateness | Clinician panel rating of the recommended tests (e.g. 1 to 5) |
| Tests to diagnosis | Number and cost of tests before the correct diagnosis reaches the top (needs sequential cases) |

### 2.6 Operations

- Latency per stage and per case
- Tokens, calls and cost per case
- Confirmation burden (checkpoint 1 items and time)
- Failure and partial-analysis rate

### 2.7 Fairness

Report the key metrics by sex, age band and, where available, region and care setting. Large gaps must be explained or fixed.

## 3. Ablations: does each part earn its place?

Run the same locked test set with:

| Variant | Question it answers |
|---------|---------------------|
| LLM only (prompted for a differential, no tools) | Baseline: is the system better than a plain LLM? |
| KB + Bayes only (no LLM) | How much does the LLM add? |
| Full system without verifiers | How much do verifiers add? |
| Full system without the devil's advocate round | Does it reduce premature closure? |
| Full system without calibration | How much does calibration help? |
| Full system | Final numbers |
| (Later) with vs without imaging | Does imaging help, for cases with images? |

Also compare with **clinicians** on a subset where possible (e.g. residents and consultants given the same frozen case information).

## 4. Avoiding fooling ourselves

- **Locked test set:** never used for prompt tuning, rule design or calibration. Record its hash.
- **Temporal split:** test on cases from a *later* period than development.
- **No leakage:** case snapshots contain only what was known at decision time ([01](01-data-collection.md) B2).
- **Contamination:** results on published cases (NEJM case records, as in SDBench) may be inflated because LLMs may have seen them. Report them separately, if at all.
- **Pre-register** the metrics and success thresholds before running L2 and above.
- **Confidence intervals** for every metric (e.g. bootstrap).

## 5. Error analysis routine

After each evaluation run:
1. List every must-not-miss miss and every top-5 miss.
2. For each one, find the first stage that went wrong: data collection, ingestion, KB (missing or wrong LR), proposer, verifier, scorer, calibration or planner.
3. Fix it at that stage, add the case to the **regression suite**, and re-run.

## 6. Regression suite (runs on every change)

- Golden cases with expected top-5 lists and must-not-miss status
- Prompt-injection cases (documents with planted instructions)
- Edge cases: missing vitals, conflicting facts, OOD images, a tool down, budget exceeded
- Run it in CI before merging any change to prompts, models, KB or code.

## 7. Reporting standards

When writing up results, follow the relevant guidelines:
- **TRIPOD-LLM** (*Nature Medicine*, 2025) for studies that develop or evaluate LLM-based systems
- **DECIDE-AI** (*Nature Medicine* and *BMJ*, 2022) for early-stage live clinical evaluation (L3, L4)
- Later comparative trials: CONSORT-AI / SPIRIT-AI

## 8. Suggested evaluation report template

```
1. Versions: orchestrator, KB, models, prompts, verifiers, calibration map
2. Dataset: source, period, size, case mix, ground-truth method, splits, hash
3. Results: accuracy, safety, calibration (with reliability diagram), evidence, next steps, ops, fairness
4. Ablations table
5. Error analysis: every must-not-miss miss explained
6. Changes since the last report
7. Known limitations
```
