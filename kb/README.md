# Knowledge Base (KB)

Version: `kb-0.1`

> **WARNING: ALL VALUES IN THIS DIRECTORY ARE ILLUSTRATIVE PLACEHOLDERS.**
> These numbers are for engineering development and testing of the reasoning engine and do NOT represent approved clinical guidance.
> Clinical values must be curated with citations and approved by the senior clinical lead.

## Files
- `priors.csv`: Disease base probabilities by presenting complaint, demographic band, season, and region.
- `likelihood_ratios.yaml`: Evidence-to-disease likelihood ratios (LR+ and LR-) validated against `schemas/likelihood-ratio.schema.json`.
- `finding_groups.yaml`: Correlated finding sets that must be combined to prevent naive Bayes evidence double-counting.
- `must_not_miss/acute_fever.yaml`: Dangerous conditions, critical red-flag triggers, and mandatory rule-out tests.
- `tests.csv`: Diagnostic test catalogue with sensitivity, specificity, cost, turnaround time, and invasiveness.

