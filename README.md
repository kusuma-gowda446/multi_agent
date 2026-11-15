# MedAgents: Agentic Differential Diagnosis System

[![CI Checks](https://github.com/kusuma-gowda446/multi_agent/actions/workflows/ci.yml/badge.svg)](https://github.com/kusuma-gowda446/multi_agent/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/release/python-3120/)
[![Status](https://img.shields.io/badge/status-Phase%201%20Completed%20%26%20Reviewed-green.svg)](docs/reviews/phase-1.md)
[![License](https://img.shields.io/badge/license-Research%20Only-lightgrey.svg)](docs/12-regulatory.md)

An auditable, safety-constrained agentic system designed to assist clinicians in formulating an evidence-grounded **differential diagnosis**. 

MedAgents couples structured medical knowledge bases with Bayesian log-odds reasoning, deterministic tool-based verifiers, an append-only case graph, and interactive clinician checkpoints.

> **Safety Notice:** MedAgents is a research and clinical decision-support design. It is **not** approved for autonomous clinical use. Every diagnostic and ordering decision is made by a licensed healthcare professional.

---

## Architecture Overview

```
                                      +-------------------------+
                                      |    Human Checkpoint 1   |
                                      |  (Clinician confirms T6)|
                                      +------------+------------+
                                                   |
[Patient Data] ---> [ Ingestion ] ---> [ Case Graph (T1-T5) ] <---> [ Imaging Models ]
                                                   |
                                                   v
                                      +-------------------------+
                                      |     Orchestrator        |
                                      |  (Deterministic Engine) |
                                      +------------+------------+
                                                   |
                   +-------------------------------+-------------------------------+
                   |                               |                               |
                   v                               v                               v
          [ Candidate Proposer ]          [ Tool Verifiers ]              [ Bayes Scorer ]
          (KB Priors + LLM Propose)     (KB Links, Labs, MNM)           (Log-Odds & Calibration)
                   |                               |                               |
                   +-------------------------------+-------------------------------+
                                                   |
                                                   v
                                      +-------------------------+
                                      |    Next Action Plan     |
                                      | (High-yield test recs)  |
                                      +------------+------------+
                                                   |
                                                   v
                                      +-------------------------+
                                      |    Human Checkpoint 2   |
                                      | (Clinician Screen & UI) |
                                      +-------------------------+
```

### Seven Core Safety Principles
1. **Trust Boundary Isolation:** Patient data stays within the hospital boundary; models run on-premise or in private enclaves.
2. **Absolute Grounding:** Every clinical fact links to an exact text span or source document; facts failing span checks are rejected.
3. **Confirmed Facts Move Scores:** Unconfirmed extractions (Tier T6) are highlighted on the screen but have likelihood ratio $LR = 1.0$ (cannot alter probabilities).
4. **LLMs Propose, Never Calculate:** Probability posteriors are calculated strictly via log-odds Bayes' rule using curated likelihood ratios from the knowledge base.
5. **Must-Not-Miss Permanence:** Dangerous diagnoses (e.g., Severe Dengue, Sepsis, Severe Malaria) are pinned at the top and cannot be removed without explicit test confirmation or clinician override.
6. **Deterministic Verification Supremacy:** Rule-based verifiers take precedence over LLM judges; LLM judges run on an independent model family from the proposer.
7. **Human-in-the-Loop:** The system only plans and presents; the clinician orders, decides, and signs off.

---

## Quickstart & Setup Guide

Follow these steps to set up and run MedAgents locally on Linux, macOS, or Windows (WSL2).

### Prerequisites
- **Python 3.12+** (`python3 --version`)
- **Git** (`git --version`)
- **Docker & Docker Compose** (optional, for local PostgreSQL and HAPI FHIR)

---

### Step 1: Clone Repository & Set Up Virtual Environment

```bash
# Clone the repository
git clone https://github.com/kusuma-gowda446/multi_agent.git
cd multi_agent

# Create Python 3.12 virtual environment
python3.12 -m venv .venv

# Activate virtual environment
# On Linux / macOS / WSL2:
source .venv/bin/activate

# On Windows PowerShell:
# .\.venv\Scripts\Activate.ps1
```

---

### Step 2: Install Dependencies

```bash
# Upgrade pip and install pinned development packages
pip install --upgrade pip
pip install -r requirements-dev.txt
```

---

### Step 3: Configure Environment Variables

```bash
cp .env.example .env
```
The default is `MEDAGENTS_LLM_MODE=off` (KB and deterministic verifiers only). To run with an LLM (local Ollama, the lab server, a hosted API, or offline replay), see [docs/DEMO.md](docs/DEMO.md).

---

### Step 4: Start Clinical Datastores (Optional)

To start PostgreSQL 17 and local HAPI FHIR JPA server in the background:

```bash
docker compose up -d

# Verify containers are running
docker compose ps
```

---

### Step 5: Run Automated Tests & Code Verification

Run all test suites and linter checks:

```bash
# Format and lint check
ruff check .
ruff format --check .

# Run all unit and integration tests
pytest
```

---

### Step 6: Launch the Clinician Web UI & API

Start the local FastAPI server:

```bash
uvicorn src.api.main:app --reload --port 8000
```

- **Interactive Clinician Screen:** Open [`http://localhost:8000/ui`](http://localhost:8000/ui) in your browser.
- **API Documentation (Swagger UI):** Open [`http://localhost:8000/docs`](http://localhost:8000/docs).
- **Demo:** how to run it (with or without an LLM) in [docs/DEMO.md](docs/DEMO.md); what the system can claim in [docs/VALIDATION.md](docs/VALIDATION.md).

---

### Step 7: Run Evaluation Benchmark & Replay

To execute the Phase 1 benchmark across synthetic DDXPlus cases:

```bash
python eval/benchmark.py
```
Outputs aggregate Top-1, Top-3, Top-5 accuracy, MRR, and Must-Not-Miss recall to `eval/reports/phase1_benchmark.json`.

To run the Phase 4 local-case evaluation (LLM variants run only when an LLM is configured):

```bash
python -m eval.eval_local_cases
```

To explore FHIR resource extraction:
```bash
python scripts/explore_fhir.py
```

---

## Repository Structure

```
medagents/
├── README.md                      # Project overview and setup guide
├── architecture.svg               # Complete end-to-end system diagram
├── pyproject.toml                 # Ruff and Pytest configurations
├── requirements.txt               # Pinned runtime dependencies
├── requirements-dev.txt           # Pinned test & development tools
├── docker-compose.yml             # PostgreSQL 17 + HAPI FHIR local services
├── .env.example                   # Local environment variable template
│
├── docs/                          # Detailed engineering & clinical specifications
│   ├── READING-GUIDE.md           # 25-document recommended reading order
│   ├── ARCHITECTURE.md            # Dataflow and module relationships
│   ├── WORKED-EXAMPLE.md          # End-to-end trace of adult fever patient
│   ├── INTERFACES.md              # Function signatures, types, and error hierarchy
│   ├── CODING-STANDARDS.md        # Style guide and definition of done
│   ├── HAZARD-LOG.md              # ISO 14971 risk management log
│   ├── reviews/                   # Formal phase review sign-offs
│   │   └── phase-1.md             # Phase 1 review (clinical sign-off pending)
│   └── team/                      # Individual ownership guides
│       ├── kusuma.md              # Control, UI, and measurement
│       ├── deepa.md               # Knowledge base and scoring
│       ├── hema.md                # Reasoning agents and verifiers
│       └── poojitha.md            # Ingestion, privacy, and case graph
│
├── schemas/                       # JSON Schemas for inter-module data
│   ├── finding.schema.json        # Patient observations, vitals, labs
│   ├── hypothesis.schema.json     # Candidate diagnoses & posterior scores
│   ├── likelihood-ratio.schema.json # Curated evidence weights
│   ├── claim.schema.json          # Propositions routed to verifiers
│   └── verdict.schema.json        # Verifier judgements with citations
│
├── kb/                            # Curated, versioned medical knowledge base
│   ├── priors.csv                 # Baseline disease probabilities by region/season
│   ├── likelihood_ratios.yaml     # Evidence-to-disease likelihood ratios
│   ├── finding_groups.yaml        # Correlated finding definitions (e.g. CBC)
│   ├── tests.csv                  # Diagnostic test sensitivities & specificities
│   └── must_not_miss/             # Critical red-flag emergency lists
│
├── src/                           # Application source code
│   ├── common/                    # Pydantic models, enums, errors, span check, clock
│   ├── graph/                     # Scoped case graph client & append-only event log
│   ├── ingestion/                 # Parsers, normalizers, and DDXPlus loader
│   ├── reasoning/                 # KB loader, Bayesian log-odds scorer, calibration
│   ├── verifiers/                 # Deterministic checkers (KB links, labs, MNM)
│   ├── orchestrator/              # Deterministic state machine & targeted dispatch
│   ├── planner/                   # Next action diagnostic test recommender
│   └── api/                       # FastAPI backend for clinician screen
│
├── ui/                            # Clinician web dashboard
│   └── index.html                 # Interactive decision support interface
│
├── eval/                          # Golden cases, benchmark datasets, and reports
│   ├── golden/                    # Single-source-of-truth worked-example.json
│   ├── data/                      # Synthetic DDXPlus benchmark sample
│   ├── harness.py                 # Top-k accuracy and MRR computation engine
│   └── benchmark.py               # Benchmark execution pipeline
│
├── scripts/                       # Developer utility scripts (e.g. explore_fhir.py)
└── tests/                         # Unit and integration test suite
    ├── common/                    # Model validation and schema conformance
    ├── graph/                     # Case graph permissions and concurrency tests
    ├── reasoning/                 # Golden worked example scoring reproduction
    ├── verifiers/                 # Verifier accuracy and edge-case handling
    ├── orchestrator/              # End-to-end loop and deterministic replay tests
    ├── ingestion/                 # DDXPlus mapping tests
    └── api/                       # Clinician screen API tests
```

---

## Team Ownership & Areas of Responsibility

| Team Member | Engineering Domain | Primary Modules |
|---|---|---|
| **Kusuma** | Control, Screen & Measurement | `src/orchestrator/`, `src/api/`, `ui/`, `eval/`, CI/CD |
| **Deepa** | Knowledge & Numbers | `kb/`, `src/reasoning/kb.py`, `src/reasoning/score.py`, `src/planner/` |
| **Hema** | Reasoning Agents & Checks | `src/verifiers/`, `src/reasoning/generate.py`, `registry/` |
| **Poojitha** | Data Path, Privacy & Security | `src/ingestion/`, `src/graph/`, `scripts/`, `schemas/finding.schema.json` |
| **Clinical lead (to be named)** | Clinical Lead | Ground truth adjudication, must-not-miss curation, phase sign-off |

---

## Documentation Guide

For in-depth explanations of every component, refer to the documentation in [`docs/`](docs/):

- **New to the project?** Start with [docs/READING-GUIDE.md](docs/READING-GUIDE.md) and [docs/GLOSSARY.md](docs/GLOSSARY.md).
- **Architecture & Interfaces:** See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/INTERFACES.md](docs/INTERFACES.md).
- **Detailed Clinical Walkthrough:** See [docs/WORKED-EXAMPLE.md](docs/WORKED-EXAMPLE.md).
- **Phase reviews:** [docs/reviews/](docs/reviews/). Clinical sign-off is pending for every phase; read [docs/VALIDATION.md](docs/VALIDATION.md) first.
