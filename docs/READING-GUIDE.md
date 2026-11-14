# Documentation Reading Guide

A guide for reading the MedAgents design specifications in logical order.

> **Status:** Phase 0 & Phase 1 implemented, tested, and reviewed.
> **Safety:** This is a research and clinical decision-support system. It is **not** approved for autonomous clinical diagnosis. A qualified clinician makes every decision.

![Architecture](../architecture.svg)

Open `architecture.svg` in a web browser to see the full diagram.

---

## The system in one paragraph

Patient data (conversation, vitals, exam, notes, labs, medicines, images) is **collected**. It is converted into clean, coded facts (**ingestion**), and each fact remembers exactly where it came from. A **clinician confirms** the facts that are uncertain or critical. The confirmed facts go into a shared **case graph**. Specialist **imaging models** add their findings to the graph as lower-trust evidence. A **reasoning loop** then works through the case:

1. **Generate** candidate diagnoses from the knowledge base and from an LLM. A fixed list of dangerous "must-not-miss" diagnoses is always included.
2. **Verify** every proposed evidence link with tools.
3. **Score** each candidate using Bayes' rule with published likelihood ratios. Only verified links count.

The loop repeats until the list is stable. The system then **plans next steps** (the most useful tests and history questions) and **presents** the result. The **clinician decides**. New results start the next round.

## Read the documents in this order

| # | File | What you learn |
|---|------|----------------|
| 0 | [GLOSSARY.md](GLOSSARY.md) | Every technical word used here, in plain language. **Start here if you are new.** |
| 1 | [ARCHITECTURE.md](ARCHITECTURE.md) | The whole system, its rules and how data flows end to end |
| 2 | [WORKED-EXAMPLE.md](WORKED-EXAMPLE.md) | One fever patient followed through every step, with numbers |
| 3 | [01-data-collection.md](01-data-collection.md) | What data we collect per patient, and which datasets we use to build and test |
| 4 | [02-ingestion.md](02-ingestion.md) | Turning messy input into trusted, coded facts |
| 5 | [03-privacy-security.md](03-privacy-security.md) | Keeping patient data safe, the laws involved, prompt injection |
| 6 | [04-case-graph.md](04-case-graph.md) | The shared memory: node types, edges, trust tiers, versioning |
| 7 | [05-knowledge-base.md](05-knowledge-base.md) | Priors, likelihood ratios, must-not-miss lists, guidelines |
| 8 | [06-imaging.md](06-imaging.md) | Using X-ray, skin and eye models safely |
| 9 | [07-reasoning-and-scoring.md](07-reasoning-and-scoring.md) | How candidates are generated and how probabilities are calculated |
| 10 | [08-verification.md](08-verification.md) | The verifiers: what each checks and how verdicts change scores |
| 11 | [09-orchestrator.md](09-orchestrator.md) | The state machine that runs everything, with stop and escalation rules |
| 12 | [10-output-and-clinician.md](10-output-and-clinician.md) | Test recommendations, the screen the doctor sees, avoiding over-trust |
| 13 | [11-evaluation.md](11-evaluation.md) | How we prove it works, with metrics and test phases |
| 14 | [12-regulatory.md](12-regulatory.md) | Why this is likely a regulated medical device and what that means |
| 15 | [ROADMAP.md](ROADMAP.md) | The build plan in phases, with exit criteria and first tasks |
| 16 | [TEAM-PLAN.md](TEAM-PLAN.md) | Who owns what, tasks per person per phase, review partners. Personal guides in [team/](team/) |
| 17 | [COLLABORATION.md](COLLABORATION.md) | How the team works together on GitHub: issues, branches, pull requests, reviews |
| 18 | [SETUP.md](SETUP.md) | Setting up your laptop: Python, Docker, PostgreSQL, HAPI FHIR, running the checks |
| 19 | [INTERFACES.md](INTERFACES.md) | How the modules call each other: function signatures, shared types, errors |
| 20 | [CODING-STANDARDS.md](CODING-STANDARDS.md) | How we write code, and the definition of done |
| 21 | [COMMON-MISTAKES.md](COMMON-MISTAKES.md) | Mistakes that make the system unsafe or the results untrustworthy |
| 22 | [decisions/](decisions/README.md) | Decision records: what we chose, why, and what is still open |
| 23 | [HAZARD-LOG.md](HAZARD-LOG.md) | Living list of hazards, controls and the tests that verify them |
| 24 | [PHASE-REVIEW.md](PHASE-REVIEW.md) | How each phase is reviewed and signed off |
| 25 | [REFERENCES.md](REFERENCES.md) | Papers, guidelines and tools cited |

**New team members:** read 0, 1 and 2, then your own guide in [team/](team/), then 18 to 21 before writing any code.

