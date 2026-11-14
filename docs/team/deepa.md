# Deepa: knowledge and numbers

You own the medical knowledge the system reasons with and every number it shows: the priors, likelihood ratios, posteriors, calibration and test recommendations. If a doctor asks "where did this 60% come from?", your work is the answer.

| | |
|---|---|
| **Stages** | K Knowledge base, 8 Score, 9 Plan (test recommender) |
| **Code folders** | `kb/`, `src/reasoning/` (scoring and calibration), `src/planner/` (test recommender) |
| **Schemas you own** | `schemas/likelihood-ratio.schema.json`, and the score fields of `schemas/hypothesis.schema.json` |
| **Cross-cutting duty** | Knowledge base curation |
| **Your reviewer** | Kusuma (the screen shows your scores) |
| **You review** | Hema (the scorer reads the verdicts) |
| **You work most with** | The clinical lead (every KB number), Hema (verdicts, candidates), Poojitha (coding, case mix data) |
| **Main documents** | [05](../05-knowledge-base.md), [07](../07-reasoning-and-scoring.md) Part B and C, [10](../10-output-and-clinician.md) Part A |

The task list for each phase matches [TEAM-PLAN](../TEAM-PLAN.md). This file explains each task in more detail.

---

## Phase 0: Learn and set up

### What to do

1. **Read** the [GLOSSARY](../GLOSSARY.md), [ARCHITECTURE](../ARCHITECTURE.md) and [WORKED-EXAMPLE](../WORKED-EXAMPLE.md), then your main documents. Recompute every number in the worked example by hand first, then in a notebook.
2. **Create the `kb/` folder** with the illustrative example rows from [05](../05-knowledge-base.md) section 2:
   - `kb/priors.csv`
   - `kb/likelihood_ratios.yaml`
   - `kb/finding_groups.yaml`
   - `kb/must_not_miss/acute_fever.yaml`
   - `kb/tests.csv`
   - Add a `kb/README.md` that explains each file's columns, and a clear warning that the numbers are placeholders.
   - **Done when** every file has at least the rows needed to reproduce the worked example.
3. **List candidate sources** for fever priors and LRs, in the order of preference in [05](../05-knowledge-base.md) section 3.
   - For each disease in the fever scope, search for diagnostic accuracy reviews and studies from India or similar endemic settings.
   - Record each source in a table: citation, population, setting, which findings or tests it reports, and whether it gives sensitivity and specificity or LRs.
   - Do not enter any number into the KB yet. The clinical lead reviews this list first.

### What to learn

- **Probability vs odds:** convert both ways. A probability of 0.20 is odds of 0.25.
- **Bayes' rule in odds form:** posterior odds = prior odds x LR.
- **Sensitivity, specificity and likelihood ratios:** LR+ = sensitivity / (1 - specificity), LR- = (1 - sensitivity) / specificity.
- **Pre-test and post-test probability** as clinicians use them. Use an introductory evidence-based medicine text on likelihood ratios and the JAMA "Rational Clinical Examination" articles.
- **Reading a diagnostic accuracy study:** the population, the reference standard, the 2x2 table.

### What you should be able to explain

- Every line of the dengue calculation in [07](../07-reasoning-and-scoring.md) Part C, from a prior of 0.20 to 0.60, and then to 0.968 after a positive NS1.
- What an LR of 1 means, what an LR of 10 means and what an LR of 0.1 means.
- Why a test with 80% sensitivity can still be a poor rule-out test when the prior is high.
- Why a likelihood ratio from a study in a different population (e.g. children in a non-endemic country) may be wrong for our patients.

---

## Phase 1: The core without an LLM

### What to do

1. **Python models** for `likelihood-ratio.schema.json` and `hypothesis.schema.json`, with tests that validate the example LR entry (`lr-0042`) in [05](../05-knowledge-base.md) and reject bad entries (e.g. an LR+ below 1, a missing source, a missing quality grade).
2. **KB loader** that reads all the `kb/` files and gives the rest of the system simple functions:
   - `prior(disease, complaint, age_band, season, region)`
   - `lr(finding_or_group, disease, present)`
   - `group_of(finding)`
   - `must_not_miss(complaint)`
   - `tests(disease)`
   - It refuses to load if any entry fails its schema, and reports which entry.
   - Every result carries the KB version (`kb-0.1`).
