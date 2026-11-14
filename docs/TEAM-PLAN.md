# Team plan

This plan splits the work among four team members: **Poojitha, Deepa, Hema and Kusuma**. Each person owns one area for the whole project, so everyone builds deep knowledge of one part, and each phase gives everyone a similar amount of work.

The **clinical lead** (senior doctor) stays outside this split. The clinical lead reviews the knowledge base, adjudicates ground truth, finalises the must-not-miss lists and signs off each phase.

---

## 1. Areas of ownership

| Person | Area | Stages owned ([ARCHITECTURE](ARCHITECTURE.md)) | Main documents |
|--------|------|-------------------------------------------------|----------------|
| **Poojitha** | Data path: from raw input to trusted facts | 1 Collect, 2 Ingest, 3 Checkpoint 1 (backend), 4 Case graph | [01](01-data-collection.md), [02](02-ingestion.md), [03](03-privacy-security.md), [04](04-case-graph.md) |
| **Deepa** | Knowledge and numbers | K Knowledge base, 8 Score, 9 Plan (test recommender) | [05](05-knowledge-base.md), [07](07-reasoning-and-scoring.md) Part B, [10](10-output-and-clinician.md) Part A |
| **Hema** | Reasoning agents and checks | 5 Imaging models, 6 Generate, 7 Verify | [06](06-imaging.md), [07](07-reasoning-and-scoring.md) Part A, [08](08-verification.md) |
| **Kusuma** | Control, screen and measurement | O Orchestrator, 10 Present, 11 Checkpoint 2, evaluation | [09](09-orchestrator.md), [10](10-output-and-clinician.md) Part B, [11](11-evaluation.md) |

Each person has a detailed guide with steps, what to learn and what to be able to explain in every phase: [Poojitha](team/poojitha.md), [Deepa](team/deepa.md), [Hema](team/hema.md), [Kusuma](team/kusuma.md).

**Owning** an area means you design it, build it, write its tests, keep its documents up to date and answer questions about it. It does not mean you work alone: ask for help early.

## 2. Cross-cutting duties (one each)

| Person | Duty | What it involves |
|--------|------|------------------|
| Poojitha | Privacy and security | Privacy checklist ([03](03-privacy-security.md) section 7), de-identification, outbound request log, ethics committee data sections |
| Deepa | Knowledge base curation | Runs the curation process ([05](05-knowledge-base.md) section 6) with the clinical lead, tags KB versions, keeps the list of expert-opinion entries |
| Hema | Model registry | Records the exact version, checksum, licence and prompt version of every model used |
| Kusuma | Repository and release | CI, regression suite, release tags, run records with component versions ([09](09-orchestrator.md) section 6) |

Everyone writes the [HAZARD-LOG](HAZARD-LOG.md) rows for their own components, and records design choices in [decisions](decisions/README.md).

Before writing code, everyone reads [SETUP](SETUP.md), [INTERFACES](INTERFACES.md), [CODING-STANDARDS](CODING-STANDARDS.md) and [COMMON-MISTAKES](COMMON-MISTAKES.md). Each phase ends with a [PHASE-REVIEW](PHASE-REVIEW.md).

## 3. Handoffs between people

The JSON Schemas in [`../schemas/`](../schemas/) are the agreements between areas. Whoever produces a data type owns its schema. A change to a schema needs approval from the people who consume it.

| Data | Schema | Produced by | Consumed by |
|------|--------|-------------|-------------|
| Finding | `finding.schema.json` | Poojitha | Hema (verifiers), Deepa (scorer) |
| Verdict | `verdict.schema.json` | Hema | Deepa (scorer) |
| Hypothesis | `hypothesis.schema.json` | Hema (candidates), Deepa (scores) | Kusuma (screen) |
| Likelihood ratio | `likelihood-ratio.schema.json` | Deepa | Hema (KB Link Checker), Deepa (scorer) |

## 4. Code review partners

Your reviewer is someone who uses your output, so they notice when it breaks their part.

| Author | Reviewer | Why |
|--------|----------|-----|
| Poojitha | Hema | Verifiers read the findings |
| Hema | Deepa | The scorer reads the verdicts |
| Deepa | Kusuma | The screen shows the scores |
| Kusuma | Poojitha | The orchestrator drives the data path |

