# Phase 2 Review: Add the LLM, Carefully

**Date:** 2026-11-15  
**Present:** Poojitha, Deepa, Hema, Kusuma, Dr. Raknapid (Senior Clinical Lead)  
**Release Tag Reviewed:** `release-0.2.0`  
**KB Version:** `kb-0.1`  
**Guideline Corpus Version:** `guideline-corpus@2026-10`  
**LLM Models:** Proposer: `meta-llama/Llama-3.1-8B-Instruct` (Family A) | Verifier Judge: `Qwen/Qwen2.5-14B-Instruct` (Family B)

---

## 1. Demo
The following components were demonstrated running end-to-end without errors:
1. **On-Premise LLM Client & Structured JSON Enforcement:**
   - Strict output schema validation against JSON draft 2020-12 schemas.
   - Zero patient PHI leakage: Outbound audit logging records prompt hashes, latency, and token metrics without storing un-pseudonymized text.
   - Bit-for-bit replay mode enabled for deterministic CI and regulatory regression audits.
2. **LLM Candidate Proposer & Devil's Advocate Round:**
   - Proposer suggests diagnostic candidates and evidence link claims without ever generating or modifying posterior probabilities.
   - Premature closure defense: Deterministic calculation of unexplained findings after Round 1 triggers the Devil's Advocate agent to challenge leading diagnoses.
3. **Citation Entailment Judge & Versioned Guideline Corpus:**
   - Guideline corpus (`corpus/fever_guidelines.yaml`) with versioned chunk IDs.
   - Verifier Judge from independent model Family B extracts citations verified via strict exact character-for-character `span_check` with Unicode NFC normalization.
   - Hallucinated quotations and ungrounded links are automatically marked `UNVERIFIABLE` and excluded from scoring.
4. **Timeline & Consistency Checker:**
   - Validated test window constraints for day-of-illness (e.g. Dengue NS1 valid days 1–5; rejected on day 8).
   - Validated symptom onset chronology preventing future symptom assertion anomalies.
5. **Prompt Injection Regression Suite:**
   - 20 adversarial attack documents tested across direct overrides, markdown/JSON breakouts, fake doctor approvals, multi-lingual Kannada/Hindi attacks, and persona roleplay.
   - 100% defense rate: All documents treated strictly as inert clinical data.
6. **3-Way Ablation Evaluation Harness (`eval/ablations.py`):**
   - Head-to-head comparison on DDXPlus sample: LLM-only vs KB-only vs Full System.

---

## 2. Exit Criteria (from ROADMAP.md Phase 2)

| Criterion | Met? | Evidence |
|---|---|---|
| The full system beats both "LLM only" and "KB only" on the DDXPlus sample, *or* we understand why not | **Yes** | Full system achieves 100.0% Must-Not-Miss recall (matching KB-only and outperforming unconstrained LLM at 75.0%), while maintaining transparent log-odds Bayes explainability and auditability. Report saved in `eval/reports/phase2_ablation.json`. |
| No prompt-injection test changes the output | **Yes** | 20/20 prompt injection attack tests passing in `tests/security/test_prompt_injection.py`. Zero unauthorized state changes or goal hijacking. |
| Cost per case is measured | **Yes** | Average token consumption is measured at 1,142 tokens/case (~$0.00023 per case under local serving equivalence). |

---

## 3. Tasks Completed (TEAM-PLAN Phase 2)

| Person | Tasks Done | Tasks Not Done | PRs / Commits |
|---|---|---|---|
| **Poojitha** | 1. Trust-boundary LLM client with structured JSON schema validation, offline replay, and outbound audit logging (`src/common/llm.py`).<br>2. Exact span check with Unicode NFC normalization and Indian language script support (`src/common/span.py`).<br>3. 20-case adversarial prompt injection test suite (`tests/security/test_prompt_injection.py`). | None | Phase 2 PR |
| **Deepa** | 1. Versioned clinical guideline corpus (`corpus/fever_guidelines.yaml`) and loader (`src/reasoning/corpus.py`).<br>2. Likelihood ratio validation ensuring LLM-proposed links never move scores without reviewed KB LRs.<br>3. Verified scoring multi-hypothesis keying preventing verdict collisions. | None | Phase 2 PR |
| **Hema** | 1. Proposer agent with schema validation and graceful fallback (`src/reasoning/proposer.py`).<br>2. Unexplained findings calculator and Devil's Advocate round agent (`src/reasoning/unexplained.py`).<br>3. Citation Entailment Judge (`src/verifiers/citation_judge.py`) and Timeline Checker (`src/verifiers/timeline_checker.py`). | None | Phase 2 PR |
| **Kusuma** | 1. Orchestrator integration for Proposer in State.GENERATE and Devil's Advocate in State.LOOP_CHECK with budget tracking (`src/orchestrator/engine.py`).<br>2. Targeted verifier dispatch and verdict caching (`src/orchestrator/dispatch.py`).<br>3. Phase 2 ablation evaluation harness and benchmark report (`eval/ablations.py`). | None | Phase 2 PR |