3. **Scorer** ([07](../07-reasoning-and-scoring.md) Part B and E).
   - Log-odds Bayes.
   - Uses an LR only when all three rules in B2 hold: confirmed finding, SUPPORT or REFUTE verdict, KB entry exists.
   - Grouping of correlated findings (B3): one combined LR per group, or the strongest single LR if no combined value exists.
   - Clipping of expert-opinion LRs to 0.5 to 2.0 (B4).
   - Returns the raw probability **and** the list of LRs used, so every score can be explained.
   - Writes a `HYPOTHESIS_RESCORED` event whose `because` field lists the verdicts used.
   - **Done when** an automated test reads `eval/golden/worked-example.json` and reproduces every expected number in it (dengue 0.60 then 0.968, scrub typhus 0.054 and 0.147), plus tests for each rule: an unconfirmed finding changes nothing; an UNVERIFIABLE verdict changes nothing; two findings in one group count once.
**Support task: DDXPlus mapping (Poojitha leads).** Map the DDXPlus pathologies and evidences that fit the fever scope to KB entries, so the scorer can run on Poojitha's sample. DDXPlus provides conditions and evidences, not published LRs, so mark any numbers you derive from it as synthetic and keep them in a separate KB file that never ships with real data.

### What to learn

- **Logarithms:** why adding logs is the same as multiplying, and why it avoids numbers that become too small or too large.
- **Naive Bayes:** what "conditional independence" means and why correlated findings break it.
- **YAML and CSV** parsing in Python, and how to give a useful error message for a bad row.
- **Testing numeric code:** comparing floats with a tolerance.

### What you should be able to explain

- Why the LLM never writes probabilities, and where every number on the screen comes from.
- Why multiplying the LRs for low platelets and low white cells separately overstates the evidence for dengue.
- What happens in the scorer for each row of the table in [07](../07-reasoning-and-scoring.md) B2.
- Why expert-opinion LRs are clipped, and what the limit protects against.
- Why each hypothesis is scored separately and the list does not add up to 100%.

---

## Phase 2: Add the LLM, carefully

### What to do

1. **Guideline corpus** ([05](../05-knowledge-base.md) section 4).
   - Collect only sources whose licence allows indexing. ICMR Standard Treatment Workflows need written permission first.
   - Split each document by section. Keep the source, edition, page and section with every chunk, and give each chunk a stable ID.
   - Version the whole corpus (e.g. `guideline-corpus@2026-10`). A citation always points to one chunk in one version.
   - Build a search index so the judge can retrieve candidate passages for a claim.
2. **Citation Entailment Judge** ([08](../08-verification.md) section 2).
   - It runs on the **judge** model, which comes from a different family from the proposer.
   - Input: a claim and retrieved passages. Output: a verdict that follows `verdict.schema.json`.
   - It must quote the passage it relies on. The quote is checked with Poojitha's span-check utility against the corpus. No exact match means UNVERIFIABLE.
   - It is used only when the KB has no entry for the link, and an LLM-judged SUPPORT **never** moves a score on its own ([08](../08-verification.md) section 2).
   - **Done when** it has a first labelled test set of claim and passage pairs (supports, contradicts, neutral) from the clinical lead, with the false SUPPORT rate reported.
3. **Verdict direction vs LR direction check** ([07](../07-reasoning-and-scoring.md) B2).
   - SUPPORT must go with LR > 1, REFUTE with LR < 1.
   - When they disagree, use LR = 1, and add the KB entry to a review queue for the clinical lead.
   - Add tests for both directions and for absent findings (LR-).

### What to learn

- **Retrieval:** chunking, keyword search, embedding search, and why retrieval is used for citations but never for numbers.
- **Natural language inference (NLI):** entailment, contradiction, neutral.
- **Copyright and licences** for medical texts.
- **False positives vs false negatives** for a judge: why a false SUPPORT is the most dangerous error.

### What you should be able to explain

- Why RAG alone cannot tell the scorer how much a finding should change a probability ([05](../05-knowledge-base.md)).
- Why the judge must run on a different model family from the proposer (Huang et al., 2024, in [REFERENCES](../REFERENCES.md)).
- What the judge does when it cannot find an exact quote, and why.
- What a disagreement between verdict direction and LR direction tells you about the KB or the verifier.

---

## Phase 3: Real-world ingestion

### What to do

1. **Coding module** ([02](../02-ingestion.md) step 4), used by Poojitha's pipeline.
   - Map symptoms, signs and disorders to SNOMED CT. Keep the original text.
   - Map lab tests to LOINC using our lab's own test catalogue. Do not guess codes from test names.
   - Convert units with UCUM to one standard unit per test, and reject impossible units.
   - Map brand-name medicines to generic ingredients.
   - Keep a list of texts that could not be mapped. The clinical lead reviews it each week.
   - Check every code against the official release you are licensed to use.
2. **Drug data table** for Hema's Medication and ADR Checker.
   - Drugs that can cause fever or low platelets, common interactions, and contrast and radiation safety rules.
   - Every row has a source and a reviewer, as in the rest of the KB.
