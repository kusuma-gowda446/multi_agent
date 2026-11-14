# Common mistakes to avoid

These are the mistakes most likely to make the system unsafe or the results untrustworthy. Most of them look reasonable at the time, which is why they are listed here. Reviewers use this list ([COLLABORATION](COLLABORATION.md) section 5), and each phase review checks it ([PHASE-REVIEW](PHASE-REVIEW.md)).

If you are unsure whether something is one of these mistakes, ask before merging.

---

## 1. Safety and reasoning

| Mistake | Why it is wrong | How to spot it | Read |
|---------|-----------------|----------------|------|
| Letting the LLM write, adjust or "sanity check" a probability | LLM numbers are not calibrated probabilities. The scorer becomes untraceable. | A number from LLM output reaches `prior`, `p_raw` or `p_calibrated` | [07](07-reasoning-and-scoring.md) Part D |
| Scoring an unconfirmed (T6) finding | Unchecked OCR, ASR or LLM output changes the differential | The scorer reads findings without filtering by tier | [07](07-reasoning-and-scoring.md) B2 |
| Using an LR when the verdict is UNVERIFIABLE or missing | An unchecked claim moves the score | The scorer looks up LRs without checking the verdict | [07](07-reasoning-and-scoring.md) B2 |
| Multiplying LRs of correlated findings separately | The same evidence is counted twice and the posterior is too high | Findings in one `finding_group` each add their own LR | [07](07-reasoning-and-scoring.md) B3 |
| Dropping a must-not-miss item because it ranks low | A dangerous diagnosis disappears from the screen | Must-not-miss items filtered by rank or band | [07](07-reasoning-and-scoring.md) A5 |
| Marking a must-not-miss item ruled out on probability alone | A low score is not the same as a negative rule-out test | `ruled_out` set without a rule-out test or a clinician reason | [07](07-reasoning-and-scoring.md) A5 |
| Letting an LLM-judged SUPPORT move a score with no KB LR | The number would come from the LLM's judgement | A score changes with no `kb_entry` in the LR trail | [08](08-verification.md) section 2 |
| Using the proposer model as its own judge | Same model, same blind spots | Proposer and judge registry entries have the same family | [08](08-verification.md) |
| Using raw imaging model confidence as a disease probability | Model confidence is not calibrated and is not a probability of disease | Model scores passed straight to the scorer | [06](06-imaging.md) section 2 |
| Treating a clinician override as the true diagnosis | Overrides can be wrong. Only confirmed outcomes are ground truth. | Overrides used for training or calibration | [10](10-output-and-clinician.md) Part C3 |
| Delaying an escalation until the loop ends | A red flag waits while the system keeps reasoning | Escalation checked only in PLAN or PRESENT | [09](09-orchestrator.md) section 3 |
| Normalising probabilities so the list adds up to 100% | A patient can have two conditions at once | A sum or softmax over hypotheses | [07](07-reasoning-and-scoring.md) B7 |

## 2. Data and ingestion

| Mistake | Why it is wrong | How to spot it | Read |
|---------|-----------------|----------------|------|
| Skipping the span check "because the LLM is good" | Invented facts enter the case | Findings with no `char_start` and `char_end` | [02](02-ingestion.md) step 2 |
| Losing negation ("no neck stiffness" stored as present) | A pertinent negative becomes a positive finding | Assertion accuracy not measured separately for negations | [02](02-ingestion.md) step 3 |
| Recording a doctor's question as a patient symptom | "Any chest pain?" is not chest pain | No speaker check on transcripts | [02](02-ingestion.md) step 3 |
| Using a textbook reference range | Our lab's ranges and units may differ | Ranges hard-coded instead of read from the local lab table | [02](02-ingestion.md) step 4 |
| Guessing LOINC codes from test names | Similar names can mean different tests | No mapping through our lab catalogue | [02](02-ingestion.md) step 4 |
| Updating a case graph row in place | History and replay are lost | `UPDATE` statements on `nodes` with no event | [04](04-case-graph.md) section 4 |
| Giving a component write access it does not need | A bug in one part can corrupt another's data | One shared database client for everyone | [04](04-case-graph.md) section 5 |
| Following instructions found inside a document | Prompt injection | Document text placed in prompts without delimiters, or able to trigger actions | [03](03-privacy-security.md) section 6 |

## 3. Evaluation

