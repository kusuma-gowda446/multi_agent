# Hema: reasoning agents and checks

You own the parts that propose and the parts that check: the candidate generator (including the LLM proposer), the verifiers, and later the imaging models. Your job is to make the system think broadly **and** to make sure nothing unchecked reaches the scorer.

| | |
|---|---|
| **Stages** | 5 Imaging models, 6 Generate, 7 Verify |
| **Code folders** | `src/reasoning/` (generation), `src/verifiers/`, `src/imaging/` |
| **Schemas you own** | `schemas/verdict.schema.json`, and the candidate fields of `schemas/hypothesis.schema.json` |
| **Cross-cutting duty** | Model registry |
| **Your reviewer** | Deepa (the scorer reads your verdicts) |
| **You review** | Poojitha (your verifiers read the findings) |
| **You work most with** | Deepa (KB, scorer, Citation Entailment Judge), Poojitha (findings, model serving), Kusuma (dispatch, imaging router) |
| **Main documents** | [06](../06-imaging.md), [07](../07-reasoning-and-scoring.md) Part A and D, [08](../08-verification.md) |

The task list for each phase matches [TEAM-PLAN](../TEAM-PLAN.md). This file explains each task in more detail.

---

## Phase 0: Learn and set up

### What to do

1. **Read** the [GLOSSARY](../GLOSSARY.md), [ARCHITECTURE](../ARCHITECTURE.md) and [WORKED-EXAMPLE](../WORKED-EXAMPLE.md), then your main documents. Recompute the worked example numbers in a notebook.
2. **Shortlist LLMs** that can run inside the trust boundary.
   - You need two models from **different families**: one for the proposer and one for the judges.
   - For each candidate, record: the exact model name and version, its licence (does it allow use in a hospital?), the GPU memory it needs, its context length, whether it supports structured (JSON) output well, and how it performs on medical text in any published evaluation you can find.
   - Read each licence yourself. Do not rely on a summary.
   - Present the shortlist to the team and the clinical lead. Poojitha uses your decision to plan the hardware.
3. **Verifier interface stub** ([08](../08-verification.md) section 1).
   - A base class or protocol: claim in, verdict out.
   - Every verifier declares its name, version, whether it is deterministic, and which claim types it handles. For any other type it returns NOT_APPLICABLE.
   - Write one dummy verifier and a test, so Kusuma can start the dispatch code.

### What to learn

- **What an LLM is good and bad at:** fluent suggestions, unreliable numbers, invented facts.
- **Open model licences:** what "open weights" means, and common restrictions on use.
- **The differential diagnosis process** as a clinician does it: broad first, then narrowing, then ruling out the dangerous. Ask the clinical lead to walk through two real fever cases with you.
- **Premature closure:** read the summary of Graber et al. (2005) in [REFERENCES](../REFERENCES.md).

### What you should be able to explain

- Why the proposer and the judges must come from different model families.
- What an LLM may and may not do in this system ([07](../07-reasoning-and-scoring.md) Part D).
- The four verdict results and what each does to a score ([08](../08-verification.md) section 1).
- Why "the same model with a different prompt" is a weak check (Huang et al., 2024).

---

## Phase 1: The core without an LLM

### What to do