3. **Terminology licences** ([05](../05-knowledge-base.md) section 5).
   - Apply for the SNOMED CT Affiliate Licence through NRCeS, and record the licence terms and any usage reports required.
   - Read and accept the LOINC licence.
   - Record both in `kb/README.md`.

### What to learn

- **SNOMED CT concepts:** concepts, descriptions, hierarchies and why "fever" and "pyrexia" map to one concept.
- **LOINC:** what its parts describe (component, property, system, scale), and why two platelet tests can have different codes.
- **UCUM:** unit syntax, e.g. `10*3/uL`, and common unit conversions for labs.
- **Licensing:** what an affiliate licence allows and what it does not.

### What you should be able to explain

- Why reasoning uses SNOMED CT while reports use ICD-10.
- How a unit error could change the score of a diagnosis, with an example.
- How your coding module handles a text it cannot map, and who sees it.

---

## Phase 4: Offline evaluation on local cases

### What to do

1. **Fill the KB with real values** for the fever scope.
   - Use the source list from Phase 0. For each entry, record the citation, population, quality grade and the two clinical reviewers.
   - Use the curation process in [05](../05-knowledge-base.md) section 6: propose, review, test, release, audit.
   - Use Poojitha's monthly case mix for seasonal priors, and report its limits.
   - Release a new KB version and record it in the registry.
2. **Calibration map** ([07](../07-reasoning-and-scoring.md) B5).
   - Run the scorer on the **tuning set** only. Never on the locked test set.
   - Fit isotonic regression (for example `IsotonicRegression` in scikit-learn) from `p_raw` to the actual outcome.
   - Draw the reliability diagram and compute ECE on held-out tuning data.
   - Save the map with the KB version it was fitted for. Refit whenever the KB changes.
3. **Test recommender** ([10](../10-output-and-clinician.md) Part A1).
   - For each available, valid, safe test: compute the posteriors after a positive and a negative result, the chance of each result, the information gain (entropy reduction) and the safety value.
   - Combine them with the cost, risk and time weights stored in the KB.
   - Output the top 3 to 5 tests, each with its reason and target hypotheses.
   - Tests that failed the safety check are shown as "avoided because ...", never recommended.
   - **Done when** a unit test with a small made-up case gives the expected ranking, and the clinical lead agrees with the reasons shown on 10 development cases.

### What to learn

- **Calibration:** reliability diagrams, ECE, Brier score, isotonic regression vs Platt scaling.
- **Overfitting:** why the calibration map must be fitted on the tuning set and checked on other data.
- **Entropy and information gain:** for example `scipy.stats.entropy`, and computing it by hand for two hypotheses.
- **Grading evidence:** what makes a study high, moderate or low quality for our purpose.

### What you should be able to explain

- Why naive Bayes is usually overconfident, and how the reliability diagram shows it.
- Why the calibration map must be refitted when the KB changes.
- Why a cheap test that separates the top two diagnoses can beat an expensive test that only confirms the leader.
- For three KB entries of your choice: the source, the population, and why the clinical reviewers accepted it.

---

## Phase 5: Imaging (chest X-ray, research only)

### What to do

1. **Imaging LRs from local validation** ([06](../06-imaging.md) section 2).
   - Take the model's sensitivity and specificity at its chosen threshold from Hema's local validation.
   - Compute LR+ and LR- for *model-detected* findings, as separate KB entries from radiologist-confirmed findings.
2. **Score T5 findings correctly.** Model findings enter the scorer only after they pass the safety gate, use the model LR, and are labelled model-derived in the calculation trail.
3. **KB review cycle** for the new imaging entries, with the clinical lead and a radiologist.

### What to learn

- How an operating threshold turns a model score into a yes or no, and how the threshold changes sensitivity and specificity.
- The difference between a model's confidence and the probability of disease.

### What you should be able to explain

- Why the LR for "consolidation seen by the model" differs from the LR for "consolidation seen by a radiologist".
- Why the raw model confidence is never used as a probability of disease.

---

## Phase 6: Silent mode

### What to do

1. **Monitor calibration drift.** Compare calibrated posteriors with outcomes as they come in. Report the reliability diagram monthly and raise an alert if ECE crosses a threshold agreed with the clinical lead.
2. **Update priors with new local data** through the normal curation process. Nothing changes automatically in production ([10](../10-output-and-clinician.md) Part C3).

### What to learn

- **Dataset shift:** why case mix changes with season, outbreaks and referral patterns.
- **Change control:** why a regulated device cannot update itself.

### What you should be able to explain

- How you would detect that priors are wrong during a dengue outbreak, and what you would do about it.
- Why a clinician override is not ground truth for updating the KB.

---

## By the end you can teach

- How a prior and a set of verified findings become a calibrated probability band on the screen.
- How a KB entry is found, reviewed, released and audited.
- How the system chooses which test to suggest next, and why.
