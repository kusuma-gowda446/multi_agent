# Decision records

A **decision record** is a short note that says what the team decided, why, and what else was considered. It stops the same argument from coming back every few weeks, and it tells a new team member (or an auditor) why the system is built the way it is.

## When to write one

Write a decision record when a choice:
- is hard to change later (a database, a model family, a framework, a data format), **or**
- affects more than one person's area, **or**
- departs from something written in the design documents, **or**
- someone is likely to ask "why did we do it this way?" in six months.

Small, local choices inside one function do not need one.

## How

1. Copy [0000-template.md](0000-template.md) to the next number, e.g. `0004-web-framework.md`.
2. Fill it in. One page is enough.
3. Open a pull request with the `docs` label. Everyone affected reviews it. The clinical lead reviews any decision that touches clinical behaviour.
4. When it is merged, its status is **Accepted**.
5. Never edit an accepted decision to change it. Write a new one that **supersedes** it, and set the old one's status to "Superseded by 00NN".

## Statuses

| Status | Meaning |
|--------|---------|
| Proposed | Under discussion in a pull request |
| Accepted | Merged. This is how we work now. |
| Superseded by 00NN | Replaced by a later decision |
| Rejected | Considered and not chosen (kept so nobody proposes it again without new reasons) |

## Index

| No. | Decision | Status |
|-----|----------|--------|
| [0001](0001-record-decisions.md) | Record design decisions in this folder | Accepted |

## Decisions already made in the design documents

These are settled. Each should get its own short record in Phase 0 or 1, written by the owner, so the reason is in one place.

| Decision | Where it is explained | Suggested owner |
|----------|----------------------|-----------------|
| First scope is adult acute undifferentiated fever | [README](../../README.md) | Clinical lead |
| Run all models inside the hospital trust boundary | [03](../03-privacy-security.md) section 1 | Poojitha |
| Case graph in PostgreSQL with an append-only event log | [04](../04-case-graph.md) section 6 | Poojitha |
| Probabilities from Bayes' rule with KB likelihood ratios, never from the LLM | [07](../07-reasoning-and-scoring.md) | Deepa |
| Proposer and judges from different model families | [08](../08-verification.md) | Hema |
| Orchestrator as a plain Python state machine first | [09](../09-orchestrator.md) section 7 | Kusuma |
| GitHub, squash merges, fixed review partners | [COLLABORATION](../COLLABORATION.md) | Kusuma |

## Decisions still open

Each one needs a record when it is made.

| Decision | Needed by | Owner |
|----------|-----------|-------|
| Which two LLMs (proposer and judge) | End of Phase 0 | Hema |
| Web framework for the API and the clinician screen | Start of Phase 1 | Kusuma |
| Model serving tool inside the boundary | Start of Phase 2 | Poojitha |
| Search method for the guideline corpus (keyword, embeddings or both) | Phase 2 | Deepa |
| ASR model (IndicConformer or Whisper) | Phase 3, if ASR is used | Poojitha |
| Stop rule and band cut-offs after tuning | Phase 4 | Deepa and Kusuma, with the clinical lead |
