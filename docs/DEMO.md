# Demo Guide

How to run MedAgents (Phases 0 to 4) for a mentor or reviewer, with or without a GPU, and
what to say about it. Read [VALIDATION.md](VALIDATION.md) first: it lists what the system
can and cannot claim today.

**Rule for every option below:** demo with the synthetic vignettes only
(`eval/data/local_fever_cases.json`, or text you type yourself). Never paste real patient
data into a demo, and never into a backend outside the trust boundary ([03](03-privacy-security.md) section 2).

---

## 1. Start the app (all options)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # then edit the LLM block (sections 2 to 5)
uvicorn src.api.main:app --port 8000
```

Open `http://localhost:8000/ui`. The status line at the top shows the KB version and the LLM
mode (or "LLM error" with the reason). After a case runs, the **Warnings** panel lists the
configuration warnings, and the line at the bottom shows the proposer and verifiers used.
Check both before the demo starts.

## 2. Pick how the LLM runs

| Option | Needs | Behaves like the real system? | Use when |
|---|---|---|---|
| A. `off` | nothing | KB + deterministic verifiers only. No proposer, devil's advocate or citation judge | Fallback; also shows graceful degradation |
| B. `replay` | the recorded files in `eval/replay/demo_records/` | Yes for the demo cases, exactly as recorded live. No network, no GPU | **Mentor meeting on a laptop (recommended)** |
| C. `live`, lab GPU server | SSH access to the server running Ollama | Yes, fully live, inside the trust boundary | Mentor has network access to the lab |
| D. `live`, hosted API | an API key | Yes, live, but outside the trust boundary | No lab access; synthetic data only |

The app reads `.env` when it starts; a variable already set in the shell wins over the file. Restart uvicorn after you change any `MEDAGENTS_*` variable. The client is built once.

## 3. Option B: replay (no GPU, no network)

Replay returns the exact responses that a live run recorded. Someone with a working backend
records the responses once (option C or D), then commits the folder. The vignettes are
synthetic, so the recordings are safe to commit.

```bash
# On the machine with the LLM, configured as in option C or D:
python scripts/record_demo.py          # writes eval/replay/demo_records/*.json
```

On the mentor's laptop, set the following in `.env`:

```bash
MEDAGENTS_LLM_MODE=replay
MEDAGENTS_LLM_RECORDS=eval/replay/demo_records
```

Then follow section 1. No backend variables are needed in replay mode.

The recordings now in the repo (35 responses, all 5 cases) were made on the lab server.
The proposer was `qwen2.5:32b-instruct` and the judge was `qwen2.5:7b-instruct`, so both
roles are the same family (section 6). Replay does not show that warning, so say it. Replay
was checked: it gave the same rankings as the live run, with no missing records.

Limits of replay (say this if asked):
- A record matches only the exact same inputs. Run a demo case unchanged and click
  **Confirm** for every item at checkpoint 1. Rejecting or editing a finding changes the
  inputs. The proposer then reports "No recorded response", and the run continues on the
  KB alone. The **Warnings** panel shows this, so it is visible and not silent.
- Re-record after any change to a prompt, the KB, a demo case, or the extraction code.

## 4. Option C: live on the lab GPU server

The lab server already runs Ollama (OpenAI-compatible API on port 11434). There are two ways to use it.

**C1. Run everything on the server; the mentor only opens a browser.** This is the easiest live option.

```bash
# On the mentor's laptop:
ssh -N -L 8000:localhost:8000 <user>@<lab-server>
# Then open http://localhost:8000/ui
```

**C2. Run the app on the laptop and only the model on the server.**

```bash
ssh -N -L 11434:<ollama-host>:11434 <user>@<lab-server>
```

Use the same `<ollama-host>` that the app on the server would use (for example the Docker
bridge address if Ollama runs in a container). Then set the following in `.env`:

```bash
MEDAGENTS_LLM_MODE=live
MEDAGENTS_PROPOSER_PROVIDER=openai
MEDAGENTS_PROPOSER_MODEL=qwen2.5:32b-instruct
MEDAGENTS_PROPOSER_BASE_URL=http://localhost:11434/v1
MEDAGENTS_PROPOSER_FAMILY=qwen
MEDAGENTS_PROPOSER_INSIDE_BOUNDARY=true
# judge: see section 6
```

