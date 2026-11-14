# Interfaces between modules

The JSON Schemas in [`../schemas/`](../schemas/) fix what the **data** looks like. This document fixes how the **modules call each other**: the function names, inputs, outputs and errors. Build against these signatures from Phase 1, so the four parts fit together without rework.

> These are starting signatures. Changing one needs a pull request that updates this file, with approval from every person who calls it ([COLLABORATION](COLLABORATION.md) section 6).

---

## 1. Ground rules

1. **Talk only through these interfaces.** No module imports another module's internal functions or reads its database tables directly.
2. **Shared types live in `src/common/`.** Pydantic models for `Finding`, `Hypothesis`, `Verdict`, `LREntry` and `Claim` are defined once there and imported everywhere. Nobody defines a second copy.
3. **Functions get what they need as arguments.** No global state, no hidden config reads inside reasoning code. This makes testing and replay possible.
4. **Time and IDs are injected.** Pass a `clock` and an `id_factory` instead of calling `datetime.now()` or `uuid4()` inside components. Replay and tests then give identical results.
5. **Every output carries versions.** Component name and version on every write, and the KB version on everything that used the KB.
6. **Errors are specific.** Raise the errors in section 10. Never return `None` to mean "something went wrong", and never catch an error and carry on silently.

### Folder for shared code

Add `src/common/` to the folder layout in the [README](../README.md):

```
src/common/
  models.py        Pydantic models for the four schemas + Claim
  errors.py        the exceptions in section 10
  types.py         small enums: TrustTier, Assertion, VerdictResult, ClaimType, Band
  clock.py         Clock and IdFactory protocols, plus fixed versions for tests
```

**Owner:** Kusuma creates `src/common/` in Phase 1. Each schema's owner writes its model ([TEAM-PLAN](TEAM-PLAN.md) section 3).

---

## 2. The `Claim` type

A claim is the one shared type without its own schema yet. Hema adds `schemas/claim.schema.json` in Phase 1 using this shape, taken from [08](08-verification.md) section 1:

```python
class Claim(BaseModel):
    claim_id: str
    encounter_id: str
    type: ClaimType            # FINDING_DISEASE_LINK, LAB_INTERPRETATION, DRUG_CAUSE,
                               # TEST_SAFETY, FACT_CONSISTENCY, IMAGING_FINDING, MNM_STATUS
    finding_id: str | None
    hypothesis_id: str | None
    test_code: str | None      # for TEST_SAFETY
    proposed_relation: Literal["supports", "refutes"] | None
    proposed_by: str           # e.g. "proposer@llm-A:prompt-v3" or "kb-lookup@0.1.0"
    round: int
```

---

## 3. Case graph client (owner: Poojitha, `src/graph/`)

Every component gets its **own** client, created by the orchestrator, with only the write permissions in [04](04-case-graph.md) section 5.

```python
class GraphClient:
    def __init__(self, component: str, component_version: str,
                 encounter_id: str, db, clock: Clock, id_factory: IdFactory): ...

    # reads (allowed for every component)
    def view(self) -> CaseView: ...                      # a read-only snapshot, see below
    def events(self, since: str | None = None) -> list[Event]: ...

    # writes (each checks permissions, validates against the schema, appends an event)
    def add_finding(self, finding: Finding, expected_version: int | None = None) -> Finding: ...
    def confirm_finding(self, finding_id: str, by: str, edited: Finding | None = None) -> Finding: ...
    def add_hypothesis(self, hypothesis: Hypothesis) -> Hypothesis: ...
    def add_claim(self, claim: Claim) -> Claim: ...
    def add_verdict(self, verdict: Verdict) -> Verdict: ...
    def update_scores(self, hypothesis_id: str, prior: float | None, p_raw: float | None,
                      p_calibrated: float | None, band: Band, lr_trail: list[dict],
                      because: list[str], expected_version: int) -> Hypothesis: ...
    def set_hypothesis_status(self, hypothesis_id: str, status: str, reason: str) -> Hypothesis: ...
    def add_edge(self, edge_type: str, src: str, dst: str, data: dict | None = None) -> Edge: ...
```

```python
class CaseView:                        # immutable snapshot: safe to pass around
    encounter_id: str
    version: int
    context: PatientContext
    findings: list[Finding]
    hypotheses: list[Hypothesis]
    claims: list[Claim]
    verdicts: list[Verdict]
    edges: list[Edge]

    def confirmed_findings(self) -> list[Finding]: ...          # tiers T1 to T5 only
    def verdict_for(self, claim_id: str) -> Verdict | None: ...
    def top_hypotheses(self, k: int = 5) -> list[Hypothesis]: ...  # by p_calibrated
```

**Errors:** `PermissionDenied` (write not allowed for this component), `StaleVersion` (re-read and retry), `SchemaValidationError`.

---

## 4. Ingestion (owner: Poojitha, `src/ingestion/`)

