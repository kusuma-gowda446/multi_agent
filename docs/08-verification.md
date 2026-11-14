# 08. Verification

**Job:** check every claim before it can affect a score, using external sources and tools. Be honest about which checks are rule-based and which use an LLM.

**How verifiers are organised:**
- Some checks can be done with rules and lookups. Others (citation checks, contradiction detection, imaging reconciliation) need an LLM to judge text.
- Every verifier is labelled **deterministic** or **LLM-judged**.
- LLM judges run on a **different model family** from the proposer.
- What happens after every possible verdict is defined.

Why independence matters: Huang et al. (ICLR 2024) showed that LLMs often fail to correct their own reasoning without external feedback, and sometimes change correct answers into wrong ones. A verifier that is the same model with a different prompt is a weak check.

---

## 1. The verifier contract

Every verifier takes a **claim** and returns a **verdict** (schema: `schemas/verdict.schema.json`).

**Input (claim):**

```json
{
  "claim_id": "c-0031",
  "type": "FINDING_DISEASE_LINK",
  "finding_id": "f-0007",
  "hypothesis_id": "h-dengue",
  "proposed_relation": "supports",
  "proposed_by": "proposer@llm-A:prompt-v3"
}
```

**Output (verdict):**

```json
{
  "verdict_id": "v-0012",
  "claim_id": "c-0031",
  "result": "SUPPORT",
  "kb_entry": "lr-0042",
  "citation": {"source": "guideline-corpus@2026-10", "chunk_id": "who-dengue-s3-p12", "quote": "<exact sentence from the source>"},
  "deterministic": true,
  "verifier": "kb-link-checker@0.2.0",
  "reason": "KB entry lr-0042 links thrombocytopenia to dengue in adults with acute fever",
  "latency_ms": 4
}
```

**Results:**

| Result | Meaning | Effect on score |
|--------|---------|-----------------|
| `SUPPORT` | A source confirms the finding is evidence **for** the hypothesis | The KB LR may be used (see [07](07-reasoning-and-scoring.md) B2) |
| `REFUTE` | A source confirms the finding is evidence **against** the hypothesis, or the claim is wrong | The KB LR may be used if its direction matches. If the proposer claimed "supports", the claim is logged as a proposer error. |
| `UNVERIFIABLE` | No source could confirm or deny it, or a tool was down | LR = 1. Shown as an open question. |
| `NOT_APPLICABLE` | This verifier does not handle this claim type | Ignored |

Rules for every verdict:
- **No citation, no SUPPORT or REFUTE.** A deterministic verifier cites a KB entry or rule ID. An LLM judge must quote an exact passage, and that passage is checked word for word against the corpus (the same span check as ingestion).
- **Deterministic results win.** If a deterministic verifier and an LLM judge disagree, the deterministic result is used and the disagreement is logged.

---

## 2. Verifier catalogue

### Deterministic (rules, lookups, calculations)

| Verifier | Checks | Source |
|----------|--------|--------|
| **KB Link Checker** | Does the KB contain a reviewed LR for this finding → disease pair, and which direction is it? | KB likelihood ratio table |
| **Lab Interpreter** | Is the value abnormal for *this* patient (age, sex)? Critical? What are the trend and day-to-day changes (deltas)? Is the unit plausible? | Local lab reference and critical ranges, UCUM |
| **Medication and ADR Checker** | (a) Could a current drug *cause* a finding (drug fever, drug-induced low platelets)? If so, it **adds a drug-induced hypothesis**. (b) Is a recommended test safe for this patient (contrast with poor kidney function, radiation in pregnancy)? | Drug data, contraindication rules |
| **Timeline and Consistency Checker** | Do dates make sense? (symptom onset before the test that found it, test valid on this illness day, e.g. NS1 early vs IgM later) Do two facts contradict each other? | Rules over the case graph |
| **Must-not-miss Rule Checker** | Is any red-flag finding present for a must-not-miss item? Has a rule-out test been done? | Must-not-miss tables |

### LLM-judged (run on a different model family from the proposer)

| Verifier | Checks | Guard rails |
|----------|--------|-------------|
| **Citation Entailment Judge** | Does the retrieved guideline passage really support the claim? (Used when the KB has no entry but a passage is cited for explanation.) | Must quote the passage. The quote must match the corpus exactly. An NLI model can be used as a second opinion. |
| **Narrative Contradiction Detector** | Does the conversation or note contradict structured data? (e.g. "no fever" vs 39.2 °C) | Output is a `contradicts` edge for clinician review. It never deletes or changes a fact. |
| **Imaging Reconciler** | Does the imaging model's finding agree with the radiologist's report? | Rule first: the report wins. The LLM only compares the report text with the model labels. |

**Important:** an LLM-judged SUPPORT **without a KB LR** never moves a score. It only adds an explanation and a citation to the screen. Numbers come only from the KB.

---

## 3. Targeted dispatch

Sending every claim to every verifier wastes time and money. For example, 10 hypotheses x 5 verifiers x 3 rounds = 150 calls. The orchestrator routes each claim type only to its verifiers:

| Claim type | Verifiers |
|------------|-----------|
| `FINDING_DISEASE_LINK` | KB Link Checker. Citation Entailment Judge only if the KB has no entry. |
| `LAB_INTERPRETATION` | Lab Interpreter |
| `DRUG_CAUSE` | Medication and ADR Checker |
| `TEST_SAFETY` | Medication and ADR Checker, Timeline Checker |
| `FACT_CONSISTENCY` | Timeline and Consistency Checker, Narrative Contradiction Detector |
| `IMAGING_FINDING` | Imaging Reconciler |
| `MNM_STATUS` | Must-not-miss Rule Checker |

Results are **cached** by (claim content, KB version, verifier version). The same claim in a later round is not checked again.

---

## 4. Disagreement and escalation

| Situation | Action |
|-----------|--------|
| Deterministic vs LLM judge disagree | Use the deterministic result, log it |
| Two LLM judges disagree | UNVERIFIABLE, show both |
| The verdict direction contradicts the KB LR direction | LR = 1, flag the KB entry for clinical review |
| Many REFUTE verdicts on the proposer's claims in one case | Mark the case "low proposer reliability" in the output, and count it in evaluation |
| A verifier finds a red flag or a critical value | **Escalate immediately** through the orchestrator |

---

## 5. Testing the verifiers themselves

Each verifier needs its own test set and metrics **before** it is trusted.

| Verifier | Test set | Metric |
|----------|----------|--------|
| KB Link Checker | Unit tests per KB entry | 100% correct lookups |
| Lab Interpreter | Synthetic values around every range boundary, with units and ages | 100% correct, critical values never missed |
| Medication and ADR Checker | Known interactions and contraindications | Sensitivity on the known list |
| Timeline Checker | Constructed conflicting cases | Precision / recall |
| Citation Entailment Judge | Claim-passage pairs labelled by clinicians (supports / contradicts / neutral) | Accuracy, false SUPPORT rate (the most important error) |
| Narrative Contradiction Detector | Labelled note-vs-data pairs | Precision / recall |
| Imaging Reconciler | Model output + report pairs labelled by a radiologist | Agreement |

Rerun these tests every time a verifier, its model or its prompt changes.