| Mistake | Why it is wrong | How to spot it | Read |
|---------|-----------------|----------------|------|
| Looking at, tuning on or "just checking" the locked test set | The final results become meaningless | Anyone other than Kusuma and the clinical lead has access; its hash changed | [11](11-evaluation.md) section 4 |
| Fitting the calibration map on the test set | Calibration looks perfect and is not | Calibration fitted on data that is also evaluated | [07](07-reasoning-and-scoring.md) B5 |
| Case snapshots that include later results | The system "sees the future" | Lab results dated after the decision time in a case | [01](01-data-collection.md) B2 |
| Reporting accuracy on published case reports as real performance | LLMs may have seen them in training | NEJM-style cases mixed into the main results | [11](11-evaluation.md) section 4 |
| Changing the success thresholds after seeing the results | The test no longer tests anything | Thresholds not pre-registered, or edited later | [11](11-evaluation.md) section 4 |
| Reporting a single number with no confidence interval | Small test sets give noisy numbers | Metrics without intervals | [11](11-evaluation.md) section 4 |
| Forgetting to refit calibration after a KB change | The old map no longer matches the new raw scores | `calibration_version` older than `kb_version` | [07](07-reasoning-and-scoring.md) B5 |
| Skipping the per-case review of must-not-miss misses | The most dangerous errors stay hidden in an average | Report has a recall number but no list of misses | [11](11-evaluation.md) section 5 |

## 4. Knowledge base

| Mistake | Why it is wrong | How to spot it | Read |
|---------|-----------------|----------------|------|
| Entering an LR with no citation, or from memory | Numbers cannot be checked | Missing `source` or `reviewed_by` | [05](05-knowledge-base.md) section 6 |
| Using an LR from a very different population | It may not hold for our patients | `population` does not match the scope | [05](05-knowledge-base.md) section 3 |
| Using the placeholder numbers from the documents as real values | They are made up to show the method | KB values equal to the illustrative ones | [05](05-knowledge-base.md) section 2 |
| Indexing guidelines without permission | Copyright breach (e.g. ICMR STWs) | Corpus sources with no licence note | [05](05-knowledge-base.md) section 4 |

## 5. Privacy and security

| Mistake | Why it is wrong | How to spot it | Read |
|---------|-----------------|----------------|------|
| Committing patient data, even "de-identified" | GitHub is outside the trust boundary | Files under `data/`, real-looking notes in tests | [COLLABORATION](COLLABORATION.md) section 1 |
| Logging patient text | Logs spread data to places with weaker protection | Log lines with sentences or names | [CODING-STANDARDS](CODING-STANDARDS.md) section 7 |
| Calling an outside LLM API with raw case text "just for a quick test" | Patient data leaves the boundary | Any model URL outside the hospital network | [03](03-privacy-security.md) section 2 |
| Putting passwords or API keys in code or `.env.example` | Keys leak through Git | Secret scanning alerts; keys in diffs | [03](03-privacy-security.md) section 5 |
| Loading downloaded model files without checking them | Malicious files can run code (e.g. untrusted pickle files) | No checksum in the registry | [03](03-privacy-security.md) section 6.2 |

## 6. Engineering and teamwork

| Mistake | Why it is wrong | How to spot it | Read |
|---------|-----------------|----------------|------|
| Calling another module's internal functions | Their change breaks your code | Imports from another area that are not in [INTERFACES](INTERFACES.md) | [INTERFACES](INTERFACES.md) section 1 |
| Retyping the worked example numbers in a test | Copies drift apart | Numbers like `0.968` typed into a test | [CODING-STANDARDS](CODING-STANDARDS.md) section 10 |
| Changing a schema without asking its consumers | Their code breaks at runtime | `schemas/` changed without the `schema-change` label | [COLLABORATION](COLLABORATION.md) section 6 |
| Editing a prompt in place | Replay and audit stop working | A prompt file changed instead of a new version added | [CODING-STANDARDS](CODING-STANDARDS.md) section 8 |
| Catching errors and carrying on silently | Failures become invisible | `except Exception: pass` | [CODING-STANDARDS](CODING-STANDARDS.md) section 6 |
| Huge pull requests | Nobody can review them properly | More than a few hundred lines changed | [COLLABORATION](COLLABORATION.md) section 7 |
| Working for days without pushing | Work can be lost, and others cannot see progress | No draft pull request for the issue | [COLLABORATION](COLLABORATION.md) section 4 |
| Staying stuck in silence | Small problems become big delays | Issue "In progress" for days with no update | [COLLABORATION](COLLABORATION.md) section 10 |
| Starting the next phase before the exit criteria are met | Problems pile up and become harder to find | Next milestone opened while the current one has open items | [ROADMAP](ROADMAP.md) |
| Making a design choice in chat and not recording it | The reason is lost and the choice drifts | No file in `docs/decisions/` | [decisions](decisions/README.md) |

---

When you find a new mistake that others could make, add it here in a pull request.
