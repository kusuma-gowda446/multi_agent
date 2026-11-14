# Collaborating on GitHub

How Poojitha, Deepa, Hema, Kusuma and the clinical lead work together in one GitHub repository. Read [TEAM-PLAN](TEAM-PLAN.md) first: it says who owns what. This file says how the work moves.

**The short version:** every piece of work starts as an **issue**, is done on its own **branch**, comes back as a **pull request**, passes **CI**, is approved by your **review partner**, and is **squash-merged** into `main`. Nobody pushes to `main` directly.

---

## 1. The most important rule: no patient data on GitHub

GitHub is **outside the hospital trust boundary** ([03](03-privacy-security.md)). The repository must be **private**, and even then it may contain only code, documents, schemas, KB files and synthetic data.

| Allowed in the repository | Never in the repository |
|---------------------------|-------------------------|
| Code, tests, documents, schemas | Real patient data, even de-identified |
| KB files (priors, LRs, must-not-miss lists) | The local fever cases and the locked test set |
| Synthetic data (DDXPlus samples, Synthea output, made-up test cases) | Real notes, lab reports, audio, images, DICOM files |
| Prompts (versioned) | Logs or prompt records that contain patient text |
| Evaluation reports with **aggregate** numbers only | Per-case outputs from real patients |
| Model registry entries (names, versions, checksums) | Model weights (store them in the model registry storage) |
| | Passwords, API keys, `.env` files |

Before every commit, run `git status` and `git diff --staged` and read what you are about to commit.

If something forbidden is pushed by mistake, **tell Poojitha (privacy owner) and the clinical lead immediately**. Deleting it in a new commit is not enough, because it stays in the Git history. The history must be cleaned and, for patient data, the breach process in [03](03-privacy-security.md) applies.

Start the repository with a `.gitignore` that blocks the common risks:

```
.env
*.env
data/
eval/locked/
*.dcm
*.wav
*.mp3
*.pt
*.pth
*.safetensors
__pycache__/
.venv/
```

---

## 2. Repository setup (Kusuma, Phase 0)

Kusuma owns this setup as part of the repository and release duty. The clinical lead is added to the repository too, because KB changes need clinical approval.

### 2.1 Settings

| Setting | Value | Why |
|---------|-------|-----|
| Visibility | **Private** | Section 1 |
| Members | The four team members and the clinical lead | Everyone reviews in GitHub |
| Merge options | Allow **squash merging** only | One commit per pull request keeps `main` easy to read and to revert |
| Automatically delete head branches | On | Old branches do not pile up |
| Secret scanning and push protection | On, if your GitHub plan offers them | Catches committed keys |

### 2.2 Protect `main`

Add a branch protection rule or ruleset for `main` (repository **Settings**, under **Branches** or **Rules**) with:

- Require a pull request before merging
- Require **1 approval**
- Require review from **Code Owners**
- Dismiss stale approvals when new commits are pushed
- Require status checks to pass (the CI job in section 2.4)
- Require conversation resolution before merging
- Block force pushes and deletion

These rules apply to everyone, including the clinical lead.

### 2.3 Code owners

Create `.github/CODEOWNERS`. GitHub then requests a review from the owner of every file a pull request changes. Replace the placeholders with real GitHub usernames.

```
# default: the review partners in TEAM-PLAN section 4 are requested by hand
src/ingestion/      @<poojitha>
src/graph/          @<poojitha>
src/reasoning/      @<deepa> @<hema>
src/planner/        @<deepa>
src/verifiers/      @<hema>
src/imaging/        @<hema>
src/orchestrator/   @<kusuma>
src/api/            @<kusuma>
ui/                 @<kusuma>
eval/               @<kusuma>
.github/            @<kusuma>
src/common/         @<kusuma>
eval/golden/        @<kusuma> @<deepa>
registry/           @<hema>
prompts/            @<hema>
docs/HAZARD-LOG.md  @<kusuma> @<clinical-lead>

# schemas: producer and consumers
schemas/finding.schema.json          @<poojitha> @<hema> @<deepa>
schemas/verdict.schema.json          @<hema> @<deepa>
schemas/hypothesis.schema.json       @<hema> @<deepa> @<kusuma>
schemas/likelihood-ratio.schema.json @<deepa> @<hema>

# knowledge base: clinical approval needed
kb/                 @<deepa> @<clinical-lead>
```

GitHub accepts an approval from **any one** listed code owner. Our rules ask for more in two places, and the reviewer must check these by hand:
- **Schema changes** need approval from **every** consumer ([TEAM-PLAN](TEAM-PLAN.md) section 3).
- **KB changes** need the clinical lead's approval and two clinical reviewers recorded in `reviewed_by` ([05](05-knowledge-base.md) section 6).

### 2.4 Continuous integration (CI)

Create `.github/workflows/ci.yml`. It runs on every push and every pull request:

```yaml
name: ci
on:
  push:
  pull_request:

jobs:
  checks:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
      - run: pip install -r requirements-dev.txt
      - run: ruff check .
      - run: ruff format --check .
      - run: pytest
```