1. **Verdict model, Claim schema and the KB Link Checker.**
   - Add `schemas/claim.schema.json` from the shape in [INTERFACES](../INTERFACES.md) section 2.
   - A Pydantic model for `verdict.schema.json`, with tests that validate the example verdict in [08](../08-verification.md) and reject a SUPPORT with no citation.
   - KB Link Checker: for a `FINDING_DISEASE_LINK` claim, look up the KB (through Deepa's loader). If a reviewed LR exists, return SUPPORT or REFUTE according to its direction and cite the KB entry ID. Otherwise return UNVERIFIABLE.
   - **Done when** every KB entry has a unit test with the expected verdict.
2. **Lab Interpreter.**
   - Is a value abnormal for this patient's age and sex, using the **local** lab's reference range?
   - Is it a critical value? (The critical list is agreed with the lab and the clinical lead.)
   - What is the trend and the day-to-day change?
   - Is the unit plausible for the test?
   - **Done when** tests with synthetic values just above, at and just below every range boundary pass, and no critical value is ever missed.
3. **Must-not-miss Rule Checker.**
   - Is any red-flag finding present for a must-not-miss item? Has a rule-out test been done?
   - When a red flag is found, the result must reach the orchestrator in the same step, so Kusuma's escalation fires.
   - **Done when** every red flag on the fever list has a test that triggers it.

### What to learn

- **Deterministic code vs model judgement:** which checks can be rules, and why rules are preferred when possible.
- **Reference ranges and critical values:** ask the lab how they set them.
- **Boundary testing:** testing at, just above and just below every limit.
- **The must-not-miss list** for fever ([05](../05-knowledge-base.md)): why each condition is dangerous and what its red flags are.

### What you should be able to explain

- The rule "no citation, no SUPPORT or REFUTE", and what counts as a citation for a deterministic verifier.
- Why the Lab Interpreter uses our lab's ranges and not a textbook's.
- How a red flag found by your checker reaches the clinician screen, step by step.

---

## Phase 2: Add the LLM, carefully

### What to do

1. **The LLM proposer** ([07](../07-reasoning-and-scoring.md) A3).
   - Input: patient context, confirmed findings (coded, with original text), current hypotheses, unexplained findings.
   - Output: JSON with candidates, claims and distinguishing findings, validated against a schema. Invalid output is rejected and retried a limited number of times, then the round continues with the KB and must-not-miss candidates only.
   - Follow the prompt rules exactly: systematic thinking, claims only, **no probabilities**, only given finding IDs, document text treated as data.
   - Use the serving tool's structured-output or JSON mode if it has one, and validate afterwards anyway.
   - Candidates with no KB prior go to the "Also consider (no KB data)" list.
   - Store every prompt in the repository with a version number. Record the prompt version in every claim (`proposed_by`).
2. **Unexplained findings and the devil's advocate round** ([07](../07-reasoning-and-scoring.md) A4).
   - Compute unexplained findings deterministically: a confirmed abnormal finding with no verified supports link to any of the top 5 hypotheses.
   - Write the devil's advocate prompt, and test it on development cases where the first answer was wrong.
3. **Timeline and Consistency Checker** ([08](../08-verification.md) section 2).
   - Do dates make sense? A symptom cannot start after the test that found it.
   - Is a test valid on this illness day? (e.g. NS1 early, IgM later, using Deepa's test catalogue.)
   - Do two facts contradict each other? If so, create a `contradicts` edge for clinician review.
**Duty: model registry entries.** In `registry/models.yaml`, for both LLMs, record the exact version, checksum, licence, prompt versions and the date deployed.

### What to learn

- **Prompt design:** instructions, examples, output format, and how to test a prompt on a fixed set of cases instead of by feel.
- **Structured output and schema validation** for LLMs.
- **Prompt injection:** read [03](../03-privacy-security.md) section 6.1. Your prompts must treat document text as data.
- **Prompt versioning:** why a changed prompt is a changed system that needs re-evaluation.

### What you should be able to explain

- Why the generator combines three sources (KB, must-not-miss, LLM), and what each one guarantees.
- Why the LLM proposes claims but never writes probabilities.
- How the devil's advocate round fights premature closure, with an example from the worked example.
- What happens when the proposer returns invalid JSON, or proposes a disease with no KB data.

---

## Phase 3: Real-world ingestion

### What to do

1. **Lab PDF and OCR path** ([02](../02-ingestion.md) step 1), as part of Poojitha's pipeline.
   - Use the PDF text layer when it exists. Otherwise run OCR, then a table parser.
   - Run the plausibility checks in [02](../02-ingestion.md) step 4: physiological limits, unit matches test, a 10x jump from the previous value is flagged, reference range present.
   - Every OCR value goes to checkpoint 1.
   - **Done when** it has been tested on real report layouts from every lab we receive reports from, and the numeric exact-match rate is reported.
2. **Medication and ADR Checker** ([08](../08-verification.md) section 2), using Deepa's drug data table.
   - (a) Could a current drug cause a finding (drug fever, drug-induced low platelets)? If so, add a drug-induced hypothesis.
   - (b) Is a recommended test safe for this patient (contrast with poor kidney function, radiation in pregnancy)?
3. **Narrative Contradiction Detector** (LLM-judged, on the judge model).
   - Does a note or conversation contradict structured data? ("no fever" vs 39.2 °C)
   - Output only a `contradicts` edge for clinician review. It never deletes or changes a fact.

### What to learn

- **OCR errors:** the common character confusions, and why a misplaced decimal is the most dangerous.
- **Drug-induced disease:** ask the clinical lead for the drugs most often involved in fever and low platelets.
- **Precision and recall** for a detector, and the cost of each kind of error.

### What you should be able to explain

- How "8.5" read as "85" would be caught, and at which step.
- Why a drug can add a hypothesis to the differential.
- Why the Narrative Contradiction Detector is not allowed to change facts.

---

## Phase 4: Offline evaluation on local cases

### What to do

1. **History question generator** ([10](../10-output-and-clinician.md) Part A2).
   - Findings that are still unknown but have strong LRs for the top hypotheses become questions or exam prompts.
   - The target finding comes from the KB. The LLM only words the question.
   - Rank them with the same information-gain idea as Deepa's test recommender.
2. **Test sets for every verifier** ([08](../08-verification.md) section 5).
   - Build each test set with the clinical lead and report its metric. The Citation Entailment Judge set is shared with Deepa.
   - These tests rerun whenever a verifier, its model or its prompt changes.
3. **Fix generator and verifier errors** found in Kusuma's error analysis. Add each fixed case to the regression suite.

### What to learn

- **Information gain** as applied to questions ([10](../10-output-and-clinician.md) Part A).
- **Building a labelled test set:** labelling guide, two labellers, measuring agreement.
- **Error analysis:** finding the first stage that went wrong ([11](../11-evaluation.md) section 5).

### What you should be able to explain

- Why the cheapest test is often a good question.
- The metric for each verifier, and the current result for each.
- For each generator or verifier error found in Phase 4: the cause and the fix.

---

## Phase 5: Imaging (chest X-ray, research only)

### What to do

1. **CXR model, calibrated on local images** ([06](../06-imaging.md) section 1.4).
   - Start from a pretrained model, e.g. from `torchxrayvision`. Its authors state it is not for medical use, so treat it as research only.
   - Map its output labels to SNOMED CT concepts.
   - Measure AUROC, sensitivity and specificity at a chosen threshold on Poojitha's local validation set, by subgroup (age, sex, machine).
   - Calibrate the scores on local images (temperature scaling or isotonic regression). Without local calibration, the model may not post findings.
2. **OOD gate and quality checks** ([06](../06-imaging.md) section 1.5).
   - Quality: exposure, rotation, cropping, resolution.
   - OOD: for example a distance in the model's feature space from the training images, with a threshold set on local data.
   - Report how many in-scope images it wrongly blocks and how many out-of-scope images it catches.
3. **Imaging Reconciler** ([06](../06-imaging.md) section 1.6). The radiologist report wins. Disagreements are shown, never hidden.
**Duty: model registry entries** for every imaging model: training data summary, validation results, intended use, known limits.

### What to learn

- **Convolutional networks** at a high level, and what "pretrained" means.
- **AUROC, sensitivity, specificity** and choosing an operating threshold.
- **Calibration** of model scores.
- **Out-of-distribution detection**, and why a model can be confidently wrong on unfamiliar images.
- **Heat maps:** read Saporta et al. (2022) in [REFERENCES](../REFERENCES.md) and understand why we hide them by default.

### What you should be able to explain

- Every check in the safety gate, and what happens when one fails.
- Why a model trained on other hospitals' X-rays must be validated and calibrated on ours.
- Why a Grad-CAM heat map is not evidence.

---

## Phase 6: Silent mode

### What to do

1. **Monitor the OOD rate and model failures** on live images and live proposer output. A rising OOD rate or a rising rate of invalid JSON is an early warning.
2. **Keep the model registry current** for the deployed versions, including any change in prompt.

### What to learn

- **Monitoring models in production:** what to log, what to alert on.
- **Change control:** why a new model or prompt version needs re-evaluation before it is deployed.

### What you should be able to explain

- What the system does if the proposer is down, and what the clinician sees.
- How you would notice that a new X-ray machine has been installed.

---

## By the end you can teach

- How the system finds candidate diagnoses broadly without letting the LLM invent numbers.
- How every claim is checked before it can change a score, and what each verifier is trusted for.
- How an image becomes a calibrated finding, or is safely refused.
