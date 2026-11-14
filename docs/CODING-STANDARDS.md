# Coding standards and definition of done

Four people writing code in four styles makes a project hard to read, review and fix. These rules keep it one project. CI checks some of them automatically. Reviewers check the rest ([COLLABORATION](COLLABORATION.md) section 5).

---

## 1. Language and formatting

- **Python 3.12** everywhere ([SETUP](SETUP.md)).
- **ruff** formats and lints all code. Do not argue about formatting: run `ruff format .` and accept the result.
- Line length and lint rules live in `pyproject.toml`. Change them only in a pull request that Kusuma approves.

## 2. Names

| Thing | Style | Example |
|-------|-------|---------|
| Files and modules | `snake_case.py` | `lab_interpreter.py` |
| Functions and variables | `snake_case` | `unexplained_findings()` |
| Classes | `PascalCase` | `KBLinkChecker` |
| Constants | `UPPER_SNAKE_CASE` | `EXPERT_OPINION_LR_MIN = 0.5` |
| Test files | `test_<module>.py` | `test_score.py` |
| Test functions | `test_<what>_<condition>_<expected>` | `test_score_unconfirmed_finding_changes_nothing` |

Use the words from the [GLOSSARY](GLOSSARY.md) and the schemas: `finding`, `hypothesis`, `verdict`, `prior`, `p_raw`, `p_calibrated`, `trust_tier`. Do not invent synonyms (`symptom_obj`, `diag`, `prob`). One concept, one name, everywhere.

## 3. Types and data

- **Type hints on every function** signature, including the return type.
- Data that crosses a module boundary is a **Pydantic model from `src/common/`** ([INTERFACES](INTERFACES.md) section 1), never a loose `dict`.
- Use the enums in `src/common/types.py` (`TrustTier`, `Assertion`, `VerdictResult`) instead of raw strings like `"T1"` scattered in code.
- Validate data at the edges: when it enters the system (ingestion, KB load, LLM output) and before it is written to the graph.

## 4. Structure

- Follow the folder layout in the [README](../README.md) and the interfaces in [INTERFACES](INTERFACES.md).
- One module, one job. If a file passes about 400 lines, it probably has two jobs.
- Prefer **pure functions** for reasoning code: same inputs, same outputs, no side effects. The scorer, the KB lookups and the deterministic verifiers should all be pure.
- No global state. Pass dependencies in as arguments.
- Never call `datetime.now()`, `uuid4()` or `random` directly in reasoning code. Use the injected `Clock` and `IdFactory`, and seed any randomness ([INTERFACES](INTERFACES.md) section 1, rule 4).

## 5. Numbers

- Combine probabilities in **log-odds** ([07](07-reasoning-and-scoring.md) B1).
- Compare floats in tests with a tolerance: `pytest.approx(0.60, abs=1e-3)`, never `==`.
- Keep full precision in calculations. Round only for display.
- No clinical number is ever written in code. Priors, LRs, thresholds, cut-offs and weights live in `kb/` or in configuration, with a source.

## 6. Errors

- Raise the specific errors from `src/common/errors.py` ([INTERFACES](INTERFACES.md) section 10).
- **Never** write a bare `except:` or `except Exception: pass`. If you catch an error, either handle it in a way the documents describe or re-raise it.
- A failure that the design handles (tool down, invalid LLM output) must leave a trace: a log entry and, where the design says so, a visible warning on the screen.

## 7. Logging

- Use Python's `logging` module. Never use `print()` outside notebooks and scripts.
- Log **IDs and codes, never patient text**: `finding_id=f-0007 loinc=777-3`, not the note sentence or the patient's name ([03](03-privacy-security.md) section 6.2).
- Include the `encounter_id`, `run_id` and component name in every log line, so a run can be followed.
- Levels: `DEBUG` for details while developing, `INFO` for normal steps, `WARNING` for handled problems (UNVERIFIABLE, fallback), `ERROR` for failures that need a person.

## 8. Prompts and models

- Prompts live in `prompts/<prompt_id>/<version>.md`, never as strings in code.
- A changed prompt is a **new version** with a new file. The old one stays for replay.
- Every model in use has an entry in `registry/models.yaml`.
- Code refers to models by registry ID, not by a hard-coded name.

## 9. Dependencies

- Add a package only in a pull request that pins its exact version in `requirements-dev.txt` (or `requirements.txt` for runtime).
- Before adding it, check its **licence** and that it is maintained. Write one line in the pull request on why it is needed.
- Prefer the tools already named in the [README](../README.md).

## 10. Tests

- Use `pytest`. Tests live in `tests/`, mirroring `src/` (`src/reasoning/score.py` gets `tests/reasoning/test_score.py`).
- One behaviour per test, in three parts: set up, act, check.
- Test the normal case, the failure cases and the boundaries (just below, at and just above every limit).
- **Synthetic data only** in tests. Shared fakes and fixtures live in `tests/fakes/` and `eval/golden/`.
- The golden numbers come from `eval/golden/worked-example.json`. Never retype them in a test.
- A bug fix comes with a test that fails before the fix and passes after it.
- Tests must not need the internet or a real LLM. Use the fake LLM client.

## 11. Comments and docstrings

- Every public function has a short docstring: what it does, its inputs and outputs, and what it raises.
- Comments explain **why**, not what. `# group correlated findings so dengue CBC evidence counts once (07 B3)` is useful. `# loop over findings` is not.
- Link to the design section when code implements a rule: `(07 B2)`, `(09 section 2)`.

## 12. Notebooks

Notebooks (`notebooks/`) are for exploring and learning only. Code that another module needs is moved into `src/` with tests. Clear the outputs before committing, so no data is saved inside the notebook file.

---

## Definition of done

A task is **done** only when every item applies:

- [ ] The behaviour matches the linked design document and [INTERFACES](INTERFACES.md)
- [ ] Type hints and docstrings on all public functions
- [ ] Tests for the normal case, failures and boundaries, all passing
- [ ] `ruff check .`, `ruff format --check .` and `pytest` pass locally and in CI
- [ ] No patient data, secrets, weights or clinical numbers in code
- [ ] Logs contain IDs and codes only
- [ ] Documents updated if behaviour or an interface changed
- [ ] A decision record written if a design choice was made ([decisions](decisions/README.md))
- [ ] Hazard log updated if the change adds or affects a hazard ([HAZARD-LOG](HAZARD-LOG.md))
- [ ] Registry updated if a model or prompt changed
- [ ] Reviewed and approved by your review partner, then squash-merged
- [ ] The issue's "done when" line is true, and the issue is closed