Check the current major versions on the GitHub pages of `actions/checkout` and `actions/setup-python` when you create the file. Pin exact versions of `ruff`, `pytest` and every other tool in `requirements-dev.txt`, so CI and every laptop use the same versions.

The `pytest` run must include:
- unit tests for every component
- validation of every `kb/` file against its schema (Deepa adds this in Phase 1)
- the worked example test, with its exact numbers
- the regression suite: golden cases and prompt-injection cases ([11](11-evaluation.md) section 6)

Keep CI fast (a few minutes). Slow evaluations such as a full DDXPlus run go in a separate workflow that is started by hand or on a schedule.

### 2.5 Templates

**`.github/pull_request_template.md`**, shown in every new pull request:

```markdown
## What and why
Closes #<issue number>

## How I tested it
- [ ] Tests added or updated
- [ ] `pytest` passes locally

## Checklist
- [ ] No patient data, secrets or model weights in this change
- [ ] Documents updated if behaviour changed
- [ ] Schema change? All consumers approved
- [ ] KB change? Citation, population, quality grade and two clinical reviewers recorded
- [ ] Prompt or model change? Version bumped and model registry updated
```

**`.github/ISSUE_TEMPLATE/`**: add three issue templates, each a markdown file with a `name`, `about` and `labels` header:
- `task.md`: what to build, which document describes it, "done when"
- `bug.md`: what happened, what was expected, steps to reproduce (using synthetic data only)
- `kb-change.md`: the entry, the source, the population, the proposed number

---

## 3. Planning with issues, milestones and a project board

| GitHub feature | How we use it |
|----------------|---------------|
| **Issues** | One issue per task in [TEAM-PLAN](TEAM-PLAN.md) section 5, plus bugs and questions. Assign each to its owner. |
| **Milestones** | One per roadmap phase: `Phase 0` to `Phase 7`, holding that phase's issues. The milestone closes when its exit criteria in [ROADMAP](ROADMAP.md) are met. |
| **Labels** | Area: `data-path`, `kb-scoring`, `agents-verifiers`, `orchestrator-ui-eval`. Type: `task`, `bug`, `kb-change`, `schema-change`, `docs`, `question`. Status: `blocked`, `help-wanted`. Safety: `safety` for anything touching must-not-miss items, escalation or critical values. |
| **Project board** | Columns: **Backlog**, **This week**, **In progress**, **In review**, **Done**. Used in the Monday planning meeting. |

Write big tasks as several smaller issues. An issue that takes more than about three days of work is too big.

**Mark work that depends on someone else.** Write "Blocked by #12" in the issue, and add the `blocked` label until #12 is merged.

---

## 4. The daily workflow, step by step

### 4.1 Start a task

```bash
git switch main
git pull
git switch -c poojitha/14-finding-model
```

**Branch names:** `<your-name>/<issue-number>-<short-description>`, for example `deepa/22-kb-loader` or `hema/31-lab-interpreter`.

Move the issue to **In progress** on the board.

### 4.2 Work in small commits

```bash
git add src/ingestion/finding.py tests/test_finding.py
git commit -m "Add Finding model with schema validation (#14)"
```

- Add files by name. Avoid `git add .` until you have checked `git status`.
- Commit messages say **what** changed, in the present tense, with the issue number.
- Commit often. Push at least once a day so your work is backed up and visible:

```bash
git push -u origin poojitha/14-finding-model
```

### 4.3 Open a draft pull request early

Open a **draft pull request** as soon as you have something to show, even if it is not finished. Your partner can comment early, and CI runs on every push.

When it is ready:
1. CI is green.
2. The template checklist is complete.
3. Click **Ready for review**, then request your review partner (and any other code owners GitHub adds).
4. Move the issue to **In review**.

### 4.4 Keep your branch up to date

When `main` has moved on:

```bash
git fetch origin
git merge origin/main
```

If Git reports a **merge conflict**, open each file it lists, find the conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`), keep the right code, delete the markers, run the tests, then:

```bash
git add <file>
git commit
git push
```

If the conflict is in someone else's area, ask them before choosing. Never resolve a conflict by deleting their work.

### 4.5 Merge

After approval and a green CI run, the **author** clicks **Squash and merge**. The squash commit message keeps the issue reference (`Closes #14`), so the issue closes automatically. The branch is deleted automatically.

---

## 5. Reviewing

Your review partners are fixed ([TEAM-PLAN](TEAM-PLAN.md) section 4):

| Author | Reviewer |
|--------|----------|
| Poojitha | Hema |
| Hema | Deepa |
| Deepa | Kusuma |
| Kusuma | Poojitha |

### 5.1 What the reviewer checks

1. **Does it do what the issue and the document say?** Read the linked document section first.
2. **Tests:** is there a test for the normal case, the failure cases and the boundaries? Do the tests actually fail when the code is wrong?
3. **Design rules** ([README](../README.md)): every fact has a source; only confirmed facts move scores; the LLM never writes numbers; must-not-miss items are never dropped.
4. **Safety:** anything labelled `safety` gets a second reviewer from the team, and the clinical lead is told.
5. **Privacy:** no patient data, secrets or weights; nothing new logged that contains patient text.
6. **Readability:** could a new team member understand it?

