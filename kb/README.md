# Knowledge Base (KB)

Version: each file and entry carries its own `version`. The app reports the version in `priors.csv` (now `kb-0.2`); `lab_derivations.yaml` is `kb-0.3`.

> **WARNING: ALL VALUES IN THIS DIRECTORY ARE ILLUSTRATIVE PLACEHOLDERS.**
> These numbers are for engineering development and testing of the reasoning engine and do NOT represent approved clinical guidance.
> Clinical values must be curated with citations and approved by the senior clinical lead.

## Files
- `priors.csv`: Disease base probabilities by presenting complaint, demographic band, season, and region.
- `likelihood_ratios.yaml`: Evidence-to-disease likelihood ratios (LR+ and LR-) validated against `schemas/likelihood-ratio.schema.json`.
- `finding_groups.yaml`: Correlated finding sets that must be combined to prevent naive Bayes evidence double-counting.
- `must_not_miss/acute_fever.yaml`: Dangerous conditions, critical red-flag triggers, and mandatory rule-out tests.
- `tests.csv`: Diagnostic test catalogue with sensitivity, specificity, cost, turnaround time, and invasiveness.
- `lab_derivations.yaml`: Rules that turn a lab or vital value into a derived concept (for example platelets < 150 gives Thrombocytopenia, SBP < 90 gives `derived:hypotension`). LR entries reference these concepts, never a raw LOINC code (docs/VALIDATION.md V-03).
- `calibration_map.json`: Hand-written example, **not fitted and not used**. Scores stay uncalibrated until a real tuning set exists (docs/VALIDATION.md I-04).

Codes with system `LOCAL` (for example `loc-dengue-ns1`) or prefix `derived:` are placeholders where a verified SNOMED CT or LOINC code has not been checked yet. Replace them only with codes looked up in the official browser, never from memory (docs/VALIDATION.md I-03).