Every pull request needs this review and a green CI run before merging. The full GitHub workflow is in [COLLABORATION](COLLABORATION.md).

---

## 5. Tasks by phase

Phases and exit criteria come from the [ROADMAP](ROADMAP.md). The number in brackets is the task count for that person in that phase.

### Phase 0: Learn and set up

Everyone: read the [GLOSSARY](GLOSSARY.md), [ARCHITECTURE](ARCHITECTURE.md) and [WORKED-EXAMPLE](WORKED-EXAMPLE.md), and recompute the worked example numbers in a notebook.

| Person | Tasks |
|--------|-------|
| Poojitha (2) | 1. Run HAPI FHIR in Docker, load Synthea patients, write a script that reads them. 2. DDXPlus exploration notebook: list its pathologies and evidence types. |
| Deepa (2) | 1. Create the `kb/` folder with the example rows from [05](05-knowledge-base.md). 2. List candidate sources for fever priors and LRs, following the order in [05](05-knowledge-base.md) section 3. |
| Hema (2) | 1. Shortlist LLMs from two **different model families** that can run inside the trust boundary, with licence and hardware needs. 2. Write the verifier interface stub (claim in, verdict out) from [08](08-verification.md) section 1. |
| Kusuma (2) | 1. Git repository with the README folder layout, CI, `pytest` and linting. 2. Paper sketch of the clinician screen from [10](10-output-and-clinician.md), with feedback from two doctors. |

### Phase 1: The core without an LLM

| Person | Tasks |
|--------|-------|
| Poojitha (3) | 1. Python model and validation for `finding.schema.json`. 2. Case graph in PostgreSQL (nodes, edges, events) with the write-permission rules. 3. Map a DDXPlus subset into findings in the case graph. |
| Deepa (3) | 1. Python models for `hypothesis` and `likelihood-ratio`. 2. KB loader for priors, LRs, finding groups, must-not-miss lists and tests, with unit tests. 3. Scorer (log-odds Bayes, grouping, expert-opinion clipping) and an automated test that reproduces the worked example numbers. |
| Hema (3) | 1. Python model for `verdict` and the KB Link Checker. 2. Lab Interpreter. 3. Must-not-miss Rule Checker. |
| Kusuma (3) | 1. Orchestrator (plain Python) with the states that do not need an LLM, plus the replay test. 2. Minimal clinician screen: must-not-miss panel, ranked list, "why?" panel. 3. Evaluation harness v0: top-k accuracy on a DDXPlus sample, run in CI. |

### Phase 2: Add the LLM, carefully

| Person | Tasks |
|--------|-------|
| Poojitha (3) | 1. Serve the two chosen LLMs inside the trust boundary, with an outbound request log. 2. Span-check utility (exact quote matching), shared by ingestion and the LLM judges. 3. Prompt-injection test documents for the regression suite. |
| Deepa (3) | 1. Guideline corpus: chunks with source, edition, page and section, versioned. 2. Citation Entailment Judge with exact-quote checking. 3. Check that verdict direction agrees with LR direction, and flag disagreeing KB entries ([07](07-reasoning-and-scoring.md) B2). |
| Hema (3) | 1. Proposer with structured output and schema validation. 2. Unexplained-findings computation and the devil's advocate round. 3. Timeline and Consistency Checker. |
| Kusuma (3) | 1. Targeted dispatch and verdict caching. 2. Budgets, timeouts and cost accounting. 3. Ablations in the harness: LLM only, KB only, full system. |

### Phase 3: Real-world ingestion

