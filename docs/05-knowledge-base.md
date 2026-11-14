# 05. Knowledge base (KB)

**Job:** hold the curated medical knowledge the system reasons with. At runtime the KB is **read-only**. It changes only through a reviewed, versioned process.

Retrieval over guidelines and textbooks (RAG) can find text to cite, but it cannot say **how much** a finding should change a probability. That is why the KB is mainly structured tables that hold those numbers, with RAG used for citations and explanations.

---

## 1. What the KB contains

| Table | Used by | Contents |
|-------|---------|----------|
| **Priors** | Scorer | Starting probability of each disease for a presenting complaint, by age band, sex, region and season |
| **Likelihood ratios (LRs)** | Scorer, KB Link Checker | Finding → disease links with LR+ / LR-, source citation, population, quality grade |
| **Finding groups** | Scorer | Sets of correlated findings that must use one combined LR |
| **Must-not-miss lists** | Generator, Orchestrator | Dangerous diagnoses per presenting complaint, with alert thresholds and the rule-out tests |
| **Test catalogue** | Planner, Lab Interpreter | Sensitivity and specificity per disease, cost, invasiveness, turnaround, local availability, contraindications |
| **Local lab ranges** | Lab Interpreter | Reference and critical ranges from *our* lab, by age and sex |
| **Drug data** | Medication and ADR Checker | Interactions, drug-induced conditions (e.g. drug fever, drug-induced thrombocytopenia), contrast and radiation safety rules |
| **Terminology** | Ingestion, everywhere | SNOMED CT, LOINC, UCUM, drug codes, ICD-10 mapping |
| **Guideline corpus (RAG)** | Citation Entailment Judge, explanation text | Indexed passages from approved guidelines and textbooks |

## 2. Example rows

> **All numbers below are ILLUSTRATIVE placeholders to show the format. They are not clinical values.** Real values must come from cited studies and be reviewed by the clinical lead.

### Priors (`kb/priors.csv`)

```
complaint,disease_snomed,disease_name,age_band,season,region,prior,source,version
acute_fever,<code>,Dengue,18-60,monsoon,south_india,0.20,<local surveillance / study>,kb-0.1
acute_fever,<code>,Scrub typhus,18-60,monsoon,south_india,0.06,<study>,kb-0.1
```

### Likelihood ratios (`kb/likelihood_ratios.yaml`, schema in `schemas/likelihood-ratio.schema.json`)

```yaml
- id: lr-0042
  disease: {system: SNOMED-CT, code: "<code>", display: "Dengue"}
  finding: {system: SNOMED-CT, code: "<code>", display: "Thrombocytopenia"}
  finding_group: cbc_dengue_pattern      # correlated with leukopenia
  lr_positive: 3.0                       # ILLUSTRATIVE
  lr_negative: 0.5                       # ILLUSTRATIVE
  population: "adults with acute fever, endemic area, outpatient"
  source: {type: study, citation: "<author, journal, year, DOI>"}
  quality: moderate                      # high / moderate / low / expert-opinion
  reviewed_by: ["clin-lead-01", "clin-02"]
  version: kb-0.1
```

### Must-not-miss list (`kb/must_not_miss/acute_fever.yaml`)

A starting list to discuss. **It must be finalised by the clinical lead.**

| Condition | Why dangerous | Example red flags | Example rule-out step |
|-----------|---------------|-------------------|-----------------------|
| Sepsis / septic shock | Rapid deterioration, death | Hypotension, high respiratory rate, altered sensorium | Clinical assessment, lactate, cultures |
| Bacterial meningitis / encephalitis | Death, brain damage | Neck stiffness, altered sensorium, seizures | Lumbar puncture when safe |
| Severe malaria (esp. *P. falciparum*) | Cerebral malaria, organ failure | Altered sensorium, jaundice, low glucose, high parasitaemia | Smear / antigen test |
| Severe dengue | Plasma leakage, shock, bleeding | WHO warning signs: abdominal pain, persistent vomiting, mucosal bleeding, lethargy, rising haematocrit with falling platelets | Serial haematocrit and platelets, clinical review |
| Leptospirosis with organ involvement | Kidney failure, lung haemorrhage | Jaundice, low urine output, bleeding, flood water exposure | Creatinine, bilirubin, serology |
| Complicated scrub typhus | ARDS, meningoencephalitis, multi-organ failure | Breathlessness, low SpO2, altered sensorium, eschar | Scrub typhus IgM, clinical response |