### 5.2 How to review

- Review within **one working day**. A waiting pull request blocks someone.
- Use **Request changes** only for real problems. Use **Comment** for suggestions and questions.
- Be specific and kind: "This returns SUPPORT when the KB entry is missing. [08] says UNVERIFIABLE. Could you add a test for that case?" is better than "This is wrong."
- Prefix optional suggestions with **nit:**, so the author knows they can skip them.
- The author answers every comment, by changing the code or by explaining why not. The reviewer resolves the conversation.
- Reviewing teaches you your neighbour's area. That is part of the job, not an interruption.

---

## 6. Special kinds of change

| Change | Extra rule |
|--------|-----------|
| **Schema** | Label `schema-change`. Every consumer approves ([TEAM-PLAN](TEAM-PLAN.md) section 3). Merge the schema change **before** the code that depends on it, and update the example JSON in the documents in the same pull request. |
| **KB entry** | Opened from a `kb-change` issue. Must include citation, population, quality grade and the two clinical reviewers in `reviewed_by`. The clinical lead approves. The evaluation suite must not reduce must-not-miss recall ([05](05-knowledge-base.md) section 6). |
| **Prompt** | A changed prompt gets a new version number. Hema updates the model registry. The regression suite must pass. |
| **Model** | A new model or model version needs a model registry entry and, from Phase 4, a re-run of the evaluation before it is used. |
| **Document** | A design decision is made in a pull request that changes the document. Discuss in the pull request, not only in chat, so the reason is kept. |
| **CI or repository settings** | Kusuma's area. Talk to Kusuma first. |

---

## 7. Working in parallel without waiting for each other

Many tasks depend on another person's work. To avoid waiting:

1. **Agree the interface first.** The schemas in `schemas/` are the interfaces. Merge them first.
2. **Use stubs.** If Deepa's scorer needs Hema's verdicts before they exist, Deepa writes a small fake verifier that returns fixed verdicts. Hema's interface stub from Phase 0 exists for this reason.
3. **Keep pull requests small.** A pull request of a few hundred lines is reviewed in an hour. One of a few thousand lines waits for days.
4. **Say early when you are blocked.** Add the `blocked` label and mention the person in the issue.

---

## 8. Releases and tags

| Tag | Example | Who | When |
|-----|---------|-----|------|
| Software release | `release-0.1.0` | Kusuma | End of each phase, or before an evaluation run |
| KB version | `kb-0.2` | Deepa | Every KB release ([05](05-knowledge-base.md) section 6) |

For each software release, Kusuma writes **release notes** on GitHub: what changed, the KB version, the model and prompt versions, and the evaluation results. The run records ([09](09-orchestrator.md) section 6) refer to these tags, so every result can be traced to the exact code that produced it.

---

## 9. Weekly rhythm on GitHub

This follows the weekly rhythm in [ROADMAP](ROADMAP.md).

| When | What happens on GitHub |
|------|------------------------|
| **Monday** | Planning: move issues from **Backlog** to **This week**. Check that the four workloads are similar ([TEAM-PLAN](TEAM-PLAN.md) section 6). |
| **Daily** | Stand-up: everyone says what they did, what they will do, and what blocks them. Update your issues. Review any pull request waiting for you. |
| **Friday** | Demo something that runs from `main`. Kusuma shares the regression suite results. Close finished issues. |
| **Every 2 weeks** | The clinical lead reviews a sample of outputs and the open `kb-change` and `safety` issues. |

---

## 10. Getting help

| You need | Do this |
|----------|---------|
| A quick question about someone's area | Comment on the related issue or pull request and mention them |
| A longer question or an idea | Open an issue with the `question` label (or use GitHub Discussions if the team turns it on) |
| You are stuck for more than half a day | Add `help-wanted` and ask your review partner first |
| You broke `main` | Say so straight away. Revert your pull request with the **Revert** button on GitHub, then fix it calmly on a new branch. |
| You pushed something sensitive | Section 1: tell Poojitha and the clinical lead immediately |

Mistakes are normal. Hiding them is the only real problem.

---

## 11. Git commands you will use

| Command | What it does |
|---------|--------------|
| `git status` | Shows what has changed and what is staged |
| `git switch main` / `git switch -c <branch>` | Moves to `main` / creates a new branch |
| `git pull` | Gets the latest changes for the current branch |
| `git add <file>` | Stages a file for the next commit |
| `git diff` / `git diff --staged` | Shows unstaged / staged changes |
| `git commit -m "<message>"` | Saves the staged changes as a commit |
| `git push -u origin <branch>` | Uploads your branch the first time (later just `git push`) |
| `git fetch origin` then `git merge origin/main` | Brings the latest `main` into your branch |
| `git log --oneline` | Lists recent commits |
| `git restore <file>` | Throws away unstaged changes to a file (careful: they are lost) |

Practise these on a throwaway repository in Phase 0 before using them on the real one.