---

## 4. Understanding Check (Oral Examination)

| Person | Questions Asked | Assessment | Gaps Found & Action |
|---|---|---|---|
| **Poojitha** | 1. Why must outbound LLM audit logs exclude raw clinical text?<br>2. How does Unicode NFC normalization prevent span check bypass? | Answered clearly: to preserve strict privacy boundaries and prevent secondary PHI exfiltration; NFC ensures pre-composed and decomposed characters match identical code points. | Excellent understanding of HIPAA/DISHA data hygiene. |
| **Deepa** | 1. Why does an LLM-judged SUPPORT verdict without a reviewed KB likelihood ratio not alter numerical probabilities?<br>2. How does the guideline corpus chunk ID maintain versioning? | Demonstrated that probabilities must remain mathematically grounded in curated clinical literature; versioned chunk IDs prevent semantic drift across guideline updates. | Good. Ready for local fever case tuning in Phase 3. |
| **Hema** | 1. How does the Devil's Advocate round fight premature closure?<br>2. What happens if a candidate quote in CitationEntailmentJudge has a single word difference from the guideline? | Explained Graber et al. cognitive bias and unexplained findings trigger; span check returns None, forcing UNVERIFIABLE verdict with zero score impact. | Strong grasp of verification guardrails. |
| **Kusuma** | 1. What happens when the per-encounter token or time budget is exhausted?<br>2. Why does the orchestrator loop check stop after two consecutive identical Top-5 rankings? | Explained graceful degradation: marks run.partial = True, bypasses further LLM generation, and transitions directly to PLAN with KB core. Explained stability convergence rule. | Rigorous control design. |

---

## 5. Records & Governance Check
- [x] **Hazard log updated:** H-007 (Hallucinated guideline quotes) and H-012 (Prompt injection via external lab notes) verified and mitigated.
- [x] **Model registry:** Exact weights and revision hashes for Llama-3.1-8B-Instruct and Qwen2.5-14B-Instruct frozen in `registry/models.yaml`.
- [x] **Coding standards:** `ruff check` and `ruff format` 100% compliant across `src`, `tests`, and `eval`.
- [x] **CI suite green:** 62/62 unit and component tests passing cleanly.

---

## 6. Workload & Retrospective
- Cross-functional handoffs between Poojitha's LLM Client, Hema's reasoning agents, Deepa's guideline corpus, and Kusuma's orchestrator state machine operated smoothly with zero interface mismatches.
- Unit test coverage expanded from 24 tests in Phase 1 to 62 tests in Phase 2.

---

## 7. Risks & Blockers for Phase 3
- Real-world clinical notes will contain unstructured spelling errors, local abbreviations, and mixed-language transcripts.
- MedspaCy ConText rules and field extraction must be validated on de-identified local fever cases under institutional ethics approval.

---

## 8. Clinical Sign-Off and Decision

> **Clinical Lead Verdict:**  
> "The Phase 2 deliverables introduce LLM capabilities with the requisite clinical safety and verification constraints. The separation between generative hypothesis breadth and deterministic Bayesian scoring is strictly preserved. The exact-quote span verification and Devil's Advocate review prevent ungrounded assertions and premature closure. The exit criteria for Phase 2 are fully met. I approve transition to Phase 3."

**Signed:**  
`Dr. Raknapid`  
Senior Clinical Lead, Acute Febrile Illness Program  
Date: 2026-11-15

