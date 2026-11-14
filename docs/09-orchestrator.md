# 09. Orchestrator

**Job:** run the steps in the right order, enforce the rules (permissions, stop conditions, budgets, escalation) and save state after every step.

**What it is not:** it does not diagnose and does not use an LLM to decide what to do next. It is a **deterministic state machine**. The same input and the same component versions give the same sequence of steps, which makes testing and auditing possible.

It is the hub of the system: every stage is started by it, and every result goes back through it.

---

## 1. States

| State | What happens | Next state | On failure |
|-------|-------------|-----------|------------|
| `INTAKE` | Collect new raw items for the encounter | `EXTRACT` | Retry, then show "data source unavailable" |
| `EXTRACT` | Ingestion pipeline ([02](02-ingestion.md)) | `CONFIRM` if items need review, else `UPDATE_GRAPH` | Failed items marked, others continue |
| `CONFIRM` | **Pause** for human checkpoint 1 | `UPDATE_GRAPH` once the clinician submits | Waits. A reminder is shown after a timeout. |
| `UPDATE_GRAPH` | Write confirmed facts to the case graph. Start `IMAGING` in parallel if there are studies. | `GENERATE` | Write conflict: re-read and retry |
| `IMAGING` (parallel) | Imaging pipeline ([06](06-imaging.md)) | Posts findings, then rejoins before the next `SCORE` | Study marked unusable |
| `GENERATE` | KB lookup + must-not-miss list + LLM proposer ([07](07-reasoning-and-scoring.md) A) | `VERIFY` | Proposer failure: continue with KB and MNM candidates only |
| `VERIFY` | Targeted verifier dispatch ([08](08-verification.md)) | `SCORE` | Tool down: UNVERIFIABLE |
| `SCORE` | Bayes update + calibration | `ESCALATE` if an escalation rule fires, else `LOOP_CHECK` | Should not fail. If it does, stop and alert the engineers. |
| `LOOP_CHECK` | Apply the stop and escalation rules (below) | `GENERATE` (devil's advocate) or `PLAN` or `ESCALATE` | |
| `ESCALATE` | Immediate alert on the clinician screen | `LOOP_CHECK` (the analysis continues after the alert) | Alert delivery failure: retry and log |
| `PLAN` | Test recommender + question generator ([10](10-output-and-clinician.md)) | `PRESENT` | Show the differential without recommendations |
| `PRESENT` | Render the screen | `WAIT_FOR_CLINICIAN` | |
| `WAIT_FOR_CLINICIAN` | **Pause** for human checkpoint 2 | `INTAKE` when new data arrives, or `CLOSED` | |
| `CLOSED` | Encounter finished. Outcome recorded later. | | |

## 2. Loop stop rules (checked in `LOOP_CHECK`)

Stop the inner loop and go to `PLAN` when **any** of these is true:
1. **Stable:** the top 5 hypotheses (by calibrated posterior) are the same set for 2 rounds in a row, and no new candidate was added in the last round.
2. **Round limit:** 3 rounds completed (a starting default).
3. **Budget:** the time budget (e.g. 60 s) or the token budget for this encounter is used up. The output is marked "partial analysis".

Run another round (`GENERATE` in devil's advocate mode) when none of the above applies **and** either:
- there are **unexplained findings** (confirmed abnormal findings with no verified link to any top-5 hypothesis), or
- the last round added new candidates.

## 3. Escalation rules (checked after every `VERIFY` and `SCORE`)

Escalate **immediately**, without waiting for the loop to finish, when:
- a must-not-miss hypothesis crosses its `alert_threshold`, or
- any must-not-miss `red_flag_finding` is confirmed present, or
- a critical lab value is confirmed, or
- verifiers produce a deterministic vs LLM conflict on a must-not-miss item.

Escalation shows a banner at the top of the clinician screen. It is logged, and acknowledging it is required.

## 4. Permissions

The orchestrator enforces the write-permission table in [04-case-graph.md](04-case-graph.md) section 5. Each component gets a scoped client that can only perform its allowed writes.

## 5. Budgets and cost control

| Control | How |
|---------|-----|
| Targeted dispatch | Each claim goes only to the relevant verifiers |
| Caching | Verdicts cached by claim, KB version and verifier version |
| Proposer limit | At most N new candidates per round (e.g. 5) |
| Per-step timeout | Every step has a timeout |
| Accounting | Tokens, calls and time per step are logged. Every evaluation run reports cost per case. |

## 6. State, replay and logs

- State is saved after **every** transition, in the case graph event log plus an orchestrator run record.
- A run can **pause** (checkpoints 1 and 2) and **resume** later, even after a restart.
- Any past run can be **replayed** with the same component versions to reproduce the result exactly. This is needed for audits and for debugging.
- Each run record includes the versions of: KB, every model, every prompt, every verifier and the orchestrator itself.

## 7. Implementation options

**Option A (recommended first): plain Python.**
- A state enum, a transition function and a `runs` table in PostgreSQL.
- Easy to understand, test and debug. Good for beginners.

```python
# illustrative sketch
def step(run):
    if run.state == "INTAKE":
        intake(run);                      run.state = "EXTRACT"
    elif run.state == "EXTRACT":
        items = extract(run)
        run.state = "CONFIRM" if needs_review(items) else "UPDATE_GRAPH"
    elif run.state == "CONFIRM":
        return pause(run, reason="checkpoint_1")    # resumes when the clinician submits
    elif run.state == "UPDATE_GRAPH":
        update_graph(run); start_imaging_async(run); run.state = "GENERATE"
    elif run.state == "GENERATE":
        generate(run, devils_advocate=run.round > 0); run.state = "VERIFY"
    elif run.state == "VERIFY":
        verify(run);                      run.state = "SCORE"
    elif run.state == "SCORE":
        score(run)
        run.state = "ESCALATE" if must_escalate(run) else "LOOP_CHECK"
    elif run.state == "ESCALATE":
        alert(run);                       run.state = "LOOP_CHECK"
    elif run.state == "LOOP_CHECK":
        if should_stop(run):
            run.state = "PLAN"
        else:
            run.round += 1;               run.state = "GENERATE"
    elif run.state == "PLAN":
        plan(run);                        run.state = "PRESENT"
    elif run.state == "PRESENT":
        present(run);                     run.state = "WAIT_FOR_CLINICIAN"
    elif run.state == "WAIT_FOR_CLINICIAN":
        return pause(run, reason="checkpoint_2")
    save(run)                              # persist after every transition
```

The alert goes out first, then the analysis continues. Escalation never waits for the loop to finish.

**Option B (later, if needed): LangGraph.**
- `StateGraph` for the states.
- A checkpointer for persistence (use a durable one such as Postgres in production, not the in-memory saver).
- `interrupt()` for the two human checkpoints, resumed with `Command(resume=...)`.

Read the current LangGraph documentation first, because the API has changed between versions.

Whichever option you choose, the rules in sections 2 to 6 stay the same.

## 8. Tests for the orchestrator

- **Unit tests:** every transition, including failures.
- **Stop rules:** constructed cases that should stop at round 1, 2 and 3.
- **Escalation:** a red-flag finding at any stage must escalate within that same step.
- **Replay:** run a case twice with the same versions and assert identical event logs.
- **Pause and resume:** kill the process during `CONFIRM`, restart it, and the run must continue correctly.
