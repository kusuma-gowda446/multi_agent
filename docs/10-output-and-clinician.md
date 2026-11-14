# 10. Planning next steps, output and the clinician

This covers stage 9 (**Plan**), stage 10 (**Present**) and stage 11 (**Clinician decides**).

---

## Part A. Plan next steps (stage 9)

### A1. Test recommender

**Goal:** suggest the few tests that will most change management:
- tests that **separate** the leading hypotheses, and
- tests that **rule out** must-not-miss conditions,
- weighed against cost, risk, speed and whether the test is **available here**.

The idea of tracking cost alongside accuracy is also used in the MAI-DxO / SDBench research (Nori et al., 2025).

**Simple method (good enough to start):**

For each candidate test T in the KB test catalogue that is available here, valid on this illness day and safe for this patient (checked by the Medication and ADR Checker):

1. For each relevant hypothesis H, use T's sensitivity and specificity to compute LR+ and LR-.
2. Compute what each hypothesis's posterior would become if T were positive, and if T were negative.
3. Estimate the chance of each result for the hypothesis H that T targets: P(T+) = P(H) x sensitivity + (1 - P(H)) x (1 - specificity), and P(T-) = 1 - P(T+).
4. **Information gain** = expected reduction in uncertainty (entropy) over the top hypotheses.
5. **Safety value** = 1 if a negative result would move a must-not-miss item below its rule-out threshold, else 0.
6. **Score:**

```
test_score = (info_gain + w_safety x safety_value) / (1 + w_cost x cost + w_risk x invasiveness + w_time x turnaround)
```

The weights `w_*` are set with the clinical lead and kept in the KB. Show the top 3 to 5 tests, each with **why**:

> "Dengue NS1: separates dengue from scrub typhus and enteric fever; best on illness days 1 to 5; result in about 2 hours; available here."

**Rules:**
- Never recommend a test that the safety check failed. Show it as "avoided because ..." instead.
- Show the target hypothesis for every test (the `discriminates` and `rules_out` edges).
- The system **recommends**. The clinician **orders**.

### A2. History and exam questions

The cheapest test is a good question. Findings that are still **unknown** but have strong LRs for the top hypotheses become questions or exam prompts:

> "Search carefully for an eschar (groin, axilla, waist). Its presence strongly favours scrub typhus."
>
> "Any contact with flood water or wet fields in the last 2 weeks?"

They are ranked with the same information-gain idea, at almost zero cost. The LLM may **word** the question, but the target finding comes from the KB.

---

## Part B. The clinician screen (stage 10)

### B1. Layout

```
+--------------------------------------------------------------------------------+
| ! ESCALATION: possible severe dengue warning sign (abdominal pain) [Acknowledge]|
+--------------------------------------------------------------------------------+
| MUST-NOT-MISS (not yet ruled out)                                               |
|  Severe dengue ........ check warning signs, serial HCT/platelets    [details]  |
|  Sepsis ............... no red flags so far; reassess vitals        [details]  |
|  Severe malaria ....... smear / antigen not done                     [details]  |
+--------------------------------------------------------------------------------+
| DIFFERENTIAL (probabilities do not add to 100%: conditions can co-exist)        |
|  1 Dengue ............. HIGH       ████████░░   [why?]                          |
|  2 Enteric fever ...... MODERATE   ████░░░░░░   [why?]                          |
|  3 Scrub typhus ....... LOW        █░░░░░░░░░   [why?]                          |
|  4 Leptospirosis ...... LOW        █░░░░░░░░░   [why?]                          |
|  Also consider (no KB data): Chikungunya  [rationale]                           |
+--------------------------------------------------------------------------------+
| NEXT STEPS                                                                      |
|  Tests:     Dengue NS1 (2 h, available) | Malaria antigen (30 min) | ...        |
|  Ask/exam:  Eschar search | Flood water exposure | Bleeding signs               |
+--------------------------------------------------------------------------------+
| DATA WARNINGS                                                                   |
|  2 unconfirmed facts not used | 1 claim UNVERIFIABLE | CXR: not analysed (OOD)  |
+--------------------------------------------------------------------------------+
| [Accept]  [Modify]  [Reject]      reason: [________]                            |
+--------------------------------------------------------------------------------+
```

### B2. The "why?" panel for each hypothesis

- **Supporting findings:** each with its LR, source (click to see the exact text or value) and verdict
- **Refuting findings:** including pertinent negatives
- **Missing information:** what would change it most
- **Calculation trail:** prior → each LR → raw → calibrated, with the KB version
- **Citations:** guideline passages, quoted exactly

### B3. Designing against automation bias

Clinicians tend to follow computer suggestions even when they are wrong:
- In a mammography study (Dratsch et al., *Radiology*, 2023), experienced readers' accuracy fell from about 82% to about 45.5% when the AI suggested a wrong category.
- A 2024 *Radiology* study found that physicians trusted AI advice more quickly when local explanations were shown, whether or not the advice was correct.

Design choices:
1. **Bands, not decimals.** This avoids false precision.
2. **Evidence before the answer.** The "why?" panel shows findings and sources, not just a label.
3. **Uncertainty is visible:** UNVERIFIABLE items, unconfirmed data and "partial analysis" are shown, not hidden.
4. **Heat maps are hidden by default** ([06-imaging.md](06-imaging.md)).
5. **Always show alternatives.** Never show a single answer.
6. **A reason is required** when accepting a high-impact suggestion or rejecting a must-not-miss item. This keeps the clinician actively involved.
7. **Training:** a short session for users on what the system can and cannot do, with examples of its errors.

---

## Part C. Clinician decides (stage 11)

### C1. Actions

| Action | Recorded |
|--------|----------|
| Accept | Which hypotheses and tests were accepted |
| Modify | Edited list, added or removed items |
| Reject | Reason code (see below) + free text |
| Rule out a must-not-miss item | Reason + evidence |
| Add new data | Starts the next outer-loop round |

**Reason codes (starting set):**
- `clinical_judgement`
- `data_wrong`
- `missing_context`
- `test_unavailable`
- `patient_preference`
- `kb_error`
- `system_error`
- `other`

### C2. Outcome capture

- The **final diagnosis** is recorded later, from the discharge summary, a definitive test or follow-up.
- Each case is linked to its encounter, so we can measure whether the system was right.

### C3. Feedback rules (what we learn from)

| Signal | Used for | Not used for |
|--------|----------|--------------|
| Outcome-confirmed final diagnosis | Recalibration, KB prior updates, evaluation | |
| Clinician override with reason `kb_error` / `data_wrong` | Review queue for KB and ingestion fixes | Direct automatic training |
| Clinician override for other reasons | Usability and trust analysis | Treated as ground truth. **An override is not ground truth.** |

Every change that comes from feedback (KB update, recalibration, prompt change) goes through the normal release process: re-evaluation, then a new version in the registry. Changes are never automatic in production. Regulators treat a self-changing device as a new device ([12-regulatory.md](12-regulatory.md)).