Data formats live in [`../schemas/`](../schemas/) as JSON Schema files. The worked example's numbers, used by the tests, are in [`../eval/golden/worked-example.json`](../eval/golden/worked-example.json). The model registry template is [`../registry/models.yaml`](../registry/models.yaml).

## Seven design rules

1. **Patient data stays inside the hospital trust boundary.** Models run on-premise or in a private cloud. Anything that must leave is pseudonymised and minimised.
2. **Every fact has a source.** Each fact links back to the exact document, text span or image it came from. Facts without a source are rejected.
3. **Only confirmed facts move scores.** Unconfirmed LLM extractions are shown but do not change any probability.
4. **The LLM proposes, it never calculates.** Probabilities come from Bayes' rule using likelihood ratios from the knowledge base, not from numbers the LLM writes.
5. **Dangerous diagnoses are never dropped.** The must-not-miss list stays visible until each item is ruled out.
6. **Verifiers use tools first and are honest about it.** Each verifier is labelled *deterministic* or *LLM-judged*. LLM judges run on a different model from the proposer.
7. **The clinician decides.** The system never orders, prescribes or diagnoses on its own.

## First project scope

**Adult acute undifferentiated fever** in an outpatient or emergency setting in India.

Why start here:
- It is very common.
- Its causes are well studied: dengue, malaria, enteric fever, scrub typhus, leptospirosis, UTI, pneumonia, TB and viral fevers.
- It has clear must-not-miss conditions: sepsis, meningitis, severe malaria and severe dengue.
- It relies mostly on history and labs, so the first version can be built **without imaging**.

Imaging (chest X-ray) comes in a later phase. See [docs/ROADMAP.md](docs/ROADMAP.md).

## Proposed folder layout (when code starts)

```
medagents/
  README.md
  architecture.svg
  docs/                 design documents
    team/               one guide per team member
    decisions/          decision records
    reviews/            filled-in phase review forms
  schemas/              JSON Schemas for facts, hypotheses, verdicts, KB entries
  kb/                   knowledge base tables (CSV/YAML), versioned, clinician reviewed
  prompts/              versioned LLM prompts, one folder per prompt
  registry/             model registry (models.yaml)
  src/
    common/             shared models, enums, errors, span check, LLM client
    ingestion/          extractors, normalisers, coders
    graph/              case graph storage and queries
    reasoning/          candidate generation, scoring, calibration
    verifiers/          one module per verifier
    imaging/            router, model wrappers, OOD gate
    orchestrator/       state machine
    planner/            test recommender, question generator
    api/                backend for the clinician screen
  ui/                   clinician screen
  eval/                 golden cases, metrics, reports
    golden/             worked-example.json and other golden cases
  tests/                unit and integration tests
    fakes/              shared fakes for testing against interfaces
```

## Proposed technology (check current versions before you pin them)

| Need | Suggested tool | Note |
|------|----------------|------|
| Language | Python | Most of the clinical NLP and imaging tools are in Python |
| Clinical data store | HAPI FHIR server (Docker) | Standard place for Observations, Conditions, etc. |
| FHIR in Python | `fhir.resources` | Pydantic models; check which FHIR release is the default in your version |
| Case graph | PostgreSQL tables (nodes, edges, events) | Simple and reliable; a graph DB is optional later |
| Negation / context in text | `medspacy` (ConText) | Marks findings as present, absent, possible, family history |
| De-identification | Microsoft Presidio (`presidio-analyzer`, `presidio-anonymizer`, `presidio-image-redactor`) | No tool finds 100% of identifiers; measure recall on our own data |
| DICOM | `pydicom` | Header reading; burned-in pixel text needs a separate step |
| Speech to text | AI4Bharat IndicConformer (22 Indian languages) or Whisper | Run inside the trust boundary |
| Chest X-ray research models | `torchxrayvision` | Research only; its authors say "not for medical use" |
| Imaging framework | MONAI | For training or fine-tuning our own models |
| Orchestration | Plain Python state machine first; LangGraph optional | LangGraph has checkpointers and `interrupt()` for human-in-the-loop |
| Practice data | DDXPlus (synthetic), Synthea (synthetic FHIR) | No real patients, safe for learning |

## Who does what

| Person | Owns |
|--------|------|
| Clinical lead (senior doctor) | Must-not-miss lists, KB review, ground truth adjudication, final sign-off |
| Poojitha | Data path: collection, ingestion, case graph, privacy and security |
| Deepa | Knowledge base, scoring, calibration, test recommender |
| Hema | Candidate generation, verifiers, imaging models, model registry |
| Kusuma | Orchestrator, clinician screen, evaluation, repository and release |

Tasks for each person in each phase are in [docs/TEAM-PLAN.md](docs/TEAM-PLAN.md).