```python
def ingest(item: RawItem, graph: GraphClient, coder: Coder, llm: LLMClient) -> IngestResult: ...

class RawItem(BaseModel):
    source_id: str
    encounter_id: str
    source_type: Literal["form", "lis", "fhir", "note", "transcript", "lab_pdf", "lab_photo"]
    content: str | bytes
    metadata: dict

class IngestResult(BaseModel):
    stored: list[Finding]          # stored at their natural tier
    to_confirm: list[Finding]      # routed to checkpoint 1 (T6 until confirmed)
    rejected: list[Rejection]      # e.g. span check failed, impossible value
```

### Span check (shared utility, `src/common/span.py`)

Used by ingestion **and** by the LLM judges for guideline quotes.

```python
def span_check(source_text: str, quote: str) -> Span | None: ...
# Span(char_start: int, char_end: int). None means not found: reject the fact.
```

---

## 5. Coding and terminology (owner: Deepa, `src/ingestion/coding/`)

```python
class Coder:
    def code_concept(self, text: str, kind: str) -> Concept | None: ...   # SNOMED CT
    def code_lab(self, local_test_code: str) -> Concept | None: ...       # LOINC, via our lab catalogue
    def normalise_unit(self, value: float, unit: str, loinc: str) -> tuple[float, str]: ...
    def generic_ingredient(self, drug_text: str) -> Concept | None: ...
```

`None` means "could not map". The caller keeps the original text and adds it to the unmapped list. `normalise_unit` raises `ImplausibleValue` for an impossible unit.

---

## 6. Knowledge base (owner: Deepa, `src/reasoning/kb.py`)

```python
class KB:
    version: str                                     # e.g. "kb-0.1"

    @classmethod
    def load(cls, path: str) -> "KB": ...            # raises SchemaValidationError, naming the entry

    def prior(self, disease: str, complaint: str, age_band: str,
              season: str, region: str) -> float | None: ...
    def lr(self, disease: str, finding_or_group: str, present: bool) -> LREntry | None: ...
    def group_of(self, disease: str, finding: str) -> str | None: ...
    def must_not_miss(self, complaint: str) -> list[MNMEntry]: ...
    def candidates_by_prior(self, complaint: str, context: PatientContext, k: int = 10) -> list[str]: ...
    def tests(self, disease: str | None = None) -> list[TestEntry]: ...
    def drug_effects(self, ingredient: str) -> list[DrugEffect]: ...
    def lab_range(self, loinc: str, age: int, sex: str) -> LabRange | None: ...
```

The KB is **read-only at runtime**. There is no write method.

---

## 7. LLM client (owner: Poojitha, `src/common/llm.py`)

All model calls go through this one client ([TEAM-PLAN](TEAM-PLAN.md), Poojitha Phase 2).

```python
class LLMClient:
    def complete_json(self, role: Literal["proposer", "judge"], prompt_id: str,
                      prompt_version: str, inputs: dict, output_schema: dict,
                      max_retries: int = 1) -> LLMResult: ...

class LLMResult(BaseModel):
    output: dict              # already validated against output_schema
    model: str                # exact model name and version
    prompt_ref: str           # e.g. "proposer:prompt-v3"
    tokens_in: int
    tokens_out: int
    latency_ms: int
    response_id: str          # key of the recorded response
```

- Prompts live in `prompts/<prompt_id>/<version>.md`, never as strings inside code.
- Every response is **recorded**. In **replay mode**, the client returns the recorded response instead of calling the model. LLMs do not give identical answers twice, so this is what makes replay exact ([09](09-orchestrator.md) section 6).
- **Errors:** `LLMUnavailable`, `LLMInvalidOutput` (still invalid after the retries).

---

## 8. Reasoning components

### 8.1 Generator (owner: Hema, `src/reasoning/generate.py`)

```python
def generate(view: CaseView, kb: KB, llm: LLMClient, round: int,
             devils_advocate: bool) -> GenerateResult: ...

class GenerateResult(BaseModel):
    hypotheses: list[Hypothesis]     # origin set: KB, MNM, LLM
    claims: list[Claim]
    unscored: list[Hypothesis]       # no KB prior: "Also consider (no KB data)"
    proposer_failed: bool            # True if the LLM part failed; KB and MNM still returned

def unexplained_findings(view: CaseView, top_k: int = 5) -> list[Finding]: ...
```

### 8.2 Verifiers (owner: Hema, `src/verifiers/`)

```python
class Verifier(Protocol):
    name: str                         # e.g. "kb-link-checker"
    version: str                      # e.g. "0.2.0"
    deterministic: bool
    handles: frozenset[ClaimType]

    def verify(self, claim: Claim, view: CaseView, kb: KB) -> Verdict: ...
```

- A claim type not in `handles` returns `NOT_APPLICABLE`.
- A tool failure returns `UNVERIFIABLE` with `unverifiable_reason: "tool_unavailable"`. It does not raise.
- SUPPORT or REFUTE always has a `kb_entry`, `rule_id` or `citation`.
- The Citation Entailment Judge (owner: Deepa) implements this same protocol.