Each item has:
- `alert_threshold`: the posterior above which the orchestrator escalates immediately
- `red_flag_findings`: any one present triggers escalation regardless of probability
- `rule_out_tests`: what the planner should suggest

### Test catalogue (`kb/tests.csv`)

```
test_code,test_name,target_disease,sensitivity,specificity,cost_inr,invasiveness,turnaround_hours,available_here,source
<loinc>,Dengue NS1 antigen,Dengue,0.80,0.97,<cost>,low,2,yes,<citation>   # ILLUSTRATIVE
```

Sensitivity often depends on the **day of illness** (e.g. NS1 is better early, IgM later). Store a `valid_days` range, or one row per range of days.

## 3. Where the numbers come from (in order of preference)

1. **Systematic reviews of diagnostic accuracy**, e.g. Cochrane diagnostic test accuracy reviews.
2. **Clinical diagnostic accuracy studies in a similar population** (India, endemic setting, adults, the same care level).
3. **The JAMA "Rational Clinical Examination" series**, which reports LRs for history and exam findings for many conditions.
4. **Local data** (later): LRs estimated from our own confirmed cases, once there are enough.
5. **Expert opinion:** allowed only with `quality: expert-opinion`, and only after two clinicians agree. These entries are listed in every evaluation report.

If no LR exists for a link, the link can still be **shown** to the clinician (with its citation), but it **does not change the score** (LR = 1).

## 4. Guideline corpus (for RAG and citations)

Candidate sources (check the licence of each before indexing):
- **WHO guidelines** (e.g. dengue, malaria)
- **India national programme guidance**, e.g. the National Center for Vector Borne Diseases Control (NCVBDC) for malaria and dengue
- **ICMR Standard Treatment Workflows (STWs).** Each STW document carries a copyright notice that forbids reproducing it without permission, so get written permission from ICMR before indexing them.
- Textbooks only under a licence that allows this use

RAG rules:
- Chunk by section, keep the source, edition, page and section with every chunk
- Store the corpus version. A citation always points to an exact chunk and version.
- Use retrieval for **citations and explanations**, never to produce numbers

## 5. Terminology licences (India)

| Standard | Licence note |
|----------|-------------|
| SNOMED CT | Free to use within India, but you need an **Affiliate Licence** obtained through NRCeS (downloads via SNOMED International's MLDS). Usage reports may be required. |
| LOINC | Has its own licence from Regenstrief Institute. Read and accept it. |
| ICD-10 | WHO licence terms apply |
| India drug codes | Check NRCeS / ABDM resources for the current standard |

## 6. Curation process

1. **Propose:** an engineer or clinician adds or edits an entry in a branch, with a citation.
2. **Review:** two clinicians check the number against the source and the population match.
3. **Test:** run the evaluation suite. The change must not reduce must-not-miss recall.
4. **Release:** merge, tag a new KB version (`kb-0.2`), record it in the registry.
5. **Audit:** every output records which KB version was used.

Review the whole KB on a fixed schedule (e.g. every 6 months) and whenever a cited guideline is updated.

## 7. Seasonal and regional priors

Fever causes in India change with season and region. Priors should come from:
- local hospital data (case mix by month)
- state or district surveillance reports where available
- published regional studies

Start coarse (e.g. two seasons, one region) and refine with local data. Report the source of every prior.