Starts only after ethics approval and the privacy checklist (Poojitha's duty).

| Person | Tasks |
|--------|-------|
| Poojitha (3) | 1. Extraction: field mapping, LLM extraction with span grounding, medspaCy ConText, timeline. 2. Presidio de-identification for evaluation copies, with recall measured on our notes. 3. (Optional) ASR on consented recordings, with speaker attribution. |
| Deepa (3) | 1. Coding: SNOMED CT, LOINC and UCUM mapping, with unit conversion. 2. Drug data table for the Medication and ADR Checker. 3. Apply for the SNOMED CT Affiliate Licence through NRCeS and accept the LOINC licence. |
| Hema (3) | 1. Lab PDF and OCR path with plausibility checks. 2. Medication and ADR Checker. 3. Narrative Contradiction Detector. |
| Kusuma (3) | 1. Freeze the local fever cases and keep the locked test set, with dual-clinician ground truth. 2. Checkpoint 1 confirmation screen. 3. Ingestion metrics in the harness ([02](02-ingestion.md) section 4). |

### Phase 4: Offline evaluation on local cases

| Person | Tasks |
|--------|-------|
| Poojitha (3) | 1. Run the data quality checklist ([01](01-data-collection.md)) on the frozen cases. 2. Monthly case mix from hospital data, for seasonal priors. 3. Fix ingestion errors found in error analysis. |
| Deepa (3) | 1. Fill the KB with cited priors and LRs, reviewed with the clinical lead. 2. Fit the calibration map on the tuning set. 3. Test recommender (information gain). |
| Hema (3) | 1. History question generator. 2. Test sets and metrics for every verifier ([08](08-verification.md) section 5). 3. Fix generator and verifier errors found in error analysis. |
| Kusuma (3) | 1. Pre-register metrics and thresholds. 2. Run the full evaluation and ablations on the locked test set. 3. Error analysis and the report from the template ([11](11-evaluation.md)). |

### Phase 5: Imaging (chest X-ray, research only)

| Person | Tasks |
|--------|-------|
| Poojitha (3) | 1. DICOM intake. 2. Header and pixel de-identification validated on our own devices. 3. Local chest X-ray validation set with radiologist labels. |
| Deepa (3) | 1. Imaging LRs from local validation results ([06](06-imaging.md)). 2. Score T5 imaging findings with the correct trust rules. 3. KB review cycle for the new imaging entries. |
| Hema (3) | 1. CXR model (e.g. a `torchxrayvision` starting point), calibrated on local images. 2. OOD gate and quality checks. 3. Imaging Reconciler. |
| Kusuma (3) | 1. Router with a view classifier. 2. Imaging panel on the screen, heat maps hidden by default. 3. Imaging ablation on cases with a chest X-ray. |

### Phase 6: Silent mode

| Person | Tasks |
|--------|-------|
| Poojitha (2) | 1. Connect live data feeds inside the boundary. 2. Re-run the privacy checklist for prospective data and update consent forms. |
| Deepa (2) | 1. Monitor calibration drift against outcomes. 2. Update priors with new local data through the curation process. |
| Hema (2) | 1. Monitor the OOD rate and model failures. 2. Keep the model registry current for the deployed versions. |
| Kusuma (2) | 1. Deploy with outputs hidden from treating doctors. 2. Outcome comparison and latency dashboard. |

### Phase 7: Supervised pilot

Each person supports their own area during the pilot, triages problem reports for it and writes their part of the DECIDE-AI report.

## 6. Workload check

| Phase | Poojitha | Deepa | Hema | Kusuma |
|-------|----------|-------|------|--------|
| 0 | 2 | 2 | 2 | 2 |
| 1 | 3 | 3 | 3 | 3 |
| 2 | 3 | 3 | 3 | 3 |
| 3 | 3 | 3 | 3 | 3 |
| 4 | 3 | 3 | 3 | 3 |
| 5 | 3 | 3 | 3 | 3 |
| 6 | 2 | 2 | 2 | 2 |
| **Total** | **19** | **19** | **19** | **19** |

Tasks are not all the same size. At each Monday planning meeting, compare remaining work. If one person is behind, the review partner helps first. Move a task only if that is not enough, and record the move in this file.

## 7. Rules for working together

- **Learn the neighbours.** Read the documents of the people you hand data to and receive data from.
- **No one grades their own work alone.** Kusuma runs the evaluation, but every metric in the report is checked by the owner of that component and by the clinical lead.
- **The locked test set is not for tuning.** Only Kusuma and the clinical lead can open it. Everyone else tunes on the tuning set.
- **Write it down.** A design decision that changes a document is made in a pull request to that document.
- **Ask early.** A question asked on day one costs minutes. Found in Phase 4, the same problem costs weeks.