### 8.3 Dispatch (owner: Kusuma, `src/orchestrator/dispatch.py`)

```python
def dispatch(claims: list[Claim], verifiers: list[Verifier], view: CaseView,
             kb: KB, cache: VerdictCache) -> list[Verdict]: ...
```

It routes by the table in [08](08-verification.md) section 3, applies the disagreement rules in section 4, and caches by (claim content, KB version, verifier version).

### 8.4 Scorer (owner: Deepa, `src/reasoning/score.py`)

```python
def score(hypothesis: Hypothesis, view: CaseView, kb: KB) -> ScoreResult | None: ...
# None: no KB prior, so the hypothesis is unscored

class ScoreResult(BaseModel):
    prior: float
    p_raw: float
    lr_trail: list[LRUsed]           # each: finding ids, group, lr, kb_entry, verdict_id
    flagged_kb_entries: list[str]    # direction disagreements (07 B2)

def calibrate(p_raw: float, calibration: CalibrationMap) -> float: ...
def band(p_calibrated: float) -> Band: ...   # HIGH, MODERATE, LOW, VERY_LOW
```

The scorer reads verdicts from the `CaseView`. It never calls a verifier itself.

### 8.5 Planner (owners: Deepa for tests, Hema for questions, `src/planner/`)

```python
def recommend_tests(view: CaseView, kb: KB, safety: Verifier,
                    max_items: int = 5) -> list[TestRecommendation]: ...
def generate_questions(view: CaseView, kb: KB, llm: LLMClient,
                       max_items: int = 5) -> list[QuestionRecommendation]: ...

class TestRecommendation(BaseModel):
    test_code: str
    name: str
    score: float
    info_gain: float
    safety_value: int
    targets: list[str]               # hypothesis ids (discriminates / rules_out)
    reason: str
    avoided: bool                    # True: failed the safety check, shown as "avoided because ..."
```

### 8.6 Imaging (owner: Hema, `src/imaging/`; router: Kusuma)

```python
def route(study: ImagingStudyInput) -> RouteResult: ...          # Kusuma
def analyse(study: ImagingStudyInput, model_id: str) -> ImagingResult: ...  # Hema

class ImagingResult(BaseModel):
    usable: bool
    reason_unusable: Literal["poor_quality", "ood", "not_validated_for_patient",
                             "no_local_calibration", "needs_human_routing"] | None
    findings: list[Finding]          # kind = "imaging", trust_tier = "T5", only if usable
    model_id: str
    model_version: str
```

---

## 9. Orchestrator (owner: Kusuma, `src/orchestrator/`)

```python
def step(run: Run, deps: Deps) -> Run: ...      # one transition, then save

class Run(BaseModel):
    run_id: str
    encounter_id: str
    state: State                     # INTAKE ... CLOSED, see 09 section 1
    round: int
    paused_reason: str | None        # "checkpoint_1" or "checkpoint_2"
    budget: Budget                   # time and tokens left
    versions: dict[str, str]         # every component, KB, model, prompt, calibration map
    partial: bool                    # True if the budget ran out

class Deps(BaseModel):               # everything the orchestrator calls, injected
    graph_factory: Callable[[str], GraphClient]   # makes a client per component
    kb: KB
    llm: LLMClient
    verifiers: list[Verifier]
    calibration: CalibrationMap
    clock: Clock
    id_factory: IdFactory
```

The orchestrator is the **only** module that calls other components. Components never call each other.

---

## 10. Shared errors (`src/common/errors.py`)

| Error | Raised when | Who handles it |
|-------|-------------|----------------|
| `SchemaValidationError` | Data does not match its schema | Caller rejects the data and logs it |
| `PermissionDenied` | A component writes outside its permissions | Logged as a bug. Never retried. |
| `StaleVersion` | Graph write with an old version | Caller re-reads and retries |
| `ImplausibleValue` | A value or unit is impossible | Ingestion rejects it, or sends it to checkpoint 1 |
| `LLMUnavailable` | The model server is down or timed out | Orchestrator continues without the LLM step ([09](09-orchestrator.md) section 1) |
| `LLMInvalidOutput` | Output still invalid after the retries | Same as above, and logged |
| `BudgetExceeded` | Time or token budget used up | Orchestrator stops the loop and marks the output "partial analysis" |

---

## 11. How to test against an interface before it exists

Write a **fake** that follows the signature and returns fixed data. Put shared fakes in `tests/fakes/` so everyone uses the same ones:

```
tests/fakes/
  fake_graph.py        in-memory GraphClient
  fake_kb.py           KB built from eval/golden/worked-example.json
  fake_llm.py          LLMClient that returns recorded JSON
  fake_verifiers.py    verifiers that return fixed verdicts
  fixed_clock.py       Clock and IdFactory with fixed values
```

When the real module is merged, run the same tests against it.