`INSIDE_BOUNDARY=true` is correct only when the server belongs to the institution. Leave it
unset for any other host: the client then treats it as external.

Expect about 1 minute per case on the lab GPU (extraction, proposer, devil's advocate and
several judge calls).

## 5. Option D: hosted API (synthetic data only)

Any OpenAI-compatible provider works with `PROVIDER=openai`. Take the base URL and the model
ID from that provider's own documentation; do not copy them from a blog post. Claude works
with `PROVIDER=anthropic` (no base URL needed).

```bash
MEDAGENTS_LLM_MODE=live
MEDAGENTS_ALLOW_EXTERNAL_LLM=synthetic-data-only   # refused without this line
MEDAGENTS_JUDGE_PROVIDER=anthropic
MEDAGENTS_JUDGE_MODEL=claude-haiku-5-5
MEDAGENTS_JUDGE_FAMILY=claude
MEDAGENTS_JUDGE_API_KEY_ENV=ANTHROPIC_API_KEY
ANTHROPIC_API_KEY=<key>
```

When an external backend is configured, the intake form also requires the box **"This is
synthetic data"** to be ticked. Keep API keys in `.env` only. `.env` is in `.gitignore`.

A free notebook GPU (for example Colab running Ollama behind a tunnel) also works, but it is
external: it needs the opt-in line, and the tunnel URL changes every session. Options B and C
are simpler on the day.

## 6. Two model families

The judge must come from a different model family from the proposer ([08](08-verification.md)). If both come
from the same family, the client still runs, and the Warnings panel says "judge
independence is reduced". The lab server currently has only Qwen models. Choose one
of these:

- Pull a second family into Ollama (for example a Llama or Gemma instruct model; check the
  tag in the Ollama library) and use it as the judge. Everything stays inside the boundary.
- Use Claude as the judge (section 5). This is external, so synthetic only.
- Demo with the warning showing, and say so. This is honest, but weaker.

## 7. What to show

1. **Frame first:** the banner and status line (synthetic cases, placeholder KB, uncalibrated).
2. **Case 1 (dengue):** checkpoint 1 with source quotes, then **why?** on Dengue: the prior and
   each likelihood ratio, with the verifier and KB entry behind it. No number comes from the LLM.
3. **Case 4 (severe malaria):** the critical value at checkpoint 1, the escalation banner,
   RED FLAG in the must-not-miss panel, a rule-out with a reason, then checkpoint 2.
4. **LLM off:** the same case still ranks the same way; the system degrades, it does not break.
5. **Close:** [VALIDATION.md](VALIDATION.md) section 3 (what is and is not proven), then section 8 below.

In replay mode, run each demo case unchanged and confirm every row at checkpoint 1 (section 3).

## 8. What still has to change before it behaves like the real system

The demo runs the real pipeline. These are the items that separate it from the system
described in [ARCHITECTURE.md](ARCHITECTURE.md), most important first:

1. **KB content verified.** Every prior, LR and test accuracy needs a checked source and
   clinician review. Several current codes and citations are placeholders (VALIDATION I-03).
2. **Real evaluation data.** Ethics approval, de-identified retrospective cases, ground truth
   from two clinicians, a separate tuning set to fit calibration, and a held-out test set.
3. **Two in-boundary model families** on institution hardware (for example vLLM or Ollama
   on the lab server), so the judge is independent and no data leaves.
4. **Persistence and audit.** A PostgreSQL case graph and event log instead of in-memory state
   (all state is lost on restart today).
5. **Ingestion as designed.** medspaCy ConText instead of regex negation, Presidio
   de-identification before any LLM call, and FHIR input.
6. **Clinician identity and access control** at both checkpoints.
7. **Must-not-miss rule-out rules** (for example a negative test, valid for the illness day,
   removes an item automatically, with the clinician seeing why). Today only the clinician
   can rule out.
8. **A test catalogue with invasive tests and contraindications**, so the "unsafe
   recommendation" metric can actually fail.
