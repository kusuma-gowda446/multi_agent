# 04. Case graph (shared memory)

**Job:** hold everything known about one encounter in a form all agents can read and write:
- the facts
- the candidate diagnoses
- the links between them
- the verdicts on those links

It is the "blackboard" every agent works on.

**Relation to FHIR:** the FHIR store is the official clinical record. The case graph is the **reasoning layer** on top of it. Finding nodes point to FHIR resource IDs instead of copying the whole record.

---

## 1. Node types

| Node | Key fields | Example |
|------|-----------|---------|
| `PatientContext` | age, sex, pregnancy_status, region, month, occupation, comorbidities | 32 y, M, district X, November, farmer |
| `Encounter` | id, setting (OPD / ED), presenting_complaint, day_0 | OPD, "fever 4 days" |
| `Finding` | code, value, unit, assertion, onset_day, trend, provenance, trust_tier, confirmation | Platelets 85, falling, T4 confirmed |
| `ImagingStudy` | modality, body_part, view, source, usable (bool), ood_score | CXR PA, usable |
| `ImagingFinding` | code, calibrated_probability, model_id, model_version | Consolidation, p = 0.12 |
| `Medication` | ingredient, dose, start_day | Paracetamol 500 mg |
| `Hypothesis` | code, origin (KB / LLM / MNM), prior, posterior, band, must_not_miss, status | Dengue, posterior 0.60, High |
| `Claim` | type, subject, object, proposed_by, proposed_lr | "thrombocytopenia supports dengue" |
| `Verdict` | claim_id, result, citation, quote, verifier_id, deterministic | SUPPORT, KB entry lr-0042 |
| `Test` | code, status (recommended / ordered / resulted), info_gain, cost, availability | Dengue NS1, recommended |
| `Question` | text, target_finding, info_gain, status | "Any exposure to flood water?" |

## 2. Edge types

| Edge | From → To | Meaning |
|------|-----------|---------|
| `supports` | Finding → Hypothesis | Raises probability (LR > 1) once verified |
| `refutes` | Finding → Hypothesis | Lowers probability (LR < 1) once verified |
| `contradicts` | Finding ↔ Finding | Two facts cannot both be true. Needs clinician review. |
| `derived_from` | Finding → source | Provenance link to a FHIR resource or document span |
| `discriminates` | Test / Question → Hypothesis pair | This test or question helps tell these two apart |
| `verified_by` | Claim → Verdict | The check result for a claim |
| `rules_out` | Test → Hypothesis | A negative result of this test would make the hypothesis very unlikely |
| `recommends` | Planner → Test / Question | Output of step 9 |

A `supports` or `refutes` edge counts in scoring **only** when:
1. the Finding is confirmed (tiers T1 to T5),
2. the link has a `SUPPORT` or `REFUTE` verdict, and
3. there is a likelihood ratio for it in the KB.

## 3. Trust tiers

| Tier | Source | Moves scores? |
|------|--------|---------------|
| T1 | Clinician-confirmed history / exam | Yes |
| T2 | LIS electronic lab result | Yes |
| T3 | Radiologist report | Yes |
| T4 | OCR value after clinician confirmation | Yes |
| T5 | Imaging model output that passed the OOD gate | Yes, using the model's validated LR, and shown as model-derived |
| T6 | Unconfirmed LLM / OCR / ASR extraction | No |

When two facts conflict, the higher tier wins. The conflict is still shown.

## 4. Versioning: an append-only event log

Nothing is updated in place. Every change is a new **event**:

```json
{
  "event_id": "ev-000231",
  "encounter_id": "enc-881",
  "at": "2026-11-14T10:23:11+05:30",
  "actor": "scorer@0.4.0",
  "type": "HYPOTHESIS_RESCORED",
  "target": "h-dengue",
  "before": {"posterior": 0.20},
  "after": {"posterior": 0.60},
  "because": ["v-0012", "v-0013"],
  "round": 1
}
```

Benefits:
- **Replay:** rebuild the graph at any moment and see exactly why a score changed.
- **Audit:** every score change points to the verdicts that caused it (`because`).
- **Concurrency:** if two agents write at once, the event with the stale version number is rejected and that agent re-reads.

## 5. Who may write what

| Writer | May write | May not write |
|--------|-----------|---------------|
| Ingestion | Finding (T6 or natural tier), contradicts edges | Hypotheses, scores |
| Checkpoint 1 (clinician) | Confirmation status, edited values | Scores |
| Imaging service | ImagingStudy, ImagingFinding | Hypotheses |
| Proposer (LLM) | Hypothesis (origin = LLM), Claim | Verdicts, scores, confirmations |
| KB lookup | Hypothesis (origin = KB or MNM) | Scores |
| Verifiers | Verdict | Claims, scores |
| Scorer | prior, posterior, band on Hypothesis | Findings, verdicts |
| Planner | Test, Question, discriminates edges | Scores |
| Clinician (checkpoint 2) | Decisions, reason codes, final diagnosis | Verdicts |

The orchestrator enforces this table. A write outside a component's permissions is rejected and logged.

## 6. Storage (beginner-friendly choice)

Start with **PostgreSQL** and three tables:

```sql
-- illustrative sketch, not final DDL
CREATE TABLE nodes  (id TEXT PRIMARY KEY, encounter_id TEXT, type TEXT, data JSONB, version INT);
CREATE TABLE edges  (id TEXT PRIMARY KEY, encounter_id TEXT, type TEXT, src TEXT, dst TEXT, data JSONB, version INT);
CREATE TABLE events (event_id TEXT PRIMARY KEY, encounter_id TEXT, at TIMESTAMPTZ, actor TEXT, type TEXT, payload JSONB);
```

- The `nodes` and `edges` tables are the **current view**. The `events` table is the **truth**. The view can always be rebuilt from the events.
- One encounter's graph is small (tens to hundreds of nodes), so a graph database is not needed at first.
- Validate `data` against the JSON Schemas in `schemas/` before writing.

## 7. Common queries agents run

| Agent | Query |
|-------|-------|
| Scorer | All confirmed findings with verified supports or refutes edges for hypothesis H |
| Proposer | Confirmed findings + current hypotheses + open questions (to suggest alternatives) |
| Planner | Top 5 hypotheses + must-not-miss items not yet ruled out + unknown high-value findings |
| Screen | Everything for the encounter, grouped by hypothesis, with verdicts and provenance |
